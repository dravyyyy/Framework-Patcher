/*
 * Sus Labs v1.0.6 — Stealth Pure-GOT Property Spoofer (libsuslabs_prop.so)
 * Zero external dependencies (libc + libdl only). 4KB & 16KB page-size safe.
 * - ZERO anonymous rwxp mmap pages and ZERO libc.so .text inline patching.
 * - Supports DT_JMPREL, DT_RELA/DT_REL, and Android packed DT_ANDROID_RELA/REL (APS2).
 * - Uses PT_LOAD + PT_GNU_RELRO segments for page protections (no /proc/self/maps spam).
 * - Hooks android_dlopen_ext & dlopen ONLY in libnativeloader.so's GOT so late-loaded
 *   DroidGuard ELFs (app_dg_cache/.../the.apk) are hooked before JNI_OnLoad runs.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <elf.h>
#include <jni.h>
#include <link.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/system_properties.h>
#include <unistd.h>

#ifdef __LP64__
#define ELF_R_SYM(i)  ELF64_R_SYM(i)
#define ELF_R_TYPE(i) ELF64_R_TYPE(i)
#define ELF_JUMP_SLOT R_AARCH64_JUMP_SLOT
#define ELF_GLOB_DAT  R_AARCH64_GLOB_DAT
typedef Elf64_Rela ElfRel;
#define USE_RELA 1
#else
#define ELF_R_SYM(i)  ELF32_R_SYM(i)
#define ELF_R_TYPE(i) ELF32_R_TYPE(i)
#define ELF_JUMP_SLOT R_ARM_JUMP_SLOT
#define ELF_GLOB_DAT  R_ARM_GLOB_DAT
typedef Elf32_Rel ElfRel;
#define USE_RELA 0
#endif

#ifndef R_AARCH64_JUMP_SLOT
#define R_AARCH64_JUMP_SLOT 1026
#endif
#ifndef R_AARCH64_GLOB_DAT
#define R_AARCH64_GLOB_DAT 1025
#endif
#ifndef R_ARM_JUMP_SLOT
#define R_ARM_JUMP_SLOT 22
#endif
#ifndef R_ARM_GLOB_DAT
#define R_ARM_GLOB_DAT 21
#endif

#ifndef DT_ANDROID_REL
#define DT_ANDROID_REL     0x6000000f
#define DT_ANDROID_RELSZ   0x60000010
#define DT_ANDROID_RELA    0x60000011
#define DT_ANDROID_RELASZ  0x60000012
#endif

#ifndef PT_GNU_RELRO
#define PT_GNU_RELRO 0x6474e552
#endif

#define RELOCATION_GROUPED_BY_INFO_FLAG         1
#define RELOCATION_GROUPED_BY_OFFSET_DELTA_FLAG 2
#define RELOCATION_GROUPED_BY_ADDEND_FLAG       4
#define RELOCATION_GROUP_HAS_ADDEND_FLAG        8

#define MAX_PROPS   96
#define MAX_KEY_LEN 96
#define MAX_VAL_LEN 256

typedef struct {
    char key[MAX_KEY_LEN];
    char val[MAX_VAL_LEN];
} PropEntry;

static pthread_mutex_t g_prop_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_hook_lock = PTHREAD_MUTEX_INITIALIZER;
static PropEntry g_props[MAX_PROPS];
static int g_prop_count = 0;
static int g_originals_ready = 0;
static __thread int t_in_dlopen_hook = 0;

typedef void (*prop_cb_t)(void *cookie, const char *name, const char *value, uint32_t serial);
typedef void (*orig_read_cb_t)(const prop_info *pi, prop_cb_t callback, void *cookie);
typedef int (*orig_prop_read_t)(const prop_info *pi, char *name, char *value);
typedef int (*orig_prop_get_t)(const char *name, char *value);
typedef void *(*orig_android_dlopen_ext_t)(const char *filename, int flags, const void *extinfo);
typedef void *(*orig_dlopen_t)(const char *filename, int flags);

static orig_read_cb_t g_orig_read_cb = NULL;
static orig_prop_read_t g_orig_prop_read = NULL;
static orig_prop_get_t g_orig_prop_get = NULL;
static orig_android_dlopen_ext_t g_orig_android_dlopen_ext = NULL;
static orig_dlopen_t g_orig_dlopen = NULL;

static int resolve_and_scan_got(void);

static int lookup_spoofed_prop(const char *name, char *out_buf, size_t out_sz) {
    if (!name || !out_buf || out_sz == 0) return 0;
    int found = 0;
    pthread_mutex_lock(&g_prop_lock);
    for (int i = 0; i < g_prop_count; i++) {
        if (strcmp(g_props[i].key, name) == 0) {
            strncpy(out_buf, g_props[i].val, out_sz - 1);
            out_buf[out_sz - 1] = '\0';
            found = 1;
            break;
        }
    }
    pthread_mutex_unlock(&g_prop_lock);
    return found;
}

typedef struct {
    prop_cb_t orig_cb;
    void *orig_cookie;
} CbWrap;

static void wrapped_prop_callback(void *cookie, const char *name, const char *value, uint32_t serial) {
    CbWrap *wrap = (CbWrap *)cookie;
    if (!wrap || !wrap->orig_cb) return;
    char spoofed[MAX_VAL_LEN];
    if (name && lookup_spoofed_prop(name, spoofed, sizeof(spoofed))) {
        wrap->orig_cb(wrap->orig_cookie, name, spoofed, serial);
        return;
    }
    wrap->orig_cb(wrap->orig_cookie, name, value, serial);
}

static void hooked_system_property_read_callback(const prop_info *pi, prop_cb_t callback, void *cookie) {
    if (!g_orig_read_cb) return;
    if (!callback) {
        g_orig_read_cb(pi, callback, cookie);
        return;
    }
    CbWrap wrap;
    wrap.orig_cb = callback;
    wrap.orig_cookie = cookie;
    g_orig_read_cb(pi, wrapped_prop_callback, &wrap);
}

typedef struct {
    char *out_name;
    char *out_value;
    int out_len;
} LegacyReadCtx;

static void legacy_read_bridge_cb(void *cookie, const char *name, const char *value, uint32_t serial) {
    (void)serial;
    LegacyReadCtx *ctx = (LegacyReadCtx *)cookie;
    if (!ctx) return;
    if (ctx->out_name && name) {
        size_t nlen = strlen(name);
        if (nlen >= 32) nlen = 31;
        memcpy(ctx->out_name, name, nlen);
        ctx->out_name[nlen] = '\0';
    }
    const char *final_val = value ? value : "";
    char spoofed[MAX_VAL_LEN];
    if (name && lookup_spoofed_prop(name, spoofed, sizeof(spoofed))) {
        final_val = spoofed;
    }
    size_t vlen = strlen(final_val);
    if (vlen >= PROP_VALUE_MAX) vlen = PROP_VALUE_MAX - 1;
    if (ctx->out_value) {
        memcpy(ctx->out_value, final_val, vlen);
        ctx->out_value[vlen] = '\0';
    }
    ctx->out_len = (int)vlen;
}

static int hooked_system_property_read(const prop_info *pi, char *name, char *value) {
    if (pi && g_orig_read_cb) {
        LegacyReadCtx ctx;
        ctx.out_name = name;
        ctx.out_value = value;
        ctx.out_len = 0;
        g_orig_read_cb(pi, legacy_read_bridge_cb, &ctx);
        return ctx.out_len;
    }
    return g_orig_prop_read ? g_orig_prop_read(pi, name, value) : 0;
}

static int hooked_system_property_get(const char *name, char *value) {
    char spoofed[MAX_VAL_LEN];
    if (name && value && lookup_spoofed_prop(name, spoofed, sizeof(spoofed))) {
        size_t len = strlen(spoofed);
        if (len >= PROP_VALUE_MAX) len = PROP_VALUE_MAX - 1;
        memcpy(value, spoofed, len);
        value[len] = '\0';
        return (int)len;
    }
    return g_orig_prop_get ? g_orig_prop_get(name, value) : 0;
}

static void *hooked_android_dlopen_ext(const char *filename, int flags, const void *extinfo) {
    if (!g_orig_android_dlopen_ext) return NULL;
    void *handle = g_orig_android_dlopen_ext(filename, flags, extinfo);
    if (handle && !t_in_dlopen_hook) {
        t_in_dlopen_hook = 1;
        resolve_and_scan_got();
        t_in_dlopen_hook = 0;
    }
    return handle;
}

static void *hooked_dlopen(const char *filename, int flags) {
    if (!g_orig_dlopen) return NULL;
    void *handle = g_orig_dlopen(filename, flags);
    if (handle && !t_in_dlopen_hook) {
        t_in_dlopen_hook = 1;
        resolve_and_scan_got();
        t_in_dlopen_hook = 0;
    }
    return handle;
}

static int addr_in_pt_load(const struct dl_phdr_info *info, uintptr_t addr, size_t len, int *out_prot) {
    uintptr_t base = (uintptr_t)info->dlpi_addr;
    int found = 0;
    int prot = PROT_READ;
    for (int i = 0; i < info->dlpi_phnum; i++) {
        const ElfW(Phdr) *ph = &info->dlpi_phdr[i];
        if (ph->p_type != PT_LOAD || ph->p_memsz == 0) continue;
        uintptr_t seg_start = base + (uintptr_t)ph->p_vaddr;
        uintptr_t seg_end = seg_start + (uintptr_t)ph->p_memsz;
        if (addr >= seg_start && (addr + len) <= seg_end) {
            prot = 0;
            if (ph->p_flags & PF_R) prot |= PROT_READ;
            if (ph->p_flags & PF_W) prot |= PROT_WRITE;
            if (ph->p_flags & PF_X) prot |= PROT_EXEC;
            found = 1;
            break;
        }
    }
    if (!found) return 0;
    for (int i = 0; i < info->dlpi_phnum; i++) {
        const ElfW(Phdr) *ph = &info->dlpi_phdr[i];
        if (ph->p_type != PT_GNU_RELRO || ph->p_memsz == 0) continue;
        uintptr_t r_start = base + (uintptr_t)ph->p_vaddr;
        uintptr_t r_end = r_start + (uintptr_t)ph->p_memsz;
        if (addr >= r_start && addr < r_end) {
            prot &= ~PROT_WRITE;
            break;
        }
    }
    if (out_prot) *out_prot = prot;
    return 1;
}

static uintptr_t resolve_dyn_ptr(const struct dl_phdr_info *info, uintptr_t val) {
    if (val == 0) return 0;
    if (addr_in_pt_load(info, val, 1, NULL)) return val;
    uintptr_t cand = (uintptr_t)info->dlpi_addr + val;
    if (addr_in_pt_load(info, cand, 1, NULL)) return cand;
    return 0;
}

static int patch_got_slot(const struct dl_phdr_info *info, void **slot, void *replacement) {
    if (!info || !slot || !replacement) return 0;
    int orig_prot = PROT_READ;
    if (!addr_in_pt_load(info, (uintptr_t)slot, sizeof(void *), &orig_prot)) return 0;
    if (*slot == replacement) return 1;

    long page_sz = sysconf(_SC_PAGESIZE);
    if (page_sz <= 0) page_sz = 4096;
    uintptr_t addr = (uintptr_t)slot;
    uintptr_t page_start = addr & ~(uintptr_t)(page_sz - 1);
    int need_restore = ((orig_prot & PROT_WRITE) == 0);
    if (need_restore) {
        if (mprotect((void *)page_start, (size_t)page_sz, orig_prot | PROT_WRITE) != 0) {
            return 0;
        }
    }
    *slot = replacement;
    __builtin___clear_cache((char *)slot, (char *)slot + sizeof(void *));
    if (need_restore) {
        mprotect((void *)page_start, (size_t)page_sz, orig_prot);
    }
    return 1;
}

static void *match_replacement(const char *sym_name, int is_nativeloader) {
    if (!sym_name) return NULL;
    if (is_nativeloader) {
        if (strcmp(sym_name, "android_dlopen_ext") == 0 && g_orig_android_dlopen_ext) {
            return (void *)&hooked_android_dlopen_ext;
        }
        if (strcmp(sym_name, "dlopen") == 0 && g_orig_dlopen) {
            return (void *)&hooked_dlopen;
        }
        return NULL;
    }
    if (strcmp(sym_name, "__system_property_read_callback") == 0 && g_orig_read_cb) {
        return (void *)&hooked_system_property_read_callback;
    }
    if (strcmp(sym_name, "__system_property_read") == 0 && (g_orig_read_cb || g_orig_prop_read)) {
        return (void *)&hooked_system_property_read;
    }
    if (strcmp(sym_name, "__system_property_get") == 0 && g_orig_prop_get) {
        return (void *)&hooked_system_property_get;
    }
    return NULL;
}

static void maybe_hook_rel(const struct dl_phdr_info *info, uintptr_t base,
                           const ElfW(Sym) *symtab, const char *strtab,
                           uintptr_t r_offset, uintptr_t r_info, int is_nativeloader) {
    uintptr_t rtype = ELF_R_TYPE(r_info);
    if (rtype != ELF_JUMP_SLOT && rtype != ELF_GLOB_DAT) return;
    uintptr_t sym_idx = ELF_R_SYM(r_info);
    const char *sym_name = strtab + symtab[sym_idx].st_name;
    void *repl = match_replacement(sym_name, is_nativeloader);
    if (repl) {
        void **slot = (void **)(base + r_offset);
        patch_got_slot(info, slot, repl);
    }
}

static void scan_reloc_table(const struct dl_phdr_info *info, uintptr_t base,
                             const ElfW(Sym) *symtab, const char *strtab,
                             const ElfRel *rels, size_t rel_bytes, int is_nativeloader) {
    if (!symtab || !strtab || !rels || rel_bytes == 0) return;
    size_t count = rel_bytes / sizeof(ElfRel);
    for (size_t i = 0; i < count; i++) {
        maybe_hook_rel(info, base, symtab, strtab,
                       (uintptr_t)rels[i].r_offset, (uintptr_t)rels[i].r_info, is_nativeloader);
    }
}

static int read_sleb128(const uint8_t **ptr, const uint8_t *end, int64_t *out) {
    uint64_t val = 0;
    unsigned shift = 0;
    uint8_t byte = 0;
    while (*ptr < end && shift < 64) {
        byte = *(*ptr)++;
        val |= ((uint64_t)(byte & 0x7F)) << shift;
        shift += 7;
        if ((byte & 0x80) == 0) break;
    }
    if (shift < 64 && (byte & 0x40)) {
        val |= (~0ULL) << shift;
    }
    *out = (int64_t)val;
    return 1;
}

static void scan_android_packed_relocs(const struct dl_phdr_info *info, uintptr_t base,
                                       const ElfW(Sym) *symtab, const char *strtab,
                                       const uint8_t *buf, size_t sz, int is_rela, int is_nativeloader) {
    if (!symtab || !strtab || !buf || sz < 8) return;
    if (memcmp(buf, "APS2", 4) != 0) return;
    const uint8_t *p = buf + 4;
    const uint8_t *end = buf + sz;
    int64_t remaining = 0, r_offset = 0;
    if (!read_sleb128(&p, end, &remaining) || !read_sleb128(&p, end, &r_offset)) return;

    int64_t r_addend = 0;
    while (remaining > 0 && p < end) {
        int64_t group_size = 0, group_flags = 0;
        if (!read_sleb128(&p, end, &group_size) || !read_sleb128(&p, end, &group_flags)) break;
        if (group_size <= 0 || group_size > remaining) break;

        int64_t group_off_delta = 0, group_r_info = 0;
        if (group_flags & RELOCATION_GROUPED_BY_OFFSET_DELTA_FLAG) {
            if (!read_sleb128(&p, end, &group_off_delta)) break;
        }
        if (group_flags & RELOCATION_GROUPED_BY_INFO_FLAG) {
            if (!read_sleb128(&p, end, &group_r_info)) break;
        }
        if (is_rela && (group_flags & RELOCATION_GROUP_HAS_ADDEND_FLAG) &&
            (group_flags & RELOCATION_GROUPED_BY_ADDEND_FLAG)) {
            int64_t delta_add = 0;
            if (!read_sleb128(&p, end, &delta_add)) break;
            r_addend += delta_add;
        }

        for (int64_t i = 0; i < group_size && p <= end; i++) {
            if (group_flags & RELOCATION_GROUPED_BY_OFFSET_DELTA_FLAG) {
                r_offset += group_off_delta;
            } else {
                int64_t d = 0;
                if (!read_sleb128(&p, end, &d)) return;
                r_offset += d;
            }
            int64_t r_info = group_r_info;
            if (!(group_flags & RELOCATION_GROUPED_BY_INFO_FLAG)) {
                if (!read_sleb128(&p, end, &r_info)) return;
            }
            if (is_rela && (group_flags & RELOCATION_GROUP_HAS_ADDEND_FLAG) &&
                !(group_flags & RELOCATION_GROUPED_BY_ADDEND_FLAG)) {
                int64_t delta_add = 0;
                if (!read_sleb128(&p, end, &delta_add)) return;
                r_addend += delta_add;
            }
            (void)r_addend;
            maybe_hook_rel(info, base, symtab, strtab,
                           (uintptr_t)r_offset, (uintptr_t)r_info, is_nativeloader);
        }
        remaining -= group_size;
    }
}

static int should_skip_elf(const char *name) {
    if (!name || name[0] == '\0') return 0;
    const char *skip[] = {
        "libsuslabs_prop", "/libc.so", "/libdl.so", "/libm.so", "/liblog.so",
        "/libc++", "/linker", "[vdso]", "/libart", "/libcrypto", "/libssl",
        "/libbinder", "/libjavacore", "/libopenjdk", "/libhwui", "/libvulkan",
        "/libEGL", "/libGLES", "/libui.so", "/libgui.so", NULL
    };
    if (strcmp(name, "libc.so") == 0 || strcmp(name, "libdl.so") == 0 ||
        strcmp(name, "linker64") == 0 || strcmp(name, "linker") == 0) {
        return 1;
    }
    for (int i = 0; skip[i] != NULL; i++) {
        if (strstr(name, skip[i]) != NULL) return 1;
    }
    return 0;
}

static int phdr_callback(struct dl_phdr_info *info, size_t size, void *data) {
    (void)size;
    (void)data;
    if (!info || !info->dlpi_phdr || info->dlpi_phnum == 0) return 0;

    int is_nativeloader = (info->dlpi_name != NULL && strstr(info->dlpi_name, "libnativeloader.so") != NULL);
    if (!is_nativeloader && should_skip_elf(info->dlpi_name)) return 0;

    uintptr_t base = (uintptr_t)info->dlpi_addr;
    const ElfW(Dyn) *dyn = NULL;
    for (int i = 0; i < info->dlpi_phnum; i++) {
        if (info->dlpi_phdr[i].p_type == PT_DYNAMIC) {
            dyn = (const ElfW(Dyn) *)(base + info->dlpi_phdr[i].p_vaddr);
            break;
        }
    }
    if (!dyn) return 0;

    const ElfW(Sym) *symtab = NULL;
    const char *strtab = NULL;
    const ElfRel *jmprel = NULL;
    size_t pltrelsz = 0;
    const ElfRel *rel = NULL;
    size_t relsz = 0;
    const uint8_t *android_rel = NULL;
    size_t android_relsz = 0;
    int android_is_rela = USE_RELA;

    for (const ElfW(Dyn) *d = dyn; d->d_tag != DT_NULL; d++) {
        switch (d->d_tag) {
            case DT_SYMTAB:
                symtab = (const ElfW(Sym) *)resolve_dyn_ptr(info, (uintptr_t)d->d_un.d_ptr);
                break;
            case DT_STRTAB:
                strtab = (const char *)resolve_dyn_ptr(info, (uintptr_t)d->d_un.d_ptr);
                break;
            case DT_JMPREL:
                jmprel = (const ElfRel *)resolve_dyn_ptr(info, (uintptr_t)d->d_un.d_ptr);
                break;
            case DT_PLTRELSZ:
                pltrelsz = (size_t)d->d_un.d_val;
                break;
#if USE_RELA
            case DT_RELA:
                rel = (const ElfRel *)resolve_dyn_ptr(info, (uintptr_t)d->d_un.d_ptr);
                break;
            case DT_RELASZ:
                relsz = (size_t)d->d_un.d_val;
                break;
            case DT_ANDROID_RELA:
                android_rel = (const uint8_t *)resolve_dyn_ptr(info, (uintptr_t)d->d_un.d_ptr);
                android_is_rela = 1;
                break;
            case DT_ANDROID_RELASZ:
                android_relsz = (size_t)d->d_un.d_val;
                break;
#else
            case DT_REL:
                rel = (const ElfRel *)resolve_dyn_ptr(info, (uintptr_t)d->d_un.d_ptr);
                break;
            case DT_RELSZ:
                relsz = (size_t)d->d_un.d_val;
                break;
            case DT_ANDROID_REL:
                android_rel = (const uint8_t *)resolve_dyn_ptr(info, (uintptr_t)d->d_un.d_ptr);
                android_is_rela = 0;
                break;
            case DT_ANDROID_RELSZ:
                android_relsz = (size_t)d->d_un.d_val;
                break;
#endif
            default:
                break;
        }
    }

    if (symtab && strtab) {
        if (jmprel && pltrelsz > 0) {
            scan_reloc_table(info, base, symtab, strtab, jmprel, pltrelsz, is_nativeloader);
        }
        if (rel && relsz > 0) {
            scan_reloc_table(info, base, symtab, strtab, rel, relsz, is_nativeloader);
        }
        if (android_rel && android_relsz > 0) {
            scan_android_packed_relocs(info, base, symtab, strtab, android_rel, android_relsz, android_is_rela, is_nativeloader);
        }
    }
    return 0;
}

static int resolve_and_scan_got(void) {
    pthread_mutex_lock(&g_hook_lock);
    if (!g_originals_ready) {
        void *libc = dlopen("libc.so", RTLD_NOW | RTLD_NOLOAD);
        if (!libc) libc = dlopen("libc.so", RTLD_NOW);
        if (libc) {
            g_orig_read_cb = (orig_read_cb_t)dlsym(libc, "__system_property_read_callback");
            g_orig_prop_read = (orig_prop_read_t)dlsym(libc, "__system_property_read");
            g_orig_prop_get = (orig_prop_get_t)dlsym(libc, "__system_property_get");
            g_originals_ready = (g_orig_read_cb != NULL || g_orig_prop_read != NULL || g_orig_prop_get != NULL);
        }
        void *libdl = dlopen("libdl.so", RTLD_NOW | RTLD_NOLOAD);
        if (!libdl) libdl = dlopen("libdl.so", RTLD_NOW);
        if (libdl) {
            g_orig_android_dlopen_ext = (orig_android_dlopen_ext_t)dlsym(libdl, "android_dlopen_ext");
            g_orig_dlopen = (orig_dlopen_t)dlsym(libdl, "dlopen");
        }
        if (!g_orig_android_dlopen_ext) {
            g_orig_android_dlopen_ext = (orig_android_dlopen_ext_t)dlsym(RTLD_DEFAULT, "android_dlopen_ext");
        }
        if (!g_orig_dlopen) {
            g_orig_dlopen = (orig_dlopen_t)dlsym(RTLD_DEFAULT, "dlopen");
        }
    }
    if (g_originals_ready) {
        dl_iterate_phdr(phdr_callback, NULL);
    }
    int ok = g_originals_ready;
    pthread_mutex_unlock(&g_hook_lock);
    return ok;
}

JNIEXPORT jboolean JNICALL
Java_com_internal_KeyboxEngine_nativeApplyProps(JNIEnv *env, jclass clazz,
                                                jobjectArray keys, jobjectArray vals) {
    (void)clazz;
    if (!env || !keys || !vals) return JNI_FALSE;

    jsize klen = (*env)->GetArrayLength(env, keys);
    jsize vlen = (*env)->GetArrayLength(env, vals);
    jsize n = klen < vlen ? klen : vlen;
    if (n <= 0) return JNI_FALSE;
    if (n > MAX_PROPS) n = MAX_PROPS;

    pthread_mutex_lock(&g_prop_lock);
    g_prop_count = 0;
    for (jsize i = 0; i < n; i++) {
        jstring jk = (jstring)(*env)->GetObjectArrayElement(env, keys, i);
        jstring jv = (jstring)(*env)->GetObjectArrayElement(env, vals, i);
        if (jk && jv) {
            const char *ck = (*env)->GetStringUTFChars(env, jk, NULL);
            const char *cv = (*env)->GetStringUTFChars(env, jv, NULL);
            if (ck && cv && ck[0] != '\0') {
                strncpy(g_props[g_prop_count].key, ck, MAX_KEY_LEN - 1);
                g_props[g_prop_count].key[MAX_KEY_LEN - 1] = '\0';
                strncpy(g_props[g_prop_count].val, cv, MAX_VAL_LEN - 1);
                g_props[g_prop_count].val[MAX_VAL_LEN - 1] = '\0';
                g_prop_count++;
            }
            if (ck) (*env)->ReleaseStringUTFChars(env, jk, ck);
            if (cv) (*env)->ReleaseStringUTFChars(env, jv, cv);
        }
        if (jk) (*env)->DeleteLocalRef(env, jk);
        if (jv) (*env)->DeleteLocalRef(env, jv);
    }
    pthread_mutex_unlock(&g_prop_lock);

    return resolve_and_scan_got() ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT jboolean JNICALL
Java_com_internal_KeyboxEngine_nativeRescanProps(JNIEnv *env, jclass clazz) {
    (void)env;
    (void)clazz;
    return resolve_and_scan_got() ? JNI_TRUE : JNI_FALSE;
}

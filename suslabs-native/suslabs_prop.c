/*
 * Sus Labs v1.0.5 — Stealth Pure-GOT Property Spoofer (libsuslabs_prop.so)
 * Zero external dependencies (libc + libdl only). 4KB & 16KB page-size safe.
 * - ZERO anonymous rwxp mmap pages and ZERO libc.so .text inline patching
 *   (avoids DroidGuard /proc/self/maps rwxp and libc integrity checks).
 * - Never hooks dlopen or dlsym. Hooks android_dlopen_ext ONLY in
 *   libnativeloader.so's GOT (which passes explicit android_dlextinfo
 *   namespaces) so late-loaded DroidGuard ELFs (app_dg_cache/.../the.apk)
 *   are GOT-hooked immediately upon load, BEFORE JNI_OnLoad or native
 *   property reads execute.
 * - Pure RELRO-restoring GOT/PLT hooking of __system_property_read_callback,
 *   __system_property_read, and __system_property_get.
 * - Exports nativeRescanProps() as an on-demand fallback rescan trigger.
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

static orig_read_cb_t g_orig_read_cb = NULL;
static orig_prop_read_t g_orig_prop_read = NULL;
static orig_prop_get_t g_orig_prop_get = NULL;
static orig_android_dlopen_ext_t g_orig_android_dlopen_ext = NULL;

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
        if (nlen >= 32) nlen = 31; /* PROP_NAME_MAX legacy bound */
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

static int query_page_prot(uintptr_t addr) {
    FILE *fp = fopen("/proc/self/maps", "r");
    if (!fp) return PROT_READ;
    char line[512];
    int prot = PROT_READ;
    while (fgets(line, sizeof(line), fp)) {
        unsigned long long s = 0, e = 0;
        char perms[8] = {0};
        if (sscanf(line, "%llx-%llx %4s", &s, &e, perms) == 3) {
            if (addr >= (uintptr_t)s && addr < (uintptr_t)e) {
                prot = 0;
                if (perms[0] == 'r') prot |= PROT_READ;
                if (perms[1] == 'w') prot |= PROT_WRITE;
                if (perms[2] == 'x') prot |= PROT_EXEC;
                break;
            }
        }
    }
    fclose(fp);
    return prot;
}

static int patch_got_slot(void **slot, void *replacement) {
    if (!slot || !replacement) return 0;
    if (*slot == replacement) return 1;
    long page_sz = sysconf(_SC_PAGESIZE);
    if (page_sz <= 0) page_sz = 4096;
    uintptr_t addr = (uintptr_t)slot;
    uintptr_t page_start = addr & ~(uintptr_t)(page_sz - 1);
    int orig_prot = query_page_prot(addr);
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

static void scan_reloc_table(uintptr_t base, const ElfW(Sym) *symtab, const char *strtab,
                             const ElfRel *rels, size_t rel_bytes, int is_nativeloader) {
    if (!symtab || !strtab || !rels || rel_bytes == 0) return;
    size_t count = rel_bytes / sizeof(ElfRel);
    for (size_t i = 0; i < count; i++) {
        uintptr_t rtype = ELF_R_TYPE(rels[i].r_info);
        if (rtype != ELF_JUMP_SLOT && rtype != ELF_GLOB_DAT) continue;
        uintptr_t sym_idx = ELF_R_SYM(rels[i].r_info);
        const char *sym_name = strtab + symtab[sym_idx].st_name;
        void *repl = match_replacement(sym_name, is_nativeloader);
        if (repl) {
            void **slot = (void **)(base + rels[i].r_offset);
            patch_got_slot(slot, repl);
        }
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

    for (const ElfW(Dyn) *d = dyn; d->d_tag != DT_NULL; d++) {
        switch (d->d_tag) {
            case DT_SYMTAB:
                symtab = (const ElfW(Sym) *)(d->d_un.d_ptr > base ? d->d_un.d_ptr : base + d->d_un.d_ptr);
                break;
            case DT_STRTAB:
                strtab = (const char *)(d->d_un.d_ptr > base ? d->d_un.d_ptr : base + d->d_un.d_ptr);
                break;
            case DT_JMPREL:
                jmprel = (const ElfRel *)(d->d_un.d_ptr > base ? d->d_un.d_ptr : base + d->d_un.d_ptr);
                break;
            case DT_PLTRELSZ:
                pltrelsz = (size_t)d->d_un.d_val;
                break;
#if USE_RELA
            case DT_RELA:
                rel = (const ElfRel *)(d->d_un.d_ptr > base ? d->d_un.d_ptr : base + d->d_un.d_ptr);
                break;
            case DT_RELASZ:
                relsz = (size_t)d->d_un.d_val;
                break;
#else
            case DT_REL:
                rel = (const ElfRel *)(d->d_un.d_ptr > base ? d->d_un.d_ptr : base + d->d_un.d_ptr);
                break;
            case DT_RELSZ:
                relsz = (size_t)d->d_un.d_val;
                break;
#endif
            default:
                break;
        }
    }

    if (symtab && strtab) {
        if (jmprel && pltrelsz > 0) {
            scan_reloc_table(base, symtab, strtab, jmprel, pltrelsz, is_nativeloader);
        }
        if (rel && relsz > 0) {
            scan_reloc_table(base, symtab, strtab, rel, relsz, is_nativeloader);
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
        }
        if (!g_orig_android_dlopen_ext) {
            g_orig_android_dlopen_ext = (orig_android_dlopen_ext_t)dlsym(RTLD_DEFAULT, "android_dlopen_ext");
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

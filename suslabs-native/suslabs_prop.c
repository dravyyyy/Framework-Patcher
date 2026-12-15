/*
 * Sus Labs v1.0.2 — Namespace-Safe Pure-C11 Property Spoofer (libsuslabs_prop.so)
 * Zero external dependencies (libc + libdl only). 4KB & 16KB page-size safe.
 * - Never hooks dlopen/android_dlopen_ext/dlsym (preserves GMS linker namespace).
 * - Prefers ARM64 inline trampoline on __system_property_read_callback &
 *   __system_property_get in libc.so so future dlopen'd DroidGuard libraries are
 *   automatically intercepted.
 * - Automatically falls back to safe GOT/PLT hooking of property getters only
 *   (including libandroid_runtime.so) if SELinux denies libc execmod.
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

#define MAX_PROPS   64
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
static int g_inline_installed = 0;
static int g_got_installed = 0;

typedef void (*prop_cb_t)(void *cookie, const char *name, const char *value, uint32_t serial);
typedef void (*orig_read_cb_t)(const prop_info *pi, prop_cb_t callback, void *cookie);
typedef int (*orig_prop_get_t)(const char *name, char *value);

static orig_read_cb_t g_orig_read_cb = NULL;
static orig_prop_get_t g_orig_prop_get = NULL;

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

#if defined(__aarch64__)
static inline int64_t sign_ext(uint64_t val, int bits) {
    uint64_t m = 1ULL << (bits - 1);
    return (int64_t)((val ^ m) - m);
}

static void emit_u32(uint32_t **p, uint32_t v) {
    **p = v;
    (*p)++;
}

static void emit_u64(uint32_t **p, uint64_t v) {
    emit_u32(p, (uint32_t)(v & 0xFFFFFFFFULL));
    emit_u32(p, (uint32_t)(v >> 32));
}

static void emit_abs_jump(uint32_t **p, uint32_t scratch_reg, uint64_t target) {
    emit_u32(p, 0x58000040U | (scratch_reg & 31U));        /* LDR Xr, #8 */
    emit_u32(p, 0xD61F0000U | ((scratch_reg & 31U) << 5)); /* BR Xr */
    emit_u64(p, target);
}

static int relocate_arm64_insn(uint32_t insn, uint64_t orig_pc, int is_last, uint32_t **out) {
    /* Bail out if function ends before 16-byte patch window (RET / BR) */
    if (!is_last &&
        ((insn & 0xFFFFFC1FU) == 0xD65F0000U ||
         (insn & 0xFFFFFC1FU) == 0xD61F0000U)) {
        return 0;
    }
    /* ADRP Xd, imm */
    if ((insn & 0x9F000000U) == 0x90000000U) {
        uint32_t rd = insn & 31U;
        uint64_t imm = (((insn >> 5) & 0x7FFFFU) << 2) | ((insn >> 29) & 3U);
        uint64_t target = (orig_pc & ~0xFFFULL) + (uint64_t)(sign_ext(imm, 21) << 12);
        emit_u32(out, 0x58000040U | rd); /* LDR Xd, #8 */
        emit_u32(out, 0x14000003U);      /* B +12 (skip 8-byte literal) */
        emit_u64(out, target);
        return 1;
    }
    /* ADR Xd, imm */
    if ((insn & 0x9F000000U) == 0x10000000U) {
        uint32_t rd = insn & 31U;
        uint64_t imm = (((insn >> 5) & 0x7FFFFU) << 2) | ((insn >> 29) & 3U);
        uint64_t target = orig_pc + (uint64_t)sign_ext(imm, 21);
        emit_u32(out, 0x58000040U | rd); /* LDR Xd, #8 */
        emit_u32(out, 0x14000003U);      /* B +12 */
        emit_u64(out, target);
        return 1;
    }
    /* B imm26 */
    if ((insn & 0xFC000000U) == 0x14000000U) {
        uint64_t target = orig_pc + (uint64_t)(sign_ext(insn & 0x3FFFFFFU, 26) << 2);
        emit_abs_jump(out, 17, target);
        return 1;
    }
    /* BL imm26 */
    if ((insn & 0xFC000000U) == 0x94000000U) {
        uint64_t target = orig_pc + (uint64_t)(sign_ext(insn & 0x3FFFFFFU, 26) << 2);
        emit_u32(out, 0x100000BEU); /* ADR X30, #20 (return right after .quad) */
        emit_abs_jump(out, 17, target);
        return 1;
    }
    /* B.cond / CBZ / CBNZ / TBZ / TBNZ / LDR literal -> bail to safe GOT fallback */
    if ((insn & 0xFF000010U) == 0x54000000U ||
        (insn & 0x7E000000U) == 0x34000000U ||
        (insn & 0x7E000000U) == 0x36000000U ||
        (insn & 0x3B000000U) == 0x18000000U) {
        return 0;
    }
    emit_u32(out, insn);
    return 1;
}

static int install_arm64_inline_hook(void *target_fn, void *hook_fn, void **trampoline_out) {
    if (!target_fn || !hook_fn || !trampoline_out) return 0;
    long page_sz = sysconf(_SC_PAGESIZE);
    if (page_sz <= 0) page_sz = 4096;

    const uint32_t *src = (const uint32_t *)target_fn;
    /* Preserve leading BTI landing pad if present on ARMv8.5+ libc */
    int skip_bti = ((src[0] & 0xFFFFFF3FU) == 0xD503241FU) ? 1 : 0;
    const uint32_t *patch_src = src + skip_bti;

    uint32_t *tramp = (uint32_t *)mmap(NULL, (size_t)page_sz,
                                       PROT_READ | PROT_WRITE | PROT_EXEC,
                                       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (tramp == MAP_FAILED) return 0;

    uint32_t *cur = tramp;
    for (int i = 0; i < 4; i++) {
        if (!relocate_arm64_insn(patch_src[i], (uint64_t)(uintptr_t)(patch_src + i), i == 3, &cur)) {
            munmap(tramp, (size_t)page_sz);
            return 0;
        }
    }
    emit_abs_jump(&cur, 17, (uint64_t)(uintptr_t)(patch_src + 4));
    __builtin___clear_cache((char *)tramp, (char *)cur);

    uintptr_t patch_addr = (uintptr_t)patch_src;
    int orig_prot = query_page_prot(patch_addr);
    if ((orig_prot & PROT_EXEC) == 0) orig_prot |= PROT_READ | PROT_EXEC;
    uintptr_t start = patch_addr & ~(uintptr_t)(page_sz - 1);
    uintptr_t end = (patch_addr + 16 + (uintptr_t)page_sz - 1) & ~(uintptr_t)(page_sz - 1);
    if (mprotect((void *)start, (size_t)(end - start), orig_prot | PROT_WRITE) != 0) {
        munmap(tramp, (size_t)page_sz);
        return 0;
    }

    uint32_t *patch = (uint32_t *)patch_addr;
    emit_abs_jump(&patch, 16, (uint64_t)(uintptr_t)hook_fn);
    __builtin___clear_cache((char *)patch_addr, (char *)patch_addr + 16);
    mprotect((void *)start, (size_t)(end - start), orig_prot);

    *trampoline_out = (void *)tramp;
    return 1;
}
#endif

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

static void *match_replacement(const char *sym_name) {
    if (!sym_name) return NULL;
    if (strcmp(sym_name, "__system_property_read_callback") == 0 && g_orig_read_cb) {
        return (void *)&hooked_system_property_read_callback;
    }
    if (strcmp(sym_name, "__system_property_get") == 0 && g_orig_prop_get) {
        return (void *)&hooked_system_property_get;
    }
    return NULL;
}

static void scan_reloc_table(uintptr_t base, const ElfW(Sym) *symtab, const char *strtab,
                             const ElfRel *rels, size_t rel_bytes) {
    if (!symtab || !strtab || !rels || rel_bytes == 0) return;
    size_t count = rel_bytes / sizeof(ElfRel);
    for (size_t i = 0; i < count; i++) {
        uintptr_t rtype = ELF_R_TYPE(rels[i].r_info);
        if (rtype != ELF_JUMP_SLOT && rtype != ELF_GLOB_DAT) continue;
        uintptr_t sym_idx = ELF_R_SYM(rels[i].r_info);
        const char *sym_name = strtab + symtab[sym_idx].st_name;
        void *repl = match_replacement(sym_name);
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
        "/linker", "[vdso]", "/libart", "/libhwui", "/libvulkan", "/libEGL",
        "/libGLES", NULL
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
    if (should_skip_elf(info->dlpi_name)) return 0;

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
            scan_reloc_table(base, symtab, strtab, jmprel, pltrelsz);
        }
        if (rel && relsz > 0) {
            scan_reloc_table(base, symtab, strtab, rel, relsz);
        }
    }
    return 0;
}

static void install_hooks_once(void) {
    pthread_mutex_lock(&g_hook_lock);
    if (g_inline_installed || g_got_installed) {
        pthread_mutex_unlock(&g_hook_lock);
        return;
    }

    void *libc = dlopen("libc.so", RTLD_NOW | RTLD_NOLOAD);
    if (!libc) libc = dlopen("libc.so", RTLD_NOW);
    if (!libc) {
        pthread_mutex_unlock(&g_hook_lock);
        return;
    }

    void *sym_read_cb = dlsym(libc, "__system_property_read_callback");
    void *sym_prop_get = dlsym(libc, "__system_property_get");

    g_orig_read_cb = (orig_read_cb_t)sym_read_cb;
    g_orig_prop_get = (orig_prop_get_t)sym_prop_get;

#if defined(__aarch64__)
    void *tramp_cb = NULL;
    if (sym_read_cb && install_arm64_inline_hook(sym_read_cb, (void *)&hooked_system_property_read_callback, &tramp_cb)) {
        g_orig_read_cb = (orig_read_cb_t)tramp_cb;
        g_inline_installed = 1;
        void *tramp_get = NULL;
        if (sym_prop_get && install_arm64_inline_hook(sym_prop_get, (void *)&hooked_system_property_get, &tramp_get)) {
            g_orig_prop_get = (orig_prop_get_t)tramp_get;
        }
        pthread_mutex_unlock(&g_hook_lock);
        return;
    }
#endif

    /* Fallback: namespace-safe GOT/PLT hook on property getters only */
    dl_iterate_phdr(phdr_callback, NULL);
    g_got_installed = 1;
    pthread_mutex_unlock(&g_hook_lock);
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

    install_hooks_once();
    return (g_inline_installed || g_got_installed) ? JNI_TRUE : JNI_FALSE;
}

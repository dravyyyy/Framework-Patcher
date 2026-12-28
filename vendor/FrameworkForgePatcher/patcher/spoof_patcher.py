#!/usr/bin/env python3
"""Spoofing (PIF, Google Photos, Per-App Device Spoof) & Complete FLAG_SECURE Bypass Patcher."""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

from .common import (
    assemble_smali,
    disassemble_dex,
    inject_after_prologue,
    make_diff,
    repack_archive,
    sha256_file,
)


# ==========================================
# PIF / SPOOF HOOKS
# ==========================================


def patch_activity_thread(content: str) -> str:
    pattern = re.compile(
        r"(iput-object\s+([vp]\d+),\s*([vp]\d+),\s*Landroid/app/ActivityThread;->mBoundApplication:Landroid/app/ActivityThread\$AppBindData;)"
    )
    m = pattern.search(content)
    if not m:
        raise ValueError("Could not find mBoundApplication assignment anchor in ActivityThread.smali")

    reg = m.group(2)
    hook = (
        f"\n\n    # --- Native Spoof Hook ---\n"
        f"    invoke-static/range {{{reg} .. {reg}}}, Landroid/security/spoof/NativeSpoofHook;->init(Ljava/lang/Object;)V\n"
        f"    # -------------------------"
    )
    return content[: m.end()] + hook + content[m.end() :]


def patch_application_package_manager(content: str) -> str:
    resolved = _resolve_method_header(content, ".method public hasSystemFeature(Ljava/lang/String;I)Z")
    if not resolved:
        raise ValueError("Could not find hasSystemFeature(Ljava/lang/String;I)Z in ApplicationPackageManager.smali")
    if "NativeSpoofHook;->hasSystemFeature" in content:
        return content
    hook = '''    # --- Native Spoof SystemFeature Hook ---
    invoke-static/range {p1 .. p2}, Landroid/security/spoof/NativeSpoofHook;->hasSystemFeature(Ljava/lang/String;I)Ljava/lang/Boolean;
    move-result-object v0
    if-eqz v0, :cond_stock_has_feature
    invoke-virtual {v0}, Ljava/lang/Boolean;->booleanValue()Z
    move-result v0
    return v0
    :cond_stock_has_feature
    # ---------------------------------------'''
    return inject_after_prologue(content, resolved, hook, "ApplicationPackageManager.hasSystemFeature", min_locals=1)



def patch_build_fields(content: str) -> str:
    fields = [
        "BRAND",
        "BRAND_FOR_ATTESTATION",
        "DEVICE",
        "DEVICE_FOR_ATTESTATION",
        "FINGERPRINT",
        "HARDWARE",
        "ID",
        "MANUFACTURER",
        "MANUFACTURER_FOR_ATTESTATION",
        "MODEL",
        "MODEL_FOR_ATTESTATION",
        "PRODUCT",
        "PRODUCT_FOR_ATTESTATION",
        "TAGS",
        "TYPE",
        "USER",
    ]
    patched = content
    for f in fields:
        patched = re.sub(
            rf"^(\.field public static(?: [a-z\-]+)*) final([^\r\n]*? {f}:Ljava/lang/String;)(?:\s*=\s*[^\r\n]*)?$",
            r"\1\2 = null",
            patched,
            flags=re.MULTILINE,
        )
    return re.sub(
        r"^(\.field public static(?: [a-z\-]+)*) final([^\r\n]*? TIME:J)",
        r"\1\2",
        patched,
        flags=re.MULTILINE,
    )



def patch_build_version_fields(content: str) -> str:
    fields = [
        "RELEASE",
        "RELEASE_OR_CODENAME",
        "RELEASE_OR_PREVIEW_DISPLAY",
        "SECURITY_PATCH",
        "DEVICE_INITIAL_SDK_INT",
        "INCREMENTAL",
    ]
    patched = content
    for f in fields:
        patched = re.sub(
            rf"(\.field public static(?: [a-z\-]+)*) final(.*? {f}:[^\s]+)",
            r"\1\2",
            patched,
        )
    return patched


def patch_system_properties(content: str) -> str:
    specs = [
        (
            ".method public static get(Ljava/lang/String;)Ljava/lang/String;",
            "SystemProperties.get(String)",
            '''    # --- Native Spoof SystemProperties Hook ---
    invoke-static/range {p0 .. p0}, Landroid/security/spoof/NativeSpoofHook;->onGetProperty(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    if-eqz v0, :cond_stock_get
    return-object v0
    :cond_stock_get
    # ------------------------------------------''',
        ),
        (
            ".method public static get(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;",
            "SystemProperties.get(String, String)",
            '''    # --- Native Spoof SystemProperties Hook ---
    invoke-static/range {p0 .. p1}, Landroid/security/spoof/NativeSpoofHook;->onGetProperty(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    if-eqz v0, :cond_stock_get_def
    return-object v0
    :cond_stock_get_def
    # ------------------------------------------''',
        ),
        (
            ".method public static getInt(Ljava/lang/String;I)I",
            "SystemProperties.getInt(String, int)",
            '''    # --- Native Spoof SystemProperties Hook ---
    invoke-static/range {p0 .. p1}, Landroid/security/spoof/NativeSpoofHook;->onGetIntProperty(Ljava/lang/String;I)Ljava/lang/Integer;
    move-result-object v0
    if-eqz v0, :cond_stock_get_int
    invoke-virtual {v0}, Ljava/lang/Integer;->intValue()I
    move-result v0
    return v0
    :cond_stock_get_int
    # ------------------------------------------''',
        ),
        (
            ".method public static getBoolean(Ljava/lang/String;Z)Z",
            "SystemProperties.getBoolean(String, boolean)",
            '''    # --- Native Spoof SystemProperties Hook ---
    invoke-static/range {p0 .. p1}, Landroid/security/spoof/NativeSpoofHook;->onGetBooleanProperty(Ljava/lang/String;Z)Ljava/lang/Boolean;
    move-result-object v0
    if-eqz v0, :cond_stock_get_bool
    invoke-virtual {v0}, Ljava/lang/Boolean;->booleanValue()Z
    move-result v0
    return v0
    :cond_stock_get_bool
    # ------------------------------------------''',
        ),
    ]
    for sig, desc, hook in specs:
        resolved = _resolve_method_header(content, sig)
        if not resolved:
            raise ValueError(f"Could not find {desc} in SystemProperties.smali")
        content = inject_after_prologue(content, resolved, hook, desc, min_locals=1)
    return content



def patch_keygen_parameter_spec(content: str) -> str:
    resolved = _resolve_method_header(content, ".method public getAttestKeyAlias()Ljava/lang/String;")
    if not resolved:
        raise ValueError("Could not find getAttestKeyAlias() in KeyGenParameterSpec.smali")
    if "NativeSpoofHook;->shouldBlockAttestKey" in content:
        return content
    hook = '''    # --- Native Spoof Block AttestKey Hook ---
    invoke-static {}, Landroid/security/spoof/NativeSpoofHook;->shouldBlockAttestKey()Z
    move-result v0
    if-eqz v0, :cond_stock_attest_key
    const/4 v0, 0x0
    return-object v0
    :cond_stock_attest_key
    # -----------------------------------------'''
    return inject_after_prologue(content, resolved, hook, "KeyGenParameterSpec.getAttestKeyAlias", min_locals=1)


def patch_keystore_spi(content: str) -> str:
    sig = "engineGetCertificateChain(Ljava/lang/String;)[Ljava/security/cert/Certificate;"
    idx = content.find(sig)
    if idx == -1:
        raise ValueError("Could not find engineGetCertificateChain in AndroidKeyStoreSpi.smali")

    end_idx = content.find(".end method", idx)
    if end_idx == -1:
        raise ValueError("Missing .end method for engineGetCertificateChain")
    method_chunk = content[idx:end_idx]
    if "NativeSpoofHook;->interceptCertificateChain" in method_chunk:
        return content

    lines = method_chunk.splitlines(keepends=True)
    out = []
    hooked = 0
    for j, ln in enumerate(lines):
        m = re.match(r"^(\s*)return-object\s+([vp]\d+)\s*$", ln)
        if m:
            indent, reg = m.group(1), m.group(2)
            prev_nonempty = ""
            for k in range(j - 1, -1, -1):
                s = lines[k].strip()
                if s and not s.startswith((".line", "#", ":")):
                    prev_nonempty = s
                    break
            if prev_nonempty == f"const/4 {reg}, 0x0":
                out.append(ln)
                continue
            out.append(
                f"{indent}invoke-static/range {{{reg} .. {reg}}}, "
                f"Landroid/security/spoof/NativeSpoofHook;->interceptCertificateChain([Ljava/security/cert/Certificate;)[Ljava/security/cert/Certificate;\n"
            )
            out.append(f"{indent}move-result-object {reg}\n")
            hooked += 1
        out.append(ln)

    if hooked == 0:
        raise ValueError("Could not locate any non-null return-object in engineGetCertificateChain")
    return content[:idx] + "".join(out) + content[end_idx:]



# ==========================================
# FLAG_SECURE & CAPTURE BYPASS HOOKS
# ==========================================


def _dex_defined_classes(dex_path: Path) -> set[str]:
    import struct
    data = dex_path.read_bytes()
    if len(data) < 112 or not data.startswith(b"dex\n"):
        return set()
    str_cnt, str_off = struct.unpack_from("<II", data, 56)
    type_cnt, type_off = struct.unpack_from("<II", data, 64)
    cls_cnt, cls_off = struct.unpack_from("<II", data, 96)
    out: set[str] = set()
    for i in range(cls_cnt):
        (class_idx,) = struct.unpack_from("<I", data, cls_off + i * 32)
        if class_idx >= type_cnt:
            continue
        (desc_idx,) = struct.unpack_from("<I", data, type_off + class_idx * 4)
        if desc_idx >= str_cnt:
            continue
        (s_off,) = struct.unpack_from("<I", data, str_off + desc_idx * 4)
        pos = s_off
        while pos < len(data) and (data[pos] & 0x80):
            pos += 1
        pos += 1
        end = data.find(b"\x00", pos)
        if end != -1:
            out.add(data[pos:end].decode("utf-8", errors="ignore"))
    return out


def _dex_index(name: str) -> int:
    import re
    m = re.fullmatch(r"classes(\d*)\.dex", name)
    if not m:
        return 0
    return int(m.group(1)) if m.group(1) else 1


def _resolve_method_header(content: str, method_sig: str):
    import re
    if method_sig in content:
        return method_sig
    m = re.search(r"([A-Za-z0-9_$<>]+\([^\n]*\)[^\s\n]+)\s*$", method_sig.strip())
    if not m:
        return None
    name_and_desc = re.escape(m.group(1))
    hit = re.search(rf"^(\.method[^\n]*\s{name_and_desc})\s*$", content, re.MULTILINE)
    return hit.group(1) if hit else None


def patch_disable_secure_param(
    content: str,
    method_sig: str,
    param_reg: str,
    override_val: str,
    label_tag: str,
    desc: str,
    optional: bool = False,
) -> str:
    resolved = _resolve_method_header(content, method_sig)
    if not resolved:
        if optional:
            print(f"[SKIP] {desc}: method not present on this Android version")
            return content
        raise RuntimeError(f"Could not locate method for {desc}: {method_sig}")
    hook = (
        "\n    # --- Native Spoof Disable Secure Window Override ---\n"
        '    const-string v0, "persist.sys.spoof.disable_secure_window"\n\n'
        "    const/4 v1, 0x0\n\n"
        "    invoke-static {v0, v1}, Landroid/os/SystemProperties;->getBoolean(Ljava/lang/String;Z)Z\n\n"
        "    move-result v0\n\n"
        f"    if-eqz v0, :cond_{label_tag}\n\n"
        f"    const {param_reg}, {override_val}\n\n"
        f"    :cond_{label_tag}\n"
        "    # -------------------------------------------------\n"
    )
    return inject_after_prologue(content, resolved, hook, desc, min_locals=2)


def patch_window_state(content: str) -> str:
    hook_ws = """
    # --- Native Spoof Disable Secure Window Hook ---
    const-string v0, "persist.sys.spoof.disable_secure_window"
    const/4 v1, 0x0
    invoke-static {v0, v1}, Landroid/os/SystemProperties;->getBoolean(Ljava/lang/String;Z)Z
    move-result v0
    if-eqz v0, :cond_spoof_secure_continue
    const/4 v0, 0x0
    return v0
    :cond_spoof_secure_continue
    # -----------------------------------------------
"""
    return inject_after_prologue(content, ".method isSecureLocked()Z", hook_ws, "WindowState.isSecureLocked", min_locals=2)


def patch_window_manager_service(content: str) -> str:
    hook_wms = """
    # --- Native Spoof Disable Secure Window Hook ---
    const-string v0, "persist.sys.spoof.disable_secure_window"
    const/4 v1, 0x0
    invoke-static {v0, v1}, Landroid/os/SystemProperties;->getBoolean(Ljava/lang/String;Z)Z
    move-result v0
    if-eqz v0, :cond_spoof_wms_continue
    const/4 v0, 0x1
    return v0
    :cond_spoof_wms_continue
    # -----------------------------------------------
"""
    return inject_after_prologue(content, ".method getDisableSecureWindows()Z", hook_wms, "WindowManagerService.getDisableSecureWindows", min_locals=2)


def patch_miui_wms_impl(content: str) -> str:
    hook_cap = (
        "\n    # --- Native Spoof Disable Secure Capture Bypass ---\n"
        '    const-string v0, "persist.sys.spoof.disable_secure_window"\n\n'
        "    const/4 v1, 0x0\n\n"
        "    invoke-static {v0, v1}, Landroid/os/SystemProperties;->getBoolean(Ljava/lang/String;Z)Z\n\n"
        "    move-result v0\n\n"
        "    if-eqz v0, :cond_spoof_miui_cap_continue\n\n"
        "    const/4 v0, 0x0\n\n"
        "    return v0\n\n"
        "    :cond_spoof_miui_cap_continue\n"
        "    # --------------------------------------------------\n"
    )
    content = inject_after_prologue(
        content,
        ".method private synthetic lambda$notAllowCaptureDisplay$14(Lcom/android/server/wm/WindowState;)Z",
        hook_cap,
        "WindowManagerServiceImpl.lambda$notAllowCaptureDisplay$14",
        min_locals=2,
    )

    sig = ".method public onSecureChangedListener(Lcom/android/server/wm/WindowState;Z)V"
    idx = content.find(sig)
    if idx == -1:
        raise ValueError("Could not find onSecureChangedListener in WindowManagerServiceImpl.smali")
    end_idx = content.find(".end method", idx)
    body = content[idx:end_idx]
    anchor = (
        "    :goto_0\n"
        "    iget-object v3, p1, Lcom/android/server/wm/WindowState;->mActivityRecord:Lcom/android/server/wm/ActivityRecord;"
    )
    if anchor not in body:
        raise ValueError("Could not find hasSecure anchor in WindowManagerServiceImpl.onSecureChangedListener")
    repl = (
        "    :goto_0\n"
        "    if-eqz v0, :cond_spoof_miui_sec_done\n\n"
        '    const-string v3, "persist.sys.spoof.disable_secure_window"\n\n'
        "    invoke-static {v3, v2}, Landroid/os/SystemProperties;->getBoolean(Ljava/lang/String;Z)Z\n\n"
        "    move-result v3\n\n"
        "    if-eqz v3, :cond_spoof_miui_sec_done\n\n"
        "    const/4 v0, 0x0\n\n"
        "    :cond_spoof_miui_sec_done\n"
        "    iget-object v3, p1, Lcom/android/server/wm/WindowState;->mActivityRecord:Lcom/android/server/wm/ActivityRecord;"
    )
    body = body.replace(anchor, repl, 1)
    return content[:idx] + body + content[end_idx:]


# ==========================================
# STAGE RUNNERS
# ==========================================


def patch_framework(
    fw_in: Path,
    fw_out: Path,
    spoof_dir: Path,
    patches_dir: Path,
    work_dir: Path,
    enable_pif: bool = True,
    enable_flag_secure: bool = False,
):
    print("\n" + "=" * 65)
    print(f">>> PATCHING FRAMEWORK.JAR [A12-A17] (pif={enable_pif}, flag_secure={enable_flag_secure})")
    print("=" * 65)

    fw_work = work_dir / "framework"
    if fw_work.exists():
        shutil.rmtree(fw_work)
    fw_work.mkdir(parents=True, exist_ok=True)

    unpacked = fw_work / "unpacked"
    with zipfile.ZipFile(fw_in, "r") as zf:
        zf.extractall(unpacked)

    dex_files = sorted(unpacked.glob("classes*.dex"), key=lambda p: _dex_index(p.name))
    stock_hashes: dict[str, str] = {}
    class_to_dex: dict[str, str] = {}
    for d in dex_files:
        stock_hashes[d.name] = sha256_file(d)
        print(f"[*] Stock {d.name}: {stock_hashes[d.name]}")
        for desc in _dex_defined_classes(d):
            class_to_dex.setdefault(desc, d.name)

    tasks_by_dex: dict[str, list[tuple[str, object, bool]]] = {}

    def _queue(rel: str, fn, optional: bool = False):
        desc = "L" + rel.removesuffix(".smali") + ";"
        dex_name = class_to_dex.get(desc)
        if not dex_name:
            if optional:
                print(f"[SKIP] {rel} not present on this Android version")
                return
            raise FileNotFoundError(f"Class {desc} ({rel}) not found in any classes*.dex of {fw_in.name}")
        tasks_by_dex.setdefault(dex_name, []).append((rel, fn, optional))

    if enable_pif:
        for rel, fn, opt in [
            ("android/app/ActivityThread.smali", patch_activity_thread, False),
            ("android/app/ApplicationPackageManager.smali", patch_application_package_manager, False),
            ("android/os/Build.smali", patch_build_fields, False),
            ("android/os/Build$VERSION.smali", patch_build_version_fields, False),
            ("android/security/keystore2/AndroidKeyStoreSpi.smali", patch_keystore_spi, True),
            ("android/security/keystore/AndroidKeyStoreSpi.smali", patch_keystore_spi, True),
            ("android/security/keystore/KeyGenParameterSpec.smali", patch_keygen_parameter_spec, True),
            ("android/os/SystemProperties.smali", patch_system_properties, False),
        ]:
            _queue(rel, fn, optional=opt)

    if enable_flag_secure:
        for rel, sig, preg, val, desc, opt in [
            ("android/view/SurfaceView.smali", ".method public whitelist setSecure(Z)V", "p1", "0x0", "SurfaceView.setSecure", False),
            ("android/view/SurfaceControl$Builder.smali", ".method public greylist-max-o setSecure(Z)Landroid/view/SurfaceControl$Builder;", "p1", "0x0", "SurfaceControl$Builder.setSecure", True),
            ("android/view/SurfaceControl$Transaction.smali", ".method public greylist-max-o setSecure(Landroid/view/SurfaceControl;Z)Landroid/view/SurfaceControl$Transaction;", "p2", "0x0", "SurfaceControl$Transaction.setSecure", True),
            ("android/window/ScreenCaptureInternal$CaptureArgs$Builder.smali", ".method public blacklist setSecureContentPolicy(I)Landroid/window/ScreenCaptureInternal$CaptureArgs$Builder;", "p1", "0x1", "ScreenCaptureInternal.setSecureContentPolicy", True),
            ("android/window/ScreenCapture$ScreenCaptureParams$Builder.smali", ".method public blacklist setSecureContentPolicy(I)Landroid/window/ScreenCapture$ScreenCaptureParams$Builder;", "p1", "0x1", "ScreenCaptureParams.setSecureContentPolicy", True),
        ]:
            tag = desc.replace(".", "_").replace("$", "_")
            _queue(
                rel,
                lambda s, _sig=sig, _p=preg, _v=val, _t=tag, _d=desc, _o=opt: patch_disable_secure_param(
                    s, _sig, _p, _v, _t, _d, optional=_o
                ),
                optional=opt,
            )

    diffs: list[str] = []
    touched_dexes: set[str] = set()

    from concurrent.futures import ThreadPoolExecutor
    import os as _os

    def _process_one_ffp_dex(dex_name: str):
        items = tasks_by_dex[dex_name]
        names_preview = ", ".join(Path(r).stem for r, _, _ in items)
        print(f"\n[*] Disassembling {dex_name} ({names_preview})...", flush=True)
        smali_dir = fw_work / f"smali_{dex_name.removesuffix('.dex')}"
        disassemble_dex(unpacked / dex_name, smali_dir)
        local_diffs: list[str] = []

        for rel, fn, opt in items:
            fp = smali_dir / "smali" / rel
            print(f"[*] Patching {dex_name}/{fp.name}...", flush=True)
            orig = fp.read_text(encoding="utf-8")
            try:
                patched = fn(orig)
            except Exception as exc:
                if opt:
                    print(f"[SKIP] {fp.name} not applicable on this Android version: {exc}", flush=True)
                    continue
                raise
            fp.write_text(patched, encoding="utf-8")
            local_diffs.append(make_diff(rel, orig, patched))

        assemble_smali(smali_dir, unpacked / dex_name)
        print(f"[+] Patched {dex_name}: {sha256_file(unpacked / dex_name)}", flush=True)
        return dex_name, local_diffs

    ordered_dexes = sorted(tasks_by_dex, key=_dex_index)
    max_w = max(1, min(4, int(_os.environ.get("DEX_MAX_WORKERS", str(_os.cpu_count() or 4)))))
    if max_w > 1 and len(ordered_dexes) > 1:
        with ThreadPoolExecutor(max_workers=min(max_w, len(ordered_dexes))) as pool:
            results = list(pool.map(_process_one_ffp_dex, ordered_dexes))
    else:
        results = [_process_one_ffp_dex(d) for d in ordered_dexes]

    for d_name, l_diffs in results:
        touched_dexes.add(d_name)
        diffs.extend(l_diffs)

    if enable_pif:
        payload_dex = spoof_dir / "bin/classes.dex"
        if not payload_dex.is_file():
            raise RuntimeError(f"NativeSpoofHook classes.dex not found at {payload_dex}")
        import os
        next_idx = max((_dex_index(d.name) for d in dex_files), default=1) + 1
        payload_name = f"classes{next_idx}.dex"
        api_lvl = int(os.environ.get("FFP_API_LEVEL", "37"))
        if api_lvl >= 37:
            p_stage = fw_work / "payload_stage"
            disassemble_dex(payload_dex, p_stage)
            assemble_smali(p_stage, unpacked / payload_name)
        else:
            shutil.copyfile(payload_dex, unpacked / payload_name)
        print(f"[+] Injected {payload_name} (API {api_lvl}): {sha256_file(unpacked / payload_name)}")

    print("\n[*] Verifying untouched framework DEX splits...")
    for u in sorted((n for n in stock_hashes if n not in touched_dexes), key=_dex_index):
        curr = sha256_file(unpacked / u)
        assert curr == stock_hashes[u], f"Hash mismatch on untouched {u}!"
        print(f"    [OK] {u} untouched: {curr}")

    print(f"\n[*] Packaging patched framework.jar -> {fw_out}...")
    repack_archive(unpacked, fw_in, fw_out)
    print(f"[+] Generated framework.jar (SHA-256: {sha256_file(fw_out)})")

    diff_path = patches_dir / "framework_hooks.diff"
    diff_path.write_text("".join(diffs), encoding="utf-8")
    print(f"[+] Saved framework diff to {diff_path}")


def patch_services(srv_in: Path, srv_out: Path, patches_dir: Path, work_dir: Path):
    print("\n" + "=" * 65)
    print(">>> PATCHING SERVICES.JAR (FLAG_SECURE BYPASS, A12-A17)")
    print("=" * 65)

    srv_work = work_dir / "services"
    if srv_work.exists():
        shutil.rmtree(srv_work)
    srv_work.mkdir(parents=True, exist_ok=True)

    unpacked = srv_work / "unpacked"
    with zipfile.ZipFile(srv_in, "r") as zf:
        zf.extractall(unpacked)

    dex_files = sorted(unpacked.glob("classes*.dex"), key=lambda p: _dex_index(p.name))
    stock_hashes: dict[str, str] = {}
    class_to_dex: dict[str, str] = {}
    for d in dex_files:
        stock_hashes[d.name] = sha256_file(d)
        print(f"[*] Stock services {d.name}: {stock_hashes[d.name]}")
        for desc in _dex_defined_classes(d):
            class_to_dex.setdefault(desc, d.name)

    def _patch_ws(orig_ws: str) -> str:
        p = patch_window_state(orig_ws)
        return patch_disable_secure_param(
            p, ".method setSecureLocked(Z)V", "p1", "0x0", "spoof_ws_set_sec", "WindowState.setSecureLocked", optional=True
        )

    def _patch_wms(orig_wms: str) -> str:
        p = patch_window_manager_service(orig_wms)
        return patch_disable_secure_param(
            p,
            ".method getCaptureArgs(ILandroid/window/ScreenCaptureInternal$CaptureArgs;I)Landroid/window/ScreenCaptureInternal$LayerCaptureArgs;",
            "p3",
            "0x0",
            "spoof_wms_cap_err",
            "WindowManagerService.getCaptureArgs",
            optional=True,
        )

    tasks_by_dex: dict[str, list[tuple[str, object, bool]]] = {}
    for rel, fn, opt in [
        ("com/android/server/wm/WindowState.smali", _patch_ws, False),
        ("com/android/server/wm/WindowManagerService.smali", _patch_wms, True),
    ]:
        desc = "L" + rel.removesuffix(".smali") + ";"
        dex_name = class_to_dex.get(desc)
        if not dex_name:
            if opt:
                print(f"[SKIP] {rel} not present in {srv_in.name}")
                continue
            raise FileNotFoundError(f"Class {desc} not found in any classes*.dex of {srv_in.name}")
        tasks_by_dex.setdefault(dex_name, []).append((rel, fn, opt))

    diffs: list[str] = []
    touched_dexes: set[str] = set()
    for dex_name in sorted(tasks_by_dex, key=_dex_index):
        smali_dir = srv_work / f"smali_{dex_name.removesuffix('.dex')}"
        print(f"[*] Disassembling services {dex_name}...")
        disassemble_dex(unpacked / dex_name, smali_dir)
        for rel, fn, opt in tasks_by_dex[dex_name]:
            fp = smali_dir / "smali" / rel
            print(f"[*] Patching {dex_name}/{fp.name}...")
            orig = fp.read_text(encoding="utf-8")
            try:
                patched = fn(orig)
            except Exception as exc:
                if opt:
                    print(f"[SKIP] {fp.name} hook not applicable on this Android version: {exc}")
                    continue
                raise
            fp.write_text(patched, encoding="utf-8")
            diffs.append(make_diff(rel, orig, patched))
        assemble_smali(smali_dir, unpacked / dex_name)
        touched_dexes.add(dex_name)
        print(f"[+] Patched {dex_name}: {sha256_file(unpacked / dex_name)}")

    for u in sorted((n for n in stock_hashes if n not in touched_dexes), key=_dex_index):
        curr = sha256_file(unpacked / u)
        assert curr == stock_hashes[u], f"Hash mismatch on untouched {u} in services.jar!"
        print(f"    [OK] {u} untouched: {curr}")

    repack_archive(unpacked, srv_in, srv_out)
    print(f"[+] Generated services.jar (SHA-256: {sha256_file(srv_out)})")

    diff_path = patches_dir / "services_hooks.diff"
    diff_path.write_text("".join(diffs), encoding="utf-8")
    print(f"[+] Saved services diff to {diff_path}")


def patch_miui_services_secure(miui_in: Path, miui_out: Path, patches_dir: Path, work_dir: Path):
    print("\n" + "=" * 65)
    print(">>> PATCHING MIUI-SERVICES.JAR (MIUI/HYPEROS CAPTURE BYPASS, A12-A17)")
    print("=" * 65)

    ms_work = work_dir / "miui_services_secure"
    if ms_work.exists():
        shutil.rmtree(ms_work)
    ms_work.mkdir(parents=True, exist_ok=True)

    unpacked = ms_work / "unpacked"
    with zipfile.ZipFile(miui_in, "r") as zf:
        zf.extractall(unpacked)

    dex_files = sorted(unpacked.glob("classes*.dex"), key=lambda p: _dex_index(p.name))
    stock_hashes: dict[str, str] = {}
    class_to_dex: dict[str, str] = {}
    for d in dex_files:
        stock_hashes[d.name] = sha256_file(d)
        for desc in _dex_defined_classes(d):
            class_to_dex.setdefault(desc, d.name)

    rel = "com/android/server/wm/WindowManagerServiceImpl.smali"
    target_dex = class_to_dex.get("Lcom/android/server/wm/WindowManagerServiceImpl;")
    diffs: list[str] = []
    touched_dexes: set[str] = set()

    if target_dex:
        smali_dir = ms_work / f"smali_{target_dex.removesuffix('.dex')}"
        print(f"[*] Disassembling {target_dex} for WindowManagerServiceImpl...")
        disassemble_dex(unpacked / target_dex, smali_dir)
        wms_impl = smali_dir / "smali" / rel
        orig = wms_impl.read_text(encoding="utf-8")
        try:
            patched = patch_miui_wms_impl(orig)
            wms_impl.write_text(patched, encoding="utf-8")
            diffs.append(make_diff(rel, orig, patched))
            assemble_smali(smali_dir, unpacked / target_dex)
            touched_dexes.add(target_dex)
            print(f"[+] Patched {target_dex}: {sha256_file(unpacked / target_dex)}")
        except Exception as exc:
            print(f"[SKIP] WindowManagerServiceImpl hook not applicable on this MIUI/HyperOS build: {exc}")
    else:
        print(f"[SKIP] {rel} not present in {miui_in.name}")

    for u in sorted((n for n in stock_hashes if n not in touched_dexes), key=_dex_index):
        curr = sha256_file(unpacked / u)
        assert curr == stock_hashes[u], f"Hash mismatch on untouched {u} in miui-services.jar!"

    tmp_out = ms_work / "miui-services.jar"
    repack_archive(unpacked, miui_in, tmp_out)
    miui_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tmp_out, miui_out)
    print(f"[+] Generated miui-services.jar (SHA-256: {sha256_file(miui_out)})")

    diff_path = patches_dir / "miui_services_secure_hooks.diff"
    diff_path.write_text("".join(diffs), encoding="utf-8")
    print(f"[+] Saved miui-services secure diff to {diff_path}")

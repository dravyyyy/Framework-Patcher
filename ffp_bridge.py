#!/usr/bin/env python3
"""
FrameworksForge / FrameworkForgePatcher Integration Bridge (v1.0.1)
Credits & Attribution:
  Play Integrity / NativeSpoofHook / libnativespoof.so / spoof-ui powered by
  FrameworksForge/FrameworkForgePatcher (https://github.com/FrameworksForge/FrameworkForgePatcher)
  by Jefino9488 / FrameworksForge. Original LICENSE and authorship notices preserved.
  Non-commercial / no paid ROMs or modules per upstream LICENSE.

This bridge dynamically introspects vendor/FrameworkForgePatcher/patcher.py (or auto-clones it
when missing) so exact upstream CLI flags, default ROM directories, and module outputs work
seamlessly with CorePatch Studio (single-file Studio mode, Live Server, and Batch ROM mode).
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_FFP_REPO = os.environ.get(
    "FFP_REPO_URL",
    "https://github.com/FrameworksForge/FrameworkForgePatcher.git",
).strip()
DEFAULT_FFP_DIR = Path(
    os.environ.get("FFP_DIR", str(BASE_DIR / "vendor" / "FrameworkForgePatcher"))
).resolve()


FFP_TIMEOUT = int(os.environ.get("FFP_TIMEOUT", "900"))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_ffp_subprocess_env(rom_dir: Path, out_dir: Path) -> dict[str, str]:
    """Build an isolated FFP environment while retaining access to this project's backend.

    FrameworkForgePatcher is copied into a temporary directory before execution. Its
    Settings.apk patcher imports BinaryAxml from this repository's server.py, so the
    temporary child process must be told where the parent Framework-Patcher checkout is.
    """
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["ROM_DIR"] = str(rom_dir)
    env["OUT_DIR"] = str(out_dir)
    env["FRAMEWORK_PATCHER_ROOT"] = str(BASE_DIR.resolve())
    return env


def _build_zipaligned_jar(entries: list[tuple[str, bytes]]) -> bytes:
    """Repack JAR entries uncompressed (STORE) with exact 4-byte alignment."""
    local_chunks = []
    cd_chunks = []
    offset = 0
    for name, data in entries:
        name_bytes = name.encode("utf-8")
        crc = zlib.crc32(data) & 0xFFFFFFFF
        size = len(data)
        pad_len = (4 - ((offset + 30 + len(name_bytes)) % 4)) % 4
        lfh = (
            struct.pack(
                "<IHHHHHIIIHH",
                0x04034B50, 20, 0, 0, 0, 0x0021, crc, size, size, len(name_bytes), pad_len,
            )
            + name_bytes
            + (b"\x00" * pad_len)
        )
        local_chunks.append(lfh)
        local_chunks.append(data)
        cdh = (
            struct.pack(
                "<IHHHHHHIIIHHHHHII",
                0x02014B50, 20, 20, 0, 0, 0, 0x0021, crc, size, size, len(name_bytes),
                0, 0, 0, 0, 0, offset,
            )
            + name_bytes
        )
        cd_chunks.append(cdh)
        offset += len(lfh) + size

    cd_size = sum(len(c) for c in cd_chunks)
    eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(entries), len(entries), cd_size, offset, 0)
    return b"".join(local_chunks) + b"".join(cd_chunks) + eocd


def ensure_ffp_repo(ffp_dir: Path | None = None) -> Path:
    """Ensure FrameworksForge/FrameworkForgePatcher is present locally (vendored or cloned)."""
    target = Path(ffp_dir).resolve() if ffp_dir else DEFAULT_FFP_DIR
    if (target / "patcher.py").is_file():
        return target

    git_bin = shutil.which("git")
    if not git_bin:
        raise RuntimeError(
            f"FrameworkForgePatcher not found at {target} and 'git' is not installed. "
            f"Clone {DEFAULT_FFP_REPO} into vendor/FrameworkForgePatcher first."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        # Never delete a directory we did not create: only reuse an empty one.
        if not target.is_dir() or any(target.iterdir()):
            raise RuntimeError(
                f"{target} exists but does not contain patcher.py. Refusing to delete it; "
                f"point FFP_DIR/--ffp-dir at an empty or valid FrameworkForgePatcher directory."
            )
    print(f"[ffp] Cloning FrameworksForge/FrameworkForgePatcher -> {target}", flush=True)
    proc = subprocess.run(
        [git_bin, "clone", "--depth", "1", DEFAULT_FFP_REPO, str(target)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not (target / "patcher.py").is_file():
        raise RuntimeError(
            f"Failed to clone {DEFAULT_FFP_REPO}: {(proc.stderr or proc.stdout).strip()[:600]}"
        )
    return target


def _introspect_patcher_cli(ffp_dir: Path) -> dict:
    """Inspect patcher.py --help and source to discover exact CLI options without guessing."""
    help_proc = subprocess.run(
        [sys.executable, str(ffp_dir / "patcher.py"), "--help"],
        cwd=str(ffp_dir),
        capture_output=True,
        text=True,
        timeout=60,
    )
    help_txt = (help_proc.stdout or "") + "\n" + (help_proc.stderr or "")
    src_txt = (ffp_dir / "patcher.py").read_text(encoding="utf-8", errors="ignore")
    common_p = ffp_dir / "patcher" / "common.py"
    common_txt = common_p.read_text(encoding="utf-8", errors="ignore") if common_p.is_file() else ""
    combined_flags = set(re.findall(r"--[a-zA-Z0-9][a-zA-Z0-9_-]*", help_txt + "\n" + src_txt))

    def pick_flag(candidates: list[str]) -> str:
        for c in candidates:
            if c in combined_flags:
                return c
        return ""

    return {
        "help": help_txt,
        "flags": sorted(combined_flags),
        "features_flag": pick_flag(["--features", "--feature", "--only", "--enable", "--include"]),
        "mode_flag": pick_flag(["--mode"]),
        "rom_dir_flag": pick_flag(["--rom-dir", "--rom", "--source", "--src", "--input-dir", "--input", "--kitchen", "--dir"]),
        "out_dir_flag": pick_flag(["--output-dir", "--output", "--out-dir", "--out", "--dest"]),
        "work_dir_flag": pick_flag(["--work-dir", "--workdir", "--tmp-dir"]),
        "export_module_flag": pick_flag(["--export-module"]),
        "no_deploy_flag": pick_flag(["--no-deploy", "--skip-deploy", "--dry-run"]),
        "api_flag": pick_flag(["--api", "--api-level", "--sdk"]),
        "src_txt": src_txt,
        "common_txt": common_txt,
    }


def _find_native_libs(search_roots: list[Path]) -> tuple[bytes | None, bytes | None]:
    """Locate arm64-v8a (64-bit) and armeabi-v7a (32-bit) libnativespoof.so ELFs."""
    lib64: bytes | None = None
    lib32: bytes | None = None

    def classify_elf(blob: bytes, hint_path: str) -> None:
        nonlocal lib64, lib32
        if len(blob) < 64 or blob[:4] != b"\x7fELF":
            return
        ei_class = blob[4]  # 2 = 64-bit, 1 = 32-bit
        low = hint_path.lower()
        if ei_class == 2 or "lib64" in low or "arm64" in low:
            if lib64 is None:
                lib64 = blob
        elif ei_class == 1 or "armeabi" in low or "/lib/" in low:
            if lib32 is None:
                lib32 = blob

    for root in search_roots:
        if not root or not root.exists():
            continue
        for so_file in sorted(root.rglob("libnativespoof*.so")):
            try:
                classify_elf(so_file.read_bytes(), str(so_file))
            except Exception:
                pass
        for zf in sorted(root.rglob("*.zip")):
            try:
                with zipfile.ZipFile(zf, "r") as zin:
                    for name in zin.namelist():
                        if "libnativespoof" in name.lower() and name.lower().endswith(".so"):
                            classify_elf(zin.read(name), name)
            except Exception:
                pass
    return lib64, lib32


def _stage_rom_tree(rom_root: Path, fw_bytes: bytes | None = None, settings_bytes: bytes | None = None) -> None:
    """Populate standard HyperOS / AOSP ROM paths so FrameworkForgePatcher finds target binaries."""
    if fw_bytes is not None:
        for rel in (
            "system/system/framework/framework.jar",
            "system/framework/framework.jar",
            "framework.jar",
        ):
            p = rom_root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(fw_bytes)

    if settings_bytes is not None:
        for rel in (
            "system_ext/priv-app/Settings/Settings.apk",
            "system/system_ext/priv-app/Settings/Settings.apk",
            "system/system/system_ext/priv-app/Settings/Settings.apk",
            "Settings.apk",
        ):
            p = rom_root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(settings_bytes)


def _locate_modified_binary(
    search_roots: list[Path],
    filename: str,
    orig_sha: str,
    orig_size: int,
) -> tuple[bytes | None, str]:
    """Find the patched target binary (preferring modified files and exported module ZIPs)."""
    candidates: list[tuple[int, float, str, bytes]] = []
    lower_target = filename.lower()

    for root in search_roots:
        if not root or not root.exists():
            continue
        # 1. Check exported module ZIPs first (highest priority)
        for zf in sorted(root.rglob("*.zip")):
            try:
                with zipfile.ZipFile(zf, "r") as zin:
                    for name in zin.namelist():
                        if Path(name).name.lower() == lower_target:
                            blob = zin.read(name)
                            if len(blob) >= 100 and blob[:4] == b"PK\x03\x04":
                                changed = (_sha256_bytes(blob) != orig_sha)
                                prio = 100 if changed else 10
                                candidates.append((prio, zf.stat().st_mtime, f"{zf.name}!/{name}", blob))
            except Exception:
                pass

        # 2. Check loose files in output/rom/work directories
        for f in sorted(root.rglob("*")):
            if not f.is_file() or f.name.lower() != lower_target:
                continue
            try:
                blob = f.read_bytes()
                if len(blob) >= 100 and blob[:4] == b"PK\x03\x04":
                    changed = (_sha256_bytes(blob) != orig_sha)
                    prio = 90 if changed else 5
                    if "out" in str(f).lower() or "patched" in str(f).lower() or "module" in str(f).lower():
                        prio += 8
                    candidates.append((prio, f.stat().st_mtime, str(f), blob))
            except Exception:
                pass

    if not candidates:
        return None, ""
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    best_prio, _, best_src, best_blob = candidates[0]
    if best_prio < 50:
        return None, best_src
    return best_blob, best_src


def _embed_native_libs_in_jar(jar_bytes: bytes, lib64: bytes | None, lib32: bytes | None) -> tuple[bytes, list[str]]:
    """Embed FrameworkForgePatcher's libnativespoof.so into framework.jar & enforce 4-byte ZipAlign."""
    entries: list[tuple[str, bytes]] = []
    staged: list[str] = []
    skip_names = {"ffp/lib64/libnativespoof.so", "ffp/lib/libnativespoof.so"}
    with zipfile.ZipFile(_bytes_io(jar_bytes), "r") as zin:
        for info in zin.infolist():
            if info.is_dir() or info.filename in skip_names:
                continue
            entries.append((info.filename, zin.read(info.filename)))
    if lib64 and lib64[:4] == b"\x7fELF":
        entries.append(("ffp/lib64/libnativespoof.so", lib64))
        staged.append("ffp/lib64/libnativespoof.so")
    if lib32 and lib32[:4] == b"\x7fELF":
        entries.append(("ffp/lib/libnativespoof.so", lib32))
        staged.append("ffp/lib/libnativespoof.so")
    return _build_zipaligned_jar(entries), staged


def _bytes_io(data: bytes):
    import io
    return io.BytesIO(data)


def _run_ffp_feature(
    feature_name: str,
    target_filename: str,
    input_bytes: bytes,
    ffp_dir: Path | None = None,
    api_level: int = 37,
    extra_env: dict[str, str] | None = None,
) -> tuple[bytes, dict]:
    """Run FrameworksForge/FrameworkForgePatcher for a single feature ('pif' or 'spoof-ui')."""
    repo_dir = ensure_ffp_repo(ffp_dir)
    cli = _introspect_patcher_cli(repo_dir)
    orig_sha = _sha256_bytes(input_bytes)

    with tempfile.TemporaryDirectory(prefix=f"ffp_{feature_name}_") as td:
        tmp_dir = Path(td)
        # Copy repo into isolated workspace so concurrent/repeated runs never pollute vendor/
        run_repo = tmp_dir / "ffp_work"
        shutil.copytree(
            repo_dir,
            run_repo,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", "screenshots", "doc"),
        )
        rom_dir = tmp_dir / "rom"
        out_dir = tmp_dir / "out"
        rom_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        fw_bytes = input_bytes if target_filename.lower() == "framework.jar" else None
        st_bytes = input_bytes if target_filename.lower() == "settings.apk" else None
        _stage_rom_tree(rom_dir, fw_bytes=fw_bytes, settings_bytes=st_bytes)

        # Also stage inside run_repo/input or run_repo/rom in case patcher.py uses relative defaults
        for default_sub in ("input", "rom"):
            sub_dir = run_repo / default_sub
            if sub_dir.exists() or f'"{default_sub}"' in cli["src_txt"] or f"'{default_sub}'" in cli["src_txt"]:
                _stage_rom_tree(sub_dir, fw_bytes=fw_bytes, settings_bytes=st_bytes)

        # Build CLI invocation based on discovered patcher.py options
        cmd = [sys.executable, str(run_repo / "patcher.py")]
        if cli["features_flag"]:
            cmd.extend([cli["features_flag"], feature_name])
        elif cli["mode_flag"]:
            cmd.extend([cli["mode_flag"], feature_name])

        if cli["rom_dir_flag"]:
            cmd.extend([cli["rom_dir_flag"], str(rom_dir)])
        if cli["out_dir_flag"]:
            cmd.extend([cli["out_dir_flag"], str(out_dir)])
        if cli["work_dir_flag"]:
            cmd.extend([cli["work_dir_flag"], str(tmp_dir / "ffp_tmp")])
        if cli["export_module_flag"]:
            # Check if --export-module takes a path or is a boolean flag
            if re.search(r"--export-module[ =](?:[A-Z][A-Z0-9_]+|<[^>]+>)(?=\s{2,}|\]|\n|$)", cli["help"]):
                cmd.extend([cli["export_module_flag"], str(out_dir / "ffp_module.zip")])
            else:
                cmd.append(cli["export_module_flag"])
        if cli["no_deploy_flag"] and cli["no_deploy_flag"] != "--dry-run":
            cmd.append(cli["no_deploy_flag"])

        # FFP runs from a copied temporary checkout. Explicitly pass the parent
        # Framework-Patcher root so settings_patcher._load_server_module() can
        # import this project's BinaryAxml implementation for Settings.apk.
        env = _build_ffp_subprocess_env(rom_dir, out_dir)
        env["FFP_API_LEVEL"] = str(api_level)
        if extra_env:
            env.update(extra_env)

        print(f"[ffp] Executing: {' '.join(cmd)}", flush=True)
        proc = subprocess.run(cmd, cwd=str(run_repo), env=env, capture_output=True, text=True, timeout=FFP_TIMEOUT)
        combined_log = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()

        # Fallback: if --features + --export-module failed due to flag syntax mismatch, retry simpler invocation
        if proc.returncode != 0:
            retry_cmd = [sys.executable, str(run_repo / "patcher.py")]
            if cli["features_flag"]:
                retry_cmd.extend([cli["features_flag"], feature_name])
            elif cli["mode_flag"]:
                retry_cmd.extend([cli["mode_flag"], feature_name])
            if cli["rom_dir_flag"]:
                retry_cmd.extend([cli["rom_dir_flag"], str(rom_dir)])
            if cli["export_module_flag"] and not re.search(r"--export-module[ =](?:[A-Z][A-Z0-9_]+|<[^>]+>)(?=\s{2,}|\]|\n|$)", cli["help"]):
                retry_cmd.append(cli["export_module_flag"])
            if retry_cmd != cmd:
                print(f"[ffp] Primary invocation exited {proc.returncode}; retrying: {' '.join(retry_cmd)}", flush=True)
                proc = subprocess.run(retry_cmd, cwd=str(run_repo), env=env, capture_output=True, text=True, timeout=FFP_TIMEOUT)
                combined_log += "\n--- RETRY ---\n" + ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()

        search_roots = [out_dir, rom_dir, run_repo]
        patched_bytes, found_src = _locate_modified_binary(
            search_roots, target_filename, orig_sha, len(input_bytes)
        )

        if patched_bytes is None:
            tail = combined_log[-4500:] if combined_log else "(no output)"
            raise RuntimeError(
                f"FrameworkForgePatcher ({feature_name}) did not produce a modified {target_filename} "
                f"(exit={proc.returncode}).\n"
                f"Detected CLI flags: {cli['flags']}\n"
                f"--- patcher.py --help ---\n{cli['help'][:800]}\n"
                f"--- output ---\n{tail}"
            )

        native_staged: list[str] = []
        if target_filename.lower() == "framework.jar":
            lib64, lib32 = _find_native_libs(search_roots)
            patched_bytes, native_staged = _embed_native_libs_in_jar(patched_bytes, lib64, lib32)

        meta = {
            "engine": "FrameworksForge/FrameworkForgePatcher",
            "credit": "FrameworksForge (Jefino9488)",
            "feature": feature_name,
            "target": target_filename,
            "source_artifact": found_src,
            "native_libs": native_staged,
            "api_level": api_level,
        }
        return patched_bytes, meta


def patch_framework_with_ffp(
    jar_bytes: bytes,
    api_level: int = 37,
    ffp_dir: Path | None = None,
) -> tuple[bytes, dict]:
    """Apply FrameworkForgePatcher 'pif' (NativeSpoofHook + libnativespoof.so + KeyStore) to framework.jar."""
    return _run_ffp_feature("pif", "framework.jar", jar_bytes, ffp_dir=ffp_dir, api_level=api_level)


def patch_settings_with_ffp(
    apk_bytes: bytes,
    api_level: int = 37,
    ffp_dir: Path | None = None,
    embed_in_suslabs: bool | None = None,
) -> tuple[bytes, dict]:
    """Apply FrameworkForgePatcher Integrity UI DEX.

    embed_in_suslabs=None inherits FFP_EMBED_IN_SUSLABS from the caller's environment
    (default "1"). An explicit bool is passed to the child process only; the parent
    os.environ is never mutated, so concurrent server requests cannot interfere.
    """
    extra_env = None
    if embed_in_suslabs is not None:
        extra_env = {"FFP_EMBED_IN_SUSLABS": "1" if embed_in_suslabs else "0"}
    return _run_ffp_feature(
        "spoof-ui", "Settings.apk", apk_bytes, ffp_dir=ffp_dir, api_level=api_level, extra_env=extra_env
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bridge to FrameworksForge/FrameworkForgePatcher (Play Integrity + Spoof UI)"
    )
    parser.add_argument("--ensure-repo", action="store_true", help="Clone/verify vendor/FrameworkForgePatcher")
    parser.add_argument("--patch-framework", nargs=2, metavar=("IN_JAR", "OUT_JAR"), help="Run FFP pif on framework.jar")
    parser.add_argument("--patch-settings", nargs=2, metavar=("IN_APK", "OUT_APK"), help="Run FFP spoof-ui on Settings.apk")
    parser.add_argument("--api", type=int, default=37)
    parser.add_argument("--ffp-dir", default="", help="Optional path to FrameworkForgePatcher repo")
    args = parser.parse_args()

    ffp_path = Path(args.ffp_dir) if args.ffp_dir else None
    if args.ensure_repo:
        p = ensure_ffp_repo(ffp_path)
        cli = _introspect_patcher_cli(p)
        print("FFP_READY:", json.dumps({"dir": str(p), "flags": cli["flags"]}, indent=2), flush=True)
        return

    if args.patch_framework:
        in_p, out_p = Path(args.patch_framework[0]), Path(args.patch_framework[1])
        patched, meta = patch_framework_with_ffp(in_p.read_bytes(), api_level=args.api, ffp_dir=ffp_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(patched)
        print("FFP_FRAMEWORK_RESULT:", json.dumps(meta, indent=2), flush=True)
        return

    if args.patch_settings:
        in_p, out_p = Path(args.patch_settings[0]), Path(args.patch_settings[1])
        patched, meta = patch_settings_with_ffp(in_p.read_bytes(), api_level=args.api, ffp_dir=ffp_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(patched)
        print("FFP_SETTINGS_RESULT:", json.dumps(meta, indent=2), flush=True)
        return

    parser.print_help()


if __name__ == "__main__":
    main()

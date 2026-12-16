# Framework-Patcher & Sus Labs v2.0.0 (Fresh Integrity — FrameworkForgePatcher Powered)

Browser-based Android 12–17 Framework / CorePatch / DSV / Secure Flag / HyperOS CN Notification / Root Hiding patcher with **Sus Labs** integrated natively inside **`Settings.apk`** and Play Integrity powered cleanly by **[FrameworksForge/FrameworkForgePatcher](https://github.com/FrameworksForge/FrameworkForgePatcher)**.

## Architecture (`v2.0.0`)
- **Play Integrity & Spoof UI (`ffp_bridge.py` → `FrameworksForge/FrameworkForgePatcher`)**: All legacy Sus Labs integrity hooks (`KeyboxEngine`, `PlayIntegrityUtils`, `libsuslabs_prop.so`, and legacy Integrity/Keybox Settings fragments) have been completely removed for a clean start. Play Integrity (`pif` — `NativeSpoofHook` + `libnativespoof.so` + KeyStore intercept) and native `spoof-ui` are powered directly by `FrameworksForge/FrameworkForgePatcher`, automatically vendored/cloned into `vendor/FrameworkForgePatcher` and staged with enforcing SELinux `u:object_r:system_lib_file:s0` labels.
- **Sus Labs (`com.android.settings.suslabs`)**: Clean 3-page native MIUI/HyperOS Settings menu (**Root Hiding**, **Spoof**, **System**) with live `Settings.Global` toggles for `FLAG_SECURE`, CorePatch/DSV, and HyperOS CN Notification Keep-Alive.
- **Standalone Smali Engine (`server.py`)**: Self-contained Android 12–17 reflection + `Unsafe` `Build` writer for `PixelPropsUtils` and `RootHideUtils`, 4-byte ZipAlign (`STORE`), and zero external Python dependencies.

## Credits & License Compliance
- **Play Integrity / NativeSpoofHook / `libnativespoof.so` / `spoof-ui`**: **[FrameworksForge / Jefino9488 — FrameworkForgePatcher](https://github.com/FrameworksForge/FrameworkForgePatcher)**. Original `LICENSE` and copyright notices are preserved verbatim inside `vendor/FrameworkForgePatcher`. Per upstream license terms, **no paid/commercial use or false authorship** is permitted.
- **CorePatch Studio & Sus Labs**: `susdraven`.

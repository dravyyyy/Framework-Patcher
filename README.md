<div align="center">

# Framework-Patcher & Sus Labs

**Android 12–17 Framework Patcher & Native Settings Suite for HyperOS, MIUI, and AOSP**

[![Version](https://img.shields.io/badge/Version-v2.1.0-111827?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![Android](https://img.shields.io/badge/Android-12%E2%80%9317%20(API%2031%E2%80%9337)-16a34a?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![ROMs](https://img.shields.io/badge/ROMs-HyperOS%20%7C%20MIUI%20%7C%20AOSP-2563eb?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![Module](https://img.shields.io/badge/Module-Magisk%20%7C%20KernelSU%20%7C%20APatch-4b5563?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)

</div>

---

## Overview

**Framework-Patcher & Sus Labs** is a browser-driven and CI-automated patching suite that modifies stock Android system archives (`framework.jar`, `services.jar`, `miui-services.jar`, and `Settings.apk`) and packages them into a single, 4-byte ZipAligned systemless module for **Magisk**, **KernelSU**, and **APatch**.

Rather than relying on persistent Xposed/LSPosed runtime hooks, patches are injected directly into framework bytecode and native libraries, with live controls integrated natively into the stock Android **Settings** app.

---

## Features

### Play Integrity & Spoof UI

| Component | Target | Capabilities |
| :--- | :--- | :--- |
| **Native & Java PIF** | `framework.jar` | Injects `NativeSpoofHook`, `libnativespoof.so`, and KeyStore attestation interception for Play Integrity. |
| **Native Spoof UI** | `Settings.apk` | Adds `SpoofSettingsFragment` directly inside Settings for on-device PIF, keybox, and per-app spoof management. |
| **SELinux & Lib Staging** | Module Scripts | Extracts `libnativespoof.so` during flash and enforces `u:object_r:system_lib_file:s0` contexts at install and boot. |

### Sus Labs — Native `Settings.apk` Suite

Injects `com.android.settings.suslabs` directly into stock `Settings.apk`, operating through native `uid=1000` `Settings.Global` APIs with no companion app or root shell calls from the UI.

| Page | Module | Capabilities |
| :--- | :--- | :--- |
| **Root Hiding** | `RootHideUtils` | Conceals 70+ root and mod packages (Termux, MT Manager, Shizuku, etc.), custom user apps, `SystemProperties`, `Build` fields, and ADB/Dev flags. |
| **Device Spoofing** | `PixelPropsUtils` | Enables unlimited original-quality Google Photos backup (Pixel XL) and 120 FPS unlocks in supported games across Android 12–17. |
| **System Controls** | `SusLabsSystem` | Live runtime toggles for Disable `FLAG_SECURE`, CorePatch / DSV, HyperOS CN Notification Fix, and one-tap CN GMS Keep-Alive. |

### Framework & HyperOS System Patches

| Feature | Target | Description |
| :--- | :--- | :--- |
| **CorePatch & DSV** | `services.jar`, `miui-services.jar` | Bypasses APK signature verification for downgrades, mismatched signatures, shared UIDs, and modified system APKs. |
| **Disable `FLAG_SECURE`** | `services.jar`, `miui-services.jar` | Removes system-wide screenshot and screen-recording restrictions. |
| **CN Notification Fix** | `miui-services.jar` | Lifts HyperOS China ROM background limits, broadcast cold-start blocks, SmartPower/Greeze/PowerFrozen throttling, and GMS termination. |

### Build & Delivery Pipeline

| Stage | Description |
| :--- | :--- |
| **CorePatch Studio UI** | Browser interface supporting local multi-file uploads, remote cloud links (Google Drive, Pixeldrain, Gofile), and post-patch DEX verification. |
| **GitHub Actions CI** | Uses APKEditor’s internal DEX engine for decode/rebuild, validates DEX headers and checksums, preserves platform signatures, and verifies injected classes. |
| **Module Packaging** | Generates flash-ready, 4-byte ZipAligned ZIPs with proper partition mapping (`system/framework` and `system/system_ext`). |

**Android 17 DEX handling:** API 37 rebuilds use DEX 041 and a 120-byte header. The backend checks the DEX magic/version, `file_size`, `header_size`, DEX 041 `container_size` / `header_offset`, SHA-1 signature, and Adler-32 checksum before replacing an archive entry. It also verifies injected helper descriptors and final JAR CRCs / four-byte alignment. Unmodified input DEX entries retain their original format; a 112-byte header is valid for DEX 039, but not for DEX 041.

`APKEDITOR_XMX` controls the APKEditor JVM heap, `DEX_MAX_WORKERS` controls parallel DEX builds, and `APKEDITOR_WORK_DIR` can override the default temporary work directory.

---

## Credits & Attribution

* **[Framework-Patcher](https://github.com/dravyyyy/Framework-Patcher)** by **susdraven (`dravyyyy`)** — CorePatch Studio Web UI, CI/Vercel pipeline, `server.py`, `ffp_bridge.py`, Sus Labs native Settings suite, `RootHideUtils`, `PixelPropsUtils`, and HyperOS CN Notification Fix.

* **[FrameworkForgePatcher](https://github.com/FrameworksForge/FrameworkForgePatcher)** by **FrameworksForge / Jefino9488** — Play Integrity & Spoof UI stack (`NativeSpoofHook`, `libnativespoof.so`, KeyStore hooks, and `SpoofSettingsFragment`).

* **[APKEditor](https://github.com/REAndroid/APKEditor)** by **REAndroid** — internal DEX decode/rebuild engine (bundled v1.4.9); Android 17 rebuilt DEX files are emitted as DEX 041 with 120-byte headers and validated checksums.
* **Android SDK Build-Tools** (`d8`, `zipalign`, `zipalign`), **CorePatch / LSPosed** community research, and **Magisk / KernelSU / APatch**.

> **License Note:** Upstream source files, copyright headers, and the original `LICENSE` for `FrameworkForgePatcher` are preserved verbatim under `vendor/FrameworkForgePatcher/`. Commercial/paid distribution and removal of original authorship notices are not permitted.

### FrameworkForgePatcher Settings.apk integration

FrameworkForgePatcher is executed from an isolated temporary copy. The bridge now passes
`FRAMEWORK_PATCHER_ROOT` to that subprocess so its Settings.apk patcher can import this
repository's `server.py` (`BinaryAxml`) even when the subprocess working directory is outside
the main checkout. A regression test covers this isolated-working-directory case.

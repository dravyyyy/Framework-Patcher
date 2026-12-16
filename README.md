# Framework-Patcher & Sus Labs

[![Version](https://img.shields.io/badge/version-2.0.0-0969da?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![Android](https://img.shields.io/badge/Android-12%E2%80%9317%20(API%2031%E2%80%9337)-1f883d?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![ROM Support](https://img.shields.io/badge/ROM-HyperOS%20%7C%20MIUI%20%7C%20AOSP-4b5563?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![Integrity Stack](https://img.shields.io/badge/Integrity-FrameworkForgePatcher-6e40c9?style=flat-square)](https://github.com/FrameworksForge/FrameworkForgePatcher)

A browser-driven and CI-automated Android framework patcher for HyperOS, MIUI, and AOSP (Android 12–17).

---

## Overview

**Framework-Patcher & Sus Labs** automates static bytecode patching of stock Android system archives—`framework.jar`, `services.jar`, `miui-services.jar`, and `Settings.apk`—and packages the output into a 4-byte ZipAligned systemless module compatible with **Magisk**, **KernelSU**, and **APatch**.

By injecting hooks directly at the framework and native library layers rather than relying on persistent Xposed/LSPosed runtime frameworks, the toolchain delivers low-overhead system modifications with native controls integrated directly into the stock Android **Settings** application.

---

## Core Capabilities

### Play Integrity & Spoof UI (`FrameworkForgePatcher`)

Powered by the vendored [FrameworksForge/FrameworkForgePatcher](https://github.com/FrameworksForge/FrameworkForgePatcher) stack via `ffp_bridge.py`:

* **Native & Java Integrity Stack (`pif`)**: Integrates `NativeSpoofHook`, `libnativespoof.so`, and KeyStore attestation interception into `framework.jar`.
* **In-Settings Spoof Management (`spoof-ui`)**: Injects `SpoofSettingsFragment` into `Settings.apk` for on-device Play Integrity, keybox, and per-app profile configuration.
* **Automated Staging & SELinux Labeling**: Embeds `libnativespoof.so` inside the patched module and automatically applies `u:object_r:system_lib_file:s0` contexts during installation (`customize.sh`) and early boot (`post-fs-data.sh`).

### Sus Labs — Native `Settings.apk` Suite

Injects the `com.android.settings.suslabs` preference hierarchy directly into `Settings.apk`. All controls operate through native `uid=1000` `Settings.Global` APIs, allowing live configuration changes without a companion APK or root shell invocations from the UI.

| Module | Implementation | Functionality |
| :--- | :--- | :--- |
| **Root Hiding** | `RootHideUtils` | Conceals 70+ root and modification packages (including Termux, MT Manager, and Shizuku), user-selected applications, `SystemProperties`, `Build` fields, and ADB/Developer Options flags. |
| **Device Spoofing** | `PixelPropsUtils` | Enables unlimited original-quality Google Photos backup (Pixel XL profile) and 120 FPS unlocks in supported titles across Android 12–17. |
| **System Controls** | `SusLabsSystem` | Live runtime toggles for Disable `FLAG_SECURE`, CorePatch / DSV, HyperOS CN Notification Fix, and one-tap CN GMS Keep-Alive. |

### System & HyperOS Framework Patches

| Component | Target Archive | Description |
| :--- | :--- | :--- |
| **CorePatch & DSV** | `services.jar`, `miui-services.jar` | Bypasses APK signature verification to permit application downgrades, mismatched signatures, shared UID installations, and modified system APKs. |
| **Disable `FLAG_SECURE`** | `services.jar`, `miui-services.jar` | Removes system-wide screenshot and screen-recording restrictions. |
| **CN Notification Fix** | `miui-services.jar` | Lifts HyperOS China ROM background restrictions, including broadcast cold-start limits, SmartPower/Greeze/PowerFrozen throttling, and GMS process termination. |

### Build & Delivery Pipeline

* **CorePatch Studio Web Interface**: Supports local multi-file uploads and remote cloud links (Google Drive, Pixeldrain, Gofile) with automated post-patch DEX verification.
* **GitHub Actions CI**: Compiles DEX artifacts, executes `FrameworkForgePatcher`, preserves platform signatures, and validates injected classes automatically.
* **Systemless Module Packaging**: Outputs flash-ready, 4-byte ZipAligned archives with accurate partition mapping (`system/framework` and `system/system_ext`).

---

## Credits & Attribution

* **[FrameworksForge / Jefino9488 — FrameworkForgePatcher](https://github.com/FrameworksForge/FrameworkForgePatcher)**
  Provides the Play Integrity and Spoof UI stack (`NativeSpoofHook`, `libnativespoof.so`, KeyStore attestation hooks, and `SpoofSettingsFragment`). All upstream source files, copyright headers, and the original `LICENSE` are retained verbatim under `vendor/FrameworkForgePatcher/`. In accordance with upstream licensing terms, commercial or paid distribution and the removal of original authorship notices are prohibited.
* **[susdraven (`dravyyyy`)](https://github.com/dravyyyy/Framework-Patcher)**
  Author of the CorePatch Studio web interface, GitHub Actions and Vercel orchestration pipeline, `server.py` Smali patching engine, `ffp_bridge.py`, Sus Labs native `Settings.apk` suite, `RootHideUtils`, `PixelPropsUtils`, and HyperOS CN Notification Fix.
* **Upstream Tooling & Community**
  * **smali / baksmali** and **Android SDK Build-Tools** (`d8`, `zipalign`, `apksigner`) for DEX assembly, compilation, alignment, and signing.
  * **CorePatch / LSPosed** for Android signature-verification bypass research.
  * **Magisk, KernelSU, and APatch** for systemless module standards.
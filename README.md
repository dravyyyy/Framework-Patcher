<div align="center">

# Framework-Patcher & Sus Labs

**Static Android 12–17 Framework Patcher & Native Settings Suite for HyperOS, MIUI, and AOSP**

[![Version](https://img.shields.io/badge/Version-v2.0.0-111827?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![Android](https://img.shields.io/badge/Android-12%E2%80%9317%20(API%2031%E2%80%9337)-16a34a?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![ROMs](https://img.shields.io/badge/ROMs-HyperOS%20%7C%20MIUI%20%7C%20AOSP-2563eb?style=flat-square)](https://github.com/dravyyyy/Framework-Patcher)
[![Integrity](https://img.shields.io/badge/Integrity-FrameworkForgePatcher-7c3aed?style=flat-square)](https://github.com/FrameworksForge/FrameworkForgePatcher)

</div>

---

## Overview

**Framework-Patcher & Sus Labs** is a browser-driven and CI-automated patching suite that modifies stock Android system archives (`framework.jar`, `services.jar`, `miui-services.jar`, and `Settings.apk`) and packages them into a single, 4-byte ZipAligned systemless module for **Magisk**, **KernelSU**, and **APatch**.

Instead of relying on persistent Xposed/LSPosed runtime hooks, patches are injected directly into framework bytecode and native libraries, with live controls integrated natively into the stock Android **Settings** app.

---

## Features

### Play Integrity & Spoof UI (`FrameworkForgePatcher`)

Powered by the vendored [FrameworksForge/FrameworkForgePatcher](https://github.com/FrameworksForge/FrameworkForgePatcher) stack via `ffp_bridge.py`:

| Component | Target | Capabilities |
| :--- | :--- | :--- |
| **Native & Java PIF (`pif`)** | `framework.jar` | Injects `NativeSpoofHook`, `libnativespoof.so`, and KeyStore attestation interception for Play Integrity. |
| **Spoof UI (`spoof-ui`)** | `Settings.apk` | Adds `SpoofSettingsFragment` directly inside Settings for on-device PIF, keybox, and per-app spoof management. |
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
| **GitHub Actions CI** | Compiles DEX artifacts, runs `FrameworkForgePatcher`, preserves platform signatures, and validates injected classes automatically. |
| **Module Packaging** | Generates flash-ready, 4-byte ZipAligned ZIPs with proper partition mapping (`system/framework` and `system/system_ext`). |

---

## Credits & Attribution

| Contributor / Project | Role |
| :--- | :--- |
| **[FrameworksForge / Jefino9488 — FrameworkForgePatcher](https://github.com/FrameworksForge/FrameworkForgePatcher)** | Play Integrity & Spoof UI stack (`NativeSpoofHook`, `libnativespoof.so`, KeyStore attestation hooks, `SpoofSettingsFragment`). All upstream source files, copyright headers, and the original `LICENSE` are preserved verbatim under `vendor/FrameworkForgePatcher/`. Commercial/paid distribution and removal of original authorship notices are strictly prohibited per upstream license terms. |
| **[susdraven (`dravyyyy`)](https://github.com/dravyyyy/Framework-Patcher)** | CorePatch Studio Web UI, GitHub Actions & Vercel pipeline, `server.py` Smali engine, `ffp_bridge.py`, Sus Labs native `Settings.apk` suite, `RootHideUtils`, `PixelPropsUtils`, and HyperOS CN Notification Fix. |
| **Upstream Tooling & Community** | **smali / baksmali** & **Android SDK Build-Tools** (`d8`, `zipalign`, `apksigner`), **CorePatch / LSPosed** signature-bypass research, and **Magisk / KernelSU / APatch** systemless module standards. |
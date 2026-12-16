# Framework-Patcher & Sus Labs

[![Version](https://img.shields.io/badge/version-v2.0.0-blue.svg)](https://github.com/dravyyyy/Framework-Patcher)
[![Android](https://img.shields.io/badge/Android-12%20--%2017%20(API%2031--37)-3DDC84.svg?logo=android&logoColor=white)](https://github.com/dravyyyy/Framework-Patcher)
[![Target](https://img.shields.io/badge/ROM-HyperOS%20%7C%20MIUI%20%7C%20AOSP-orange.svg)](https://github.com/dravyyyy/Framework-Patcher)
[![Integrity](https://img.shields.io/badge/Integrity-FrameworkForgePatcher-6f42c1.svg)](https://github.com/FrameworksForge/FrameworkForgePatcher)

## What It Is Used For

**Framework-Patcher & Sus Labs** is a web-based and GitHub Actions-powered Android 12–17 framework patcher for HyperOS, MIUI, and AOSP ROMs. It modifies system archives (`framework.jar`, `services.jar`, `miui-services.jar`, and `Settings.apk`) and packages them into a single, 4-byte ZipAligned flashable module for **Magisk**, **KernelSU**, and **APatch**—giving you native in-Settings toggles and system-level patches without needing Xposed/LSPosed frameworks.

---

## Features

* **Play Integrity & Spoof UI (`FrameworkForgePatcher`)**
  * Integrates `NativeSpoofHook`, `libnativespoof.so`, and KeyStore attestation hooks into `framework.jar` (`pif`).
  * Injects `SpoofSettingsFragment` into `Settings.apk` (`spoof-ui`) for on-device PIF, Keybox, and per-app spoofing controls.
  * Automatically extracts `libnativespoof.so` and applies `u:object_r:system_lib_file:s0` SELinux labels during module installation.
* **Sus Labs — Native `Settings.apk` Controls**
  * **Root Hiding (`RootHideUtils`)**: Hides root/mod packages (including Termux, MT Manager, and Shizuku), custom user apps, `SystemProperties`, and ADB/Developer Options flags.
  * **Device Spoofing (`PixelPropsUtils`)**: Unlocks unlimited original-quality Google Photos backup (Pixel XL spoof) and 120FPS in supported games.
  * **System Toggles**: Live switches for **Disable `FLAG_SECURE`**, **CorePatch / DSV**, **HyperOS CN Notification Fix**, and **CN GMS Keep-Alive**.
* **CorePatch, DSV & HyperOS System Patches**
  * **CorePatch & Disable Signature Verification (DSV)**: Allows APK downgrades, mismatched signatures, shared UID installs, and modified system APKs.
  * **Disable `FLAG_SECURE`**: Removes screenshot and screen-recording restrictions system-wide.
  * **HyperOS CN Notification Fix**: Bypasses China ROM background/broadcast cold-start limits, SmartPower/Greeze/PowerFrozen restrictions, and GMS background killing.
* **Web Studio & Cloud Build Pipeline**
  * Drag-and-drop or cloud-URL file loading (`index.html`) with automated GitHub Actions compilation, signature preservation, and flashable ZIP packaging.

---

## Credits & License

* **[FrameworksForge / Jefino9488 — FrameworkForgePatcher](https://github.com/FrameworksForge/FrameworkForgePatcher)**
  Provides the Play Integrity and Spoof UI stack (`NativeSpoofHook`, `libnativespoof.so`, KeyStore attestation hooks, and `SpoofSettingsFragment`). All upstream source files, headers, and the original `LICENSE` are preserved inside `vendor/FrameworkForgePatcher/`. In accordance with upstream licensing terms, **commercial/paid use and removal of original authorship notices are prohibited**.
* **[susdraven (`dravyyyy`)](https://github.com/dravyyyy/Framework-Patcher)**
  CorePatch Studio Web UI, GitHub Actions & Vercel pipeline, `server.py` Smali patching engine, `ffp_bridge.py`, Sus Labs native `Settings.apk` integration, `RootHideUtils`, `PixelPropsUtils`, and HyperOS CN Notification Fix.
* **Open-Source Community**
  * **smali / baksmali** & **Android SDK Build-Tools (`d8`, `zipalign`, `apksigner`)** for bytecode assembly and APK packaging.
  * **CorePatch / LSPosed** for Android signature-verification bypass research.
  * **Magisk / KernelSU / APatch** for systemless module mounting standards.
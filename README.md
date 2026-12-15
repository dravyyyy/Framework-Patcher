<div align="center">

# CorePatch Studio — Sus Labs Universal

**Cloud-Powered Android Framework Patcher & Native Settings Suite**

![Version](https://img.shields.io/badge/Version-v1.0.1-blue?style=for-the-badge)
![Android](https://img.shields.io/badge/Android-12--17%20(API%2031--37)-3DDC84?style=for-the-badge&logo=android&logoColor=white)
![ROMs](https://img.shields.io/badge/ROMs-MIUI%20%7C%20HyperOS%20%7C%20AOSP-FF6900?style=for-the-badge)
![Root](https://img.shields.io/badge/Root-KernelSU%20Next%20%7C%20Magisk-6E40C9?style=for-the-badge)

*Patch `framework.jar`, `services.jar`, `miui-services.jar`, and `Settings.apk` in the cloud—with zero local build setup and automated GitHub Release delivery.*

</div>

---

## Overview

**CorePatch Studio (Sus Labs Universal)** is an all-in-one cloud patching platform and native Android Settings integration designed for power users running **MIUI, HyperOS, and AOSP** on **Android 12 through Android 17**. Upload your stock system files through the web studio, let GitHub Actions apply version-isolated patches, and flash the resulting KernelSU/Magisk module—complete with a live, native **Sus Labs** control panel inside System Settings.

---

## Core Features

### Play Integrity & Attestation Suite
* **Framework-Level Keybox Engine:** Intercepts and signs hardware attestation chains directly inside `framework.jar` with full custom `keybox.xml` support.
* **Built-In PIF Management:** Ships with curated Pixel device presets, custom `pif.json` / `pif.prop` import, and one-tap Canary PIF fetching.
* **Native File Browser (SAF):** Browse and import `keybox.xml` and PIF files directly from anywhere on device storage.
* **Dedicated Keybox Status Page:** Inspect active keybox integrity, X.509 certificate validity, chain counts, and expiration dates from a clean **Manage Keybox** sub-page.

### System & CorePatch Bypasses
* **CorePatch & DSV:** Disables APK signature verification, allows version downgrades, and bypasses MIUI system app integrity checks (`services.jar` & `miui-services.jar`).
* **System-Wide `FLAG_SECURE` Bypass:** Enables screenshots and screen recording across protected apps with a live toggle.

### CN ROM Notification & Freezer Fix
* **Aggressive Freezer Bypass:** Hooks MIUI/HyperOS background restrictions (`BroadcastQueue`, `AutoStart`, `MILLET`) so push notifications arrive reliably on CN builds.
* **Automatic Boot Keep-Alive:** Automatically whitelists Google Play Services (`GMS`, `GSF`, `Vending`) in Doze and AppOps on every boot.
* **Flicker-Safe Profiles:** Tuned specifically for Android 13+ MIUI/HyperOS builds to eliminate notification shade and UI redraw flickering.

### Per-Android-Version Patch Architecture
* **Isolated Version Profiles:** Uses dedicated JSON patch definitions (`patches/android_12.json` through `patches/android_17.json`) so version-specific hooks never conflict across Android releases.
* **Native Settings Integration:** Injects a clean, flicker-free **Sus Labs** menu directly into `Settings.apk` for instant, rebootless toggling of system and integrity features.

### Cloud Studio & Automated Releases
* **Zero Local Setup:** Patching, DEX compilation, and module packaging run entirely in GitHub Actions via a clean web interface.
* **Direct GitHub Release Links:** Completed builds are automatically published to **GitHub Releases** and surfaced as direct download buttons on the web studio.

---

## Compatibility Matrix

| Category | Supported Targets |
| :--- | :--- |
| **Android Versions** | Android 12, 13, 14, 15, 16, 17 (`API 31 – 37`) |
| **ROMs** | MIUI 13/14, HyperOS 1–4 (CN & Global), AOSP |
| **Root Frameworks** | KernelSU, KernelSU Next, Magisk |
| **Patchable Targets** | `framework.jar`, `services.jar`, `miui-services.jar`, `Settings.apk` |

---

## How It Works

1. **Select & Upload:** Open the web studio, choose your target Android version, and upload your stock system JARs/APKs.
2. **Cloud Patch:** GitHub Actions loads the matching `patches/android_<ver>.json` profile, compiles the native Sus Labs components, and packages a flashable ZIP.
3. **Download & Flash:** Grab the direct **GitHub Release** ZIP right from the studio, flash it in **KernelSU Next** or **Magisk**, and reboot.
4. **Control Live:** Open **Settings → Sus Labs** to manage Play Integrity, Keybox, CorePatch, and CN notification settings on the fly.

---

## Disclaimer

> This project is provided for educational and personal device customization purposes. Modifying Android system framework files carries inherent risks—always maintain a backup of your stock ROM or boot image before flashing.

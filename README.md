<div align="center">

# CorePatch Studio `V1`

**Browser-Based Android Framework & HyperOS Patcher**

![Version](https://img.shields.io/badge/Version-V1-2563EB?style=for-the-badge)
![Android](https://img.shields.io/badge/Android-12%E2%80%9317%20(API%2031%E2%80%9337)-10B981?style=for-the-badge)
![ROMs](https://img.shields.io/badge/MIUI%2013%20%E2%80%93%20HyperOS%204-8B5CF6?style=for-the-badge)
![Telegram](https://img.shields.io/badge/Telegram-@susdraven-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)

Patch `framework.jar`, `services.jar`, `miui-services.jar`, and raw `.dex` files directly in your browser—complete with 4-byte `STORE` ZipAlign, 1-click `framework.jar` Smali injection, and built-in **Bootloop Auto-Disable Protection**.

</div>

---

## Website

## **https://framework-patcher.vercel.app/**

---

## Overview

**CorePatch Studio V1** is a fast, client-side Android framework patching studio designed for **Magisk**, **KernelSU**, **KernelSU Next**, and **APatch**. All core DEX bytecode patching and 4-byte ZipAlign verification happen locally in your browser, while optional Smali injections (`Root Hiding`, `Google Photos Unlimited`, and `120FPS Games`) run seamlessly via **GitHub Actions** or a self-hosted **Live Server**.

---

## Key Features

### 1. In-Browser DEX & ZipAlign Engine
- **100% Local Core Patching:** Extracts, patches, and repacks JAR/DEX files directly in your browser—no external uploads required for core patches.
- **Bytecode & Verifier Safety:** Preserves exact Dalvik instruction widths, validates `try_item` boundaries, and automatically recalculates DEX SHA-1 and Adler-32 headers.
- **Strict 4-Byte ZipAlign:** Repacks every JAR uncompressed (`STORE`) and verifies exact 4-byte alignment (`zipalign -c 4`).

### 2. Version-Aware Patch Catalog (Android 12–17)
Automatically filters out incompatible rules for your selected Android version and routes MIUI/HyperOS JARs between `system/framework/` and `system/system_ext/framework/` (with bidirectional path auto-alignment in `customize.sh` at flash time).

| Category | Included Patches |
| :--- | :--- |
| **CorePatch & DSV** | APK signature verifier bypass, V1 signature scheme & manifest digest support, app downgrade allowance, SharedUID mismatch (A13+), Upgrade KeySet bypass, signature-level permission grants, surgical install/scan/reconcile bypasses, and HyperOS & AOSP *"are not updateable"* system app bypass (A13+). |
| **Secure Flag** | Disables `FLAG_SECURE` in `WindowState` / `WindowManagerService` and bypasses MIUI/HyperOS display capture blocks for screenshots and screen recording. |
| **CN Notification Fix** | International build gates (`IS_INTERNATIONAL_BUILD`), cold-start push broadcasts & services, background force-stop prevention, Greeze & SmartPower intercept disable, PowerFrozen/broadcast blocklist bypass (A13+/A14+), and optional HyperOS boot keep-alive guard. |

### 3. Extras — Smali Injection Engine (Zero `.sh`)
Powered by `baksmali`/`smali` 3.0.10 via 1-click chunked **GitHub Actions** staging (or optional **Live Server**):
- **Root Hiding (`Lcom/internal/RootHideUtils;`):** Spoofs verified boot and build properties, hides ADB & Developer Options, normalizes `test-keys`/`dev-keys` Build tags, and hides root manager packages from user apps—while keeping Zygote, `system_server`, `SystemUI`, `Settings`, package installers, and `com.miui.*` / `com.xiaomi.*` processes completely untouched.
- **Google Photos Unlimited (Pixel XL) & 120FPS Games (`Lcom/internal/PixelPropsUtils;`):** Injects Pixel XL spoofing and optional 120FPS game profiles directly into `framework.jar` (standalone or combined with Root Hiding).

### 4. Built-In Bootloop Auto-Disable Protection
Every generated module ZIP automatically includes a two-stage rescue guard:
- **Next-Boot Auto-Disable (`post-fs-data.sh`):** Runs before modules are mounted. If the previous boot failed to finish, it automatically creates `disable`, clears ART/Dalvik caches, and triggers a clean reboot.
- **Active Boot Watchdog (`service.sh`):** Monitors Zygote during startup and auto-disables the module if Zygote crash-loops 4 times or boot hangs past **240 seconds**. Once Android boots stably (`sys.boot_completed=1` + 20s), the guard disarms itself.
- **Diagnostics:** Rescue events are logged to `/data/adb/modules/dsv_corepatch_module/bootloop_guard.log`.

---

## Quick Usage

1. **Add Files:** Drop your device's stock deodexed `framework.jar`, `services.jar`, and `miui-services.jar` (or import via direct URL).
2. **Select Patches:** Choose your core patch groups and optionally toggle **Extras** (`Root Hiding`, `Google Photos Unlimited`, or `120FPS Games`).
3. **Build & Flash:** Select your matching **Android Version (12–17)**, click **Build Module**, and flash the generated `Framework-Patcher_Android*.zip` in **KernelSU / Magisk / APatch**.

> **Note:** Always use stock deodexed JARs from the exact ROM build currently installed on your device. First boot after flashing may take slightly longer while ART rebuilds cleared caches.

---

## Contact & Support

Have questions, feedback, or bug reports? Reach out on Telegram:

- **Developer:** [@susdraven](https://t.me/susdraven)

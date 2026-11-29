<div align="center">

# CorePatch Studio

**Client-Side Android Framework & HyperOS Patcher**

[![Version](https://img.shields.io/badge/version-v1.0-3B82F6?style=flat-square)](https://github.com/dravyyyy/Framework-patcher)
[![Android](https://img.shields.io/badge/Android-12%20--%2017-10B981?style=flat-square)](#compatibility)
[![ROM Support](https://img.shields.io/badge/MIUI%2013%20--%20HyperOS%204-AOSP%20Compatible-8B5CF6?style=flat-square)](#compatibility)
[![Root](https://img.shields.io/badge/Root-KernelSU%20%7C%20Magisk%20%7C%20APatch-F59E0B?style=flat-square)](#installation)

Patch Android system framework archives directly in your browser with automatic bytecode stream verification, exact 4-byte ZipAlign (`STORE`), and one-click root module packaging.

</div>

---

## Overview

**CorePatch Studio** is a web-based patching utility designed for Android enthusiasts and ROM customizers. Core DEX patching and alignment execute **locally in your browser**—your framework archives never leave your device unless you opt into cloud-based Smali injection under **Extras**.

Every patch is applied surgically at Dalvik instruction boundaries with automatic instruction-stream verification, rollback protection, DEX hash recalculation (`SHA-1` + `Adler-32`), and `zipalign -c 4` validation before packaging.

---

## Capabilities

| Category | Target Archive(s) | Included Patches |
| :--- | :--- | :--- |
| **CorePatch & DSV** | `framework.jar`<br>`services.jar`<br>`miui-services.jar` | • Bypass APK & package signature verification (`ApkSignatureVerifier`, `PackageManagerServiceUtils`)<br>• Allow V1 signature schemes and try/catch-safe manifest digest bypass (`StrictJarVerifier`)<br>• Allow app downgrades, SharedUID mismatches, and upgrade KeySet changes<br>• Grant signature-level permissions and allow modified system apps at boot<br>• **Non-Updateable System App Bypass:** Neutralizes HyperOS (`Package ... are not updateable.`) and AOSP persistent-app update blocks (e.g., `Settings.apk`)<br>• Disable MIUI/HyperOS system app integrity checks (`SecurityManagerService.checkSysAppCrack`) |
| **Secure Flag** | `services.jar`<br>`miui-services.jar` | • Disable window `FLAG_SECURE` to enable screenshots and screen recording in restricted apps<br>• Bypass HyperOS display capture blocks (`WindowManagerServiceImpl`) |
| **CN Notifications** | `miui-services.jar`<br>`system.prop`, `service.sh` *(optional)* | • Switch CN-gated `IS_INTERNATIONAL_BUILD` checks to global behavior across notification, alarm, and background services<br>• Allow cold-start FCM push broadcasts and background services after reboot<br>• Disable broadcast blocklists, background force-stops, SmartPower interception, and PowerFrozen/Greeze cgroup freezing<br>• Optional **Boot Keep-Alive Guard** (`system.prop` + `service.sh`) for persistent AppOps & MILLET allowlisting |
| **Extras** *(Add-on)* | `framework.jar`<br>`sysconfig/*.xml` *(optional)* | • **Google Photos Unlimited (Pixel XL):** Direct `PixelPropsUtils` Smali injection for unlimited original-quality backup<br>• **Google Photos + 120FPS Games:** Combines Pixel XL Google Photos spoofing with high-FPS device spoofs for supported titles<br>• **Pixel 2016 Sysconfig XMLs:** Standalone XML bundle for users pairing with an external Zygisk/LSPosed spoofer |

---

## Compatibility

| Android Version | MIUI / HyperOS | API Level | Target Archives |
| :--- | :--- | :---: | :--- |
| **Android 17** | HyperOS 4 | `API 37` | `framework.jar`, `services.jar`, `miui-services.jar` |
| **Android 16** | HyperOS 3 | `API 36` | `framework.jar`, `services.jar`, `miui-services.jar` |
| **Android 15** | HyperOS 2 | `API 35` | `framework.jar`, `services.jar`, `miui-services.jar` |
| **Android 14** | HyperOS 1 | `API 34` | `framework.jar`, `services.jar`, `miui-services.jar` |
| **Android 13** | MIUI 14 | `API 33` | `framework.jar`, `services.jar`, `miui-services.jar` |
| **Android 12** | MIUI 13 | `API 31` | `framework.jar`, `services.jar`, `miui-services.jar` |

> [!NOTE]
> **AOSP & Non-Xiaomi ROMs:** Upload only `framework.jar` and `services.jar`. All `miui-services.jar` patches are safely ignored when that archive is not queued.

---

## Prerequisites

1. **Root Solution:** KernelSU, KernelSU Next, Magisk, or APatch installed on your device.
2. **Deodexed Framework JARs:** Target archives must contain `classes*.dex`.
3. **Stock Backups:** Always retain clean copies of your original framework JARs before flashing.

> [!IMPORTANT]
> Stock **odexed** JARs (archives containing only `META-INF/` with `.odex`/`.vdex` stored externally) cannot be patched directly. Deodex your framework JARs first before loading them into CorePatch Studio.

---

## Quick Start

### 1. Extract Framework Archives

Pull your device's JARs using **MT Manager** (with root access) or via **ADB**:

```bash
adb pull /system/framework/framework.jar
adb pull /system/framework/services.jar
adb pull /system_ext/framework/miui-services.jar
```

### 2. Queue Files (Step 01)

1. Open **CorePatch Studio** in your browser.
2. Load your `.jar`, `.zip`, or `.dex` files using **Add Files**, **Folder**, drag-and-drop, or **Import From URL** (supports direct links, Pixeldrain, and GitHub raw links).
3. Verify the target partition badge on each queued item (`system/framework/` vs. `system/system_ext/framework/`). Tap any path badge to toggle its destination partition if your ROM layout differs.

> [!TIP]
> Dropping a previously built module `.zip` automatically extracts its inner `.jar` files into the queue so you can re-patch or update an existing build.

### 3. Configure Patches (Step 02)

Choose a preset or expand individual category drawers to customize your selection:

| Preset | Scope |
| :--- | :--- |
| **Recommended** | Boot-safe CorePatch & DSV + Secure Flag + HyperOS CN Notification fixes |
| **CorePatch** | Signature verification, downgrade, SharedUID, and non-updateable app bypasses |
| **Secure Flag** | Window `FLAG_SECURE` and HyperOS display capture bypasses |
| **CN Fix** | HyperOS China ROM notification, cold-start, and freezer fixes |

Use the **Category Dropdown**, **Search** bar, or **Active** filter chip to audit enabled rules before building.

### 4. Build & Download (Step 03)

1. Select your device's **Android Version** (`Android 12` – `Android 17`).
2. *(Optional)* Expand **Module Info** to customize the module **Name** and **Author**.
3. Click **Build Module**.
4. Once `zipalign -c 4` verification completes, download either:
   * **`CorePatch_DSV_AndroidXX_<author>.zip`** — Ready-to-flash root module.
   * **Individual Patched Files** — Standalone ROM-ready `.jar` files and `PATCH_REPORT.txt`.

---

## Using Extras (Google Photos Unlimited & 120FPS Games)

Direct Smali injection into `framework.jar` runs through the built-in **Extras Smali Engine**:

1. In **Step 02 → Extras**, toggle on either **Google Photos Unlimited (Pixel XL)** or **Google Photos + 120FPS Games**.
2. In **Step 03**, select your target **Android Version**.
3. Upload your `framework.jar` to **Pixeldrain** or a **GitHub Release** and copy the download link.
4. Paste the URL into **Extras Smali Engine → GitHub Actions** and click **Run Action**.
5. Once the runner finishes, click **Download framework.jar (ZIP)** and extract the patched `framework.jar`.
6. *(Optional)* Drop that injected `framework.jar` into **Step 01** alongside `services.jar` and `miui-services.jar` (with Extras switches turned off) and click **Build Module** to package everything into a single flashable module. The build log will print `[VERIFIED]` confirming all spoof hooks are intact.

---

## Installation

1. Open **KernelSU**, **KernelSU Next**, **Magisk**, or **APatch**.
2. Navigate to **Modules → Install from storage**.
3. Select your generated `CorePatch_DSV_AndroidXX_<author>.zip`.
4. **Reboot** your device.

The module installer (`customize.sh`) automatically sets proper file permissions and clears `/data/dalvik-cache`, ART cache, and `/data/system/package_cache` so the patched frameworks take effect on boot.

> [!NOTE]
> The first reboot after flashing clears ART/Dalvik caches and may take slightly longer than a normal startup.

---

## Troubleshooting & Recovery

<details>
<summary><strong>Build console reports <code>0 methods matched</code></strong></summary>

Your input JARs are either **odexed** (missing `classes*.dex` entries) or you tested with the built-in **Demo** placeholder JARs. Inspect the archive in MT Manager and confirm `classes.dex` is present inside each JAR.

</details>

<details>
<summary><strong>URL import or GitHub Action fails on a Google Drive link</strong></summary>

Google Drive blocks browser CORS fetches and returns an HTML virus-scan warning page for large binaries. Upload your JAR to **Pixeldrain** or a **GitHub Release** instead, or load the file locally from device storage.

</details>

<details>
<summary><strong>Live-installing a modified <code>Settings.apk</code> (<code>UID 1000</code>)</strong></summary>

Ensure both `services.jar` and `miui-services.jar` are patched with **Allow Non-Updateable System Apps** enabled and flashed before installing. Because `com.android.settings` runs under the shared system UID (`1000`), reboot once after installing to prevent temporary Settings or SystemUI instability.

</details>

<details>
<summary><strong>Recovering from a bootloop</strong></summary>

If an incompatible ROM build fails to boot after flashing:
1. Boot into **Safe Mode** (most root managers auto-disable modules) or custom recovery (**TWRP / OrangeFox**).
2. Remove the module directory:
   ```bash
   rm -rf /data/adb/modules/dsv_corepatch_module
   ```
3. Clear cached framework artifacts and reboot:
   ```bash
   rm -rf /data/dalvik-cache/* /data/system/package_cache/*
   ```

</details>

---

## Disclaimer

> [!WARNING]
> Patching Android system framework files modifies core OS components and carries an inherent risk of bootloops on unsupported or odexed ROM builds. Always maintain backups of your stock JARs and ensure you have a reliable recovery method before flashing.

---

<div align="center">
  <sub>Created by <strong>susdraven</strong> &bull; CorePatch Studio v1.0</sub>
</div>
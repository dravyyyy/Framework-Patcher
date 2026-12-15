<div align="center">

# ⚡ CorePatch Studio — Sus Labs Universal

### Cloud-Powered MIUI & HyperOS Framework Patcher & Native Settings Suite

<p>
  <img src="https://img.shields.io/badge/Version-v1.0.1-0A84FF?style=for-the-badge" alt="Version v1.0.1" />
  <img src="https://img.shields.io/badge/Android-12%20--%2017%20(API%2031--37)-3DDC84?style=for-the-badge&logo=android&logoColor=white" alt="Android 12-17" />
  <img src="https://img.shields.io/badge/ROMs-MIUI%20%7C%20HyperOS-FF6900?style=for-the-badge&logo=xiaomi&logoColor=white" alt="MIUI & HyperOS" />
  <img src="https://img.shields.io/badge/Root-KernelSU%20Next%20%7C%20Magisk-7C3AED?style=for-the-badge" alt="KernelSU Next & Magisk" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-blue?style=for-the-badge" alt="License: GPL-3.0" /></a>
</p>

<p>
  <b>Patch <code>framework.jar</code>, <code>services.jar</code>, <code>miui-services.jar</code>, and <code>Settings.apk</code> in the cloud</b><br/>
  Zero local build setup • Per-version isolated profiles • Automated GitHub Release delivery
</p>

<p>
  <a href="#-overview">Overview</a> •
  <a href="#-core-features">Features</a> •
  <a href="#-compatibility">Compatibility</a> •
  <a href="#-how-it-works">How It Works</a> •
  <a href="#-license">License</a>
</p>

</div>

---

## 📖 Overview

**CorePatch Studio (Sus Labs Universal)** is a streamlined cloud patching platform and native Settings suite engineered exclusively for **MIUI and HyperOS** (CN & Global) across **Android 12 to Android 17**.

Simply upload your stock system files through the web studio—GitHub Actions applies version-isolated patches, compiles the native components, and delivers a ready-to-flash **KernelSU Next / Magisk** module complete with a live **Sus Labs** control panel built directly into your device's System Settings.

---

## ✨ Core Features

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🛡️ Play Integrity & Attestation</h3>
      <ul>
        <li><b>Framework Keybox Engine:</b> Signs hardware attestation chains directly in <code>framework.jar</code> with custom <code>keybox.xml</code> support.</li>
        <li><b>Built-In PIF Suite:</b> Curated Pixel presets, custom <code>pif.json</code> / <code>pif.prop</code> import, and one-tap Canary fetching.</li>
        <li><b>Native File Browser (SAF):</b> Pick <code>keybox.xml</code> and PIF files directly from anywhere on device storage.</li>
        <li><b>Keybox Status Dashboard:</b> Dedicated <i>Manage Keybox</i> page displaying X.509 validity, chain counts, and expiry dates.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🔔 CN Notification & Freezer Fix</h3>
      <ul>
        <li><b>Freezer Bypass:</b> Hooks MIUI/HyperOS background restrictions (<code>BroadcastQueue</code>, <code>AutoStart</code>, <code>MILLET</code>) for reliable push delivery on CN ROMs.</li>
        <li><b>Auto Boot Keep-Alive:</b> Automatically whitelists <code>GMS</code>, <code>GSF</code>, and <code>Play Store</code> in Doze & AppOps on every boot.</li>
        <li><b>Flicker-Safe Profiles:</b> Tuned for Android 13+ MIUI/HyperOS builds to eliminate notification shade and UI redraw flickering.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🔓 CorePatch & System Bypasses</h3>
      <ul>
        <li><b>CorePatch & DSV:</b> Disables APK signature verification, enables app downgrades, and bypasses MIUI/HyperOS system app integrity checks.</li>
        <li><b>FLAG_SECURE Bypass:</b> Unlocks screenshots and screen recording in protected apps with a live toggle.</li>
        <li><b>Native Settings Integration:</b> Injects a clean, flicker-free <b>Sus Labs</b> menu directly into <code>Settings.apk</code> for rebootless control.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>☁️ Cloud Studio & Isolation</h3>
      <ul>
        <li><b>Per-Version Profiles:</b> Dedicated JSON definitions (<code>android_12.json</code> – <code>android_17.json</code>) prevent cross-version hook conflicts.</li>
        <li><b>Zero Local Setup:</b> All DEX compilation, patching, and ZIP packaging runs automatically in GitHub Actions.</li>
        <li><b>Direct Release Links:</b> Finished builds auto-publish to <b>GitHub Releases</b> with instant download buttons on the web studio.</li>
      </ul>
    </td>
  </tr>
</table>

---

## 📱 Compatibility

| Component | Supported Targets |
| :--- | :--- |
| **Android Versions** | Android 12, 13, 14, 15, 16, 17 (`API 31 – 37`) |
| **Supported ROMs** | MIUI 13 / 14 & HyperOS 1 – 4 *(CN & Global)* |
| **Root Solutions** | KernelSU, KernelSU Next, Magisk |
| **Patchable Targets** | `framework.jar` • `services.jar` • `miui-services.jar` • `Settings.apk` |

---

## 🚀 How It Works

```text
  [1. Upload Stock Files] ──▶ [2. Cloud Patch (Actions)] ──▶ [3. Flash Module] ──▶ [4. Control in Settings]
```

1. **Select & Upload** — Open the web studio, pick your target Android version, and upload your stock MIUI/HyperOS system files.
2. **Cloud Patch** — GitHub Actions loads the matching `patches/android_<ver>.json` profile and packages your flashable module.
3. **Download & Flash** — Grab the direct **GitHub Release** ZIP from the studio, flash it in **KernelSU Next** or **Magisk**, and reboot.
4. **Control Live** — Open **Settings → Sus Labs** to manage Play Integrity, Keybox, CorePatch, and CN notification fixes on the fly.

---

## 📄 License

Copyright (C) 2026 **susdraven**

This project is licensed under the **GNU General Public License v3.0** — see the [LICENSE](LICENSE) file for details.

---

> [!CAUTION]
> **Disclaimer:** This project is intended for educational and personal device customization purposes. Modifying Android system framework files carries inherent risks—always keep a backup of your stock ROM or boot image before flashing.
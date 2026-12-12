# CorePatch Studio v1.0

Browser-based Android framework patcher supporting **Android 12–17 (API 31–37)** and **MIUI 13–HyperOS 4**, featuring version-aware patch filtering, 4-byte `STORE` ZipAlign, CorePatch/DSV signature bypass, HyperOS & AOSP non-updateable system app bypass, `FLAG_SECURE` removal, HyperOS/MIUI CN Notification fixes, and 1-click `framework.jar` Smali injection (`PixelPropsUtils`) via **GitHub Actions + Vercel**.

## Features

- **In-Browser DEX & ZipAlign Engine:** Patches `framework.jar`, `services.jar`, `miui-services.jar`, and raw `.dex` files locally with automatic SHA-1/Adler-32 recalculation, `try_item` verification, and strict 4-byte `STORE` ZipAlign verification.
- **Version-Aware Patch Catalog (Android 12–17):** Automatically hides and disables patches that are unnecessary or incompatible with the selected Android version (e.g., Android 12 / MIUI 13 runs only the safe MIUI 13-compatible CN Notification rules while skipping MIUI 14+/HyperOS-only SmartPower/Greeze/build-gate patches, and auto-routes all JARs to `system/framework/`).
  - **CorePatch & DSV:** APK signature verifier bypass, V1 scheme & digest support, downgrade allowance, SharedUID mismatch (A13+), Upgrade KeySet, signature permissions, install/scan/reconcile bypasses, and non-updateable system app bypass (A13+).
  - **Secure Flag:** Window `FLAG_SECURE` and MIUI/HyperOS display capture bypass.
  - **CN Notifications (A12–A17):** International build gates, SmartPower/PowerFrozen/Greeze disable, cold-start push broadcasts & services, broadcast blocklist (A14+), and optional HyperOS boot keep-alive guard (A14+).
  - **Extras (Smali Engine — Zero `.sh`):** 1-click chunked `framework.jar` Smali injection via GitHub Actions (`baksmali`/`smali` 3.0.10) for **Root Hiding** (`Lcom/internal/RootHideUtils;` — boot/prop spoofing, ADB/Dev Options hiding, Build tag normalization, and root manager package hiding on A12–A17), **Google Photos Unlimited (Pixel XL)**, and **120FPS Games** (standalone or combined).
- **Ready-to-Flash Output + Built-In Bootloop Protection:** Generates a Magisk / KernelSU / APatch module ZIP (`Framework-Patcher_Android<ver>_<author>.zip`) with an automatic **Bootloop Auto-Disable Guard** (`post-fs-data.sh` + `service.sh` watchdog that disables the module on failed boot, 4x zygote crash-loop, or 240s boot hang), plus individual ROM-ready patched JARs and `PATCH_REPORT.txt`.

## Repository Layout

```text
Framework-Patcher/
├── index.html                           # CorePatch Studio v1.0 Web UI + local DEX/ZipAlign engine
├── server.py                            # Smali 3.0.10 CLI/HTTP injector (used by GitHub Actions)
├── vercel.json                          # Vercel serverless timeout & cache-control headers
├── README.md                            # Project documentation
├── api/
│   └── github-workflow.js               # Vercel serverless proxy + chunked staging for GitHub Actions
└── .github/
    └── workflows/
        └── patch-framework.yml          # GitHub Actions Smali injection workflow
```

## Deployment (Vercel + GitHub Actions)

### 1. Push to GitHub
Push all files in this repository to `main` on `dravyyyy/Framework-Patcher`, then open the **Actions** tab and confirm **Patch framework.jar (Smali Injector)** is enabled.

### 2. Create a Fine-Grained GitHub Token
1. Open **GitHub -> Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens -> Generate new token**.
2. Set **Repository access** to **Only select repositories** -> `dravyyyy/Framework-Patcher`.
3. Under **Repository permissions**, set:
   - **Actions:** Read and write
   - **Contents:** Read and write (required for temporary chunked Release staging)
4. Generate and copy the `github_pat_...` token.

### 3. Configure Vercel
Import `dravyyyy/Framework-Patcher` on [Vercel](https://vercel.com) (**Framework Preset:** `Other`, empty Build Command and Output Directory), add these Environment Variables across **Production / Preview / Development**, and **Redeploy**:

| Key | Value |
| :--- | :--- |
| `GITHUB_TOKEN` | Your fine-grained PAT (`github_pat_...`) |
| `GITHUB_OWNER` | `dravyyyy` |
| `GITHUB_REPO` | `Framework-Patcher` |
| `GITHUB_WORKFLOW` | `patch-framework.yml` |
| `GITHUB_REF` | `main` |

### 4. Verify
- Open `https://<your-site>.vercel.app/api/github-workflow?action=health` and confirm `"ok": true`.
- Open your site and verify **Step 03 -> Extras Smali Engine** shows **`Connected • dravyyyy/Framework-Patcher`**.

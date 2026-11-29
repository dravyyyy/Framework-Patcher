# CorePatch Studio v1.0

Browser-based Android framework patcher supporting **Android 12–17 (API 31–37)** and **MIUI 13–HyperOS 4**, featuring 4-byte `STORE` ZipAlign, CorePatch/DSV signature bypass, HyperOS & AOSP non-updateable system app bypass, `FLAG_SECURE` removal, HyperOS CN Notification fixes, and direct `framework.jar` Smali injection (`PixelPropsUtils`) via **GitHub Actions + Vercel**.

## Features

- **In-Browser DEX & ZipAlign Engine:** Patches `framework.jar`, `services.jar`, `miui-services.jar`, and raw `.dex` files locally with automatic SHA-1/Adler-32 recalculation and 4-byte `zipalign -c 4` verification.
- **29 Multi-Version Patch Rules (Android 12–17):**
  - **CorePatch & DSV:** APK signature verifier bypass, V1 scheme & digest support, downgrade allowance, SharedUID mismatch, Upgrade KeySet, signature permissions, install/scan/reconcile bypasses, and HyperOS/AOSP `"are not updateable"` system app bypass (`Settings.apk`, etc.).
  - **Secure Flag:** Window `FLAG_SECURE` and HyperOS display capture bypass.
  - **CN Notifications (MIUI/HyperOS):** International build gates, Greeze/PowerFrozen disable, cold-start push broadcasts & services, force-stop and SmartPower intercept removal, plus optional boot keep-alive guard.
  - **Extras (Smali Engine):** Direct `framework.jar` injection for Google Photos Unlimited (Pixel XL) and optional 120FPS game spoofs via GitHub Actions (`baksmali`/`smali` 3.0.10).
- **Ready-to-Flash Output:** Generates a Magisk / KernelSU / APatch module ZIP (`CorePatch_DSV_Android<ver>_<author>.zip`) plus individual ROM-ready patched JARs and `PATCH_REPORT.txt`.

## Repository Layout

```text
Framework-patcher/
├── index.html                           # CorePatch Studio v1.0 Web UI + local DEX/ZipAlign engine
├── server.py                            # Smali 3.0.10 CLI injector (used by GitHub Actions)
├── vercel.json                          # Vercel serverless timeout & cache-control headers
├── .gitignore                           # Git ignore rules
├── .gitattributes                       # LF line-ending normalization
├── README.md                            # Project documentation
├── api/
│   └── github-workflow.js               # Vercel serverless proxy for GitHub Actions
└── .github/
    └── workflows/
        └── patch-framework.yml          # GitHub Actions Smali injection workflow
```

## Deployment (Vercel + GitHub Actions)

### 1. Push to GitHub
Push all files in this repository to `main` on `dravyyyy/Framework-patcher`, then open the **Actions** tab and confirm **Patch framework.jar (Smali Injector)** is enabled.

### 2. Create a Fine-Grained GitHub Token
1. Open **GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Set **Repository access** to **Only select repositories** → `dravyyyy/Framework-patcher`.
3. Under **Repository permissions**, set **Actions** to **Read and write**.
4. Generate and copy the `github_pat_...` token.

### 3. Configure Vercel
Import `dravyyyy/Framework-patcher` on [Vercel](https://vercel.com) (**Framework Preset:** `Other`, empty Build Command and Output Directory), add these Environment Variables across **Production / Preview / Development**, and **Redeploy**:

| Key | Value |
| :--- | :--- |
| `GITHUB_TOKEN` | Your fine-grained PAT (`github_pat_...`) |
| `GITHUB_OWNER` | `dravyyyy` |
| `GITHUB_REPO` | `Framework-patcher` |
| `GITHUB_WORKFLOW` | `patch-framework.yml` |
| `GITHUB_REF` | `main` |

### 4. Verify
- Open `https://<your-site>.vercel.app/api/github-workflow?action=health` and confirm `"ok": true`.
- Open your site and verify **Step 03 → Extras Smali Engine** shows **`Connected • dravyyyy/Framework-patcher`**.

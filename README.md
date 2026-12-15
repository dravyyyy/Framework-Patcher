# Framework-Patcher & Sus Labs v4.0.7 (Pure Native Edition)

Browser-based Android 12–17 Framework / CorePatch / DSV / Secure Flag / HyperOS CN Notification patcher with **Sus Labs** integrated natively inside **`Settings.apk`** and **native C++ property spoofing (`libsuslabs_prop.so`)**—zero Zygisk, zero TrickyStore, zero PlayIntegrityFork, zero external modules.

## Pure Native Architecture (`v4.0.7`)
- **`Settings.apk` (`com.android.settings.suslabs`)**: 4 focused native pages (**Integrity**, **Root Hiding**, **Spoof**, **System**). Zero `AndroidManifest.xml` / `resources.arsc` edits; preserves original platform signature.
- **Built-in Native C++ Property Spoofer (`suslabs-native/suslabs_prop.c` → `/system/lib64/libsuslabs_prop.so`)**: Automatically compiled by GitHub Actions (arm64-v8a + armeabi-v7a, 4KB/16KB page-size safe), embedded into `framework.jar`, and auto-extracted by `customize.sh`. Hooks native libc `__system_property_read_callback`, `__system_property_get`, `dlopen`, `android_dlopen_ext`, and `dlsym` inside `com.google.android.gms.unstable` so C++ DroidGuard checks match your Java `Build` spoof.
- **Pure-Java `KeyboxEngine` (`suslabs-framework/src/com/internal/KeyboxEngine.java`)**: Adaptive Android 12–17 static-final `Build` writer, Conscrypt-clean SEC1/PKCS#1/PKCS#8 keybox loader, and Keymaster 3–4 / KeyMint 1–4 attestation leaf re-signer.
- **16 Verified Pixel Presets + Fixed Live Google Canary Fetcher**: Includes `Pixel 6a (bluejay) ZP11.261016.008`, `Pixel 11 (cubs) DP11.261109.008.A1`, `Pixel 11 Pro Fold (yogi)`, `Pixel Fold (felix)`, and `Pixel Tablet (tangorpro)`, plus manual custom fields and JSON/`pif.prop` paste.

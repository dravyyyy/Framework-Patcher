# Framework-Patcher & Sus Labs (Integrated in `Settings.apk`)

Browser-based Android Framework / CorePatch / DSV / Secure Flag / HyperOS CN Notification patcher with **Sus Labs** integrated natively inside **`Settings.apk`** (no extra APK).

## Architecture (Zero Extra APK)
- **Universal Toggle in CorePatch Studio**: Enabling **Sus Labs** (or dropping `Settings.apk`) automatically enables all Extras (`Pixel Props + 120FPS`, `Root Hiding`, and live `services.jar` / `miui-services.jar` toggles) so every switch inside **Settings → Sus Labs** works on the device immediately. You can still uncheck an individual Extra manually after toggling Sus Labs if desired.
- **`Settings.apk` (`com.android.settings.suslabs.SusLabsActivity`)**:
  - Compiled directly into `Settings.apk` as the next `classesN.dex` (zero extra XML layouts or `R.id` resource conflicts).
  - Runs natively under `android.uid.system` — writes `Settings.Global` (`suslabs_*`) and calls `ActivityManager.forceStopPackage()` with no root prompts and no `privapp-permissions.xml`.
  - Automatically adapts to MIUI/HyperOS Dark and Light themes.
- **Toggle-Aware System JARs (`server.py`)**:
  - `framework.jar` (`--inject`): `PixelPropsUtils` (`suslabs_gphotos`, `suslabs_120fps`) and `RootHideUtils` (`suslabs_roothide`).
  - `services.jar` (`--patch-services`): `SusLabsSvcFlags` (`suslabs_flag_secure`, `suslabs_corepatch`).
  - `miui-services.jar` (`--patch-miui-services`): `SusLabsMiuiFlags` (`suslabs_flag_secure`, `suslabs_corepatch`, `suslabs_cn_notif`).
  - Both server flag helpers return `true` during early boot until `sys.boot_completed=1`, ensuring re-signed `Settings.apk` loads safely on every reboot.

---

## Option A — Automated Build via GitHub Actions (Recommended)
1. Push all files from this ZIP to `main`.
2. Open **GitHub → Actions → CorePatch Studio — Unified Patcher & Sus Labs Builder → Run workflow**.
3. Paste direct HTTPS links to whichever files you want patched (`Settings.apk`, `framework.jar`, `services.jar`, `miui-services.jar`), choose your API level (`31` for MIUI 13 / Android 12, `37` for HyperOS 4 / Android 17), and run.
4. Download the **`SusLabs-Settings-Integrated`** artifact containing:
   - `SusLabs_Integrated_API<ver>_susdraven.zip` — single ready-to-flash Magisk / KernelSU module (auto-aligns `/system/priv-app/Settings` vs `/system/system_ext/priv-app/Settings`, clears stale `.odex` / ART caches, and includes Bootloop Auto-Disable Guard).
   - `rom_files/` — individual patched `Settings.apk`, `framework.jar`, `services.jar`, `miui-services.jar` for direct ROM baking.
   - `manual_mt_manager/suslabs_classes.dex` — ready-made DEX fallback if you prefer patching `Settings.apk` manually in MT Manager.

---

## Option B — Manual `Settings.apk` Drop-In via MT Manager
If a specific HyperOS `Settings.apk` rejects `apktool` resource rebuilding, grab `manual_mt_manager/suslabs_classes.dex` from the GitHub Actions run (or compile it with `javac` + `d8`) and apply these 3 steps in **MT Manager**:

1. **Add the DEX:** Open `Settings.apk` in MT Manager, check the highest `classesN.dex`, rename `suslabs_classes.dex` to the next number (e.g., `classes6.dex`), and add it (compression: **Store**).
2. **Register the Activity in `AndroidManifest.xml`** (right before `</application>`):
   ```xml
   <activity
       android:name="com.android.settings.suslabs.SusLabsActivity"
       android:exported="true"
       android:label="Sus Labs"
       android:theme="@android:style/Theme.DeviceDefault.NoActionBar">
       <intent-filter>
           <action android:name="com.android.settings.SUS_LABS" />
           <category android:name="android.intent.category.DEFAULT" />
       </intent-filter>
   </activity>
   ```
3. **Add the Menu Entry in `res/xml/settings_headers.xml`** (MIUI / HyperOS headers) or **`res/xml/top_level_settings.xml`** (`PreferenceScreen`):
   - For `<preference-headers>`:
     ```xml
     <header
         android:icon="@android:drawable/ic_menu_preferences"
         android:title="Sus Labs"
         android:summary="Spoofing, FLAG_SECURE, CorePatch &amp; CN tweaks">
         <intent
             android:action="com.android.settings.SUS_LABS"
             android:targetPackage="com.android.settings"
             android:targetClass="com.android.settings.suslabs.SusLabsActivity" />
     </header>
     ```
   - For `<PreferenceScreen>`:
     ```xml
     <Preference
         android:icon="@android:drawable/ic_menu_preferences"
         android:key="sus_labs_entry"
         android:title="Sus Labs"
         android:summary="Spoofing, FLAG_SECURE, CorePatch &amp; CN tweaks">
         <intent
             android:action="com.android.settings.SUS_LABS"
             android:targetPackage="com.android.settings"
             android:targetClass="com.android.settings.suslabs.SusLabsActivity" />
     </Preference>
     ```
4. Save, sign, and stage via module (with `.replace` inside the `Settings/` folder) or bake into the ROM with CorePatch active.

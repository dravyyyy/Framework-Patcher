package com.android.settings.suslabs;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.os.Build;
import android.text.InputType;
import android.view.Gravity;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;

import androidx.preference.CheckBoxPreference;
import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Sus Labs v4.0.3 — Pure Native Integrity Page (Android 12–17).
 * 100% self-contained inside Settings.apk + framework.jar + libsuslabs_prop.so (zero external modules).
 */
public class SusLabsIntegrityFragment extends BaseSusLabsFragment {

    private Preference nativeStatusPref;
    private Preference autoModePref;

    private CheckBoxPreference swKeyboxEnabled;
    private Preference keyboxStatusPref;

    private Preference pifProfilePref;

    private CheckBoxPreference swPifEnabled;
    private CheckBoxPreference swPifProps;
    private CheckBoxPreference swPifVending;
    private CheckBoxPreference swPifVendingSdk;
    private CheckBoxPreference swPifProvider;

    @Override
    protected String getPageTitle() {
        return "Integrity";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catAuto = addCategory(ctx, screen, "Native Engine & Quick Setup (A12–A17)");
        nativeStatusPref = addAction(ctx, catAuto,
                "Native C++ Engine",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Native engine status refreshed");
                });
        autoModePref = addAction(ctx, catAuto,
                "Auto-configure for Android " + Build.VERSION.RELEASE,
                "Checking device API & keybox...",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    String msg = SusLabsStore.applyRecommendedIntegrityPreset(c);
                    postToast(msg);
                    refreshStates();
                }));

        PreferenceCategory catKb = addCategory(ctx, screen, "Keybox Attestation (DEVICE / STRONG)");
        swKeyboxEnabled = addGlobalFlagSwitch(ctx, catKb,
                SusLabsStore.KEY_KEYBOX_ENABLED,
                "Enable Keybox attestation",
                "Sign KeyStore attestation chains natively using your loaded keybox.xml",
                true, false);
        keyboxStatusPref = addAction(ctx, catKb,
                "Active keybox",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Keybox status refreshed");
                });
        addAction(ctx, catKb,
                "Import keybox.xml from Downloads",
                "Load /sdcard/Download/keybox.xml directly inside Settings",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    String msg = SusLabsStore.importKeyboxFromStorage(c);
                    postToast(msg);
                    refreshStates();
                }));
        addAction(ctx, catKb,
                "Paste custom keybox.xml",
                "Paste raw keybox.xml contents directly inside Settings",
                this::showPasteKeyboxDialog);
        addAction(ctx, catKb,
                "Clear keybox",
                "Remove loaded keybox.xml from Settings.Global",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.clearKeyboxXml(c);
                    postToast(ok ? "Keybox cleared" : "Clear failed");
                    refreshStates();
                }));

        PreferenceCategory catProfile = addCategory(ctx, screen, "PIF Profile (Pixel List & Custom)");
        pifProfilePref = addAction(ctx, catProfile,
                "Active PIF profile",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("PIF profile refreshed");
                });
        addAction(ctx, catProfile,
                "Fetch latest Pixel Canary PIF (Online)",
                "Download newest Google Pixel 6a (bluejay) Canary build & restart GMS",
                () -> {
                    postToast("Fetching newest Pixel 6a Canary from Google...");
                    runAsync(() -> {
                        Context c = getContext();
                        if (c == null) return;
                        String msg = SusLabsStore.fetchLiveCanaryPif(c, "bluejay_beta", "bluejay", "Pixel 6a", "32");
                        postToast(msg);
                        refreshStates();
                    });
                });
        addSubPage(ctx, catProfile,
                "Select Pixel device PIF",
                "16 verified Pixel presets (bluejay, Pixel 11 cubs, yogi, felix, tangorpro)",
                "com.android.settings.suslabs.SusLabsPifPresetsFragment");
        addAction(ctx, catProfile,
                "Add custom PIF (Manual fields)",
                "Enter Model, Fingerprint, Security Patch & First API manually",
                this::showCustomPifFormDialog);
        addAction(ctx, catProfile,
                "Paste custom pif.json / pif.prop",
                "Paste full JSON or KEY=VALUE properties directly",
                this::showPastePifDialog);
        addAction(ctx, catProfile,
                "Import pif.json from Downloads",
                "Load /sdcard/Download/pif.json or pif.prop directly",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    String msg = SusLabsStore.importPifJsonFromStorage(c);
                    postToast(msg);
                    refreshStates();
                }));
        addAction(ctx, catProfile,
                "Apply & restart Play Services",
                "Force-stop GMS & Play Store so updated Keybox & PIF take effect",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.restartGmsAndVending(c);
                    postToast(ok ? "GMS & Play Store restarted" : "Restart failed");
                }));
        addAction(ctx, catProfile,
                "Clear PIF profile",
                "Revert to built-in Pixel 6a (bluejay) ZP11.261016.008 default",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.clearPifJson(c);
                    postToast(ok ? "PIF profile reset to built-in default" : "Clear failed");
                    refreshStates();
                }));

        PreferenceCategory catAdv = addCategory(ctx, screen, "Spoof Flags");
        swPifEnabled = addGlobalFlagSwitch(ctx, catAdv,
                SusLabsStore.KEY_PIF_ENABLED,
                "Enable PIF spoof",
                "Spoof Java Build & enforced SystemProperties inside DroidGuard",
                true, false);
        swPifProps = addGlobalFlagSwitch(ctx, catAdv,
                SusLabsStore.KEY_PIF_PROPS,
                "Spoof native C++ props (spoofProps)",
                "Load libsuslabs_prop.so inside DroidGuard (leave OFF if BASIC drops to 0/3)",
                false, false);
        swPifVending = addGlobalFlagSwitch(ctx, catAdv,
                SusLabsStore.KEY_PIF_VENDING,
                "Spoof Play Store",
                "Also apply active PIF props to com.android.vending",
                false, false);
        swPifVendingSdk = addGlobalFlagSwitch(ctx, catAdv,
                SusLabsStore.KEY_PIF_VENDING_SDK,
                "Spoof Play Store SDK (<A13)",
                "Spoof SDK_INT=32 in Play Store on A13+ without keybox (OFF on A12 / with keybox)",
                false, false);
        swPifProvider = addGlobalFlagSwitch(ctx, catAdv,
                SusLabsStore.KEY_PIF_PROVIDER,
                "Spoof KeyStore provider",
                "DroidGuard software fallback on A12 when no keybox is loaded (OFF with keybox)",
                false, false);
    }

    private void showPasteKeyboxDialog() {
        Activity act = getActivity();
        if (act == null) return;
        EditText input = new EditText(act);
        input.setHint("<AndroidAttestation>...</AndroidAttestation>");
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        input.setMinLines(6);
        input.setMaxLines(12);
        input.setGravity(Gravity.TOP | Gravity.START);

        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(48, 24, 48, 12);
        box.addView(input);

        new AlertDialog.Builder(act)
                .setTitle("Paste keybox.xml")
                .setMessage("Paste your complete keybox.xml (EC and/or RSA private key + certificates):")
                .setView(box)
                .setPositiveButton("Save", (d, w) -> {
                    final String xml = input.getText().toString();
                    runAsync(() -> {
                        Context c = getContext();
                        if (c == null) return;
                        String msg = SusLabsStore.saveKeyboxXml(c, xml);
                        postToast(msg);
                        refreshStates();
                    });
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void showPastePifDialog() {
        Activity act = getActivity();
        if (act == null) return;
        EditText input = new EditText(act);
        input.setHint("{\"MODEL\":\"Pixel 6a\",\"FINGERPRINT\":\"google/bluejay_beta/...\",\"SECURITY_PATCH\":\"2026-11-05\"}");
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        input.setMinLines(6);
        input.setMaxLines(12);
        input.setGravity(Gravity.TOP | Gravity.START);

        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(48, 24, 48, 12);
        box.addView(input);

        new AlertDialog.Builder(act)
                .setTitle("Paste Custom PIF")
                .setMessage("Paste pif.json or KEY=VALUE (pif.prop) lines:")
                .setView(box)
                .setPositiveButton("Save", (d, w) -> {
                    final String txt = input.getText().toString();
                    runAsync(() -> {
                        Context c = getContext();
                        if (c == null) return;
                        boolean ok = SusLabsStore.saveNormalizedPifInput(c, txt);
                        postToast(ok ? "Custom PIF saved — tap Apply & restart Play Services" : "Invalid PIF JSON / prop format");
                        refreshStates();
                    });
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void showCustomPifFormDialog() {
        Activity act = getActivity();
        if (act == null) return;

        LinearLayout form = new LinearLayout(act);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(48, 24, 48, 12);

        final EditText etModel = new EditText(act);
        etModel.setHint("Model (e.g. Pixel 11)");
        form.addView(etModel);

        final EditText etMfr = new EditText(act);
        etMfr.setHint("Manufacturer (default: Google)");
        etMfr.setText("Google");
        form.addView(etMfr);

        final EditText etFp = new EditText(act);
        etFp.setHint("Fingerprint (google/cubs_beta/cubs:...)");
        etFp.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        form.addView(etFp);

        final EditText etPatch = new EditText(act);
        etPatch.setHint("Security Patch (YYYY-MM-DD, e.g. 2026-11-05)");
        form.addView(etPatch);

        final EditText etApi = new EditText(act);
        etApi.setHint("First API Level (optional, e.g. 32)");
        etApi.setInputType(InputType.TYPE_CLASS_NUMBER);
        form.addView(etApi);

        ScrollView scroll = new ScrollView(act);
        scroll.addView(form);

        new AlertDialog.Builder(act)
                .setTitle("Add Custom PIF")
                .setMessage("Brand, Product, Device, ID, Type & Tags are auto-extracted from the Fingerprint.")
                .setView(scroll)
                .setPositiveButton("Save", (d, w) -> {
                    final String model = etModel.getText().toString();
                    final String mfr = etMfr.getText().toString();
                    final String fp = etFp.getText().toString();
                    final String patch = etPatch.getText().toString();
                    final String api = etApi.getText().toString();
                    runAsync(() -> {
                        Context c = getContext();
                        if (c == null) return;
                        boolean ok = SusLabsStore.saveCustomPifFields(c, model, mfr, fp, patch, api);
                        postToast(ok ? "Custom PIF saved — tap Apply & restart Play Services" : "Enter at least a valid Model or Fingerprint");
                        refreshStates();
                    });
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final String nativeStatus = SusLabsStore.getNativeEngineStatus(c);
            final boolean kbOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_KEYBOX_ENABLED, true);
            final String kbSummary = SusLabsStore.getKeyboxSummary(c);
            final boolean pifOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_ENABLED, true);
            final boolean propsOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_PROPS, false);
            final boolean vendOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_VENDING, false);
            final boolean vendSdkOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_VENDING_SDK, false);
            final boolean provOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_PROVIDER, false);
            final String pifSummary = SusLabsStore.getPifSummary(c);
            final String recSummary = SusLabsStore.getRecommendedModeLabel(c);
            runUi(() -> {
                suppressListeners = true;
                if (swKeyboxEnabled != null) swKeyboxEnabled.setChecked(kbOn);
                if (swPifEnabled != null) swPifEnabled.setChecked(pifOn);
                if (swPifProps != null) swPifProps.setChecked(propsOn);
                if (swPifVending != null) swPifVending.setChecked(vendOn);
                if (swPifVendingSdk != null) swPifVendingSdk.setChecked(vendSdkOn);
                if (swPifProvider != null) swPifProvider.setChecked(provOn);
                suppressListeners = false;
                if (nativeStatusPref != null) nativeStatusPref.setSummary(nativeStatus);
                if (autoModePref != null) autoModePref.setSummary(recSummary);
                if (keyboxStatusPref != null) keyboxStatusPref.setSummary(kbSummary);
                if (pifProfilePref != null) pifProfilePref.setSummary(pifSummary);
            });
        });
    }
}

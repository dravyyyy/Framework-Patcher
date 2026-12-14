package com.android.settings.suslabs;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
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
 * Native MIUI / HyperOS Integrity page — Keybox Attestation + Pixel PIF List + Custom PIF.
 * Backed by pure-Java KeyboxEngine + PlayIntegrityUtils in framework.jar (zero native .so, zero root).
 */
public class SusLabsIntegrityFragment extends BaseSusLabsFragment {

    private Preference autoModePref;
    private CheckBoxPreference swKeyboxEnabled;
    private Preference keyboxStatusPref;

    private CheckBoxPreference swPifEnabled;
    private CheckBoxPreference swPifVending;
    private CheckBoxPreference swPifVendingSdk;
    private CheckBoxPreference swPifProvider;
    private Preference pifProfilePref;

    @Override
    protected String getPageTitle() {
        return "Integrity";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catAuto = addCategory(ctx, screen, "Quick Setup (Android 12–17)");
        autoModePref = addAction(ctx, catAuto,
                "Auto-configure for Android " + android.os.Build.VERSION.RELEASE,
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
                "Sign KeyStore attestation chains using your loaded keybox.xml",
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
                "Load /sdcard/Download/keybox.xml directly without root",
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

        PreferenceCategory catPif = addCategory(ctx, screen, "Play Integrity Spoof (PIF)");
        swPifEnabled = addGlobalFlagSwitch(ctx, catPif,
                SusLabsStore.KEY_PIF_ENABLED,
                "Enable PIF spoof",
                "Spoof certified Build props inside DroidGuard (gms.unstable)",
                true, false);
        swPifVending = addGlobalFlagSwitch(ctx, catPif,
                SusLabsStore.KEY_PIF_VENDING,
                "Spoof Play Store",
                "Also apply active PIF Build props to com.android.vending",
                false, false);
        swPifVendingSdk = addGlobalFlagSwitch(ctx, catPif,
                SusLabsStore.KEY_PIF_VENDING_SDK,
                "Spoof Play Store SDK (<A13)",
                "Spoof SDK_INT=32 in Play Store for legacy DEVICE checks (OFF with keybox)",
                false, false);
        swPifProvider = addGlobalFlagSwitch(ctx, catPif,
                SusLabsStore.KEY_PIF_PROVIDER,
                "Spoof KeyStore provider",
                "DroidGuard software fallback when no keybox is loaded (OFF with Keybox / Tricky Store)",
                false, false);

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
                "Download newest Google Pixel 6a (bluejay) Canary PIF & restart GMS",
                () -> {
                    postToast("Fetching latest Pixel 6a Canary from Google...");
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
                "14 verified ZP11.261016.008 Pixel devices (bluejay / felix / tangorpro top)",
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
                "Load /sdcard/Download/pif.json or pif.prop without root",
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
                "Remove custom PIF from Settings.Global",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.clearPifJson(c);
                    postToast(ok ? "PIF profile cleared" : "Clear failed");
                    refreshStates();
                }));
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
        input.setHint("{\"MODEL\":\"Pixel 10 Pro XL\",\"FINGERPRINT\":\"google/...\",\"SECURITY_PATCH\":\"2026-09-05\"}");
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
        etModel.setHint("Model (e.g. Pixel 10 Pro XL)");
        form.addView(etModel);

        final EditText etMfr = new EditText(act);
        etMfr.setHint("Manufacturer (default: Google)");
        etMfr.setText("Google");
        form.addView(etMfr);

        final EditText etFp = new EditText(act);
        etFp.setHint("Fingerprint (google/mustang_beta/mustang:...)");
        etFp.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        form.addView(etFp);

        final EditText etPatch = new EditText(act);
        etPatch.setHint("Security Patch (YYYY-MM-DD, e.g. 2026-10-05)");
        form.addView(etPatch);

        final EditText etApi = new EditText(act);
        etApi.setHint("First API Level (optional, e.g. 32 or 36)");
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
            final boolean kbOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_KEYBOX_ENABLED, true);
            final String kbSummary = SusLabsStore.getKeyboxSummary(c);
            final boolean pifOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_ENABLED, true);
            final boolean vendOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_VENDING, false);
            final boolean vendSdkOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_VENDING_SDK, false);
            final boolean provOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_PROVIDER, SusLabsStore.getDefaultPifProvider(c));
            final String pifSummary = SusLabsStore.getPifSummary(c);
            final String recSummary = SusLabsStore.getRecommendedModeLabel(c);
            runUi(() -> {
                suppressListeners = true;
                if (swKeyboxEnabled != null) swKeyboxEnabled.setChecked(kbOn);
                if (swPifEnabled != null) swPifEnabled.setChecked(pifOn);
                if (swPifVending != null) swPifVending.setChecked(vendOn);
                if (swPifVendingSdk != null) swPifVendingSdk.setChecked(vendSdkOn);
                if (swPifProvider != null) swPifProvider.setChecked(provOn);
                suppressListeners = false;
                if (autoModePref != null) autoModePref.setSummary(recSummary);
                if (keyboxStatusPref != null) keyboxStatusPref.setSummary(kbSummary);
                if (pifProfilePref != null) pifProfilePref.setSummary(pifSummary);
            });
        });
    }
}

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
 * Sus Labs v4.0.5 — Clean Native Integrity Page (Android 12–17).
 * Groups keybox & custom PIF actions into tidy dialogs and moves advanced flags to a sub-page.
 */
public class SusLabsIntegrityFragment extends BaseSusLabsFragment {

    private Preference engineStatusPref;
    private Preference autoModePref;
    private CheckBoxPreference swKeyboxEnabled;
    private Preference keyboxStatusPref;
    private Preference pifProfilePref;

    @Override
    protected String getPageTitle() {
        return "Integrity";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catStatus = addCategory(ctx, screen, "Status");
        engineStatusPref = addAction(ctx, catStatus,
                "Integrity engine",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Status refreshed");
                });
        autoModePref = addAction(ctx, catStatus,
                "Quick setup",
                "Optimize flags for Android " + Build.VERSION.RELEASE,
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    String msg = SusLabsStore.applyRecommendedIntegrityPreset(c);
                    postToast(msg);
                    refreshStates();
                }));

        PreferenceCategory catKb = addCategory(ctx, screen, "Keybox");
        swKeyboxEnabled = addGlobalFlagSwitch(ctx, catKb,
                SusLabsStore.KEY_KEYBOX_ENABLED,
                "Keybox attestation",
                "Sign hardware attestation chains with keybox.xml",
                true, false);
        keyboxStatusPref = addAction(ctx, catKb,
                "Active keybox",
                "Checking...",
                this::showManageKeyboxDialog);
        addAction(ctx, catKb,
                "Manage keybox",
                "Import from Downloads, paste XML, or clear",
                this::showManageKeyboxDialog);

        PreferenceCategory catProfile = addCategory(ctx, screen, "PIF Profile");
        pifProfilePref = addAction(ctx, catProfile,
                "Active profile",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("PIF profile refreshed");
                });
        addAction(ctx, catProfile,
                "Fetch latest Canary PIF",
                "Download newest Pixel 6a Canary build online",
                () -> {
                    postToast("Fetching newest Pixel 6a Canary...");
                    runAsync(() -> {
                        Context c = getContext();
                        if (c == null) return;
                        String msg = SusLabsStore.fetchLiveCanaryPif(c, "bluejay_beta", "bluejay", "Pixel 6a", "32");
                        postToast(msg);
                        refreshStates();
                    });
                });
        addSubPage(ctx, catProfile,
                "Pixel device presets",
                "Choose from 16 verified Pixel fingerprints",
                "com.android.settings.suslabs.SusLabsPifPresetsFragment");
        addAction(ctx, catProfile,
                "Custom PIF",
                "Manual entry, paste JSON/prop, import, or reset",
                this::showCustomPifMenuDialog);
        addAction(ctx, catProfile,
                "Apply & restart Play Services",
                "Force-stop GMS & Play Store to apply changes",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.restartGmsAndVending(c);
                    postToast(ok ? "GMS & Play Store restarted" : "Restart failed");
                }));

        PreferenceCategory catAdv = addCategory(ctx, screen, "Advanced");
        addSubPage(ctx, catAdv,
                "Spoof flags",
                "PIF toggle, native C++ props, Play Store & provider",
                "com.android.settings.suslabs.SusLabsIntegrityAdvancedFragment");
    }

    private void showManageKeyboxDialog() {
        Activity act = getActivity();
        if (act == null) return;
        String[] items = {
                "Import from Downloads (/sdcard/Download/keybox.xml)",
                "Paste custom keybox.xml",
                "Clear loaded keybox"
        };
        new AlertDialog.Builder(act)
                .setTitle("Manage keybox")
                .setItems(items, (d, which) -> {
                    if (which == 0) {
                        runAsync(() -> {
                            Context c = getContext();
                            if (c == null) return;
                            String msg = SusLabsStore.importKeyboxFromStorage(c);
                            postToast(msg);
                            refreshStates();
                        });
                    } else if (which == 1) {
                        showPasteKeyboxDialog();
                    } else if (which == 2) {
                        runAsync(() -> {
                            Context c = getContext();
                            boolean ok = c != null && SusLabsStore.clearKeyboxXml(c);
                            postToast(ok ? "Keybox cleared" : "Clear failed");
                            refreshStates();
                        });
                    }
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void showCustomPifMenuDialog() {
        Activity act = getActivity();
        if (act == null) return;
        String[] items = {
                "Enter fields manually",
                "Paste pif.json or pif.prop",
                "Import from Downloads",
                "Reset to built-in default"
        };
        new AlertDialog.Builder(act)
                .setTitle("Custom PIF")
                .setItems(items, (d, which) -> {
                    if (which == 0) {
                        showCustomPifFormDialog();
                    } else if (which == 1) {
                        showPastePifDialog();
                    } else if (which == 2) {
                        runAsync(() -> {
                            Context c = getContext();
                            if (c == null) return;
                            String msg = SusLabsStore.importPifJsonFromStorage(c);
                            postToast(msg);
                            refreshStates();
                        });
                    } else if (which == 3) {
                        runAsync(() -> {
                            Context c = getContext();
                            boolean ok = c != null && SusLabsStore.clearPifJson(c);
                            postToast(ok ? "Reset to Pixel 6a Canary default" : "Reset failed");
                            refreshStates();
                        });
                    }
                })
                .setNegativeButton("Cancel", null)
                .show();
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
        box.setPadding(56, 28, 56, 12);
        box.addView(input);

        new AlertDialog.Builder(act)
                .setTitle("Paste keybox.xml")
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
        input.setHint("{\"MODEL\":\"Pixel 6a\",\"FINGERPRINT\":\"...\",\"SECURITY_PATCH\":\"2026-11-05\"}");
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        input.setMinLines(6);
        input.setMaxLines(12);
        input.setGravity(Gravity.TOP | Gravity.START);

        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(56, 28, 56, 12);
        box.addView(input);

        new AlertDialog.Builder(act)
                .setTitle("Paste PIF JSON / prop")
                .setView(box)
                .setPositiveButton("Save", (d, w) -> {
                    final String txt = input.getText().toString();
                    runAsync(() -> {
                        Context c = getContext();
                        if (c == null) return;
                        boolean ok = SusLabsStore.saveNormalizedPifInput(c, txt);
                        postToast(ok ? "Custom PIF saved • Tap Apply & restart" : "Invalid PIF format");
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
        form.setPadding(56, 28, 56, 12);

        final EditText etModel = new EditText(act);
        etModel.setHint("Model (e.g. Pixel 6a)");
        form.addView(etModel);

        final EditText etMfr = new EditText(act);
        etMfr.setHint("Manufacturer");
        etMfr.setText("Google");
        form.addView(etMfr);

        final EditText etFp = new EditText(act);
        etFp.setHint("Fingerprint");
        etFp.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        form.addView(etFp);

        final EditText etPatch = new EditText(act);
        etPatch.setHint("Security patch (YYYY-MM-DD)");
        form.addView(etPatch);

        final EditText etApi = new EditText(act);
        etApi.setHint("First API level (optional)");
        etApi.setInputType(InputType.TYPE_CLASS_NUMBER);
        form.addView(etApi);

        ScrollView scroll = new ScrollView(act);
        scroll.addView(form);

        new AlertDialog.Builder(act)
                .setTitle("Manual PIF")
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
                        postToast(ok ? "Custom PIF saved • Tap Apply & restart" : "Enter a valid Model or Fingerprint");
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
            final String engineStatus = SusLabsStore.getNativeEngineStatus(c);
            final String recSummary = SusLabsStore.getRecommendedModeLabel(c);
            final boolean kbOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_KEYBOX_ENABLED, true);
            final String kbSummary = SusLabsStore.getKeyboxSummary(c);
            final String pifSummary = SusLabsStore.getPifSummary(c);
            runUi(() -> {
                suppressListeners = true;
                if (swKeyboxEnabled != null) swKeyboxEnabled.setChecked(kbOn);
                suppressListeners = false;
                if (engineStatusPref != null) engineStatusPref.setSummary(engineStatus);
                if (autoModePref != null) autoModePref.setSummary(recSummary);
                if (keyboxStatusPref != null) keyboxStatusPref.setSummary(kbSummary);
                if (pifProfilePref != null) pifProfilePref.setSummary(pifSummary);
            });
        });
    }
}

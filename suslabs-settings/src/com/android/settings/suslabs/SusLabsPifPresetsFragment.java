package com.android.settings.suslabs;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.text.InputType;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;

import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Native MIUI / HyperOS sub-page listing built-in Pixel Device PIF profiles
 * plus a quick Custom PIF option and one-tap GMS restart.
 */
public class SusLabsPifPresetsFragment extends BaseSusLabsFragment {

    private PreferenceCategory catPixels;

    @Override
    protected String getPageTitle() {
        return "Pixel Device PIF";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catAct = addCategory(ctx, screen, "Custom & Apply");
        addAction(ctx, catAct,
                "Fetch latest Pixel 6a Canary (Online)",
                "Live-fetch newest Google Canary fingerprint directly from flash.android.com",
                () -> {
                    postToast("Fetching live Canary PIF from Google...");
                    runAsync(() -> {
                        Context c = getContext();
                        if (c == null) return;
                        String msg = SusLabsStore.fetchLiveCanaryPif(c, "bluejay_beta", "bluejay", "Pixel 6a", "32");
                        postToast(msg);
                        refreshStates();
                    });
                });
        addAction(ctx, catAct,
                "Add custom PIF",
                "Enter a custom Model, Fingerprint & Security Patch manually",
                this::showCustomAddDialog);
        addAction(ctx, catAct,
                "Apply & restart Play Services",
                "Force-stop GMS & Play Store after picking a Pixel profile",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.restartGmsAndVending(c);
                    postToast(ok ? "GMS & Play Store restarted" : "Restart failed");
                }));

        catPixels = addCategory(ctx, screen, "Pixel Devices");
    }

    private void showCustomAddDialog() {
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
        etPatch.setHint("Security Patch (YYYY-MM-DD)");
        form.addView(etPatch);

        final EditText etApi = new EditText(act);
        etApi.setHint("First API Level (optional, e.g. 32 or 36)");
        etApi.setInputType(InputType.TYPE_CLASS_NUMBER);
        form.addView(etApi);

        ScrollView scroll = new ScrollView(act);
        scroll.addView(form);

        new AlertDialog.Builder(act)
                .setTitle("Add Custom PIF")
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
                        postToast(ok ? "Custom PIF saved" : "Enter a valid Model or Fingerprint");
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
            if (c == null || catPixels == null) return;
            final String activeFp = SusLabsStore.getActivePifFingerprint(c);
            runUi(() -> {
                Context uiCtx = getContext();
                if (uiCtx == null || catPixels == null) return;
                catPixels.removeAll();
                for (int i = 0; i < SusLabsStore.PIXEL_PIF_PRESETS.length; i++) {
                    final int idx = i;
                    final String[] p = SusLabsStore.PIXEL_PIF_PRESETS[i];
                    final String model = p[0];
                    final String dev = p[1];
                    final String fp = p[3];
                    final String patch = p[4];
                    final String note = p[6];
                    boolean isActive = fp.equals(activeFp);
                    String title = (isActive ? "[Active] " : "") + model + " (" + dev + ")";
                    String summary = note + "  •  Patch " + patch;
                    addAction(uiCtx, catPixels, title, summary, () -> runAsync(() -> {
                        Context bgCtx = getContext();
                        if (bgCtx == null) return;
                        boolean ok = SusLabsStore.applyPixelPreset(bgCtx, idx);
                        postToast(ok ? ("Selected " + model + " — tap Apply & restart Play Services") : "Failed to save preset");
                        refreshStates();
                    }));
                }
            });
        });
    }
}

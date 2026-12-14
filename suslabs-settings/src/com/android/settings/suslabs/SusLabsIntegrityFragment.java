package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Native MIUI / HyperOS Integrity page — strictly Play Integrity controls only.
 * Backed by pure-Java PlayIntegrityUtils in framework.jar (zero native .so, zero root).
 */
public class SusLabsIntegrityFragment extends BaseSusLabsFragment {

    private CheckBoxPreference swPifEnabled;
    private CheckBoxPreference swPifProvider;
    private CheckBoxPreference swPifVending;
    private Preference pifProfilePref;

    @Override
    protected String getPageTitle() {
        return "Integrity";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catPif = addCategory(ctx, screen, "Play Integrity Spoof");
        swPifEnabled = addGlobalFlagSwitch(ctx, catPif,
                SusLabsStore.KEY_PIF_ENABLED,
                "Enable PIF spoof",
                "Spoof certified Build props inside DroidGuard (gms.unstable)",
                true, false);
        swPifProvider = addGlobalFlagSwitch(ctx, catPif,
                SusLabsStore.KEY_PIF_PROVIDER,
                "Spoof KeyStore provider",
                "Force DroidGuard software fallback (ON for standalone A12; OFF with Tricky Store)",
                false, false);
        swPifVending = addGlobalFlagSwitch(ctx, catPif,
                SusLabsStore.KEY_PIF_VENDING,
                "Spoof Play Store",
                "Also apply active pif.json Build props to com.android.vending",
                false, false);

        PreferenceCategory catProfile = addCategory(ctx, screen, "PIF Profile (pif.json)");
        pifProfilePref = addAction(ctx, catProfile,
                "Active PIF profile",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("PIF profile refreshed");
                });
        addAction(ctx, catProfile,
                "Import pif.json from Downloads",
                "Load /sdcard/Download/pif.json into framework without root",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    String msg = SusLabsStore.importPifJsonFromStorage(c);
                    postToast(msg);
                    refreshStates();
                }));
        addAction(ctx, catProfile,
                "Apply & restart Play Services",
                "Force-stop GMS & Play Store so updated PIF settings take effect",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.restartGmsAndVending(c);
                    postToast(ok ? "GMS & Play Store restarted" : "Restart failed");
                }));
        addAction(ctx, catProfile,
                "Clear PIF profile",
                "Remove custom pif.json from Settings.Global",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.clearPifJson(c);
                    postToast(ok ? "PIF profile cleared" : "Clear failed");
                    refreshStates();
                }));
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final boolean pifOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_ENABLED, true);
            final boolean provOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_PROVIDER, false);
            final boolean vendOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_VENDING, false);
            final String summary = SusLabsStore.getPifSummary(c);
            runUi(() -> {
                suppressListeners = true;
                if (swPifEnabled != null) swPifEnabled.setChecked(pifOn);
                if (swPifProvider != null) swPifProvider.setChecked(provOn);
                if (swPifVending != null) swPifVending.setChecked(vendOn);
                suppressListeners = false;
                if (pifProfilePref != null) pifProfilePref.setSummary(summary);
            });
        });
    }
}

package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Sus Labs v1.0.3 — Advanced Integrity Spoof Flags Sub-page.
 */
public class SusLabsIntegrityAdvancedFragment extends BaseSusLabsFragment {

    private CheckBoxPreference swPifEnabled;
    private CheckBoxPreference swPifProps;
    private CheckBoxPreference swPifProvider;
    private CheckBoxPreference swPifVending;
    private CheckBoxPreference swPifVendingSdk;

    @Override
    protected String getPageTitle() {
        return "Spoof flags";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catDg = addCategory(ctx, screen, "DroidGuard");
        swPifEnabled = addGlobalFlagSwitch(ctx, catDg,
                SusLabsStore.KEY_PIF_ENABLED,
                "Enable PIF spoof",
                "Spoof Java Build & enforced SystemProperties",
                true, false);
        swPifProps = addGlobalFlagSwitch(ctx, catDg,
                SusLabsStore.KEY_PIF_PROPS,
                "Native C++ props (spoofProps)",
                "Stealth GOT-only property hook (toggle OFF if Basic drops)",
                true, false);
        swPifProvider = addGlobalFlagSwitch(ctx, catDg,
                SusLabsStore.KEY_PIF_PROVIDER,
                "KeyStore provider fallback",
                "Software fallback without keybox (OFF with keybox)",
                false, false);

        PreferenceCategory catStore = addCategory(ctx, screen, "Play Store");
        swPifVending = addGlobalFlagSwitch(ctx, catStore,
                SusLabsStore.KEY_PIF_VENDING,
                "Spoof Play Store",
                "Apply active PIF profile to com.android.vending (OFF w/ keybox)",
                false, false);
        swPifVendingSdk = addGlobalFlagSwitch(ctx, catStore,
                SusLabsStore.KEY_PIF_VENDING_SDK,
                "Spoof Play Store SDK (<A13)",
                "Force SDK 32 on A13+ without keybox (OFF on A12)",
                false, false);

        PreferenceCategory catApply = addCategory(ctx, screen, "Apply");
        addAction(ctx, catApply,
                "Apply & restart Play Services",
                "Force-stop GMS & Play Store to apply flag changes",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.restartGmsAndVending(c);
                    postToast(ok ? "GMS & Play Store restarted" : "Restart failed");
                }));
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final boolean pifOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_ENABLED, true);
            final boolean propsOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_PROPS, true);
            final boolean provOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_PROVIDER, false);
            final boolean vendOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_VENDING, false);
            final boolean vendSdkOn = SusLabsStore.getFlag(c, SusLabsStore.KEY_PIF_VENDING_SDK, false);
            runUi(() -> {
                suppressListeners = true;
                if (swPifEnabled != null) swPifEnabled.setChecked(pifOn);
                if (swPifProps != null) swPifProps.setChecked(propsOn);
                if (swPifProvider != null) swPifProvider.setChecked(provOn);
                if (swPifVending != null) swPifVending.setChecked(vendOn);
                if (swPifVendingSdk != null) swPifVendingSdk.setChecked(vendSdkOn);
                suppressListeners = false;
            });
        });
    }
}

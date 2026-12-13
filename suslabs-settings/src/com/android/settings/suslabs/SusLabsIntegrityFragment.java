package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

public class SusLabsIntegrityFragment extends BaseSusLabsFragment {

    private Preference statusPref;
    private CheckBoxPreference swRootHide;

    @Override
    protected String getPageTitle() {
        return "Integrity";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catStatus = addCategory(ctx, screen, "Status");
        statusPref = addAction(ctx, catStatus,
                "Verified Boot & SELinux",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Integrity status refreshed");
                });

        PreferenceCategory catHide = addCategory(ctx, screen, "Root Hiding");
        swRootHide = addGlobalFlagSwitch(ctx, catHide,
                SusLabsStore.KEY_ROOTHIDE,
                "Root hiding (Smali v2.2)",
                "Hide root managers, Termux/MT, ADB/Dev flags & verified boot props",
                true, true);

        PreferenceCategory catTools = addCategory(ctx, screen, "Attestation & Props");
        addAction(ctx, catTools,
                "Re-apply native verified boot props",
                "Run resetprop -n for green/locked bootloader properties",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.applyNativeResetprop();
                    refreshStates();
                    postToast(ok ? "Native props applied" : "su/resetprop unavailable");
                }));
        addAction(ctx, catTools,
                "Check Tricky Store & keybox",
                "Inspect /data/adb/tricky_store keybox.xml and target.txt",
                () -> runAsync(() -> postToast(SusLabsStore.checkTrickyStoreStatus())));
        addAction(ctx, catTools,
                "Refresh Play Integrity cache",
                "Clear Play Store & GMS DroidGuard cache (keeps logins) & restart",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.clearPlayIntegrityCaches(c);
                    postToast(ok ? "Play Integrity caches cleared & GMS restarted" : "Cache clear failed");
                }));
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final boolean rh = SusLabsStore.getFlag(c, SusLabsStore.KEY_ROOTHIDE, true);
            final String summary = SusLabsStore.getIntegritySummary();
            runUi(() -> {
                suppressListeners = true;
                if (swRootHide != null) swRootHide.setChecked(rh);
                suppressListeners = false;
                if (statusPref != null) statusPref.setSummary(summary);
            });
        });
    }
}

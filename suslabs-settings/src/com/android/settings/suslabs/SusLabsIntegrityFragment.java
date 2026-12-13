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
                "Root hiding (Smali v2.3)",
                "Hide root managers, custom apps, ADB/Dev flags & verified boot props",
                true, true);
        addSubPage(ctx, catHide,
                "Hide specific apps",
                "Choose any installed app to hide from banking & other apps",
                "com.android.settings.suslabs.SusLabsHiddenAppsFragment");

        PreferenceCategory catTools = addCategory(ctx, screen, "Play Services");
        addAction(ctx, catTools,
                "Refresh Play Integrity cache",
                "Clear Play Store & GMS caches (keeps logins) & restart services",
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

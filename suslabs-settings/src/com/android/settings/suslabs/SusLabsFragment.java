package com.android.settings.suslabs;

import android.content.Context;
import android.os.Build;

import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Sus Labs v2.0.0 — Clean Native MIUI / HyperOS Main Menu.
 * Play Integrity / PIF / Keybox is handled cleanly by FrameworksForge/FrameworkForgePatcher.
 */
public class SusLabsFragment extends BaseSusLabsFragment {

    private Preference osTile;
    private Preference hooksTile;
    private Preference ffpTile;

    @Override
    protected String getPageTitle() {
        return "Sus Labs";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catStatus = addCategory(ctx, screen, "Status");

        osTile = addAction(ctx, catStatus,
                Build.MODEL + " (" + Build.DEVICE + ")",
                SusLabsStore.getOsDisplayName(),
                () -> {
                    refreshStates();
                    postToast("Status refreshed");
                });

        hooksTile = addAction(ctx, catStatus,
                "Active Sus Labs hooks",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Hooks refreshed");
                });

        ffpTile = addAction(ctx, catStatus,
                "Play Integrity (FrameworkForgePatcher)",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Open Spoofing & Integrity in Settings for PIF / Keybox");
                });

        PreferenceCategory catMods = addCategory(ctx, screen, "Modules");

        addSubPage(ctx, catMods,
                "Root hiding",
                "Hide root managers, apps & boot props",
                "com.android.settings.suslabs.SusLabsHiddenAppsFragment");
        addSubPage(ctx, catMods,
                "Spoof",
                "Google Photos unlimited & 120FPS unlock",
                "com.android.settings.suslabs.SusLabsSpoofFragment");
        addSubPage(ctx, catMods,
                "System",
                "FLAG_SECURE, CorePatch, DSV & CN notifications",
                "com.android.settings.suslabs.SusLabsSystemFragment");
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final String osStr = SusLabsStore.getOsDisplayName();
            final String hooksStr = SusLabsStore.getHooksStatusSummary(c);
            final String ffpStr = SusLabsStore.getFfpStatusSummary();
            runUi(() -> {
                if (osTile != null) osTile.setSummary(osStr);
                if (hooksTile != null) hooksTile.setSummary(hooksStr);
                if (ffpTile != null) ffpTile.setSummary(ffpStr);
            });
        });
    }
}

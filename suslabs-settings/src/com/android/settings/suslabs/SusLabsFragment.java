package com.android.settings.suslabs;

import android.content.Context;
import android.os.Build;

import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Sus Labs v3.3 — Clean MIUI / HyperOS Native Main Menu.
 * Strictly 4 core framework sections (zero bloated extra menus).
 */
public class SusLabsFragment extends BaseSusLabsFragment {

    private Preference osTile;
    private Preference hooksTile;

    @Override
    protected String getPageTitle() {
        return "Sus Labs";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        String catStatusTitle = SusLabsStore.isHyperOs() ? "System status" : "Status";
        PreferenceCategory catStatus = addCategory(ctx, screen, catStatusTitle);

        osTile = addAction(ctx, catStatus,
                Build.MODEL + " (" + Build.DEVICE + ")",
                SusLabsStore.getOsDisplayName(),
                () -> {
                    refreshStates();
                    postToast("Status refreshed");
                });

        hooksTile = addAction(ctx, catStatus,
                "Active Framework Hooks",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Hook states refreshed");
                });

        String catModsTitle = SusLabsStore.isHyperOs() ? "Framework Modules" : "Modules";
        PreferenceCategory catMods = addCategory(ctx, screen, catModsTitle);

        addSubPage(ctx, catMods,
                "Integrity",
                "Pure-Java PIF spoof, KeyStore fallback & pif.json profile",
                "com.android.settings.suslabs.SusLabsIntegrityFragment");
        addSubPage(ctx, catMods,
                "Root Hiding",
                "Hide root managers, custom apps & verified-boot props",
                "com.android.settings.suslabs.SusLabsHiddenAppsFragment");
        addSubPage(ctx, catMods,
                "Spoof",
                "Google Photos unlimited & 120FPS game unlock",
                "com.android.settings.suslabs.SusLabsSpoofFragment");
        addSubPage(ctx, catMods,
                "System",
                "FLAG_SECURE, CorePatch, DSV & CN notification fix",
                "com.android.settings.suslabs.SusLabsSystemFragment");
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final String osStr = SusLabsStore.getOsDisplayName();
            final String hooksStr = SusLabsStore.getHooksStatusSummary(c);
            runUi(() -> {
                if (osTile != null) osTile.setSummary(osStr);
                if (hooksTile != null) hooksTile.setSummary(hooksStr);
            });
        });
    }
}

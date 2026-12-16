package com.android.settings.suslabs;

import android.content.Context;
import android.os.Build;

import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Sus Labs v2.1.0 — Unified Native MIUI / HyperOS Hub (Android 12-17).
 * Play Integrity / PIF / Keybox / Per-App Spoofing (powered by FrameworkForgePatcher)
 * is integrated directly under Sus Labs -> Integrity with zero duplicate Settings entries.
 */
public class SusLabsFragment extends BaseSusLabsFragment {

    private static final String INTEGRITY_FRAGMENT = "com.android.settings.spoof.SpoofSettingsFragment";

    private Preference osTile;
    private Preference hooksTile;
    private Preference ffpTile;

    private static boolean hasIntegrityFragment() {
        try {
            Class.forName(INTEGRITY_FRAGMENT);
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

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
                "Play Integrity",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Open Integrity below to manage PIF, keybox & app spoofing");
                });

        PreferenceCategory catMods = addCategory(ctx, screen, "Modules");

        if (hasIntegrityFragment()) {
            addSubPage(ctx, catMods,
                    "Integrity",
                    "Play Integrity, PIF profile, keybox & app spoofing",
                    INTEGRITY_FRAGMENT);
        } else {
            addAction(ctx, catMods,
                    "Integrity",
                    "Enable Play Integrity (FrameworkForge) when building Settings.apk",
                    () -> postToast("Rebuild with Play Integrity enabled to activate this page"));
        }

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

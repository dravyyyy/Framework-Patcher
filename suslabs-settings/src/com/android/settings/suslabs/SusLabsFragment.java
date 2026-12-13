package com.android.settings.suslabs;

import android.content.Context;
import android.os.Build;

import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Sus Labs v2.8 — Stock MIUI / HyperOS Native Main Menu with Live Status Tiles.
 * Inherits stock MIUIX styling automatically (MIUI look on MIUI, HyperOS look on HyperOS).
 */
public class SusLabsFragment extends BaseSusLabsFragment {

    private Preference osTile;
    private Preference integrityTile;
    private Preference hooksTile;
    private Preference displayPerfTile;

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

        integrityTile = addAction(ctx, catStatus,
                "Integrity & Verified Boot",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Integrity status refreshed");
                });

        hooksTile = addAction(ctx, catStatus,
                "Active Framework Hooks",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Hook states refreshed");
                });

        displayPerfTile = addAction(ctx, catStatus,
                "Display, Performance & DNS",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Display & performance status refreshed");
                });

        String catModsTitle = SusLabsStore.isHyperOs() ? "Customizations" : "Modules & Tweaks";
        PreferenceCategory catMods = addCategory(ctx, screen, catModsTitle);

        addSubPage(ctx, catMods,
                "Integrity",
                "Root hiding, verified-boot props & Play Integrity",
                "com.android.settings.suslabs.SusLabsIntegrityFragment");
        addSubPage(ctx, catMods,
                "Spoof",
                "Google Photos unlimited & 120FPS game unlock",
                "com.android.settings.suslabs.SusLabsSpoofFragment");
        addSubPage(ctx, catMods,
                "Performance",
                "High performance mode, 0.5x animations, RAM & DexOpt",
                "com.android.settings.suslabs.SusLabsPerformanceFragment");
        addSubPage(ctx, catMods,
                "Display",
                "Refresh rate lock, window glass blur & SurfaceFlinger",
                "com.android.settings.suslabs.SusLabsDisplayFragment");
        addSubPage(ctx, catMods,
                "Network & Privacy",
                "AdGuard Private DNS, system ads & hidden 5G RadioInfo",
                "com.android.settings.suslabs.SusLabsNetworkFragment");
        addSubPage(ctx, catMods,
                "System",
                "FLAG_SECURE, CorePatch, DSV & CN notification fix",
                "com.android.settings.suslabs.SusLabsSystemFragment");
        addSubPage(ctx, catMods,
                "Utilities & Power",
                "Cache trim, SystemUI reload & advanced reboot",
                "com.android.settings.suslabs.SusLabsToolsFragment");
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final String osStr = SusLabsStore.getOsDisplayName();
            final String intStr = SusLabsStore.getIntegritySummary();
            final String hooksStr = SusLabsStore.getHooksStatusSummary(c);
            final String dpStr = SusLabsStore.getDisplayPerfSummary(c);
            runUi(() -> {
                if (osTile != null) osTile.setSummary(osStr);
                if (integrityTile != null) integrityTile.setSummary(intStr);
                if (hooksTile != null) hooksTile.setSummary(hooksStr);
                if (displayPerfTile != null) displayPerfTile.setSummary(dpStr);
            });
        });
    }
}

package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

import java.util.List;
import java.util.Set;

/**
 * Native MIUI / HyperOS sub-page for Smali Root Hiding & Custom App Hiding (zero root required).
 */
public class SusLabsHiddenAppsFragment extends BaseSusLabsFragment {

    private CheckBoxPreference swRootHide;
    private PreferenceCategory catApps;

    @Override
    protected String getPageTitle() {
        return "Root Hiding";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catHide = addCategory(ctx, screen, "Framework Root Hiding");
        swRootHide = addSwitch(ctx, catHide,
                "Root hiding (Smali v2.4)",
                "Hide root managers, custom apps, ADB/Dev flags & verified-boot props",
                true,
                (checked) -> runAsync(() -> {
                    Context c = appCtx;
                    if (c == null) return;
                    boolean ok = SusLabsStore.setFlag(c, SusLabsStore.KEY_ROOTHIDE, checked);
                    if (ok) {
                        SusLabsStore.forceStopPackage(c, "com.google.android.gms");
                        SusLabsStore.forceStopPackage(c, "com.android.vending");
                        postToast("Root hiding " + (checked ? "enabled" : "disabled") + " • GMS restarted");
                    } else {
                        postToast("Failed to update Root hiding");
                    }
                }));
        addAction(ctx, catHide,
                "Clear custom hidden app list",
                "Unhide all custom-selected apps (built-in root apps stay hidden)",
                () -> runAsync(() -> {
                    Context c = appCtx;
                    boolean ok = c != null && SusLabsStore.clearCustomHiddenApps(c);
                    if (ok) {
                        SusLabsStore.forceStopPackage(c, "com.google.android.gms");
                        SusLabsStore.forceStopPackage(c, "com.android.vending");
                    }
                    postToast(ok ? "Custom hidden app list cleared • GMS restarted" : "Clear failed");
                    refreshStates();
                }));

        catApps = addCategory(ctx, screen, "Hide Specific Apps");
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null || catApps == null) return;
            final boolean rh = SusLabsStore.getFlag(c, SusLabsStore.KEY_ROOTHIDE, true);
            final List<String[]> apps = SusLabsStore.getInstalledUserApps(c);
            final Set<String> hidden = SusLabsStore.getCustomHiddenApps(c);
            runUi(() -> {
                Context uiCtx = getContext();
                if (uiCtx == null || catApps == null) return;
                suppressListeners = true;
                if (swRootHide != null) swRootHide.setChecked(rh);
                catApps.removeAll();
                for (final String[] entry : apps) {
                    final String appName = entry[0];
                    final String pkgName = entry[1];
                    boolean isHid = hidden.contains(pkgName);
                    CheckBoxPreference sw = addSwitch(uiCtx, catApps, appName, pkgName, isHid, (checked) -> runAsync(() -> {
                        Context bgCtx = appCtx;
                        if (bgCtx == null) return;
                        boolean ok = SusLabsStore.setCustomHiddenApp(bgCtx, pkgName, checked);
                        postToast(ok
                                ? (appName + (checked ? " hidden (relaunch target apps)" : " unhidden"))
                                : "Failed to save hidden app");
                    }));
                    sw.setChecked(isHid);
                }
                suppressListeners = false;
            });
        });
    }
}

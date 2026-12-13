package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

import java.util.List;
import java.util.Set;

/**
 * Native MIUI / HyperOS sub-page to select any installed user app to hide
 * from other apps via RootHideUtils (zero root required).
 */
public class SusLabsHiddenAppsFragment extends BaseSusLabsFragment {

    private PreferenceCategory catApps;

    @Override
    protected String getPageTitle() {
        return "Hide Apps";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catInfo = addCategory(ctx, screen, "Custom App Hiding");
        addAction(ctx, catInfo,
                "Clear hidden app list",
                "Unhide all custom-selected apps (built-in root apps stay hidden)",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.clearCustomHiddenApps(c);
                    postToast(ok ? "Custom hidden app list cleared" : "Clear failed");
                    refreshStates();
                }));

        catApps = addCategory(ctx, screen, "Installed User Apps");
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null || catApps == null) return;
            final List<String[]> apps = SusLabsStore.getInstalledUserApps(c);
            final Set<String> hidden = SusLabsStore.getCustomHiddenApps(c);
            runUi(() -> {
                Context uiCtx = getContext();
                if (uiCtx == null || catApps == null) return;
                catApps.removeAll();
                suppressListeners = true;
                for (final String[] entry : apps) {
                    final String appName = entry[0];
                    final String pkgName = entry[1];
                    boolean isHid = hidden.contains(pkgName);
                    CheckBoxPreference sw = addSwitch(uiCtx, catApps, appName, pkgName, isHid, (checked) -> runAsync(() -> {
                        Context bgCtx = getContext();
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

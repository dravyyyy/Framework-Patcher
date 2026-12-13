package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

public class SusLabsSystemFragment extends BaseSusLabsFragment {

    private CheckBoxPreference swFlagSecure;
    private CheckBoxPreference swCorePatch;
    private CheckBoxPreference swCnNotif;

    @Override
    protected String getPageTitle() {
        return "System";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catHooks = addCategory(ctx, screen, "Live System Server Hooks");
        swFlagSecure = addGlobalFlagSwitch(ctx, catHooks,
                SusLabsStore.KEY_FLAG_SECURE,
                "Disable FLAG_SECURE",
                "Allow screenshots & screen recording in banking and private tabs",
                true, false);
        swCorePatch = addGlobalFlagSwitch(ctx, catHooks,
                SusLabsStore.KEY_COREPATCH,
                "CorePatch & DSV",
                "Bypass APK signature checks, downgrades & system app verification",
                true, false);
        swCnNotif = addGlobalFlagSwitch(ctx, catHooks,
                SusLabsStore.KEY_CN_NOTIF,
                "CN notification & freezer bypass",
                "Allow FCM cold-start wakes & bypass MIUI/HyperOS freezer",
                true, false);

        PreferenceCategory catKeep = addCategory(ctx, screen, "Notification Keep-Alive");
        addAction(ctx, catKeep,
                "Apply CN keep-alive whitelist",
                "Whitelist GMS/FCM in MILLET, Greezer & AppOps",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.applyCnKeepAlive(c);
                    postToast(ok ? "CN keep-alive applied" : "Updated MILLET whitelist");
                }));
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final boolean fs = SusLabsStore.getFlag(c, SusLabsStore.KEY_FLAG_SECURE, true);
            final boolean cp = SusLabsStore.getFlag(c, SusLabsStore.KEY_COREPATCH, true);
            final boolean cn = SusLabsStore.getFlag(c, SusLabsStore.KEY_CN_NOTIF, true);
            runUi(() -> {
                suppressListeners = true;
                if (swFlagSecure != null) swFlagSecure.setChecked(fs);
                if (swCorePatch != null) swCorePatch.setChecked(cp);
                if (swCnNotif != null) swCnNotif.setChecked(cn);
                suppressListeners = false;
            });
        });
    }
}

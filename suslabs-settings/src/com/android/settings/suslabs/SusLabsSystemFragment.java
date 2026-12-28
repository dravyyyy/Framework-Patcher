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
        PreferenceCategory catHooks = addCategory(ctx, screen, "System Hooks");
        swFlagSecure = addGlobalFlagSwitch(ctx, catHooks,
                SusLabsStore.KEY_FLAG_SECURE,
                "Disable FLAG_SECURE",
                "Allow screenshots in protected apps",
                true, false);
        swCorePatch = addGlobalFlagSwitch(ctx, catHooks,
                SusLabsStore.KEY_COREPATCH,
                "CorePatch & DSV",
                "Bypass signature & downgrade checks",
                true, false);
        swCnNotif = addGlobalFlagSwitch(ctx, catHooks,
                SusLabsStore.KEY_CN_NOTIF,
                "CN notifications",
                "Keep FCM push unfrozen",
                true, false);

        PreferenceCategory catKeep = addCategory(ctx, screen, "Keep-Alive");
        addAction(ctx, catKeep,
                "Apply keep-alive whitelist",
                "Whitelist GMS & FCM",
                () -> runAsync(() -> {
                    Context c = appCtx;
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
                setSwitchCheckedQuietly(swFlagSecure, fs);
                setSwitchCheckedQuietly(swCorePatch, cp);
                setSwitchCheckedQuietly(swCnNotif, cn);
                suppressListeners = false;
            });
        });
    }
}

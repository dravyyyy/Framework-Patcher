package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

public class SusLabsSpoofFragment extends BaseSusLabsFragment {

    private CheckBoxPreference swGPhotos;
    private CheckBoxPreference sw120Fps;

    @Override
    protected String getPageTitle() {
        return "Spoof";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catApps = addCategory(ctx, screen, "Device Spoofing");
        swGPhotos = addGlobalFlagSwitch(ctx, catApps,
                SusLabsStore.KEY_GPHOTOS,
                "Google Photos unlimited",
                "Spoof Pixel XL (marlin) & Nexus Preload for original-quality backup",
                true, true);
        sw120Fps = addGlobalFlagSwitch(ctx, catApps,
                SusLabsStore.KEY_120FPS,
                "120FPS game unlock",
                "Spoof flagship device models for supported high-FPS games",
                true, true);

        PreferenceCategory catAct = addCategory(ctx, screen, "Apply");
        addAction(ctx, catAct,
                "Restart Photos & supported games",
                "Force-stop target apps so new spoofed Build props take effect",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    SusLabsStore.forceStopPackage(c, SusLabsStore.PKG_PHOTOS);
                    SusLabsStore.forceStopPackages(c, SusLabsStore.GAME_PACKAGES);
                    postToast("Photos & supported games restarted");
                }));
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final boolean gp = SusLabsStore.getFlag(c, SusLabsStore.KEY_GPHOTOS, true);
            final boolean fps = SusLabsStore.getFlag(c, SusLabsStore.KEY_120FPS, true);
            runUi(() -> {
                suppressListeners = true;
                if (swGPhotos != null) swGPhotos.setChecked(gp);
                if (sw120Fps != null) sw120Fps.setChecked(fps);
                suppressListeners = false;
            });
        });
    }
}

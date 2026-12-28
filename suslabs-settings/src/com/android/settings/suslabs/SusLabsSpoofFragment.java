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
        PreferenceCategory catApps = addCategory(ctx, screen, "Spoofing");
        swGPhotos = addGlobalFlagSwitch(ctx, catApps,
                SusLabsStore.KEY_GPHOTOS,
                "Google Photos",
                "Unlimited original-quality backup",
                true, true);
        sw120Fps = addGlobalFlagSwitch(ctx, catApps,
                SusLabsStore.KEY_120FPS,
                "120FPS games",
                "ROG 8 Pro, iQOO 13, RedMagic 9 Pro & more",
                true, true);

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

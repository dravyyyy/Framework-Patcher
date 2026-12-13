package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

public class SusLabsDisplayFragment extends BaseSusLabsFragment {

    private Preference refreshRatePref;
    private CheckBoxPreference swWindowBlur;
    private CheckBoxPreference swFpsOverlay;
    private CheckBoxPreference swForceGpu;
    private int currentHz = 0;

    @Override
    protected String getPageTitle() {
        return "Display";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catRate = addCategory(ctx, screen, "Refresh Rate");
        refreshRatePref = addAction(ctx, catRate,
                "Lock refresh rate",
                "Current: Auto (tap to cycle Auto / 120Hz / 144Hz / 60Hz)",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    int nextHz = (currentHz == 0) ? 120 : (currentHz == 120 ? 144 : (currentHz == 144 ? 60 : 0));
                    boolean ok = SusLabsStore.setRefreshRateHz(c, nextHz);
                    if (ok) {
                        currentHz = nextHz;
                        final String lbl = (nextHz == 0) ? "Auto" : (nextHz + "Hz");
                        runUi(() -> {
                            if (refreshRatePref != null) {
                                refreshRatePref.setSummary("Current: " + lbl + " (tap to cycle Auto / 120Hz / 144Hz / 60Hz)");
                            }
                        });
                        postToast("Refresh rate set to " + lbl);
                    } else {
                        postToast("Failed to update refresh rate");
                    }
                }));

        PreferenceCategory catComp = addCategory(ctx, screen, "Visuals & SurfaceFlinger");
        swWindowBlur = addSwitch(ctx, catComp,
                "Window glass blurs",
                "Enable or disable system window-level cross-blur effects",
                true,
                (checked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setWindowBlurEnabled(c, checked);
                    if (!ok) postToast("Failed to update window blur");
                }));
        swFpsOverlay = addSwitch(ctx, catComp,
                "Live refresh rate overlay",
                "Show real-time SurfaceFlinger Hz counter on screen",
                false,
                (checked) -> runAsync(() -> {
                    boolean ok = SusLabsStore.setShowRefreshRateOverlay(checked);
                    if (!ok) postToast("SurfaceFlinger call not permitted on this ROM");
                }));
        swForceGpu = addSwitch(ctx, catComp,
                "Force GPU compositing",
                "Disable HWC overlays via SurfaceFlinger (resets on reboot)",
                false,
                (checked) -> runAsync(() -> {
                    boolean ok = SusLabsStore.setDisableHwOverlays(checked);
                    if (!ok) postToast("SurfaceFlinger call not permitted on this ROM");
                }));
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final int hz = SusLabsStore.getRefreshRateHz(c);
            final boolean blur = SusLabsStore.isWindowBlurEnabled(c);
            final String lbl = (hz == 0) ? "Auto" : (hz + "Hz");
            runUi(() -> {
                suppressListeners = true;
                currentHz = hz;
                if (refreshRatePref != null) {
                    refreshRatePref.setSummary("Current: " + lbl + " (tap to cycle Auto / 120Hz / 144Hz / 60Hz)");
                }
                if (swWindowBlur != null) swWindowBlur.setChecked(blur);
                suppressListeners = false;
            });
        });
    }
}

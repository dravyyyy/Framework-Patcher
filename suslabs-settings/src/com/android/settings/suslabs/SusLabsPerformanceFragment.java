package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

public class SusLabsPerformanceFragment extends BaseSusLabsFragment {

    private CheckBoxPreference swPerfMode;
    private CheckBoxPreference swFastAnim;
    private CheckBoxPreference swPhantomOff;
    private CheckBoxPreference swMiuiOptOff;

    @Override
    protected String getPageTitle() {
        return "Performance";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catSpeed = addCategory(ctx, screen, "Speed & Scheduling");
        swPerfMode = addSwitch(ctx, catSpeed,
                "High performance mode",
                "Enable MIUI performance scheduling & reduce CPU throttling",
                false,
                (checked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setPerformanceMode(c, checked);
                    if (!ok) postToast("Failed to toggle performance mode");
                }));
        swFastAnim = addSwitch(ctx, catSpeed,
                "Snappy 0.5x animations",
                "Set window, transition & animator scales to 0.5x",
                false,
                (checked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setFastAnimations(c, checked);
                    if (!ok) postToast("Failed to update animation scale");
                }));

        PreferenceCategory catBg = addCategory(ctx, screen, "Background Processes");
        swPhantomOff = addSwitch(ctx, catBg,
                "Disable phantom process killer",
                "Prevents Android from killing Termux, GameHub & child processes",
                false,
                (checked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setPhantomKillerDisabled(c, checked);
                    if (!ok) postToast("Failed to update phantom process setting");
                }));
        swMiuiOptOff = addSwitch(ctx, catBg,
                "Disable MIUI optimization",
                "Helps install split APKs & reduces aggressive background killing",
                false,
                (checked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setMiuiOptDisabled(c, checked);
                    if (!ok) postToast("Failed to update MIUI optimization");
                }));

        PreferenceCategory catMem = addCategory(ctx, screen, "Memory & Runtime");
        addAction(ctx, catMem,
                "Drop kernel RAM caches",
                "Flush pagecache to reclaim free memory immediately",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.dropRamCaches();
                    postToast(ok ? "Kernel RAM caches dropped" : "su required");
                }));
        addAction(ctx, catMem,
                "Run background ART DexOpt",
                "Trigger bg-dexopt-job to optimize installed app bytecode",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.triggerBgDexopt();
                    postToast(ok ? "Background ART optimization started" : "su required");
                }));
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final boolean pm = SusLabsStore.isPerformanceModeOn(c);
            final boolean fa = SusLabsStore.isFastAnimationsEnabled(c);
            final boolean ph = SusLabsStore.isPhantomKillerDisabled(c);
            final boolean mo = SusLabsStore.isMiuiOptDisabled(c);
            runUi(() -> {
                suppressListeners = true;
                if (swPerfMode != null) swPerfMode.setChecked(pm);
                if (swFastAnim != null) swFastAnim.setChecked(fa);
                if (swPhantomOff != null) swPhantomOff.setChecked(ph);
                if (swMiuiOptOff != null) swMiuiOptOff.setChecked(mo);
                suppressListeners = false;
            });
        });
    }
}

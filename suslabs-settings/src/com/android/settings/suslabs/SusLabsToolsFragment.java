package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

public class SusLabsToolsFragment extends BaseSusLabsFragment {

    private String pendingRebootMode = null;
    private long pendingRebootTs = 0L;

    @Override
    protected String getPageTitle() {
        return "Utilities & Power";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catMaint = addCategory(ctx, screen, "Maintenance");
        addAction(ctx, catMaint,
                "Trim app caches",
                "Reclaim cached app storage cleanly via pm trim-caches",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.trimCaches(c);
                    postToast(ok ? "App caches trimmed" : "Trim failed");
                }));
        addAction(ctx, catMaint,
                "Restart SystemUI",
                "Reload status bar & lockscreen without a full reboot",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.restartSystemUi(c);
                    if (!ok) postToast("Restart SystemUI failed");
                }));
        addAction(ctx, catMaint,
                "Reset all Sus Labs toggles",
                "Restore all core Sus Labs switches to default ON state",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.resetAllDefaults(c);
                    postToast(ok ? "All toggles restored to ON" : "Reset failed");
                }));

        PreferenceCategory catPower = addCategory(ctx, screen, "Advanced Reboot");
        addAction(ctx, catPower,
                "Reboot to Recovery",
                "Tap twice within 4 seconds to reboot into Recovery",
                () -> confirmAndReboot("recovery", "Recovery"));
        addAction(ctx, catPower,
                "Reboot to Fastboot",
                "Tap twice within 4 seconds to reboot into Fastboot / Bootloader",
                () -> confirmAndReboot("bootloader", "Fastboot"));
    }

    private void confirmAndReboot(final String mode, final String label) {
        long now = System.currentTimeMillis();
        if (mode.equals(pendingRebootMode) && (now - pendingRebootTs) < 4000L) {
            pendingRebootMode = null;
            runAsync(() -> {
                Context c = getContext();
                if (c == null || !SusLabsStore.rebootDevice(c, mode)) {
                    postToast("Failed to reboot to " + label);
                }
            });
        } else {
            pendingRebootMode = mode;
            pendingRebootTs = now;
            postToast("Tap again to reboot to " + label);
        }
    }
}

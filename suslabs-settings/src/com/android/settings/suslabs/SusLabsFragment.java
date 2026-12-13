package com.android.settings.suslabs;

import android.app.Activity;
import android.content.Context;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import androidx.fragment.app.Fragment;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Sus Labs v2.6 — Full Native MIUI / HyperOS Settings Suite.
 * Sections: Integrity | Spoof | Performance | Display | Network & Privacy | System | Utilities & Power.
 * Zero XML/ARSC/Manifest dependencies.
 */
public class SusLabsFragment extends Fragment {

    private ExecutorService executor;
    private final Map<String, Switch> switchMap = new LinkedHashMap<>();

    private Switch swPerfMode;
    private Switch swFastAnim;
    private Switch swPhantomOff;
    private Switch swMiuiOptOff;
    private Switch swWindowBlur;
    private Switch swFpsOverlay;
    private Switch swDisableHwOverlays;
    private Switch swAdGuardDns;
    private Switch swMiuiAdsOff;

    private TextView refreshRatePill;
    private TextView integrityPill;
    private TextView statusFooter;
    private boolean suppressListeners = false;
    private int currentHz = 0;
    private String pendingRebootMode = null;
    private long pendingRebootTs = 0L;

    private int colBg;
    private int colSurface;
    private int colInset;
    private int colBorder;
    private int colDivider;
    private int colTextMain;
    private int colTextSub;
    private int colTextMute;
    private int colAccent;
    private int colAccentSoft;
    private int colBadgeText;
    private int colRipple;

    @Override
    public View onCreateView(LayoutInflater inflater, ViewGroup container, Bundle savedInstanceState) {
        Context ctx = inflater != null ? inflater.getContext() : getContext();
        if (executor == null || executor.isShutdown()) {
            executor = Executors.newSingleThreadExecutor();
        }
        initPalette(ctx);
        View root = buildUi(ctx);
        refreshAllStates();
        return root;
    }

    @Override
    public void onResume() {
        super.onResume();
        Activity act = getActivity();
        if (act != null) {
            try {
                act.setTitle("Sus Labs");
            } catch (Throwable ignored) {
            }
        }
        refreshAllStates();
    }

    @Override
    public void onDestroy() {
        super.onDestroy();
        if (executor != null) {
            executor.shutdownNow();
            executor = null;
        }
    }

    private void initPalette(Context ctx) {
        int night = ctx.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        boolean dark = (night == Configuration.UI_MODE_NIGHT_YES);
        if (dark) {
            colBg         = Color.parseColor("#000000");
            colSurface    = Color.parseColor("#141417");
            colInset      = Color.parseColor("#1D1D22");
            colBorder     = Color.parseColor("#26262E");
            colDivider    = Color.parseColor("#222229");
            colTextMain   = Color.parseColor("#F5F5F7");
            colTextSub    = Color.parseColor("#A1A1AA");
            colTextMute   = Color.parseColor("#71717A");
            colAccent     = Color.parseColor("#3B82F6");
            colAccentSoft = Color.parseColor("#172554");
            colBadgeText  = Color.parseColor("#93C5FD");
            colRipple     = Color.parseColor("#24FFFFFF");
        } else {
            colBg         = Color.parseColor("#F3F4F8");
            colSurface    = Color.parseColor("#FFFFFF");
            colInset      = Color.parseColor("#EFF1F6");
            colBorder     = Color.parseColor("#E2E5EE");
            colDivider    = Color.parseColor("#EAECEF");
            colTextMain   = Color.parseColor("#111114");
            colTextSub    = Color.parseColor("#52525B");
            colTextMute   = Color.parseColor("#71717A");
            colAccent     = Color.parseColor("#2563EB");
            colAccentSoft = Color.parseColor("#DBEAFE");
            colBadgeText  = Color.parseColor("#1D4ED8");
            colRipple     = Color.parseColor("#16000000");
        }
    }

    private int dp(Context ctx, int v) {
        return Math.round(v * ctx.getResources().getDisplayMetrics().density);
    }

    private GradientDrawable roundedBox(Context ctx, int fillColor, int strokeColor, int radiusDp) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fillColor);
        gd.setCornerRadius(dp(ctx, radiusDp));
        if (strokeColor != 0) {
            gd.setStroke(Math.max(1, dp(ctx, 1)), strokeColor);
        }
        return gd;
    }

    private RippleDrawable rippleBox(Context ctx, int fillColor, int strokeColor, int radiusDp) {
        GradientDrawable content = roundedBox(ctx, fillColor, strokeColor, radiusDp);
        return new RippleDrawable(ColorStateList.valueOf(colRipple), content, content);
    }

    private View buildUi(Context ctx) {
        switchMap.clear();
        ScrollView scroll = new ScrollView(ctx);
        scroll.setBackgroundColor(colBg);
        scroll.setFillViewport(true);
        scroll.setVerticalScrollBarEnabled(false);

        LinearLayout root = new LinearLayout(ctx);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(ctx, 16), dp(ctx, 12), dp(ctx, 16), dp(ctx, 32));
        scroll.addView(root, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        // ── Hero Banner Card ──
        LinearLayout hero = new LinearLayout(ctx);
        hero.setOrientation(LinearLayout.VERTICAL);
        hero.setBackground(roundedBox(ctx, colSurface, colBorder, 20));
        hero.setPadding(dp(ctx, 18), dp(ctx, 16), dp(ctx, 18), dp(ctx, 16));
        LinearLayout.LayoutParams heroLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        heroLp.bottomMargin = dp(ctx, 14);
        root.addView(hero, heroLp);

        LinearLayout heroTop = new LinearLayout(ctx);
        heroTop.setOrientation(LinearLayout.HORIZONTAL);
        heroTop.setGravity(Gravity.CENTER_VERTICAL);
        hero.addView(heroTop);

        TextView heroTitle = new TextView(ctx);
        heroTitle.setText("Sus Labs");
        heroTitle.setTextSize(22f);
        heroTitle.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        heroTitle.setTextColor(colTextMain);
        heroTop.addView(heroTitle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView verPill = new TextView(ctx);
        verPill.setText("API " + Build.VERSION.SDK_INT + "  •  v2.6");
        verPill.setTextSize(11f);
        verPill.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        verPill.setTextColor(colBadgeText);
        verPill.setBackground(roundedBox(ctx, colAccentSoft, 0, 99));
        verPill.setPadding(dp(ctx, 10), dp(ctx, 4), dp(ctx, 10), dp(ctx, 4));
        heroTop.addView(verPill);

        TextView heroSub = new TextView(ctx);
        heroSub.setText(Build.MODEL + " (" + Build.DEVICE + ")  •  Native System Control");
        heroSub.setTextSize(12.5f);
        heroSub.setTextColor(colTextSub);
        heroSub.setPadding(0, dp(ctx, 4), 0, dp(ctx, 10));
        hero.addView(heroSub);

        integrityPill = new TextView(ctx);
        integrityPill.setText("Checking verified boot & SELinux...");
        integrityPill.setTextSize(11f);
        integrityPill.setTypeface(Typeface.MONOSPACE);
        integrityPill.setTextColor(colTextSub);
        integrityPill.setBackground(roundedBox(ctx, colInset, colBorder, 10));
        integrityPill.setPadding(dp(ctx, 11), dp(ctx, 7), dp(ctx, 11), dp(ctx, 7));
        integrityPill.setOnClickListener(v -> runAsync(() -> {
            refreshIntegrityPill();
            postToast("Status refreshed");
        }));
        hero.addView(integrityPill);

        // ── 1. INTEGRITY ──
        addSectionHeader(ctx, root, "INTEGRITY", "Root Hide & Attestation");
        LinearLayout cardIntegrity = addCard(ctx, root);
        addToggleRow(ctx, cardIntegrity, SusLabsStore.KEY_ROOTHIDE,
                "Integrity / Root Hiding",
                "Mask root managers, Termux/MT, ADB/Dev flags & verified boot props",
                true, true);
        addDivider(ctx, cardIntegrity);
        addActionRow(ctx, cardIntegrity,
                "Integrity / Re-Apply Native Props",
                "Run resetprop -n for green/locked verified boot state",
                "Apply",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.applyNativeResetprop();
                    refreshIntegrityPill();
                    postToast(ok ? "Native verified-boot props applied" : "su/resetprop unavailable");
                }));
        addDivider(ctx, cardIntegrity);
        addActionRow(ctx, cardIntegrity,
                "Integrity / Check Keybox & Tricky Store",
                "Verify /data/adb/tricky_store keybox.xml and target count",
                "Check",
                () -> runAsync(() -> postToast(SusLabsStore.checkTrickyStoreStatus())));
        addDivider(ctx, cardIntegrity);
        addActionRow(ctx, cardIntegrity,
                "Integrity / Refresh Play Integrity Cache",
                "Clear Play Store & GMS DroidGuard cache (keeps logins) & restart",
                "Refresh",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.clearPlayIntegrityCaches();
                    postToast(ok ? "Play Integrity caches cleared & GMS restarted" : "su required");
                }));

        // ── 2. SPOOF ──
        addSectionHeader(ctx, root, "SPOOF", "Photos & Gaming Unlocks");
        LinearLayout cardSpoof = addCard(ctx, root);
        addToggleRow(ctx, cardSpoof, SusLabsStore.KEY_GPHOTOS,
                "Spoof / Google Photos Unlimited",
                "Spoof Pixel XL (marlin) & Nexus Preload for original-quality backup",
                true, true);
        addDivider(ctx, cardSpoof);
        addToggleRow(ctx, cardSpoof, SusLabsStore.KEY_120FPS,
                "Spoof / 120FPS Game Unlock",
                "Spoof flagship device models for supported high-refresh-rate games",
                true, true);
        addDivider(ctx, cardSpoof);
        addActionRow(ctx, cardSpoof,
                "Spoof / Restart Photos & Games",
                "Force-stop Google Photos and spoofed games to apply changes",
                "Restart",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    SusLabsStore.forceStopPackage(c, SusLabsStore.PKG_PHOTOS);
                    SusLabsStore.forceStopPackages(c, SusLabsStore.GAME_PACKAGES);
                    postToast("Photos & supported games restarted");
                }));

        // ── 3. PERFORMANCE ──
        addSectionHeader(ctx, root, "PERFORMANCE", "Speed, RAM & Background Procs");
        LinearLayout cardPerf = addCard(ctx, root);
        swPerfMode = addCustomToggleRow(ctx, cardPerf,
                "Performance / High Performance Mode",
                "Enable MIUI performance scheduling & reduce CPU throttling",
                false,
                (isChecked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setPerformanceMode(c, isChecked);
                    postStatus(ok ? ("Performance Mode -> " + (isChecked ? "ON" : "OFF")) : "Write failed");
                }));
        addDivider(ctx, cardPerf);
        swFastAnim = addCustomToggleRow(ctx, cardPerf,
                "Performance / Snappy 0.5x Animations",
                "Set window, transition & animator scales to 0.5x for faster UI",
                false,
                (isChecked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setFastAnimations(c, isChecked);
                    postStatus(ok ? ("Animations -> " + (isChecked ? "0.5x" : "1.0x")) : "Animation scale write failed");
                }));
        addDivider(ctx, cardPerf);
        swPhantomOff = addCustomToggleRow(ctx, cardPerf,
                "Performance / Disable Phantom Process Killer",
                "Prevents Android from killing Termux, GameHub & child processes",
                false,
                (isChecked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setPhantomKillerDisabled(c, isChecked);
                    postStatus(ok ? ("Phantom Process Killer -> " + (isChecked ? "OFF" : "ON")) : "Write failed");
                }));
        addDivider(ctx, cardPerf);
        swMiuiOptOff = addCustomToggleRow(ctx, cardPerf,
                "Performance / Disable MIUI Optimization",
                "Helps install split APKs & reduces aggressive background killing",
                false,
                (isChecked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setMiuiOptDisabled(c, isChecked);
                    postStatus(ok ? ("MIUI Optimization -> " + (isChecked ? "OFF" : "ON")) : "Write failed");
                }));
        addDivider(ctx, cardPerf);
        addActionRow(ctx, cardPerf,
                "Performance / Drop RAM Page Caches",
                "Flush kernel pagecache & reclaim free memory immediately",
                "Flush",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.dropRamCaches();
                    postToast(ok ? "Kernel RAM caches dropped" : "su required");
                }));
        addDivider(ctx, cardPerf);
        addActionRow(ctx, cardPerf,
                "Performance / Run Background ART DexOpt",
                "Trigger bg-dexopt-job to optimize installed app bytecode",
                "Optimize",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.triggerBgDexopt();
                    postToast(ok ? "Background ART optimization started" : "su required");
                }));

        // ── 4. DISPLAY ──
        addSectionHeader(ctx, root, "DISPLAY", "Refresh Rate, HWC & Blur");
        LinearLayout cardDisplay = addCard(ctx, root);
        refreshRatePill = addActionRow(ctx, cardDisplay,
                "Display / Lock Refresh Rate",
                "Cycle refresh rate lock (Auto / 120Hz / 144Hz / 60Hz)",
                "Auto",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    int nextHz = (currentHz == 0) ? 120 : (currentHz == 120 ? 144 : (currentHz == 144 ? 60 : 0));
                    boolean ok = SusLabsStore.setRefreshRateHz(c, nextHz);
                    if (ok) {
                        currentHz = nextHz;
                        final String lbl = (nextHz == 0) ? "Auto" : (nextHz + "Hz");
                        Activity act = getActivity();
                        if (act != null) {
                            act.runOnUiThread(() -> {
                                if (refreshRatePill != null) refreshRatePill.setText(lbl);
                            });
                        }
                        postToast("Refresh rate set to " + lbl);
                    } else {
                        postToast("Failed to update refresh rate");
                    }
                }));
        addDivider(ctx, cardDisplay);
        swWindowBlur = addCustomToggleRow(ctx, cardDisplay,
                "Display / Window Glass Blurs",
                "Enable or disable system window-level cross-blur effects",
                true,
                (isChecked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setWindowBlurEnabled(c, isChecked);
                    postStatus(ok ? ("Window Blurs -> " + (isChecked ? "ON" : "OFF")) : "Write failed");
                }));
        addDivider(ctx, cardDisplay);
        swFpsOverlay = addCustomToggleRow(ctx, cardDisplay,
                "Display / Live Refresh Rate Overlay",
                "Show real-time SurfaceFlinger Hz counter on screen",
                false,
                (isChecked) -> runAsync(() -> {
                    boolean ok = SusLabsStore.setShowRefreshRateOverlay(isChecked);
                    postStatus(ok ? ("Refresh Rate Overlay -> " + (isChecked ? "ON" : "OFF")) : "su required");
                }));
        addDivider(ctx, cardDisplay);
        swDisableHwOverlays = addCustomToggleRow(ctx, cardDisplay,
                "Display / Force GPU Compositing",
                "Disable HWC overlays via SurfaceFlinger (resets on reboot)",
                false,
                (isChecked) -> runAsync(() -> {
                    boolean ok = SusLabsStore.setDisableHwOverlays(isChecked);
                    postStatus(ok ? ("GPU Compositing -> " + (isChecked ? "ON" : "OFF")) : "su required");
                }));

        // ── 5. NETWORK & PRIVACY ──
        addSectionHeader(ctx, root, "NETWORK & PRIVACY", "Ad-Block, 5G & Telemetry");
        LinearLayout cardNet = addCard(ctx, root);
        swAdGuardDns = addCustomToggleRow(ctx, cardNet,
                "Network / Private DNS (AdGuard)",
                "Route DNS via dns.adguard-dns.com for system-wide ad blocking",
                false,
                (isChecked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setAdGuardDns(c, isChecked);
                    postStatus(ok ? ("AdGuard Private DNS -> " + (isChecked ? "ON" : "Auto")) : "DNS write failed");
                }));
        addDivider(ctx, cardNet);
        swMiuiAdsOff = addCustomToggleRow(ctx, cardNet,
                "Privacy / Disable MIUI System Ads & Logs",
                "Turn off personalized ad flags and diagnostic log uploads",
                false,
                (isChecked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setMiuiAdsDisabled(c, isChecked);
                    postStatus(ok ? ("MIUI System Ads -> " + (isChecked ? "BLOCKED" : "DEFAULT")) : "Write failed");
                }));
        addDivider(ctx, cardNet);
        addActionRow(ctx, cardNet,
                "Network / Hidden 5G & Radio Info",
                "Open *#*#4636#*#* phone testing & NR-only 5G lock menu",
                "Open",
                () -> {
                    Context c = getContext();
                    if (c == null || !SusLabsStore.openRadioInfo(c)) {
                        postToast("RadioInfo activity not found on this ROM");
                    }
                });

        // ── 6. SYSTEM / COREPATCH ──
        addSectionHeader(ctx, root, "SYSTEM / COREPATCH", "Live System Server Hooks");
        LinearLayout cardSys = addCard(ctx, root);
        addToggleRow(ctx, cardSys, SusLabsStore.KEY_FLAG_SECURE,
                "System / Disable FLAG_SECURE",
                "Allow screenshots & screen recording in banking and private tabs",
                true, false);
        addDivider(ctx, cardSys);
        addToggleRow(ctx, cardSys, SusLabsStore.KEY_COREPATCH,
                "System / CorePatch & DSV",
                "Bypass APK signature checks, downgrades & system app verification",
                true, false);
        addDivider(ctx, cardSys);
        addToggleRow(ctx, cardSys, SusLabsStore.KEY_CN_NOTIF,
                "System / CN Notification Fix",
                "Allow FCM cold-start wakes & bypass MIUI/HyperOS background freezer",
                true, false);
        addDivider(ctx, cardSys);
        addActionRow(ctx, cardSys,
                "System / Apply CN Keep-Alive",
                "Whitelist GMS/FCM in MILLET, Greezer & AppOps",
                "Run",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.applyCnKeepAlive(c);
                    postToast(ok ? "CN Keep-Alive & FCM whitelist applied" : "Updated MILLET whitelist");
                }));

        // ── 7. UTILITIES & POWER ──
        addSectionHeader(ctx, root, "UTILITIES & POWER", "Maintenance & Reboot");
        LinearLayout cardTools = addCard(ctx, root);
        addActionRow(ctx, cardTools,
                "Tools / Trim App Caches",
                "Reclaim cached app storage cleanly via pm trim-caches",
                "Clean",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.trimCaches();
                    postToast(ok ? "App caches trimmed" : "su required to trim caches");
                }));
        addDivider(ctx, cardTools);
        addActionRow(ctx, cardTools,
                "Tools / Restart SystemUI",
                "Reload status bar & lockscreen without a full reboot",
                "Reload",
                () -> runAsync(() -> {
                    boolean ok = SusLabsStore.restartSystemUi();
                    if (!ok) postToast("su required to restart SystemUI");
                }));
        addDivider(ctx, cardTools);
        addActionRow(ctx, cardTools,
                "Power / Reboot to Recovery",
                "Tap twice within 4s to reboot into Recovery",
                "Recovery",
                () -> confirmAndReboot("recovery", "Recovery"));
        addDivider(ctx, cardTools);
        addActionRow(ctx, cardTools,
                "Power / Reboot to Fastboot",
                "Tap twice within 4s to reboot into Fastboot / Bootloader",
                "Fastboot",
                () -> confirmAndReboot("bootloader", "Fastboot"));
        addDivider(ctx, cardTools);
        addActionRow(ctx, cardTools,
                "Tools / Reset All Sus Labs Toggles",
                "Restore all core Sus Labs switches to default ON state",
                "Reset",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.resetAllDefaults(c);
                    refreshAllStates();
                    postToast(ok ? "All toggles restored to ON" : "Reset failed");
                }));

        statusFooter = new TextView(ctx);
        statusFooter.setText("Sus Labs v2.6  •  Settings.Global + Native System Control");
        statusFooter.setTextSize(11.5f);
        statusFooter.setTextColor(colTextMute);
        statusFooter.setGravity(Gravity.CENTER_HORIZONTAL);
        statusFooter.setPadding(0, dp(ctx, 16), 0, 0);
        root.addView(statusFooter);

        return scroll;
    }

    private void confirmAndReboot(final String mode, final String label) {
        long now = System.currentTimeMillis();
        if (mode.equals(pendingRebootMode) && (now - pendingRebootTs) < 4000L) {
            pendingRebootMode = null;
            runAsync(() -> {
                if (!SusLabsStore.rebootDevice(mode)) {
                    postToast("su required to reboot to " + label);
                }
            });
        } else {
            pendingRebootMode = mode;
            pendingRebootTs = now;
            postToast("Tap again to reboot to " + label);
        }
    }

    private void addSectionHeader(Context ctx, LinearLayout parent, String title, String hint) {
        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(ctx, 6), dp(ctx, 14), dp(ctx, 6), dp(ctx, 6));

        TextView tvTitle = new TextView(ctx);
        tvTitle.setText(title);
        tvTitle.setTextSize(11.5f);
        tvTitle.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        tvTitle.setLetterSpacing(0.07f);
        tvTitle.setTextColor(colAccent);
        row.addView(tvTitle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView tvHint = new TextView(ctx);
        tvHint.setText(hint);
        tvHint.setTextSize(11f);
        tvHint.setTextColor(colTextMute);
        row.addView(tvHint);

        parent.addView(row);
    }

    private LinearLayout addCard(Context ctx, LinearLayout parent) {
        LinearLayout card = new LinearLayout(ctx);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(roundedBox(ctx, colSurface, colBorder, 18));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(ctx, 4);
        parent.addView(card, lp);
        return card;
    }

    private void addDivider(Context ctx, LinearLayout card) {
        View div = new View(ctx);
        div.setBackgroundColor(colDivider);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 1);
        lp.leftMargin = dp(ctx, 16);
        lp.rightMargin = dp(ctx, 16);
        card.addView(div, lp);
    }

    private interface ToggleCallback {
        void onChanged(boolean isChecked);
    }

    private Switch addCustomToggleRow(Context ctx, LinearLayout card, String title, String summary,
                                      boolean defaultVal, final ToggleCallback cb) {
        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setBackground(rippleBox(ctx, Color.TRANSPARENT, 0, 14));
        row.setPadding(dp(ctx, 16), dp(ctx, 14), dp(ctx, 14), dp(ctx, 14));

        LinearLayout textCol = new LinearLayout(ctx);
        textCol.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams tLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        tLp.rightMargin = dp(ctx, 12);
        row.addView(textCol, tLp);

        TextView tvTitle = new TextView(ctx);
        tvTitle.setText(title);
        tvTitle.setTextSize(14.5f);
        tvTitle.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        tvTitle.setTextColor(colTextMain);
        textCol.addView(tvTitle);

        TextView tvSub = new TextView(ctx);
        tvSub.setText(summary);
        tvSub.setTextSize(12f);
        tvSub.setTextColor(colTextSub);
        tvSub.setPadding(0, dp(ctx, 2), 0, 0);
        textCol.addView(tvSub);

        final Switch sw = new Switch(ctx);
        sw.setChecked(defaultVal);
        row.addView(sw);

        row.setOnClickListener(v -> sw.toggle());
        sw.setOnCheckedChangeListener((buttonView, isChecked) -> {
            if (suppressListeners) return;
            cb.onChanged(isChecked);
        });

        card.addView(row);
        return sw;
    }

    private void addToggleRow(Context ctx, LinearLayout card, final String key, String title, String summary,
                              boolean defaultVal, final boolean forceStopTarget) {
        Switch sw = addCustomToggleRow(ctx, card, title, summary, defaultVal, (isChecked) -> runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            boolean ok = SusLabsStore.setFlag(c, key, isChecked);
            if (ok && forceStopTarget) {
                if (SusLabsStore.KEY_GPHOTOS.equals(key)) {
                    SusLabsStore.forceStopPackage(c, SusLabsStore.PKG_PHOTOS);
                } else if (SusLabsStore.KEY_120FPS.equals(key)) {
                    SusLabsStore.forceStopPackages(c, SusLabsStore.GAME_PACKAGES);
                }
            }
            postStatus(ok
                    ? (title + " -> " + (isChecked ? "ON" : "OFF"))
                    : ("Write failed for " + key));
        }));
        switchMap.put(key, sw);
    }

    private TextView addActionRow(Context ctx, LinearLayout card, String title, String summary,
                                  String pillText, final Runnable onClick) {
        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setBackground(rippleBox(ctx, Color.TRANSPARENT, 0, 14));
        row.setPadding(dp(ctx, 16), dp(ctx, 13), dp(ctx, 14), dp(ctx, 13));

        LinearLayout textCol = new LinearLayout(ctx);
        textCol.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams tLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        tLp.rightMargin = dp(ctx, 12);
        row.addView(textCol, tLp);

        TextView tvTitle = new TextView(ctx);
        tvTitle.setText(title);
        tvTitle.setTextSize(14f);
        tvTitle.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        tvTitle.setTextColor(colTextMain);
        textCol.addView(tvTitle);

        TextView tvSub = new TextView(ctx);
        tvSub.setText(summary);
        tvSub.setTextSize(12f);
        tvSub.setTextColor(colTextSub);
        tvSub.setPadding(0, dp(ctx, 2), 0, 0);
        textCol.addView(tvSub);

        TextView pill = new TextView(ctx);
        pill.setText(pillText);
        pill.setTextSize(12f);
        pill.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        pill.setTextColor(colBadgeText);
        pill.setBackground(roundedBox(ctx, colAccentSoft, 0, 99));
        pill.setPadding(dp(ctx, 12), dp(ctx, 6), dp(ctx, 12), dp(ctx, 6));
        row.addView(pill);

        row.setOnClickListener(v -> onClick.run());
        card.addView(row);
        return pill;
    }

    private void refreshIntegrityPill() {
        final String summary = SusLabsStore.getIntegritySummary();
        Activity act = getActivity();
        if (act == null) return;
        act.runOnUiThread(() -> {
            if (integrityPill != null) integrityPill.setText(summary);
        });
    }

    private void refreshAllStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final Map<String, Boolean> vals = new LinkedHashMap<>();
            for (String key : SusLabsStore.ALL_KEYS) {
                vals.put(key, SusLabsStore.getFlag(c, key, true));
            }
            final int hz = SusLabsStore.getRefreshRateHz(c);
            final boolean perfMode = SusLabsStore.isPerformanceModeOn(c);
            final boolean fastAnim = SusLabsStore.isFastAnimationsEnabled(c);
            final boolean phantomOff = SusLabsStore.isPhantomKillerDisabled(c);
            final boolean miuiOptOff = SusLabsStore.isMiuiOptDisabled(c);
            final boolean blurOn = SusLabsStore.isWindowBlurEnabled(c);
            final boolean adGuard = SusLabsStore.isAdGuardDnsEnabled(c);
            final boolean adsOff = SusLabsStore.isMiuiAdsDisabled(c);
            final String summary = SusLabsStore.getIntegritySummary();

            Activity act = getActivity();
            if (act == null) return;
            act.runOnUiThread(() -> {
                suppressListeners = true;
                for (Map.Entry<String, Boolean> e : vals.entrySet()) {
                    Switch sw = switchMap.get(e.getKey());
                    if (sw != null) sw.setChecked(Boolean.TRUE.equals(e.getValue()));
                }
                currentHz = hz;
                if (refreshRatePill != null) {
                    refreshRatePill.setText(hz == 0 ? "Auto" : (hz + "Hz"));
                }
                if (swPerfMode != null) swPerfMode.setChecked(perfMode);
                if (swFastAnim != null) swFastAnim.setChecked(fastAnim);
                if (swPhantomOff != null) swPhantomOff.setChecked(phantomOff);
                if (swMiuiOptOff != null) swMiuiOptOff.setChecked(miuiOptOff);
                if (swWindowBlur != null) swWindowBlur.setChecked(blurOn);
                if (swAdGuardDns != null) swAdGuardDns.setChecked(adGuard);
                if (swMiuiAdsOff != null) swMiuiAdsOff.setChecked(adsOff);
                suppressListeners = false;
                if (integrityPill != null) integrityPill.setText(summary);
            });
        });
    }

    private void runAsync(Runnable r) {
        if (executor != null && !executor.isShutdown()) {
            executor.execute(r);
        }
    }

    private void postStatus(final String msg) {
        Activity act = getActivity();
        if (act == null) return;
        act.runOnUiThread(() -> {
            if (statusFooter != null) statusFooter.setText(msg);
        });
    }

    private void postToast(final String msg) {
        Activity act = getActivity();
        if (act == null) return;
        act.runOnUiThread(() -> {
            if (statusFooter != null) statusFooter.setText(msg);
            Toast.makeText(act, msg, Toast.LENGTH_SHORT).show();
        });
    }
}

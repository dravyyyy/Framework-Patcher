package com.android.settings.suslabs;

import android.app.Activity;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsetsController;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class SusLabsActivity extends Activity {

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Map<String, Switch> switchMap = new LinkedHashMap<>();
    private TextView statusFooter;
    private boolean suppressListeners = false;

    private int colBg;
    private int colSurface;
    private int colInset;
    private int colBorder;
    private int colTextMain;
    private int colTextSub;
    private int colTextMute;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        initPalette();
        buildUi();
        refreshAllStates();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshAllStates();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        executor.shutdownNow();
    }

    private void initPalette() {
        int night = getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        boolean dark = (night == Configuration.UI_MODE_NIGHT_YES);
        if (dark) {
            colBg       = Color.parseColor("#09090B");
            colSurface  = Color.parseColor("#141418");
            colInset    = Color.parseColor("#1C1C22");
            colBorder   = Color.parseColor("#27272A");
            colTextMain = Color.parseColor("#FAFAFA");
            colTextSub  = Color.parseColor("#A1A1AA");
            colTextMute = Color.parseColor("#71717A");
        } else {
            colBg       = Color.parseColor("#F4F5F7");
            colSurface  = Color.parseColor("#FFFFFF");
            colInset    = Color.parseColor("#ECEEF2");
            colBorder   = Color.parseColor("#D4D4D8");
            colTextMain = Color.parseColor("#09090B");
            colTextSub  = Color.parseColor("#52525B");
            colTextMute = Color.parseColor("#71717A");
        }
        Window w = getWindow();
        if (w != null) {
            w.setStatusBarColor(colBg);
            w.setNavigationBarColor(colBg);
            if (!dark && Build.VERSION.SDK_INT >= 30) {
                WindowInsetsController ctrl = w.getInsetsController();
                if (ctrl != null) {
                    ctrl.setSystemBarsAppearance(
                            WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS,
                            WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS);
                }
            }
        }
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private GradientDrawable roundedBox(int fillColor, int strokeColor, int radiusDp) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(fillColor);
        d.setCornerRadius(dp(radiusDp));
        d.setStroke(dp(1), strokeColor);
        return d;
    }

    private void buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(colBg);
        scroll.setFillViewport(true);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(18), dp(20), dp(18), dp(28));
        scroll.addView(root, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        // Native Settings Header with Back Button
        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams headerLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        headerLp.bottomMargin = dp(18);
        root.addView(header, headerLp);

        TextView backBtn = new TextView(this);
        backBtn.setText("\u2190");
        backBtn.setTextColor(colTextMain);
        backBtn.setTextSize(20f);
        backBtn.setGravity(Gravity.CENTER);
        backBtn.setBackground(roundedBox(colInset, colBorder, 10));
        backBtn.setOnClickListener(v -> finish());
        LinearLayout.LayoutParams backLp = new LinearLayout.LayoutParams(dp(38), dp(38));
        backLp.rightMargin = dp(12);
        header.addView(backBtn, backLp);

        LinearLayout titleCol = new LinearLayout(this);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams titleColLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        header.addView(titleCol, titleColLp);

        TextView title = new TextView(this);
        title.setText("Sus Labs");
        title.setTextColor(colTextMain);
        title.setTextSize(22f);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        titleCol.addView(title);

        TextView sub = new TextView(this);
        sub.setText("Additional Settings Integrated \u2022 Android " + Build.VERSION.RELEASE + " (API " + Build.VERSION.SDK_INT + ")");
        sub.setTextColor(colTextMute);
        sub.setTextSize(12f);
        titleCol.addView(sub);

        TextView sysPill = new TextView(this);
        sysPill.setText("SYSTEM");
        sysPill.setTextColor(colTextMain);
        sysPill.setTextSize(10.5f);
        sysPill.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        sysPill.setPadding(dp(10), dp(5), dp(10), dp(5));
        sysPill.setBackground(roundedBox(colInset, colBorder, 8));
        header.addView(sysPill);

        // Section 1: Framework Spoofing
        addSectionLabel(root, "FRAMEWORK SPOOFING (framework.jar)");
        LinearLayout fwCard = addCard(root);
        addToggleRow(fwCard, SusLabsStore.KEY_GPHOTOS,
                "Pixel Props (Photos Unlimited)",
                "Spoofs Pixel XL + PIXEL_2016 features for Google Photos. Auto-restarts Photos on toggle.",
                true, true);
        addDivider(fwCard);
        addToggleRow(fwCard, SusLabsStore.KEY_120FPS,
                "120FPS Game Unlocker",
                "Spoofs ROG 6, S24 Ultra, Y700, OP9 Pro, POCO F5 & more. Restart game to apply.",
                true, false);
        addDivider(fwCard);
        addToggleRow(fwCard, SusLabsStore.KEY_ROOTHIDE,
                "Root Hiding (Java Layer)",
                "Masks Build tags, verified-boot props, ADB/Dev flags & root packages for user apps.",
                true, false);

        // Section 2: System & Security
        addSectionLabel(root, "SYSTEM & SECURITY (services.jar / miui-services.jar)");
        LinearLayout sysCard = addCard(root);
        addToggleRow(sysCard, SusLabsStore.KEY_FLAG_SECURE,
                "Disable FLAG_SECURE",
                "Allows screenshots & display capture in protected apps (live within ~2s).",
                true, false);
        addDivider(sysCard);
        addToggleRow(sysCard, SusLabsStore.KEY_COREPATCH,
                "CorePatch & DSV (Runtime)",
                "Bypasses signature mismatch, downgrades, SharedUID & system-app crack checks (boot-safe).",
                true, false);
        addDivider(sysCard);
        addToggleRow(sysCard, SusLabsStore.KEY_CN_NOTIF,
                "CN Notification Fix",
                "Allows cold-start push broadcasts and disables SmartPower / Greeze / cgroup freezer (live ~2s).",
                true, false);

        // Section 3: Quick Actions
        addSectionLabel(root, "QUICK ACTIONS");
        LinearLayout actCard = addCard(root);
        actCard.setPadding(dp(12), dp(12), dp(12), dp(12));

        LinearLayout row1 = new LinearLayout(this);
        row1.setOrientation(LinearLayout.HORIZONTAL);
        actCard.addView(row1, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        addActionButton(row1, "Restart Photos", true, v -> runAsyncAction(
                "Restarting Google Photos...",
                () -> SusLabsStore.forceStopPackage(this, SusLabsStore.PKG_PHOTOS),
                "Google Photos force-stopped",
                "Could not stop Google Photos"
        ));
        addActionButton(row1, "Restart Games", false, v -> runAsyncAction(
                "Stopping supported games...",
                () -> SusLabsStore.forceStopPackages(this, SusLabsStore.GAME_PACKAGES),
                "Supported 120FPS games stopped",
                "Could not stop game processes"
        ));

        LinearLayout row2 = new LinearLayout(this);
        row2.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams row2Lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        row2Lp.topMargin = dp(8);
        actCard.addView(row2, row2Lp);

        addActionButton(row2, "Apply CN Keep-Alive", true, v -> runAsyncAction(
                "Applying MILLET & FCM keep-alive...",
                () -> SusLabsStore.applyCnKeepAlive(this),
                "CN keep-alive applied",
                "Keep-alive failed"
        ));
        addActionButton(row2, "Reset All ON", false, v -> resetAllToDefault());

        statusFooter = new TextView(this);
        statusFooter.setText("Integrated in com.android.settings \u2022 Settings.Global (suslabs_*)");
        statusFooter.setTextColor(colTextMute);
        statusFooter.setTextSize(11.5f);
        statusFooter.setTypeface(Typeface.MONOSPACE);
        statusFooter.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams footLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        footLp.topMargin = dp(18);
        root.addView(statusFooter, footLp);

        setContentView(scroll);
    }

    private void addSectionLabel(LinearLayout parent, String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(colTextMute);
        tv.setTextSize(11f);
        tv.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(10);
        lp.bottomMargin = dp(6);
        lp.leftMargin = dp(4);
        parent.addView(tv, lp);
    }

    private LinearLayout addCard(LinearLayout parent) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(roundedBox(colSurface, colBorder, 14));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(8);
        parent.addView(card, lp);
        return card;
    }

    private void addDivider(LinearLayout card) {
        View div = new View(this);
        div.setBackgroundColor(colBorder);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(1));
        lp.leftMargin = dp(14);
        lp.rightMargin = dp(14);
        card.addView(div, lp);
    }

    private void addToggleRow(LinearLayout card, String key, String titleText, String descText,
                              boolean defaultVal, boolean restartPhotosOnToggle) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(14), dp(13), dp(14), dp(13));

        LinearLayout textCol = new LinearLayout(this);
        textCol.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams textLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        textLp.rightMargin = dp(12);
        row.addView(textCol, textLp);

        TextView title = new TextView(this);
        title.setText(titleText);
        title.setTextColor(colTextMain);
        title.setTextSize(15f);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        textCol.addView(title);

        TextView desc = new TextView(this);
        desc.setText(descText);
        desc.setTextColor(colTextSub);
        desc.setTextSize(12.2f);
        LinearLayout.LayoutParams descLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        descLp.topMargin = dp(3);
        textCol.addView(desc, descLp);

        Switch sw = new Switch(this);
        sw.setChecked(defaultVal);
        sw.setOnCheckedChangeListener((btn, isChecked) -> {
            if (suppressListeners) return;
            executor.execute(() -> {
                boolean ok = SusLabsStore.setFlag(this, key, isChecked);
                if (ok && restartPhotosOnToggle) {
                    SusLabsStore.forceStopPackage(this, SusLabsStore.PKG_PHOTOS);
                }
                runOnUiThread(() -> {
                    if (!ok) {
                        suppressListeners = true;
                        sw.setChecked(!isChecked);
                        suppressListeners = false;
                        toast("Failed to write " + key);
                    } else {
                        String msg = titleText + ": " + (isChecked ? "ON" : "OFF");
                        if (restartPhotosOnToggle) msg += " (Photos restarted)";
                        statusFooter.setText(msg);
                    }
                });
            });
        });

        row.setOnClickListener(v -> sw.toggle());
        row.addView(sw);
        switchMap.put(key, sw);
        card.addView(row);
    }

    private void addActionButton(LinearLayout row, String label, boolean addRightGap, View.OnClickListener listener) {
        Button btn = new Button(this);
        btn.setText(label);
        btn.setAllCaps(false);
        btn.setTextColor(colTextMain);
        btn.setTextSize(12.8f);
        btn.setBackground(roundedBox(colInset, colBorder, 10));
        btn.setPadding(dp(8), dp(10), dp(8), dp(10));
        btn.setOnClickListener(listener);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        if (addRightGap) lp.rightMargin = dp(8);
        row.addView(btn, lp);
    }

    private void refreshAllStates() {
        suppressListeners = true;
        for (Map.Entry<String, Switch> e : switchMap.entrySet()) {
            e.getValue().setChecked(SusLabsStore.getFlag(this, e.getKey(), true));
        }
        suppressListeners = false;
    }

    private void resetAllToDefault() {
        runAsyncAction(
                "Resetting all Sus Labs flags to ON...",
                () -> {
                    boolean allOk = true;
                    for (String key : SusLabsStore.ALL_KEYS) {
                        if (!SusLabsStore.setFlag(this, key, true)) allOk = false;
                    }
                    return allOk;
                },
                "All toggles reset to ON",
                "Failed to reset flags"
        );
        executor.execute(() -> runOnUiThread(this::refreshAllStates));
    }

    private interface BoolTask {
        boolean run();
    }

    private void runAsyncAction(String busyMsg, BoolTask task, String okMsg, String errMsg) {
        statusFooter.setText(busyMsg);
        executor.execute(() -> {
            boolean ok = task.run();
            runOnUiThread(() -> {
                statusFooter.setText(ok ? okMsg : errMsg);
                toast(ok ? okMsg : errMsg);
            });
        });
    }

    private void toast(String msg) {
        Toast.makeText(this, msg, Toast.LENGTH_SHORT).show();
    }
}

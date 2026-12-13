package com.android.settings.suslabs;

import android.app.Activity;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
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
 * Native MIUI / HyperOS Settings Fragment (loaded directly via settings_headers.xml android:fragment).
 * Zero AndroidManifest.xml edits, zero resources.arsc edits, auto-sets ActionBar title to "Sus Labs".
 */
public class SusLabsFragment extends Fragment {

    private ExecutorService executor;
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
            colBg       = Color.parseColor("#0A0A0D");
            colSurface  = Color.parseColor("#141418");
            colInset    = Color.parseColor("#1C1C22");
            colBorder   = Color.parseColor("#2A2A32");
            colTextMain = Color.parseColor("#FAFAFA");
            colTextSub  = Color.parseColor("#B4B4BE");
            colTextMute = Color.parseColor("#8A8A96");
        } else {
            colBg       = Color.parseColor("#F2F3F7");
            colSurface  = Color.parseColor("#FFFFFF");
            colInset    = Color.parseColor("#ECEEF3");
            colBorder   = Color.parseColor("#D8DCE6");
            colTextMain = Color.parseColor("#111115");
            colTextSub  = Color.parseColor("#4A4A55");
            colTextMute = Color.parseColor("#6E6E7A");
        }
    }

    private int dp(Context ctx, int v) {
        return Math.round(v * ctx.getResources().getDisplayMetrics().density);
    }

    private GradientDrawable roundedBox(Context ctx, int fillColor, int strokeColor, int radiusDp) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fillColor);
        gd.setCornerRadius(dp(ctx, radiusDp));
        gd.setStroke(Math.max(1, dp(ctx, 1)), strokeColor);
        return gd;
    }

    private View buildUi(Context ctx) {
        switchMap.clear();
        ScrollView scroll = new ScrollView(ctx);
        scroll.setBackgroundColor(colBg);
        scroll.setFillViewport(true);

        LinearLayout root = new LinearLayout(ctx);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(ctx, 16), dp(ctx, 14), dp(ctx, 16), dp(ctx, 28));
        scroll.addView(root, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        // Header Card
        LinearLayout hero = new LinearLayout(ctx);
        hero.setOrientation(LinearLayout.VERTICAL);
        hero.setBackground(roundedBox(ctx, colSurface, colBorder, 16));
        hero.setPadding(dp(ctx, 18), dp(ctx, 16), dp(ctx, 18), dp(ctx, 16));
        LinearLayout.LayoutParams heroLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        heroLp.bottomMargin = dp(ctx, 14);
        root.addView(hero, heroLp);

        TextView title = new TextView(ctx);
        title.setText("Sus Labs");
        title.setTextSize(21f);
        title.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        title.setTextColor(colTextMain);
        hero.addView(title);

        TextView subtitle = new TextView(ctx);
        subtitle.setText("Live Framework, Spoofing & System Tweaks");
        subtitle.setTextSize(12.5f);
        subtitle.setTextColor(colTextSub);
        subtitle.setPadding(0, dp(ctx, 3), 0, 0);
        hero.addView(subtitle);

        // Section 1: Framework Spoofing
        addSectionTitle(ctx, root, "FRAMEWORK SPOOFING");
        LinearLayout cardSpoof = addCardContainer(ctx, root);
        addToggleRow(ctx, cardSpoof, SusLabsStore.KEY_GPHOTOS,
                "Google Photos Unlimited",
                "Spoof Pixel XL (marlin) & Nexus Preload features for Photos",
                true, true);
        addDivider(ctx, cardSpoof);
        addToggleRow(ctx, cardSpoof, SusLabsStore.KEY_120FPS,
                "120FPS Game Unlock",
                "Spoof flagship device models for supported high-FPS games",
                true, true);
        addDivider(ctx, cardSpoof);
        addToggleRow(ctx, cardSpoof, SusLabsStore.KEY_ROOTHIDE,
                "Root Hiding (Smali v2.2)",
                "Hide root packages, debug/ADB settings & verified-boot props",
                true, true);

        // Section 2: System Server
        addSectionTitle(ctx, root, "SYSTEM SERVER");
        LinearLayout cardSys = addCardContainer(ctx, root);
        addToggleRow(ctx, cardSys, SusLabsStore.KEY_FLAG_SECURE,
                "Disable FLAG_SECURE",
                "Allow screenshots & screen recording in protected apps",
                true, false);
        addDivider(ctx, cardSys);
        addToggleRow(ctx, cardSys, SusLabsStore.KEY_COREPATCH,
                "CorePatch & DSV",
                "Bypass signature checks, downgrades & system app verification",
                true, false);
        addDivider(ctx, cardSys);
        addToggleRow(ctx, cardSys, SusLabsStore.KEY_CN_NOTIF,
                "CN Notification & Freezer Bypass",
                "Allow FCM cold-start wakes and disable MIUI/HyperOS freezer",
                true, false);

        // Section 3: Quick Actions
        addSectionTitle(ctx, root, "QUICK ACTIONS");
        LinearLayout cardAct = addCardContainer(ctx, root);
        LinearLayout btnRow = new LinearLayout(ctx);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        btnRow.setPadding(dp(ctx, 12), dp(ctx, 12), dp(ctx, 12), dp(ctx, 12));
        cardAct.addView(btnRow);

        Button btnPhotos = makeActionButton(ctx, "Restart Photos");
        btnPhotos.setOnClickListener(v -> runAsync(() -> {
            Context c = getContext();
            boolean ok = c != null && SusLabsStore.forceStopPackage(c, SusLabsStore.PKG_PHOTOS);
            postToast(ok ? "Google Photos restarted" : "Restart Photos manually to apply");
        }));
        LinearLayout.LayoutParams lp1 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        lp1.rightMargin = dp(ctx, 8);
        btnRow.addView(btnPhotos, lp1);

        Button btnKeepAlive = makeActionButton(ctx, "Apply CN Keep-Alive");
        btnKeepAlive.setOnClickListener(v -> runAsync(() -> {
            Context c = getContext();
            boolean ok = c != null && SusLabsStore.applyCnKeepAlive(c);
            postToast(ok ? "CN Keep-Alive & FCM whitelist applied" : "Updated MILLET whitelist");
        }));
        LinearLayout.LayoutParams lp2 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        btnRow.addView(btnKeepAlive, lp2);

        statusFooter = new TextView(ctx);
        statusFooter.setText("Storage: Settings.Global (native system UID)");
        statusFooter.setTextSize(11.5f);
        statusFooter.setTextColor(colTextMute);
        statusFooter.setGravity(Gravity.CENTER_HORIZONTAL);
        statusFooter.setPadding(0, dp(ctx, 14), 0, 0);
        root.addView(statusFooter);

        return scroll;
    }

    private void addSectionTitle(Context ctx, LinearLayout parent, String label) {
        TextView tv = new TextView(ctx);
        tv.setText(label);
        tv.setTextSize(11f);
        tv.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        tv.setLetterSpacing(0.08f);
        tv.setTextColor(colTextMute);
        tv.setPadding(dp(ctx, 6), dp(ctx, 10), dp(ctx, 6), dp(ctx, 6));
        parent.addView(tv);
    }

    private LinearLayout addCardContainer(Context ctx, LinearLayout parent) {
        LinearLayout card = new LinearLayout(ctx);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(roundedBox(ctx, colSurface, colBorder, 14));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(ctx, 6);
        parent.addView(card, lp);
        return card;
    }

    private void addDivider(Context ctx, LinearLayout card) {
        View div = new View(ctx);
        div.setBackgroundColor(colBorder);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 1);
        lp.leftMargin = dp(ctx, 16);
        lp.rightMargin = dp(ctx, 16);
        card.addView(div, lp);
    }

    private void addToggleRow(Context ctx, LinearLayout card, final String key, String title, String summary,
                              boolean defaultVal, final boolean forceStopTarget) {
        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(ctx, 16), dp(ctx, 13), dp(ctx, 14), dp(ctx, 13));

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
            runAsync(() -> {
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
                        ? (title + ": " + (isChecked ? "ON" : "OFF"))
                        : ("Write failed for " + key));
            });
        });

        switchMap.put(key, sw);
        card.addView(row);
    }

    private Button makeActionButton(Context ctx, String label) {
        Button b = new Button(ctx);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(12.5f);
        b.setTextColor(colTextMain);
        b.setBackground(roundedBox(ctx, colInset, colBorder, 10));
        b.setPadding(dp(ctx, 10), dp(ctx, 9), dp(ctx, 10), dp(ctx, 9));
        return b;
    }

    private void refreshAllStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final Map<String, Boolean> vals = new LinkedHashMap<>();
            for (String key : SusLabsStore.ALL_KEYS) {
                vals.put(key, SusLabsStore.getFlag(c, key, true));
            }
            Activity act = getActivity();
            if (act == null) return;
            act.runOnUiThread(() -> {
                suppressListeners = true;
                for (Map.Entry<String, Boolean> e : vals.entrySet()) {
                    Switch sw = switchMap.get(e.getKey());
                    if (sw != null) sw.setChecked(Boolean.TRUE.equals(e.getValue()));
                }
                suppressListeners = false;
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

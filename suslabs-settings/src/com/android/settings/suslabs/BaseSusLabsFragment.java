package com.android.settings.suslabs;

import android.app.Activity;
import android.content.Context;
import android.os.Bundle;
import android.widget.Toast;

import androidx.preference.CheckBoxPreference;
import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceManager;
import androidx.preference.PreferenceScreen;

import com.android.settings.MiuiSettingsPreferenceFragment;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Base native MIUI / HyperOS Settings preference fragment.
 * Inherits stock MIUIX ActionBar, collapsing title, rounded cards, spring overscroll,
 * and native sliding switches without requiring any XML or resources.arsc edits.
 */
public abstract class BaseSusLabsFragment extends MiuiSettingsPreferenceFragment {

    protected ExecutorService executor;
    /** Application context captured at creation so queued writes still work after the fragment detaches. */
    protected Context appCtx;
    protected boolean suppressListeners = false;

    @Override
    public int getMetricsCategory() {
        return 0;
    }

    protected abstract String getPageTitle();

    protected abstract void buildScreen(Context ctx, PreferenceScreen screen);

    protected void refreshStates() {}

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (executor == null || executor.isShutdown()) {
            executor = Executors.newSingleThreadExecutor();
        }
        PreferenceManager pm = getPreferenceManager();
        Context ctx = (pm != null && pm.getContext() != null) ? pm.getContext() : getContext();
        if (ctx != null) {
            Context app = ctx.getApplicationContext();
            appCtx = (app != null) ? app : ctx;
        }
        if (pm != null && ctx != null) {
            PreferenceScreen screen = pm.createPreferenceScreen(ctx);
            buildScreen(ctx, screen);
            setPreferenceScreen(screen);
        }
    }

    @Override
    public void onResume() {
        super.onResume();
        Activity act = getActivity();
        if (act != null) {
            try {
                act.setTitle(getPageTitle());
            } catch (Throwable ignored) {
            }
        }
        refreshStates();
    }

    @Override
    public void onDestroy() {
        super.onDestroy();
        if (executor != null) {
            // shutdown(), not shutdownNow(): let already-queued setting writes finish.
            executor.shutdown();
            executor = null;
        }
    }

    protected PreferenceCategory addCategory(Context ctx, PreferenceScreen screen, String title) {
        PreferenceCategory cat = new PreferenceCategory(ctx);
        cat.setTitle(title);
        cat.setIconSpaceReserved(false);
        screen.addPreference(cat);
        return cat;
    }

    protected Preference addSubPage(Context ctx, PreferenceCategory cat, String title, String summary, String fragmentClass) {
        Preference p = new Preference(ctx);
        p.setTitle(title);
        p.setSummary(summary);
        p.setFragment(fragmentClass);
        p.setPersistent(false);
        p.setIconSpaceReserved(false);
        cat.addPreference(p);
        return p;
    }

    protected Preference addAction(Context ctx, PreferenceCategory cat, String title, String summary, final Runnable onClick) {
        Preference p = new Preference(ctx);
        p.setTitle(title);
        p.setSummary(summary);
        p.setPersistent(false);
        p.setIconSpaceReserved(false);
        p.setOnPreferenceClickListener(pref -> {
            onClick.run();
            return true;
        });
        cat.addPreference(p);
        return p;
    }

    protected interface BoolCallback {
        void onChanged(boolean enabled);
    }

    protected CheckBoxPreference addSwitch(Context ctx, PreferenceCategory cat, String title, String summary,
                                           boolean defaultVal, final BoolCallback cb) {
        CheckBoxPreference sw = new CheckBoxPreference(ctx);
        sw.setTitle(title);
        sw.setSummary(summary);
        sw.setPersistent(false);
        sw.setIconSpaceReserved(false);
        sw.setChecked(defaultVal);
        sw.setOnPreferenceChangeListener((pref, newValue) -> {
            if (suppressListeners) return true;
            boolean checked = Boolean.TRUE.equals(newValue);
            cb.onChanged(checked);
            return true;
        });
        cat.addPreference(sw);
        return sw;
    }

    protected void setSwitchCheckedQuietly(CheckBoxPreference sw, boolean checked) {
        if (sw != null && sw.isChecked() != checked) {
            sw.setChecked(checked);
        }
    }

    protected CheckBoxPreference addGlobalFlagSwitch(Context ctx, PreferenceCategory cat, final String key,
                                                     final String title, String summary,
                                                     boolean defaultVal, final boolean forceStopTarget) {
        boolean initialVal = SusLabsStore.getFlag(ctx, key, defaultVal);
        return addSwitch(ctx, cat, title, summary, initialVal, (checked) -> runAsync(() -> {
            Context c = appCtx;
            if (c == null) return;
            boolean ok = SusLabsStore.setFlag(c, key, checked);
            if (ok && forceStopTarget) {
                if (SusLabsStore.KEY_GPHOTOS.equals(key)) {
                    SusLabsStore.forceStopPackage(c, SusLabsStore.PKG_PHOTOS);
                    postToast("Google Photos " + (checked ? "enabled" : "disabled") + " • App restarted");
                } else if (SusLabsStore.KEY_120FPS.equals(key)) {
                    SusLabsStore.forceStopPackages(c, SusLabsStore.GAME_PACKAGES);
                    postToast("120FPS unlock " + (checked ? "enabled" : "disabled") + " • Games restarted");
                }
            }
            if (!ok) {
                postToast("Failed to save " + title);
            }
        }));
    }

    protected void runAsync(Runnable r) {
        if (executor != null && !executor.isShutdown()) {
            executor.execute(r);
        }
    }

    protected void runUi(Runnable r) {
        Activity act = getActivity();
        if (act != null) {
            act.runOnUiThread(r);
        }
    }

    protected void postToast(final String msg) {
        runUi(() -> {
            Activity act = getActivity();
            if (act != null) {
                Toast.makeText(act, msg, Toast.LENGTH_SHORT).show();
            }
        });
    }
}

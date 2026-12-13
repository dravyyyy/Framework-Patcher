package com.android.settings.suslabs;

import android.app.ActivityManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.provider.Settings;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.Method;

public final class SusLabsStore {
    public static final String KEY_GPHOTOS     = "suslabs_gphotos";
    public static final String KEY_120FPS      = "suslabs_120fps";
    public static final String KEY_ROOTHIDE    = "suslabs_roothide";
    public static final String KEY_FLAG_SECURE = "suslabs_flag_secure";
    public static final String KEY_COREPATCH   = "suslabs_corepatch";
    public static final String KEY_CN_NOTIF    = "suslabs_cn_notif";

    public static final String[] ALL_KEYS = {
        KEY_GPHOTOS, KEY_120FPS, KEY_ROOTHIDE,
        KEY_FLAG_SECURE, KEY_COREPATCH, KEY_CN_NOTIF
    };

    public static final String PKG_PHOTOS = "com.google.android.apps.photos";
    public static final String[] GMS_PACKAGES = {
        "com.google.android.gms",
        "com.google.android.gsf",
        "com.android.vending"
    };

    public static final String[] GAME_PACKAGES = {
        "com.ea.gp.fifamobile",
        "com.gameloft.android.ANMP.GloftA9HM",
        "com.madfingergames.legends",
        "com.pearlabyss.blackdesertm",
        "com.pearlabyss.blackdesertm.gl",
        "com.activision.callofduty.shooter",
        "com.garena.game.codm",
        "com.tencent.tmgp.kr.codm",
        "com.vng.codmvn",
        "com.pubg.imobile",
        "com.tencent.ig",
        "com.pubg.krmobile",
        "com.rekoo.pubgm",
        "com.tencent.tmgp.pubgmhd",
        "com.vng.pubgmobile",
        "com.netease.lztgglobal",
        "com.riotgames.league.wildrift",
        "com.riotgames.league.wildrifttw",
        "com.riotgames.league.wildriftvn",
        "com.riotgames.league.teamfighttactics",
        "com.riotgames.league.teamfighttacticstw",
        "com.riotgames.league.teamfighttacticsvn",
        "com.epicgames.fortnite",
        "com.epicgames.portal",
        "com.tencent.lolm",
        "com.supercell.clashofclans",
        "com.ea.gp.apexlegendsmobilefps",
        "com.levelinfinite.hotta.gp",
        "com.vng.mlbbvn",
        "com.levelinfinite.sgameGlobal",
        "com.tencent.tmgp.sgame",
        "com.dts.freefiremax",
        "com.dts.freefireth",
        "com.mobile.legends",
        "com.proximabeta.mf.uamo"
    };

    private SusLabsStore() {}

    // --- Core Settings.Global Flags ---

    public static boolean getFlag(Context ctx, String key, boolean defaultVal) {
        try {
            return Settings.Global.getInt(ctx.getContentResolver(), key, defaultVal ? 1 : 0) != 0;
        } catch (Throwable ignored) {
            return defaultVal;
        }
    }

    public static boolean setFlag(Context ctx, String key, boolean enabled) {
        try {
            return Settings.Global.putInt(ctx.getContentResolver(), key, enabled ? 1 : 0);
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean resetAllDefaults(Context ctx) {
        boolean allOk = true;
        for (String key : ALL_KEYS) {
            if (!setFlag(ctx, key, true)) {
                allOk = false;
            }
        }
        return allOk;
    }

    // --- Integrity & Telemetry ---

    public static String getSystemProp(String key, String def) {
        try {
            Class<?> sp = Class.forName("android.os.SystemProperties");
            Method m = sp.getMethod("get", String.class, String.class);
            String val = (String) m.invoke(null, key, def);
            return (val == null || val.isEmpty()) ? def : val;
        } catch (Throwable ignored) {
            return def;
        }
    }

    public static String getIntegritySummary() {
        String vb = getSystemProp("ro.boot.verifiedbootstate", "unknown");
        String ds = getSystemProp("ro.boot.vbmeta.device_state", "unknown");
        String tags = Build.TAGS != null ? Build.TAGS : "unknown";
        String se = runOptionalSuOutput("getenforce 2>/dev/null");
        if (se == null || se.isEmpty()) se = "n/a";
        return "Boot: " + vb + "  •  VBMeta: " + ds + "  •  SE: " + se + "  •  " + tags;
    }

    public static String checkTrickyStoreStatus() {
        String out = runOptionalSuOutput(
            "KB=0; TG=0; " +
            "[ -s /data/adb/tricky_store/keybox.xml ] && KB=1; " +
            "[ -s /data/adb/tricky_store/target.txt ] && TG=$(wc -l < /data/adb/tricky_store/target.txt | tr -d ' '); " +
            "echo \"keybox=$KB targets=$TG\""
        );
        if (out == null || out.isEmpty()) {
            return "su required to inspect /data/adb/tricky_store";
        }
        if (out.contains("keybox=1")) {
            return "Tricky Store OK (" + out + ")";
        }
        return "No keybox.xml found (" + out + ")";
    }

    public static boolean clearPlayIntegrityCaches() {
        String cmd =
            "rm -rf /data/user/0/com.android.vending/cache/* " +
            "/data/user/0/com.google.android.gms/cache/* " +
            "/data/user/0/com.google.android.gms/app_dg_cache/* >/dev/null 2>&1; " +
            "am force-stop com.android.vending >/dev/null 2>&1; " +
            "am force-stop com.google.android.gms >/dev/null 2>&1; exit 0";
        return runOptionalSu(cmd);
    }

    public static boolean applyNativeResetprop() {
        String cmd =
            "RP=\"\"; " +
            "for C in /data/adb/ksu/bin/resetprop /data/adb/ap/bin/resetprop $(command -v resetprop 2>/dev/null); do " +
            "  [ -x \"$C\" ] && RP=\"$C\" && break; " +
            "done; " +
            "[ -z \"$RP\" ] && exit 1; " +
            "$RP -n ro.boot.verifiedbootstate green >/dev/null 2>&1; " +
            "$RP -n ro.boot.vbmeta.device_state locked >/dev/null 2>&1; " +
            "$RP -n ro.boot.veritymode enforcing >/dev/null 2>&1; " +
            "$RP -n ro.boot.flash.locked 1 >/dev/null 2>&1; " +
            "$RP -n ro.secureboot.lockstate locked >/dev/null 2>&1; " +
            "$RP -n ro.boot.lockstate locked >/dev/null 2>&1; " +
            "$RP -n ro.debuggable 0 >/dev/null 2>&1; " +
            "$RP -n ro.secure 1 >/dev/null 2>&1; " +
            "$RP -n ro.adb.secure 1 >/dev/null 2>&1; " +
            "$RP -n sys.oem_unlock_allowed 0 >/dev/null 2>&1; " +
            "$RP -n ro.oem_unlock_supported 0 >/dev/null 2>&1; " +
            "exit 0";
        return runOptionalSu(cmd);
    }

    // --- Performance Controls ---

    public static boolean isPerformanceModeOn(Context ctx) {
        try {
            return Settings.System.getInt(ctx.getContentResolver(), "POWER_PERFORMANCE_MODE_OPEN", 0) == 1;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setPerformanceMode(Context ctx, boolean on) {
        boolean ok = false;
        try {
            ok = Settings.System.putInt(ctx.getContentResolver(), "POWER_PERFORMANCE_MODE_OPEN", on ? 1 : 0);
            Settings.System.putInt(ctx.getContentResolver(), "speed_mode", on ? 1 : 0);
        } catch (Throwable ignored) {
        }
        return ok;
    }

    public static boolean isPhantomKillerDisabled(Context ctx) {
        try {
            String v = Settings.Global.getString(ctx.getContentResolver(), "settings_enable_monitor_phantom_procs");
            return "false".equalsIgnoreCase(v);
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setPhantomKillerDisabled(Context ctx, boolean disabled) {
        boolean ok = false;
        try {
            ok = Settings.Global.putString(ctx.getContentResolver(),
                    "settings_enable_monitor_phantom_procs", disabled ? "false" : "true");
        } catch (Throwable ignored) {
        }
        if (disabled) {
            runOptionalSu("device_config set_sync_disabled_for_tests persistent >/dev/null 2>&1; " +
                    "device_config put activity_manager max_phantom_processes 2147483647 >/dev/null 2>&1");
        } else {
            runOptionalSu("device_config put activity_manager max_phantom_processes 32 >/dev/null 2>&1");
        }
        return ok;
    }

    public static boolean isFastAnimationsEnabled(Context ctx) {
        try {
            float s = Settings.Global.getFloat(ctx.getContentResolver(), Settings.Global.ANIMATOR_DURATION_SCALE, 1.0f);
            return s > 0f && s <= 0.6f;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setFastAnimations(Context ctx, boolean fast) {
        float scale = fast ? 0.5f : 1.0f;
        try {
            boolean a = Settings.Global.putFloat(ctx.getContentResolver(), Settings.Global.WINDOW_ANIMATION_SCALE, scale);
            boolean b = Settings.Global.putFloat(ctx.getContentResolver(), Settings.Global.TRANSITION_ANIMATION_SCALE, scale);
            boolean c = Settings.Global.putFloat(ctx.getContentResolver(), Settings.Global.ANIMATOR_DURATION_SCALE, scale);
            return a && b && c;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean isMiuiOptDisabled(Context ctx) {
        try {
            return Settings.Secure.getInt(ctx.getContentResolver(), "miui_optimization", 1) == 0;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setMiuiOptDisabled(Context ctx, boolean disabled) {
        boolean ok = false;
        try {
            ok = Settings.Secure.putInt(ctx.getContentResolver(), "miui_optimization", disabled ? 0 : 1);
        } catch (Throwable ignored) {
        }
        runOptionalSu("setprop persist.sys.miui_optimization " + (disabled ? "false" : "true") + " >/dev/null 2>&1");
        return ok;
    }

    public static boolean dropRamCaches() {
        return runOptionalSu("sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null; exit 0");
    }

    public static boolean triggerBgDexopt() {
        return runOptionalSu("cmd package bg-dexopt-job >/dev/null 2>&1 &");
    }

    // --- Display Controls ---

    public static int getRefreshRateHz(Context ctx) {
        try {
            float min = Settings.System.getFloat(ctx.getContentResolver(), "min_refresh_rate", 0f);
            float peak = Settings.System.getFloat(ctx.getContentResolver(), "peak_refresh_rate", 0f);
            if (min >= 140f) return 144;
            if (min >= 115f) return 120;
            if (peak > 0f && peak <= 62f) return 60;
        } catch (Throwable ignored) {
        }
        return 0; // Auto / dynamic
    }

    public static boolean setRefreshRateHz(Context ctx, int hz) {
        boolean ok = false;
        try {
            if (hz <= 0) {
                Settings.System.putFloat(ctx.getContentResolver(), "min_refresh_rate", 60f);
                Settings.System.putFloat(ctx.getContentResolver(), "peak_refresh_rate", 144f);
                Settings.Secure.putInt(ctx.getContentResolver(), "user_refresh_rate", 120);
                ok = true;
            } else {
                Settings.System.putFloat(ctx.getContentResolver(), "min_refresh_rate", (float) hz);
                Settings.System.putFloat(ctx.getContentResolver(), "peak_refresh_rate", (float) hz);
                Settings.Secure.putInt(ctx.getContentResolver(), "user_refresh_rate", hz);
                Settings.System.putInt(ctx.getContentResolver(), "miui_refresh_rate", hz);
                ok = true;
            }
        } catch (Throwable ignored) {
        }
        return ok;
    }

    public static boolean isWindowBlurEnabled(Context ctx) {
        try {
            return Settings.Global.getInt(ctx.getContentResolver(), "disable_window_blurs", 0) == 0;
        } catch (Throwable ignored) {
            return true;
        }
    }

    public static boolean setWindowBlurEnabled(Context ctx, boolean enabled) {
        try {
            return Settings.Global.putInt(ctx.getContentResolver(), "disable_window_blurs", enabled ? 0 : 1);
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setShowRefreshRateOverlay(boolean show) {
        return runOptionalSu("service call SurfaceFlinger 1034 i32 " + (show ? "1" : "0") + " >/dev/null 2>&1");
    }

    public static boolean setDisableHwOverlays(boolean disable) {
        return runOptionalSu("service call SurfaceFlinger 1008 i32 " + (disable ? "1" : "0") + " >/dev/null 2>&1");
    }

    // --- Network & Privacy ---

    public static boolean isAdGuardDnsEnabled(Context ctx) {
        try {
            String mode = Settings.Global.getString(ctx.getContentResolver(), "private_dns_mode");
            String host = Settings.Global.getString(ctx.getContentResolver(), "private_dns_specifier");
            return "hostname".equals(mode) && host != null && host.contains("adguard");
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setAdGuardDns(Context ctx, boolean enabled) {
        try {
            if (enabled) {
                boolean a = Settings.Global.putString(ctx.getContentResolver(), "private_dns_mode", "hostname");
                boolean b = Settings.Global.putString(ctx.getContentResolver(), "private_dns_specifier", "dns.adguard-dns.com");
                return a && b;
            } else {
                return Settings.Global.putString(ctx.getContentResolver(), "private_dns_mode", "opportunistic");
            }
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean isMiuiAdsDisabled(Context ctx) {
        try {
            return Settings.Global.getInt(ctx.getContentResolver(), "personalized_ad_enabled", 1) == 0;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setMiuiAdsDisabled(Context ctx, boolean disabled) {
        boolean ok = false;
        try {
            ok = Settings.Global.putInt(ctx.getContentResolver(), "personalized_ad_enabled", disabled ? 0 : 1);
            Settings.Global.putInt(ctx.getContentResolver(), "miui_ad_enabled", disabled ? 0 : 1);
            Settings.Secure.putInt(ctx.getContentResolver(), "upload_log_pref", disabled ? 0 : 1);
        } catch (Throwable ignored) {
        }
        return ok;
    }

    public static boolean openRadioInfo(Context ctx) {
        String[][] targets = {
            {"com.android.phone", "com.android.phone.settings.RadioInfo"},
            {"com.android.settings", "com.android.settings.RadioInfo"}
        };
        for (String[] t : targets) {
            try {
                Intent i = new Intent(Intent.ACTION_MAIN);
                i.setComponent(new ComponentName(t[0], t[1]));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(i);
                return true;
            } catch (Throwable ignored) {
            }
        }
        return false;
    }

    // --- Package & System Actions ---

    public static boolean forceStopPackage(Context ctx, String pkg) {
        try {
            ActivityManager am = (ActivityManager) ctx.getSystemService(Context.ACTIVITY_SERVICE);
            if (am != null) {
                Method m = ActivityManager.class.getMethod("forceStopPackage", String.class);
                m.invoke(am, pkg);
                return true;
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    public static boolean forceStopPackages(Context ctx, String[] pkgs) {
        try {
            ActivityManager am = (ActivityManager) ctx.getSystemService(Context.ACTIVITY_SERVICE);
            if (am != null) {
                Method m = ActivityManager.class.getMethod("forceStopPackage", String.class);
                for (String pkg : pkgs) {
                    try {
                        m.invoke(am, pkg);
                    } catch (Throwable ignored) {
                    }
                }
                return true;
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    public static boolean trimCaches() {
        return runOptionalSu("pm trim-caches 999G >/dev/null 2>&1; sync");
    }

    public static boolean restartSystemUi() {
        return runOptionalSu("pkill -f com.android.systemui >/dev/null 2>&1");
    }

    public static boolean rebootDevice(String mode) {
        if ("recovery".equals(mode)) {
            return runOptionalSu("svc power reboot recovery || reboot recovery");
        } else if ("bootloader".equals(mode)) {
            return runOptionalSu("svc power reboot bootloader || reboot bootloader");
        }
        return runOptionalSu("svc power reboot || reboot");
    }

    public static boolean applyCnKeepAlive(Context ctx) {
        boolean anyOk = false;
        try {
            String cur = Settings.System.getString(ctx.getContentResolver(), "MILLET_NO_RESTRICT_APP");
            String base = (cur == null || "null".equals(cur)) ? "" : cur;
            StringBuilder updated = new StringBuilder(base);
            for (String pkg : GMS_PACKAGES) {
                if (!("," + updated + ",").contains("," + pkg + ",")) {
                    if (updated.length() > 0) updated.append(',');
                    updated.append(pkg);
                }
            }
            if (Settings.System.putString(ctx.getContentResolver(), "MILLET_NO_RESTRICT_APP", updated.toString())) {
                anyOk = true;
            }
        } catch (Throwable ignored) {
        }

        String cmd =
            "device_config put activity_manager greezer_gms_limit false >/dev/null 2>&1; " +
            "dumpsys greezer IM GMS disable >/dev/null 2>&1; " +
            "for pkg in com.google.android.gms com.google.android.gsf com.android.vending; do " +
            "  dumpsys deviceidle whitelist \"+$pkg\" >/dev/null 2>&1; " +
            "  am set-standby-bucket \"$pkg\" active >/dev/null 2>&1; " +
            "  cmd appops set \"$pkg\" 10008 allow >/dev/null 2>&1; " +
            "  cmd appops set \"$pkg\" 10053 allow >/dev/null 2>&1; " +
            "  cmd appops set \"$pkg\" RUN_IN_BACKGROUND allow >/dev/null 2>&1; " +
            "  cmd appops set \"$pkg\" RUN_ANY_IN_BACKGROUND allow >/dev/null 2>&1; " +
            "  dumpsys greezer LM add \"$pkg\" >/dev/null 2>&1; " +
            "done; " +
            "am broadcast -a com.google.android.intent.action.GCM_RECONNECT -p com.google.android.gms >/dev/null 2>&1; " +
            "am broadcast -a com.google.android.intent.action.MCS_HEARTBEAT -p com.google.android.gms >/dev/null 2>&1";
        if (runOptionalSu(cmd)) {
            anyOk = true;
        }
        return anyOk;
    }

    private static boolean runOptionalSu(String command) {
        Process proc = null;
        try {
            proc = new ProcessBuilder("su", "-c", command).redirectErrorStream(true).start();
            return proc.waitFor() == 0;
        } catch (Throwable ignored) {
            return false;
        } finally {
            if (proc != null) {
                try { proc.destroy(); } catch (Throwable ignored) {}
            }
        }
    }

    private static String runOptionalSuOutput(String command) {
        Process proc = null;
        try {
            proc = new ProcessBuilder("su", "-c", command).redirectErrorStream(true).start();
            BufferedReader br = new BufferedReader(new InputStreamReader(proc.getInputStream()));
            String line = br.readLine();
            proc.waitFor();
            return line != null ? line.trim() : "";
        } catch (Throwable ignored) {
            return "";
        } finally {
            if (proc != null) {
                try { proc.destroy(); } catch (Throwable ignored) {}
            }
        }
    }
}

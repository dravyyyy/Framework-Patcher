package com.android.settings.suslabs;

import android.app.ActivityManager;
import android.content.Context;
import android.os.Build;
import android.provider.Settings;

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
        return "Boot: " + vb + "  •  VBMeta: " + ds + "  •  " + tags;
    }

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
            "$RP -n ro.debuggable 0 >/dev/null 2>&1; " +
            "$RP -n ro.secure 1 >/dev/null 2>&1; " +
            "$RP -n ro.adb.secure 1 >/dev/null 2>&1; " +
            "$RP -n sys.oem_unlock_allowed 0 >/dev/null 2>&1; " +
            "exit 0";
        return runOptionalSu(cmd);
    }

    public static boolean restartSystemUi() {
        return runOptionalSu("pkill -f com.android.systemui >/dev/null 2>&1");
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
}

package com.android.settings.suslabs;

import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.os.Build;
import android.provider.Settings;

import java.io.File;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/**
 * SusLabsStore v1.0.1 — Clean, 100% Rootless (Native uid=1000 System APIs Only).
 * Powers Root Hiding, Device Spoof (Photos/120FPS), and System hooks.
 * Play Integrity / PIF / Keybox is cleanly delegated to FrameworksForge/FrameworkForgePatcher.
 */
public final class SusLabsStore {
    public static final String KEY_GPHOTOS     = "suslabs_gphotos";
    public static final String KEY_120FPS      = "suslabs_120fps";
    public static final String KEY_ROOTHIDE    = "suslabs_roothide";
    public static final String KEY_FLAG_SECURE = "suslabs_flag_secure";
    public static final String KEY_COREPATCH   = "suslabs_corepatch";
    public static final String KEY_CN_NOTIF    = "suslabs_cn_notif";
    public static final String KEY_HIDDEN_APPS = "suslabs_hidden_apps";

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

    public static boolean isHyperOs() {
        String hos = getSystemProp("ro.mi.os.version.name", "");
        if (!hos.isEmpty()) return true;
        String hosCode = getSystemProp("ro.mi.os.version.code", "");
        return !hosCode.isEmpty();
    }

    public static String getOsDisplayName() {
        String hos = getSystemProp("ro.mi.os.version.name", "");
        if (!hos.isEmpty()) {
            return "HyperOS " + hos.replace("OS", "").trim() + "  •  Android " + Build.VERSION.RELEASE;
        }
        String miui = getSystemProp("ro.miui.ui.version.name", "");
        if (!miui.isEmpty()) {
            return "MIUI " + miui.replace("V", "").trim() + "  •  Android " + Build.VERSION.RELEASE;
        }
        return "Android " + Build.VERSION.RELEASE + " (API " + Build.VERSION.SDK_INT + ")";
    }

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

    public static String getHooksStatusSummary(Context ctx) {
        boolean rh = getFlag(ctx, KEY_ROOTHIDE, true);
        boolean cp = getFlag(ctx, KEY_COREPATCH, true);
        boolean fs = getFlag(ctx, KEY_FLAG_SECURE, true);
        boolean cn = getFlag(ctx, KEY_CN_NOTIF, true);
        return "RootHide: " + (rh ? "ON" : "OFF")
                + "  •  CorePatch: " + (cp ? "ON" : "OFF")
                + "  •  Secure: " + (fs ? "OFF" : "ON")
                + "  •  CN: " + (cn ? "ON" : "OFF");
    }

    public static String getFfpStatusSummary() {
        String[] paths = {
            "/system/lib64/libnativespoof.so",
            "/system_ext/lib64/libnativespoof.so",
            "/system/lib/libnativespoof.so",
            "/system_ext/lib/libnativespoof.so"
        };
        for (String p : paths) {
            try {
                File f = new File(p);
                if (f.exists() && f.length() > 1024) {
                    return "Native libnativespoof.so installed • Powered by FrameworksForge";
                }
            } catch (Throwable ignored) {
            }
        }
        return "Managed by FrameworksForge/FrameworkForgePatcher";
    }

    public static Set<String> getCustomHiddenApps(Context ctx) {
        Set<String> set = new LinkedHashSet<>();
        try {
            String raw = Settings.Global.getString(ctx.getContentResolver(), KEY_HIDDEN_APPS);
            if (raw != null && !raw.isEmpty()) {
                for (String part : raw.split(",")) {
                    String p = part.trim();
                    if (!p.isEmpty()) set.add(p);
                }
            }
        } catch (Throwable ignored) {
        }
        return set;
    }

    public static boolean setCustomHiddenApp(Context ctx, String pkg, boolean hidden) {
        if (pkg == null || pkg.trim().isEmpty()) return false;
        Set<String> set = getCustomHiddenApps(ctx);
        if (hidden) {
            set.add(pkg.trim());
        } else {
            set.remove(pkg.trim());
        }
        StringBuilder sb = new StringBuilder();
        for (String p : set) {
            if (sb.length() > 0) sb.append(',');
            sb.append(p);
        }
        try {
            return Settings.Global.putString(ctx.getContentResolver(), KEY_HIDDEN_APPS, sb.toString());
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean clearCustomHiddenApps(Context ctx) {
        try {
            return Settings.Global.putString(ctx.getContentResolver(), KEY_HIDDEN_APPS, "");
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static List<String[]> getInstalledUserApps(Context ctx) {
        List<String[]> list = new ArrayList<>();
        try {
            PackageManager pm = ctx.getPackageManager();
            List<ApplicationInfo> apps = pm.getInstalledApplications(0);
            for (ApplicationInfo ai : apps) {
                if (ai == null || ai.packageName == null) continue;
                boolean isSystem = (ai.flags & ApplicationInfo.FLAG_SYSTEM) != 0;
                if (isSystem) continue;
                CharSequence lbl = pm.getApplicationLabel(ai);
                String name = (lbl != null && lbl.length() > 0) ? lbl.toString() : ai.packageName;
                list.add(new String[]{name, ai.packageName});
            }
            Collections.sort(list, (a, b) -> a[0].compareToIgnoreCase(b[0]));
        } catch (Throwable ignored) {
        }
        return list;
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
                boolean anyOk = false;
                for (String pkg : pkgs) {
                    try {
                        m.invoke(am, pkg);
                        anyOk = true;
                    } catch (Throwable ignored) {
                    }
                }
                return anyOk;
            }
        } catch (Throwable ignored) {
        }
        return false;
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

        try {
            Intent r1 = new Intent("com.google.android.intent.action.GCM_RECONNECT");
            r1.setPackage("com.google.android.gms");
            ctx.sendBroadcast(r1);
            Intent r2 = new Intent("com.google.android.intent.action.MCS_HEARTBEAT");
            r2.setPackage("com.google.android.gms");
            ctx.sendBroadcast(r2);
            anyOk = true;
        } catch (Throwable ignored) {
        }
        return anyOk;
    }
}

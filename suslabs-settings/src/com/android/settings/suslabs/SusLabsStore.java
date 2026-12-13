package com.android.settings.suslabs;

import android.app.ActivityManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import android.os.Build;
import android.os.IBinder;
import android.os.Parcel;
import android.os.PowerManager;
import android.provider.Settings;

import java.lang.reflect.Method;

/**
 * SusLabsStore v3.0 — 100% Rootless (Native uid=1000 System APIs Only).
 * Never invokes 'su' — works identically for manual ROM installations and
 * KernelSU / Magisk / APatch module users without triggering root prompts.
 */
public final class SusLabsStore {
    public static final String KEY_GPHOTOS     = "suslabs_gphotos";
    public static final String KEY_120FPS      = "suslabs_120fps";
    public static final String KEY_ROOTHIDE    = "suslabs_roothide";
    public static final String KEY_FLAG_SECURE = "suslabs_flag_secure";
    public static final String KEY_COREPATCH   = "suslabs_corepatch";
    public static final String KEY_CN_NOTIF    = "suslabs_cn_notif";
    public static final String KEY_HIDDEN_APPS = "suslabs_hidden_apps";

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

    // --- OS Detection (MIUI vs HyperOS) ---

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

    // --- Status Tiles & Telemetry (Pure System APIs) ---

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

    public static boolean setSystemProp(String key, String val) {
        try {
            Class<?> sp = Class.forName("android.os.SystemProperties");
            Method m = sp.getMethod("set", String.class, String.class);
            m.invoke(null, key, val);
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static String getSeLinuxMode() {
        try {
            Class<?> se = Class.forName("android.os.SELinux");
            Method isEnf = se.getMethod("isSELinuxEnforced");
            boolean enforced = Boolean.TRUE.equals(isEnf.invoke(null));
            return enforced ? "Enforcing" : "Permissive";
        } catch (Throwable ignored) {
            return "Unknown";
        }
    }

    public static String getIntegritySummary() {
        String vb = getSystemProp("ro.boot.verifiedbootstate", "unknown");
        String ds = getSystemProp("ro.boot.vbmeta.device_state", "unknown");
        String tags = Build.TAGS != null ? Build.TAGS : "unknown";
        return "Boot: " + vb + "  •  VBMeta: " + ds + "  •  SE: " + getSeLinuxMode() + "  •  " + tags;
    }

    public static String getHooksStatusSummary(Context ctx) {
        boolean rh = getFlag(ctx, KEY_ROOTHIDE, true);
        boolean cp = getFlag(ctx, KEY_COREPATCH, true);
        boolean fs = getFlag(ctx, KEY_FLAG_SECURE, true);
        boolean gp = getFlag(ctx, KEY_GPHOTOS, true);
        boolean fps = getFlag(ctx, KEY_120FPS, true);
        return "RootHide: " + (rh ? "ON" : "OFF")
                + "  •  CorePatch: " + (cp ? "ON" : "OFF")
                + "  •  Secure: " + (fs ? "OFF" : "ON")
                + "  •  Photos: " + (gp ? "ON" : "OFF")
                + "  •  120FPS: " + (fps ? "ON" : "OFF");
    }

    public static String getDisplayPerfSummary(Context ctx) {
        int hz = getRefreshRateHz(ctx);
        String hzStr = (hz == 0) ? "Auto" : (hz + "Hz");
        String anim = isFastAnimationsEnabled(ctx) ? "0.5x" : "1.0x";
        String perf = isPerformanceModeOn(ctx) ? "High" : "Balanced";
        String dns = isAdGuardDnsEnabled(ctx) ? "AdGuard" : "Auto";
        return "Rate: " + hzStr + "  •  Anim: " + anim + "  •  Perf: " + perf + "  •  DNS: " + dns;
    }


    // --- Custom Hidden Apps (Zero Root — Stored in Settings.Global, read by RootHideUtils) ---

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

    // --- Integrity Actions (Pure uid=1000) ---

    public static boolean clearPlayIntegrityCaches(Context ctx) {
        boolean anyOk = false;
        try {
            PackageManager pm = ctx.getPackageManager();
            Class<?> observerCls = Class.forName("android.content.pm.IPackageDataObserver");
            Method delCache = pm.getClass().getMethod("deleteApplicationCacheFiles", String.class, observerCls);
            for (String pkg : GMS_PACKAGES) {
                try {
                    delCache.invoke(pm, pkg, null);
                    anyOk = true;
                } catch (Throwable ignored) {
                }
            }
        } catch (Throwable ignored) {
        }
        if (forceStopPackages(ctx, GMS_PACKAGES)) {
            anyOk = true;
        }
        return anyOk;
    }

    // --- Performance Controls (Pure uid=1000) ---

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
        try {
            return Settings.Global.putString(ctx.getContentResolver(),
                    "settings_enable_monitor_phantom_procs", disabled ? "false" : "true");
        } catch (Throwable ignored) {
            return false;
        }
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
        if (setSystemProp("persist.sys.miui_optimization", disabled ? "false" : "true")) {
            ok = true;
        }
        return ok;
    }

    // --- Display Controls (Pure SurfaceFlinger Binder + Settings) ---

    public static int getRefreshRateHz(Context ctx) {
        try {
            float min = Settings.System.getFloat(ctx.getContentResolver(), "min_refresh_rate", 0f);
            float peak = Settings.System.getFloat(ctx.getContentResolver(), "peak_refresh_rate", 0f);
            if (min >= 140f) return 144;
            if (min >= 115f) return 120;
            if (peak > 0f && peak <= 62f) return 60;
        } catch (Throwable ignored) {
        }
        return 0;
    }

    public static boolean setRefreshRateHz(Context ctx, int hz) {
        try {
            if (hz <= 0) {
                Settings.System.putFloat(ctx.getContentResolver(), "min_refresh_rate", 60f);
                Settings.System.putFloat(ctx.getContentResolver(), "peak_refresh_rate", 144f);
                Settings.Secure.putInt(ctx.getContentResolver(), "user_refresh_rate", 120);
                return true;
            } else {
                Settings.System.putFloat(ctx.getContentResolver(), "min_refresh_rate", (float) hz);
                Settings.System.putFloat(ctx.getContentResolver(), "peak_refresh_rate", (float) hz);
                Settings.Secure.putInt(ctx.getContentResolver(), "user_refresh_rate", hz);
                Settings.System.putInt(ctx.getContentResolver(), "miui_refresh_rate", hz);
                return true;
            }
        } catch (Throwable ignored) {
            return false;
        }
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

    private static boolean transactSurfaceFlinger(int code, int value) {
        Parcel data = null;
        try {
            Class<?> sm = Class.forName("android.os.ServiceManager");
            Method getSvc = sm.getMethod("getService", String.class);
            IBinder flinger = (IBinder) getSvc.invoke(null, "SurfaceFlinger");
            if (flinger != null) {
                data = Parcel.obtain();
                data.writeInterfaceToken("android.ui.ISurfaceComposer");
                data.writeInt(value);
                flinger.transact(code, data, null, 0);
                return true;
            }
        } catch (Throwable ignored) {
        } finally {
            if (data != null) {
                try { data.recycle(); } catch (Throwable ignored) {}
            }
        }
        return false;
    }

    public static boolean setShowRefreshRateOverlay(boolean show) {
        return transactSurfaceFlinger(1034, show ? 1 : 0);
    }

    public static boolean setDisableHwOverlays(boolean disable) {
        return transactSurfaceFlinger(1008, disable ? 1 : 0);
    }

    // --- Network & Privacy (Pure uid=1000) ---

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

    // --- Package & System Actions (Pure uid=1000) ---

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

    public static boolean trimCaches(Context ctx) {
        try {
            PackageManager pm = ctx.getPackageManager();
            Class<?> observerCls = Class.forName("android.content.pm.IPackageDataObserver");
            Method freeM = pm.getClass().getMethod("freeStorageAndNotify", long.class, observerCls);
            freeM.invoke(pm, Long.MAX_VALUE / 2L, null);
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean restartSystemUi(Context ctx) {
        return forceStopPackage(ctx, "com.android.systemui");
    }

    public static boolean rebootDevice(Context ctx, String mode) {
        try {
            PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
            if (pm != null) {
                if ("recovery".equals(mode)) {
                    pm.reboot("recovery");
                } else if ("bootloader".equals(mode)) {
                    pm.reboot("bootloader");
                } else {
                    pm.reboot(null);
                }
                return true;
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

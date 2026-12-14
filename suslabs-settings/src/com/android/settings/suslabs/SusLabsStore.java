package com.android.settings.suslabs;

import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.os.Build;
import android.provider.Settings;
import android.util.Xml;

import org.json.JSONObject;
import org.xmlpull.v1.XmlPullParser;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.io.StringReader;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * SusLabsStore v3.4 — Minimal, 100% Rootless (Native uid=1000 System APIs Only).
 * Powers Keybox Attestation, Pixel PIF Presets, Custom PIF, Root Hiding, Spoof & System hooks.
 */
public final class SusLabsStore {
    public static final String KEY_GPHOTOS         = "suslabs_gphotos";
    public static final String KEY_120FPS          = "suslabs_120fps";
    public static final String KEY_ROOTHIDE        = "suslabs_roothide";
    public static final String KEY_FLAG_SECURE     = "suslabs_flag_secure";
    public static final String KEY_COREPATCH       = "suslabs_corepatch";
    public static final String KEY_CN_NOTIF        = "suslabs_cn_notif";
    public static final String KEY_HIDDEN_APPS     = "suslabs_hidden_apps";

    public static final String KEY_PIF_ENABLED     = "suslabs_pif_enabled";
    public static final String KEY_PIF_PROVIDER    = "suslabs_pif_provider";
    public static final String KEY_PIF_VENDING     = "suslabs_pif_vending";
    public static final String KEY_PIF_VENDING_SDK = "suslabs_pif_vending_sdk";
    public static final String KEY_PIF_JSON        = "suslabs_pif_json";
    public static final String KEY_KEYBOX_ENABLED  = "suslabs_keybox_enabled";
    public static final String KEY_KEYBOX_XML      = "suslabs_keybox_xml";

    public static final String PKG_PHOTOS = "com.google.android.apps.photos";
    public static final String[] GMS_PACKAGES = {
        "com.google.android.gms",
        "com.google.android.gsf",
        "com.android.vending"
    };

    // Built-in Pixel Device PIF Presets:
    // { Model, Device, Product, Fingerprint, SecurityPatch, FirstApiLevel, LabelNote }
    public static final String[][] PIXEL_PIF_PRESETS = {
        {
            "Pixel 10 Pro XL", "mustang", "mustang_beta",
            "google/mustang_beta/mustang:CANARY/ZP11.260821.010/16290768:user/release-keys",
            "2026-09-05", "36", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel 10 Pro", "blazer", "blazer_beta",
            "google/blazer_beta/blazer:CANARY/ZP11.260821.010/16290768:user/release-keys",
            "2026-09-05", "36", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel 10", "frankel", "frankel_beta",
            "google/frankel_beta/frankel:CANARY/ZP11.260821.010/16290768:user/release-keys",
            "2026-09-05", "36", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel 10a", "stallion", "stallion_beta",
            "google/stallion_beta/stallion:CANARY/ZP11.260220.007/14993212:user/release-keys",
            "2026-03-05", "36", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel 9 Pro XL", "komodo", "komodo_beta",
            "google/komodo_beta/komodo:CANARY/ZP11.260821.010/16290768:user/release-keys",
            "2026-09-05", "34", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel 9 Pro Fold", "comet", "comet_beta",
            "google/comet_beta/comet:16/BP41.250822.010/14082742:user/release-keys",
            "2025-09-05", "34", "Beta BP41 • Keybox / Legacy"
        },
        {
            "Pixel 9a", "tegu", "tegu_beta",
            "google/tegu_beta/tegu:CANARY/ZP11.260821.010/16290768:user/release-keys",
            "2026-09-05", "32", "Canary ZP11 • First API 32"
        },
        {
            "Pixel 9", "tokay", "tokay_beta",
            "google/tokay_beta/tokay:CANARY/ZP11.260821.010/16290768:user/release-keys",
            "2026-09-05", "34", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel 8 Pro", "husky", "husky_beta",
            "google/husky_beta/husky:CANARY/ZP11.260821.010/16290768:user/release-keys",
            "2026-09-05", "34", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel 8a", "akita", "akita_beta",
            "google/akita_beta/akita:CANARY/ZP11.260821.010/16290768:user/release-keys",
            "2026-09-05", "34", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel Fold", "felix", "felix_beta",
            "google/felix_beta/felix:CANARY/DP11.261016.003/16540000:user/release-keys",
            "2026-10-05", "33", "Canary DP11 • Latest 2026-10"
        },
        {
            "Pixel 7a", "lynx", "lynx_beta",
            "google/lynx_beta/lynx:CANARY/ZP11.260220.007/14993212:user/release-keys",
            "2026-03-05", "33", "Canary ZP11 • Best with Keybox"
        },
        {
            "Pixel 6 Pro", "raven", "raven_beta",
            "google/raven_beta/raven:16/BP41.250916.015/14394155:user/release-keys",
            "2025-10-05", "31", "Beta BP41 • A12 First API 31"
        },
        {
            "Pixel 6", "oriole", "oriole_beta",
            "google/oriole_beta/oriole:16/BP41.250725.006/13939570:user/release-keys",
            "2025-08-05", "31", "Beta BP41 • A12 First API 31"
        }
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
        boolean kb = hasKeyboxLoaded(ctx) && getFlag(ctx, KEY_KEYBOX_ENABLED, true);
        boolean pif = getFlag(ctx, KEY_PIF_ENABLED, true);
        boolean rh = getFlag(ctx, KEY_ROOTHIDE, true);
        boolean cp = getFlag(ctx, KEY_COREPATCH, true);
        boolean fs = getFlag(ctx, KEY_FLAG_SECURE, true);
        return "Keybox: " + (kb ? "ACTIVE" : "NONE")
                + "  •  PIF: " + (pif ? "ON" : "OFF")
                + "  •  RootHide: " + (rh ? "ON" : "OFF")
                + "  •  CorePatch: " + (cp ? "ON" : "OFF")
                + "  •  Secure: " + (fs ? "OFF" : "ON");
    }

    public static boolean hasKeyboxLoaded(Context ctx) {
        try {
            String raw = Settings.Global.getString(ctx.getContentResolver(), KEY_KEYBOX_XML);
            return raw != null && raw.trim().length() >= 32;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static int[] inspectKeyboxXml(String rawXml) {
        try {
            if (rawXml == null) return null;
            String clean = rawXml.trim();
            if (clean.startsWith("\uFEFF")) clean = clean.substring(1).trim();
            if (clean.length() < 32) return null;

            XmlPullParser p = Xml.newPullParser();
            p.setInput(new StringReader(clean));
            String curAlg = null;
            int ecCerts = 0, rsaCerts = 0, ecPriv = 0, rsaPriv = 0;

            int ev = p.getEventType();
            while (ev != XmlPullParser.END_DOCUMENT) {
                if (ev == XmlPullParser.START_TAG) {
                    String tag = p.getName();
                    if ("Key".equalsIgnoreCase(tag)) {
                        String a = p.getAttributeValue(null, "algorithm");
                        if (a != null) {
                            String low = a.toLowerCase(Locale.ROOT);
                            if (low.contains("ec")) curAlg = "EC";
                            else if (low.contains("rsa")) curAlg = "RSA";
                            else curAlg = null;
                        } else {
                            curAlg = null;
                        }
                    } else if ("PrivateKey".equalsIgnoreCase(tag) && curAlg != null) {
                        String body = p.nextText();
                        if (body != null && body.trim().length() > 32) {
                            if ("EC".equals(curAlg)) ecPriv = 1;
                            else if ("RSA".equals(curAlg)) rsaPriv = 1;
                        }
                    } else if ("Certificate".equalsIgnoreCase(tag) && curAlg != null) {
                        String body = p.nextText();
                        if (body != null && body.trim().length() > 32) {
                            if ("EC".equals(curAlg)) ecCerts++;
                            else if ("RSA".equals(curAlg)) rsaCerts++;
                        }
                    }
                } else if (ev == XmlPullParser.END_TAG && "Key".equalsIgnoreCase(p.getName())) {
                    curAlg = null;
                }
                ev = p.next();
            }
            if ((ecPriv == 1 && ecCerts > 0) || (rsaPriv == 1 && rsaCerts > 0)) {
                return new int[]{ecCerts, rsaCerts, ecPriv, rsaPriv};
            }
            return null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    public static String getKeyboxSummary(Context ctx) {
        try {
            String raw = Settings.Global.getString(ctx.getContentResolver(), KEY_KEYBOX_XML);
            if (raw == null || raw.trim().isEmpty()) {
                return "No keybox.xml loaded — import from Downloads or paste below";
            }
            int[] stats = inspectKeyboxXml(raw);
            if (stats == null) {
                return "Invalid keybox.xml — re-import a valid XML with EC/RSA keys";
            }
            StringBuilder sb = new StringBuilder("Loaded (");
            boolean added = false;
            if (stats[2] == 1 && stats[0] > 0) {
                sb.append("EC: ").append(stats[0]).append(" certs");
                added = true;
            }
            if (stats[3] == 1 && stats[1] > 0) {
                if (added) sb.append("  •  ");
                sb.append("RSA: ").append(stats[1]).append(" certs");
            }
            sb.append(")");
            return sb.toString();
        } catch (Throwable ignored) {
            return "Unable to read keybox state";
        }
    }

    public static String saveKeyboxXml(Context ctx, String rawXml) {
        int[] stats = inspectKeyboxXml(rawXml);
        if (stats == null) {
            return "Invalid keybox.xml (missing <Key>, <PrivateKey>, or <Certificate>)";
        }
        try {
            boolean ok = Settings.Global.putString(ctx.getContentResolver(), KEY_KEYBOX_XML, rawXml.trim());
            if (!ok) return "Failed to save keybox.xml to Settings.Global";
            Settings.Global.putInt(ctx.getContentResolver(), KEY_KEYBOX_ENABLED, 1);
            Settings.Global.putInt(ctx.getContentResolver(), KEY_PIF_PROVIDER, 0);
            return "Keybox saved (EC: " + stats[0] + " certs, RSA: " + stats[1] + " certs)";
        } catch (Throwable ignored) {
            return "Error saving keybox.xml";
        }
    }

    public static String importKeyboxFromStorage(Context ctx) {
        String[] candidates = {
            "/sdcard/Download/keybox.xml",
            "/storage/emulated/0/Download/keybox.xml",
            "/data/local/tmp/keybox.xml"
        };
        for (String path : candidates) {
            File f = new File(path);
            if (!f.exists() || !f.canRead() || f.length() == 0 || f.length() > 131072) continue;
            String content = readFileUtf8(f);
            if (content != null) {
                return saveKeyboxXml(ctx, content);
            }
        }
        return "Place keybox.xml in /sdcard/Download/ or use Paste custom keybox.xml";
    }

    public static boolean clearKeyboxXml(Context ctx) {
        try {
            return Settings.Global.putString(ctx.getContentResolver(), KEY_KEYBOX_XML, "");
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static String getActivePifFingerprint(Context ctx) {
        try {
            String raw = Settings.Global.getString(ctx.getContentResolver(), KEY_PIF_JSON);
            if (raw != null && raw.trim().length() > 2) {
                return new JSONObject(raw).optString("FINGERPRINT", "");
            }
        } catch (Throwable ignored) {
        }
        return "";
    }

    public static String getPifSummary(Context ctx) {
        try {
            String raw = Settings.Global.getString(ctx.getContentResolver(), KEY_PIF_JSON);
            if (raw == null || raw.trim().length() < 3) {
                return "No PIF loaded — pick a Pixel device or add custom PIF below";
            }
            JSONObject obj = new JSONObject(raw);
            String model = obj.optString("MODEL", "");
            String dev = obj.optString("DEVICE", "");
            String patch = obj.optString("SECURITY_PATCH", "");
            String fp = obj.optString("FINGERPRINT", "");
            StringBuilder sb = new StringBuilder();
            if (!model.isEmpty()) sb.append(model);
            if (!dev.isEmpty()) {
                if (sb.length() > 0) sb.append(" (").append(dev).append(")");
                else sb.append(dev);
            }
            if (!patch.isEmpty()) {
                if (sb.length() > 0) sb.append("  •  ");
                sb.append(patch);
            }
            if (sb.length() == 0 && !fp.isEmpty()) {
                sb.append(fp.length() > 42 ? fp.substring(0, 42) + "..." : fp);
            }
            return sb.length() > 0 ? sb.toString() : "Custom PIF loaded";
        } catch (Throwable ignored) {
            return "Invalid PIF JSON — pick a preset or re-add";
        }
    }

    public static boolean applyPixelPreset(Context ctx, int index) {
        if (index < 0 || index >= PIXEL_PIF_PRESETS.length) return false;
        String[] p = PIXEL_PIF_PRESETS[index];
        return saveCustomPifFields(ctx, p[0], "Google", p[3], p[4], p[5]);
    }

    public static boolean saveCustomPifFields(
            Context ctx,
            String model,
            String manufacturer,
            String fingerprint,
            String securityPatch,
            String firstApiLevel) {
        try {
            JSONObject obj = new JSONObject();
            String mfr = (manufacturer == null || manufacturer.trim().isEmpty()) ? "Google" : manufacturer.trim();
            obj.put("MANUFACTURER", mfr);
            if (model != null && !model.trim().isEmpty()) obj.put("MODEL", model.trim());
            if (fingerprint != null && !fingerprint.trim().isEmpty()) obj.put("FINGERPRINT", fingerprint.trim());
            if (securityPatch != null && !securityPatch.trim().isEmpty()) obj.put("SECURITY_PATCH", securityPatch.trim());
            if (firstApiLevel != null && !firstApiLevel.trim().isEmpty()) {
                try {
                    int api = Integer.parseInt(firstApiLevel.trim());
                    if (api > 0) obj.put("DEVICE_INITIAL_SDK_INT", api);
                } catch (Throwable ignored) {
                }
            }
            return saveNormalizedPifObject(ctx, obj);
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean saveNormalizedPifInput(Context ctx, String rawInput) {
        if (rawInput == null || rawInput.trim().length() < 3) return false;
        String trimmed = rawInput.trim();
        try {
            if (trimmed.startsWith("{")) {
                return saveNormalizedPifObject(ctx, new JSONObject(trimmed));
            }
            JSONObject obj = new JSONObject();
            String[] lines = trimmed.split("\\r?\\n");
            for (String line : lines) {
                String t = line.trim();
                if (t.isEmpty() || t.startsWith("#")) continue;
                int eq = t.indexOf('=');
                if (eq <= 0) continue;
                String k = t.substring(0, eq).trim().toUpperCase(Locale.ROOT);
                String v = t.substring(eq + 1).trim();
                if (v.startsWith("\"") && v.endsWith("\"") && v.length() >= 2) {
                    v = v.substring(1, v.length() - 1);
                }
                if (!v.isEmpty()) obj.put(k, v);
            }
            return obj.length() > 0 && saveNormalizedPifObject(ctx, obj);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean saveNormalizedPifObject(Context ctx, JSONObject obj) {
        try {
            String fp = obj.optString("FINGERPRINT", "").trim();
            if (!fp.isEmpty()) {
                String[] colonParts = fp.split(":");
                if (colonParts.length >= 3) {
                    String[] left = colonParts[0].split("/");
                    if (left.length >= 3) {
                        if (obj.optString("BRAND", "").isEmpty()) obj.put("BRAND", left[0]);
                        if (obj.optString("PRODUCT", "").isEmpty()) obj.put("PRODUCT", left[1]);
                        if (obj.optString("DEVICE", "").isEmpty()) obj.put("DEVICE", left[2]);
                    }
                    String[] mid = colonParts[1].split("/");
                    if (mid.length >= 1 && obj.optString("RELEASE", "").isEmpty()) {
                        obj.put("RELEASE", mid[0]);
                    }
                    if (mid.length >= 2 && obj.optString("ID", "").isEmpty()) {
                        obj.put("ID", mid[1]);
                    }
                    if (mid.length >= 3 && obj.optString("INCREMENTAL", "").isEmpty()) {
                        obj.put("INCREMENTAL", mid[2]);
                    }
                    String[] right = colonParts[2].split("/");
                    if (right.length >= 2) {
                        if (obj.optString("TYPE", "").isEmpty()) obj.put("TYPE", right[0]);
                        if (obj.optString("TAGS", "").isEmpty()) obj.put("TAGS", right[1]);
                    }
                }
            }
            if (obj.optString("FINGERPRINT", "").isEmpty() && obj.optString("MODEL", "").isEmpty()) {
                return false;
            }
            return Settings.Global.putString(ctx.getContentResolver(), KEY_PIF_JSON, obj.toString());
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static String importPifJsonFromStorage(Context ctx) {
        String[] candidates = {
            "/sdcard/Download/pif.json",
            "/storage/emulated/0/Download/pif.json",
            "/sdcard/Download/custom.pif.json",
            "/sdcard/Download/pif.prop",
            "/data/local/tmp/pif.json"
        };
        for (String path : candidates) {
            File f = new File(path);
            if (!f.exists() || !f.canRead() || f.length() == 0 || f.length() > 65536) continue;
            String content = readFileUtf8(f);
            if (content != null) {
                if (saveNormalizedPifInput(ctx, content)) {
                    return "Loaded " + f.getName() + " from " + f.getParent();
                }
                return "Found " + f.getName() + " but format was invalid";
            }
        }
        return "Place pif.json or pif.prop in Downloads, or use Add custom PIF";
    }

    public static boolean clearPifJson(Context ctx) {
        try {
            return Settings.Global.putString(ctx.getContentResolver(), KEY_PIF_JSON, "");
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean restartGmsAndVending(Context ctx) {
        return forceStopPackages(ctx, GMS_PACKAGES);
    }

    private static String readFileUtf8(File f) {
        BufferedReader br = null;
        try {
            br = new BufferedReader(new InputStreamReader(new FileInputStream(f), StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line).append('\n');
            }
            return sb.toString();
        } catch (Throwable ignored) {
            return null;
        } finally {
            if (br != null) {
                try { br.close(); } catch (Throwable ignored) {}
            }
        }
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

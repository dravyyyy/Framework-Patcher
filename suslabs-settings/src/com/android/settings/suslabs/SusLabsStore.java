package com.android.settings.suslabs;

import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.util.Xml;

import org.json.JSONObject;
import org.xmlpull.v1.XmlPullParser;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.StringReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.lang.reflect.Method;
import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.text.SimpleDateFormat;
import java.util.Date;
import android.util.Base64;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * SusLabsStore v1.0.3 — Minimal, 100% Rootless (Native uid=1000 System APIs Only).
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
    public static final String KEY_PIF_PROPS       = "suslabs_pif_props";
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

    // Verified Pixel PIF Presets (Native C++ + Java Spoof):
    // { Model, Device, Product, Fingerprint, SecurityPatch, FirstApiLevel, LabelNote }
    public static final String[][] PIXEL_PIF_PRESETS = {
        {
            "Pixel 11", "cubs", "cubs_beta",
            "google/cubs_beta/cubs:17/DP11.261109.008.A1/17161117:user/release-keys",
            "2026-11-05", "37", "Recommended • QPR3 Beta 5.1 • Strong w/ Keybox"
        },
        {
            "Pixel 6a", "bluejay", "bluejay_beta",
            "google/bluejay_beta/bluejay:17/DP11.261109.008.A1/17161117:user/release-keys",
            "2026-11-05", "32", "Best for A12–A17 • QPR3 Beta 5.1 (Dec 10)"
        },
        {
            "Pixel 11 Pro Fold", "yogi", "yogi_beta",
            "google/yogi_beta/yogi:17/DP11.261109.008.A1/17161117:user/release-keys",
            "2026-11-05", "32", "QPR3 Beta 5.1 • Strong w/ Keybox"
        },
        {
            "Pixel Fold", "felix", "felix_beta",
            "google/felix_beta/felix:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "33", "Recommended • Non-RKP • API 33"
        },
        {
            "Pixel Tablet", "tangorpro", "tangorpro_beta",
            "google/tangorpro_beta/tangorpro:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "33", "Recommended • Non-RKP • API 33"
        },
        {
            "Pixel 7a", "lynx", "lynx_beta",
            "google/lynx_beta/lynx:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "33", "Canary ZP11 • API 33"
        },
        {
            "Pixel 7 Pro", "cheetah", "cheetah_beta",
            "google/cheetah_beta/cheetah:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "33", "Canary ZP11 • API 33"
        },
        {
            "Pixel 7", "panther", "panther_beta",
            "google/panther_beta/panther:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "33", "Canary ZP11 • API 33"
        },
        {
            "Pixel 8 Pro", "husky", "husky_beta",
            "google/husky_beta/husky:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "34", "Canary ZP11 • API 34"
        },
        {
            "Pixel 8", "shiba", "shiba_beta",
            "google/shiba_beta/shiba:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "34", "Canary ZP11 • API 34"
        },
        {
            "Pixel 8a", "akita", "akita_beta",
            "google/akita_beta/akita:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "34", "Canary ZP11 • API 34"
        },
        {
            "Pixel 9 Pro XL", "komodo", "komodo_beta",
            "google/komodo_beta/komodo:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "34", "Canary ZP11 • API 34"
        },
        {
            "Pixel 9 Pro", "caiman", "caiman_beta",
            "google/caiman_beta/caiman:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "34", "Canary ZP11 • API 34"
        },
        {
            "Pixel 9", "tokay", "tokay_beta",
            "google/tokay_beta/tokay:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "34", "Canary ZP11 • API 34"
        },
        {
            "Pixel 9a", "tegu", "tegu_beta",
            "google/tegu_beta/tegu:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "35", "Canary ZP11 • API 35"
        },
        {
            "Pixel 10 Pro XL", "mustang", "mustang_beta",
            "google/mustang_beta/mustang:CANARY/ZP11.261016.008/16754936:user/release-keys",
            "2026-11-05", "36", "Canary ZP11 • Needs RKP Keybox"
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

    private static byte[] decodePemBytes(String pem) {
        if (pem == null) return null;
        String s = pem.replace("&#10;", "\n").replace("&#13;", "").replace("\\n", "\n");
        s = s.replaceAll("-----BEGIN [A-Za-z0-9 _-]+-----", "");
        s = s.replaceAll("-----END [A-Za-z0-9 _-]+-----", "");
        s = s.replaceAll("\\s+", "");
        if (s.length() < 16) return null;
        try {
            return Base64.decode(s, Base64.DEFAULT);
        } catch (Throwable ignored) {
            return null;
        }
    }

    /**
     * Parses and validates keybox.xml with X.509 CertificateFactory.
     * Returns {ecValidCerts, rsaValidCerts, ecPrivOk, rsaPrivOk, invalidCerts, cert0IsCa (1/0), expired (1/0)}
     */
    public static int[] inspectKeyboxXml(String rawXml) {
        try {
            if (rawXml == null) return null;
            String clean = rawXml.trim();
            if (clean.startsWith("\uFEFF")) clean = clean.substring(1).trim();
            if (clean.length() < 32) return null;

            CertificateFactory cf = CertificateFactory.getInstance("X.509");
            XmlPullParser p = Xml.newPullParser();
            p.setInput(new StringReader(clean));
            String curAlg = null;
            int ecCerts = 0, rsaCerts = 0, ecPriv = 0, rsaPriv = 0, badCerts = 0;
            int cert0Ca = -1;
            int expired = 0;
            Date now = new Date();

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
                        byte[] pk = decodePemBytes(p.nextText());
                        if (pk != null && pk.length >= 24) {
                            if ("EC".equals(curAlg)) ecPriv = 1;
                            else if ("RSA".equals(curAlg)) rsaPriv = 1;
                        }
                    } else if ("Certificate".equalsIgnoreCase(tag) && curAlg != null) {
                        byte[] der = decodePemBytes(p.nextText());
                        if (der != null && der.length >= 64) {
                            try {
                                X509Certificate cert = (X509Certificate) cf.generateCertificate(new ByteArrayInputStream(der));
                                if (cert != null) {
                                    if ("EC".equals(curAlg)) {
                                        if (ecCerts == 0 && cert0Ca < 0) {
                                            cert0Ca = cert.getBasicConstraints() >= 0 ? 1 : 0;
                                        }
                                        ecCerts++;
                                    } else if ("RSA".equals(curAlg)) {
                                        if (rsaCerts == 0 && cert0Ca < 0) {
                                            cert0Ca = cert.getBasicConstraints() >= 0 ? 1 : 0;
                                        }
                                        rsaCerts++;
                                    }
                                    if (cert.getNotAfter() != null && cert.getNotAfter().before(now)) {
                                        expired = 1;
                                    }
                                } else {
                                    badCerts++;
                                }
                            } catch (Throwable certErr) {
                                badCerts++;
                            }
                        } else {
                            badCerts++;
                        }
                    }
                } else if (ev == XmlPullParser.END_TAG && "Key".equalsIgnoreCase(p.getName())) {
                    curAlg = null;
                }
                ev = p.next();
            }
            if ((ecPriv == 1 && ecCerts > 0) || (rsaPriv == 1 && rsaCerts > 0)) {
                return new int[]{ecCerts, rsaCerts, ecPriv, rsaPriv, badCerts, cert0Ca < 0 ? 0 : cert0Ca, expired};
            }
            return null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static String extractKeyboxExpiryLabel(String rawXml) {
        try {
            CertificateFactory cf = CertificateFactory.getInstance("X.509");
            XmlPullParser p = Xml.newPullParser();
            p.setInput(new StringReader(rawXml.trim()));
            Date earliest = null;
            int ev = p.getEventType();
            while (ev != XmlPullParser.END_DOCUMENT) {
                if (ev == XmlPullParser.START_TAG && "Certificate".equalsIgnoreCase(p.getName())) {
                    byte[] der = decodePemBytes(p.nextText());
                    if (der != null && der.length >= 64) {
                        X509Certificate cert = (X509Certificate) cf.generateCertificate(new ByteArrayInputStream(der));
                        if (cert != null && cert.getNotAfter() != null) {
                            if (earliest == null || cert.getNotAfter().before(earliest)) {
                                earliest = cert.getNotAfter();
                            }
                        }
                    }
                }
                ev = p.next();
            }
            if (earliest != null) {
                return new SimpleDateFormat("MMM d, yyyy", Locale.US).format(earliest);
            }
        } catch (Throwable ignored) {
        }
        return "";
    }

    public static String getKeyboxSummary(Context ctx) {
        try {
            String raw = Settings.Global.getString(ctx.getContentResolver(), KEY_KEYBOX_XML);
            if (raw == null || raw.trim().isEmpty()) {
                return "Not loaded • Tap Manage keybox to import";
            }
            int[] stats = inspectKeyboxXml(raw);
            if (stats == null) {
                return "Corrupt or unreadable PEM • Re-import a valid keybox.xml";
            }
            StringBuilder sb = new StringBuilder();
            boolean added = false;
            if (stats[2] == 1 && stats[0] > 0) {
                sb.append("EC (").append(stats[0]).append(" certs)");
                added = true;
            }
            if (stats[3] == 1 && stats[1] > 0) {
                if (added) sb.append(" + ");
                sb.append("RSA (").append(stats[1]).append(" certs)");
            }
            if (stats[6] == 1) {
                sb.append(" • Expired");
            } else if (stats[5] == 0) {
                sb.append(" • Warning: CA:FALSE");
            } else {
                String exp = extractKeyboxExpiryLabel(raw);
                if (!exp.isEmpty()) {
                    sb.append(" • Valid until ").append(exp);
                }
            }
            if (stats[4] > 0) {
                sb.append(" (").append(stats[4]).append(" bad)");
            }
            return sb.toString();
        } catch (Throwable ignored) {
            return "Unable to read keybox state";
        }
    }

    public static String saveKeyboxXml(Context ctx, String rawXml) {
        int[] stats = inspectKeyboxXml(rawXml);
        if (stats == null) {
            return "Invalid or corrupt keybox.xml (X.509 decode failed)";
        }
        try {
            boolean ok = Settings.Global.putString(ctx.getContentResolver(), KEY_KEYBOX_XML, rawXml.trim());
            if (!ok) return "Failed to save keybox.xml";
            Settings.Global.putInt(ctx.getContentResolver(), KEY_KEYBOX_ENABLED, 1);
            Settings.Global.putInt(ctx.getContentResolver(), KEY_PIF_PROVIDER, 0);
            String warn = stats[6] == 1 ? " [EXPIRED]" : (stats[5] == 0 ? " [CA:FALSE]" : "");
            return "Saved keybox (EC: " + stats[0] + ", RSA: " + stats[1] + ")" + warn;
        } catch (Throwable ignored) {
            return "Error saving keybox.xml";
        }
    }

    private static String readTextFromUri(Context ctx, Uri uri) {
        if (ctx == null || uri == null) return null;
        InputStream is = null;
        BufferedReader br = null;
        try {
            is = ctx.getContentResolver().openInputStream(uri);
            if (is == null) return null;
            br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8));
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
            if (is != null) {
                try { is.close(); } catch (Throwable ignored) {}
            }
        }
    }

    public static String importKeyboxFromUri(Context ctx, Uri uri) {
        String txt = readTextFromUri(ctx, uri);
        if (txt == null || txt.trim().length() < 32) {
            return "Could not read selected keybox file";
        }
        return saveKeyboxXml(ctx, txt);
    }

    public static String importPifFromUri(Context ctx, Uri uri) {
        String txt = readTextFromUri(ctx, uri);
        if (txt == null || txt.trim().length() < 3) {
            return "Could not read selected PIF file";
        }
        boolean ok = saveNormalizedPifInput(ctx, txt);
        return ok ? "Imported PIF file • Tap Apply & restart" : "Invalid PIF JSON or prop format";
    }

    public static String getKeyboxValidityTile(Context ctx) {
        try {
            boolean enabled = getFlag(ctx, KEY_KEYBOX_ENABLED, true);
            String raw = Settings.Global.getString(ctx.getContentResolver(), KEY_KEYBOX_XML);
            if (raw == null || raw.trim().isEmpty()) {
                return "No keybox loaded";
            }
            int[] stats = inspectKeyboxXml(raw);
            if (stats == null) {
                return "Invalid or corrupt XML / PEM";
            }
            String state = enabled ? "Enabled" : "Disabled";
            if (stats[6] == 1) {
                return state + " • Expired certificate";
            }
            if (stats[5] == 0) {
                return state + " • Warning: Leaf is CA:FALSE";
            }
            String exp = extractKeyboxExpiryLabel(raw);
            return state + " • Valid X.509 (CA:TRUE)" + (!exp.isEmpty() ? " • Until " + exp : "");
        } catch (Throwable ignored) {
            return "Unable to inspect keybox";
        }
    }

    public static String getKeyboxChainTile(Context ctx) {
        try {
            String raw = Settings.Global.getString(ctx.getContentResolver(), KEY_KEYBOX_XML);
            if (raw == null || raw.trim().isEmpty()) {
                return "Browse or import a keybox.xml below";
            }
            int[] stats = inspectKeyboxXml(raw);
            if (stats == null) {
                return "Re-import a clean XML without stray text";
            }
            StringBuilder sb = new StringBuilder();
            if (stats[2] == 1 && stats[0] > 0) sb.append("EC: ").append(stats[0]).append(" certs");
            if (stats[3] == 1 && stats[1] > 0) {
                if (sb.length() > 0) sb.append(" • ");
                sb.append("RSA: ").append(stats[1]).append(" certs");
            }
            if (stats[4] > 0) {
                sb.append(" • ").append(stats[4]).append(" unreadable");
            }
            return sb.length() > 0 ? sb.toString() : "No valid certificates found";
        } catch (Throwable ignored) {
            return "Unable to parse certificate chain";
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
                return "Built-in default: Pixel 11 (cubs) • DP11.261109.008.A1 • 2026-11-05";
            }
            JSONObject obj = new JSONObject(raw);
            String model = obj.optString("MODEL", "");
            String dev = obj.optString("DEVICE", "");
            String bid = obj.optString("ID", "");
            String patch = obj.optString("SECURITY_PATCH", "");
            String fp = obj.optString("FINGERPRINT", "");
            StringBuilder sb = new StringBuilder();
            if (!model.isEmpty()) sb.append(model);
            if (!dev.isEmpty()) {
                if (sb.length() > 0) sb.append(" (").append(dev).append(")");
                else sb.append(dev);
            }
            if (!bid.isEmpty()) {
                if (sb.length() > 0) sb.append(" • ");
                sb.append(bid);
            }
            if (!patch.isEmpty()) {
                if (sb.length() > 0) sb.append(" • ");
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
                    if (api > 0) {
                        obj.put("DEVICE_INITIAL_SDK_INT", api);
                        obj.put("ro.product.first_api_level", api);
                        obj.put("ro.board.first_api_level", api > 32 ? 32 : api);
                    }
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
                String rawKey = t.substring(0, eq).trim();
                String k = rawKey.toLowerCase(Locale.ROOT).startsWith("ro.")
                        ? rawKey.toLowerCase(Locale.ROOT)
                        : rawKey.toUpperCase(Locale.ROOT);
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
                    if (mid.length >= 2 && obj.optString("ID", "").isEmpty()) {
                        obj.put("ID", mid[1]);
                    }
                    if (mid.length >= 1 && obj.optString("RELEASE", "").isEmpty()) {
                        String relVal = mid[0].trim();
                        if (!relVal.isEmpty() && !Character.isDigit(relVal.charAt(0))) {
                            String bidCheck = obj.optString("ID", "");
                            relVal = bidCheck.startsWith("DP") ? "17" : "16";
                        }
                        obj.put("RELEASE", relVal);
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

    private static String httpGetText(String urlStr, String referer) {
        HttpURLConnection conn = null;
        BufferedReader br = null;
        try {
            conn = (HttpURLConnection) new URL(urlStr).openConnection();
            conn.setConnectTimeout(12000);
            conn.setReadTimeout(12000);
            conn.setRequestMethod("GET");
            conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android " + Build.VERSION.RELEASE + ") AppleWebKit/537.36");
            if (referer != null && !referer.isEmpty()) {
                conn.setRequestProperty("Referer", referer);
            }
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) return null;
            br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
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
            if (conn != null) {
                try { conn.disconnect(); } catch (Throwable ignored) {}
            }
        }
    }

    /**
     * Live-fetches the latest official Pixel Canary build from Google's Android Flash Tool API
     * (same endpoint used by autopif4.sh), preferring bluejay_beta (Pixel 6a, non-RKP).
     */
    public static String fetchLiveCanaryPif(Context ctx, String product, String device, String model, String firstApi) {
        try {
            String html = httpGetText("https://flash.android.com/", null);
            if (html == null || html.isEmpty()) {
                return "Offline or blocked: unable to reach flash.android.com";
            }
            String apiKey = null;
            Matcher mk = Pattern.compile("data-client-config=\"[^\"]*?;([^&;\"]+)", Pattern.CASE_INSENSITIVE).matcher(html);
            if (mk.find()) {
                apiKey = mk.group(1).trim();
            } else {
                Matcher mk2 = Pattern.compile("AIza[0-9A-Za-z_-]{35}").matcher(html);
                if (mk2.find()) apiKey = mk2.group(0);
            }
            if (apiKey == null || apiKey.length() < 20) {
                return "Could not extract Google Flash Tool API key";
            }

            String buildsUrl = "https://content-flashstation-pa.googleapis.com/v1/builds?product=" + product + "&key=" + apiKey;
            String body = httpGetText(buildsUrl, "https://flash.android.com/");
            if (body == null || body.isEmpty()) {
                return "Failed to fetch live Canary build list for " + product;
            }

            String cleanJson = body.trim();
            if (cleanJson.startsWith(")]}'")) {
                int nl = cleanJson.indexOf('\n');
                cleanJson = (nl >= 0) ? cleanJson.substring(nl + 1).trim() : cleanJson.substring(4).trim();
            }

            String bestBuildId = "";
            String bestInc = "";
            String bestPatch = "";
            boolean bestIsActive = false;
            long bestScore = -1L;

            Pattern pCanaryYm = Pattern.compile("canary-(\\d{4})(\\d{2})", Pattern.CASE_INSENSITIVE);
            Pattern pBuildIdPat = Pattern.compile("([A-Z]{2}\\d{2}\\.\\d{6}\\.\\d{3}(?:\\.[A-Z0-9]+)?)");

            // 1. Primary path: structured JSON parsing of previewMetadata
            try {
                JSONObject root = new JSONObject(cleanJson);
                org.json.JSONArray builds = root.optJSONArray("flashstationBuild");
                if (builds == null) builds = root.optJSONArray("builds");
                if (builds == null) {
                    java.util.Iterator<String> keys = root.keys();
                    while (keys.hasNext()) {
                        org.json.JSONArray arr = root.optJSONArray(keys.next());
                        if (arr != null && arr.length() > 0) {
                            builds = arr;
                            break;
                        }
                    }
                }
                if (builds != null) {
                    for (int i = 0; i < builds.length(); i++) {
                        JSONObject b = builds.optJSONObject(i);
                        if (b == null) continue;

                        JSONObject pm = b.optJSONObject("previewMetadata");
                        String pmId = (pm != null) ? pm.optString("id", "").trim() : "";
                        boolean isCanary = b.optBoolean("canary", false)
                                || (pm != null && pm.optBoolean("canary", false))
                                || pmId.toLowerCase(Locale.ROOT).startsWith("canary-");
                        if (!isCanary) continue;

                        boolean isActive = (pm != null && pm.optBoolean("active", false));
                        String bid = b.optString("releaseCandidateName", "").trim();
                        String inc = b.optString("buildId", "").trim();
                        if (bid.isEmpty() || bid.matches("\\d+")) {
                            String dlUrl = b.optString("factoryImageDownloadUrl", "").toUpperCase(Locale.ROOT);
                            Matcher mId = pBuildIdPat.matcher(dlUrl);
                            if (mId.find()) bid = mId.group(1);
                        }
                        if (bid.isEmpty() || inc.isEmpty() || bid.matches("\\d+")) continue;

                        long score = computeBuildRecencyScore(bid, inc);
                        boolean better = (score > bestScore)
                                || (score == bestScore && (isActive || !bestIsActive));
                        if (better) {
                            bestScore = score;
                            bestIsActive = isActive;
                            bestBuildId = bid;
                            bestInc = inc;
                            Matcher mYm = pCanaryYm.matcher(pmId);
                            if (mYm.find()) {
                                bestPatch = mYm.group(1) + "-" + mYm.group(2) + "-05";
                            } else {
                                bestPatch = derivePatchFromBuildId(bid);
                            }
                        }
                    }
                }
            } catch (Throwable ignored) {
            }

            // 2. Fallback path: strip huge licenseText arrays so buildId/releaseCandidateName sit right next to previewMetadata
            if (bestBuildId.isEmpty() || bestInc.isEmpty()) {
                String compact = cleanJson.replaceAll("\"licenseText\"\\s*:\\s*\\[[\\s\\S]*?\\]\\s*,?", "");
                Matcher mc = Pattern.compile("\"canary\"\\s*:\\s*true", Pattern.CASE_INSENSITIVE).matcher(compact);
                Pattern pRc = Pattern.compile("\"releaseCandidateName\"\\s*:\\s*\"([^\"]+)\"");
                Pattern pInc = Pattern.compile("\"buildId\"\\s*:\\s*\"([^\"]+)\"");
                while (mc.find()) {
                    int s = Math.max(0, mc.start() - 1200);
                    int e = Math.min(compact.length(), mc.end() + 200);
                    String seg = compact.substring(s, e);
                    Matcher m1 = pRc.matcher(seg);
                    Matcher m2 = pInc.matcher(seg);
                    String bid = "";
                    String inc = "";
                    while (m1.find()) bid = m1.group(1).trim();
                    while (m2.find()) inc = m2.group(1).trim();
                    if (!bid.isEmpty() && !inc.isEmpty() && !bid.matches("\\d+")) {
                        long score = computeBuildRecencyScore(bid, inc);
                        if (score >= bestScore) {
                            bestScore = score;
                            bestBuildId = bid;
                            bestInc = inc;
                            Matcher mYm = pCanaryYm.matcher(seg);
                            String ymPatch = "";
                            while (mYm.find()) {
                                ymPatch = mYm.group(1) + "-" + mYm.group(2) + "-05";
                            }
                            bestPatch = !ymPatch.isEmpty() ? ymPatch : derivePatchFromBuildId(bid);
                        }
                    }
                }
            }

            if (bestBuildId.isEmpty() || bestInc.isEmpty()) {
                return "Could not parse live Canary buildId from Google response";
            }

            String fp = "google/" + product + "/" + device + ":CANARY/" + bestBuildId + "/" + bestInc + ":user/release-keys";
            boolean ok = saveCustomPifFields(ctx, model, "Google", fp, bestPatch, firstApi);
            if (ok) {
                restartGmsAndVending(ctx);
                return "Fetched live " + model + ": " + bestBuildId + " (" + bestPatch + ") & restarted GMS";
            }
            return "Failed to save fetched PIF";
        } catch (Throwable t) {
            return "Fetch failed: " + t.getClass().getSimpleName();
        }
    }

    private static long computeBuildRecencyScore(String buildId, String inc) {
        long datePart = 0L;
        long incPart = 0L;
        try {
            Matcher m = Pattern.compile("\\.(\\d{6})\\.").matcher(buildId);
            if (m.find()) {
                datePart = Long.parseLong(m.group(1));
            }
        } catch (Throwable ignored) {
        }
        try {
            String digits = inc.replaceAll("[^0-9]", "");
            if (!digits.isEmpty()) incPart = Long.parseLong(digits);
        } catch (Throwable ignored) {
        }
        return datePart * 1000000000L + incPart;
    }

    private static String derivePatchFromBuildId(String buildId) {
        // e.g. ZP11.261016.008 -> YY=26, MM=10 -> next month's security patch 2026-11-05
        try {
            Matcher m = Pattern.compile("\\.(\\d{2})(\\d{2})(\\d{2})\\.").matcher(buildId);
            if (m.find()) {
                int yr = 2000 + Integer.parseInt(m.group(1));
                int mo = Integer.parseInt(m.group(2));
                int day = Integer.parseInt(m.group(3));
                if (day >= 10) {
                    mo += 1;
                    if (mo > 12) {
                        mo = 1;
                        yr += 1;
                    }
                }
                return String.format(Locale.US, "%04d-%02d-05", yr, mo);
            }
        } catch (Throwable ignored) {
        }
        return "2026-12-05";
    }

    public static boolean clearPifJson(Context ctx) {
        try {
            return Settings.Global.putString(ctx.getContentResolver(), KEY_PIF_JSON, "");
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean isNativePropEngineInstalled() {
        String[] paths = {
            "/system/lib64/libsuslabs_prop.so",
            "/system_ext/lib64/libsuslabs_prop.so",
            "/system/lib/libsuslabs_prop.so",
            "/system_ext/lib/libsuslabs_prop.so"
        };
        for (String p : paths) {
            try {
                File f = new File(p);
                if (f.exists() && f.length() > 1024) return true;
            } catch (Throwable ignored) {
            }
        }
        return false;
    }

    public static String getNativeEngineStatus(Context ctx) {
        boolean nativeOk = isNativePropEngineInstalled();
        boolean propsOn = getFlag(ctx, KEY_PIF_PROPS, true);
        boolean kbOn = hasKeyboxLoaded(ctx) && getFlag(ctx, KEY_KEYBOX_ENABLED, true);
        String cPart = nativeOk ? (propsOn ? "C++ props ON" : "C++ ready (OFF)") : "Java-only";
        return cPart + " • Keybox " + (kbOn ? "ON" : "OFF");
    }

    public static boolean getDefaultPifProvider(Context ctx) {
        return false;
    }

    public static String getRecommendedModeLabel(Context ctx) {
        boolean hasKb = hasKeyboxLoaded(ctx);
        return hasKb
                ? "Android " + Build.VERSION.RELEASE + " • Keybox ON, PIF + C++ props ON, Vending OFF"
                : "Android " + Build.VERSION.RELEASE + " • PIF + C++ props ON, Provider OFF";
    }

    public static String applyRecommendedIntegrityPreset(Context ctx) {
        int sdk = Build.VERSION.SDK_INT;
        boolean hasKb = hasKeyboxLoaded(ctx);
        setFlag(ctx, KEY_PIF_ENABLED, true);
        setFlag(ctx, KEY_PIF_PROPS, true);
        setFlag(ctx, KEY_KEYBOX_ENABLED, hasKb);
        setFlag(ctx, KEY_PIF_PROVIDER, false);
        setFlag(ctx, KEY_PIF_VENDING, false);
        setFlag(ctx, KEY_PIF_VENDING_SDK, sdk >= 33 && !hasKb);
        restartGmsAndVending(ctx);
        return "Applied Android " + Build.VERSION.RELEASE
                + (hasKb ? " Keybox + PIF preset" : " clean PIF preset")
                + " & restarted GMS";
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

package com.internal;

import android.app.Application;
import android.content.ContentResolver;
import android.content.Context;
import android.os.Build;
import android.os.Process;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Base64;
import android.util.Xml;

import org.json.JSONObject;
import org.xmlpull.v1.XmlPullParser;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.StringReader;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.security.interfaces.ECPrivateKey;
import java.security.spec.PKCS8EncodedKeySpec;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;
import java.util.TreeMap;

/**
 * Pure-Java Universal Play Integrity + Keybox Attestation Engine (Android 12-17 / API 31-37).
 *  - Captures real device SDK_INT / RELEASE before PIF mutates Build.VERSION (accurate A12-A17 osVersion)
 *  - 3-tier static-final field writer with read-back verification (A12-A15 Field.set, A16-A17 Unsafe)
 *  - Full PIF spoofing for Build, Build.VERSION & SystemProperties (enforced prop checks)
 *  - Keymaster 3 / 4.0 / 4.1 & KeyMint 1-4 compliant KeyStore attestation chain forging via keybox.xml
 */
public final class KeyboxEngine {

    private static final String ATTESTATION_OID = "1.3.6.1.4.1.11129.2.1.17";
    private static final String KEY_USAGE_OID = "2.5.29.15";
    private static final String BASIC_CONSTRAINTS_OID = "2.5.29.19";
    private static final String SETTING_KEYBOX_ENABLED = "suslabs_keybox_enabled";
    private static final String SETTING_KEYBOX_XML = "suslabs_keybox_xml";
    private static final String SETTING_PIF_JSON = "suslabs_pif_json";
    private static final String SETTING_PIF_PROPS = "suslabs_pif_props";

    // Snapshot true ROM Android version BEFORE any PIF or SDK_INT=32 spoofing occurs
    private static final int REAL_SDK_INT = Build.VERSION.SDK_INT;
    private static final String REAL_RELEASE = Build.VERSION.RELEASE != null ? Build.VERSION.RELEASE : "";
    private static final String REAL_SECURITY_PATCH = Build.VERSION.SECURITY_PATCH != null ? Build.VERSION.SECURITY_PATCH : "";

    // Verified Strong Pixel 11 QPR3 Beta 5.1 default (ro.board.first_api_level=32 + ro.product.first_api_level=37)
    private static final String DEFAULT_PIF_JSON =
            "{\"MANUFACTURER\":\"Google\",\"BRAND\":\"google\",\"PRODUCT\":\"cubs_beta\","
            + "\"DEVICE\":\"cubs\",\"MODEL\":\"Pixel 11\",\"RELEASE\":\"17\","
            + "\"ID\":\"DP11.261109.008.A1\",\"INCREMENTAL\":\"17161117\",\"TYPE\":\"user\","
            + "\"TAGS\":\"release-keys\",\"SECURITY_PATCH\":\"2026-11-05\","
            + "\"DEVICE_INITIAL_SDK_INT\":37,\"ro.board.first_api_level\":32,"
            + "\"ro.product.first_api_level\":37,"
            + "\"FINGERPRINT\":\"google/cubs_beta/cubs:17/DP11.261109.008.A1/17161117:user/release-keys\"}";

    private static final Object CACHE_LOCK = new Object();
    private static int sCachedXmlHash = 0;
    private static int sCachedXmlLen = 0;
    private static KeyboxEntry sCachedEc = null;
    private static KeyboxEntry sCachedRsa = null;

    // Active PIF SystemProperties maps (populated ONLY inside gms.unstable / vending)
    private static volatile HashMap<String, String> sPifStrProps = null;
    private static volatile HashMap<String, Integer> sPifIntProps = null;
    private static volatile boolean sNativeLoaded = false;
    private static volatile boolean sNativeAttempted = false;
    private static volatile long sLastNativeRescanMs = 0L;

    private static native boolean nativeApplyProps(String[] keys, String[] vals);
    private static native boolean nativeRescanProps();

    // Cached Unsafe reflection handles (A12-A17: jdk.internal.misc.Unsafe + sun.misc.Unsafe)
    private static volatile boolean sUnsafeInitDone = false;
    private static Object sUnsafeInst = null;
    private static Method sStaticFieldBase = null;
    private static Method sStaticFieldOffset = null;
    private static Method sObjectFieldOffset = null;
    private static Method sPutObj = null;
    private static Method sPutInt = null;

    private KeyboxEngine() {}

    private static final class KeyboxEntry {
        final PrivateKey privateKey;
        final X509Certificate[] chain;

        KeyboxEntry(PrivateKey privateKey, X509Certificate[] chain) {
            this.privateKey = privateKey;
            this.chain = chain;
        }
    }

    private static final class DerNode {
        final int tagClass;
        final int tagNum;
        final byte[] raw;
        final byte[] content;

        DerNode(int tagClass, int tagNum, byte[] raw, byte[] content) {
            this.tagClass = tagClass;
            this.tagNum = tagNum;
            this.raw = raw;
            this.content = content;
        }
    }

    public static int getRealSdkInt() {
        return REAL_SDK_INT;
    }

    // -----------------------------------------------------------------------
    // Universal A12-A17 Static Final Field Writer (with read-back check)
    // -----------------------------------------------------------------------

    private static void initUnsafeOnce() {
        if (sUnsafeInitDone) return;
        sUnsafeInitDone = true;
        String[] candidates = {
            "jdk.internal.misc.Unsafe",
            "sun.misc.Unsafe"
        };
        for (String clsName : candidates) {
            try {
                Class<?> cls = Class.forName(clsName);
                Object inst = null;
                try {
                    Method getU = cls.getMethod("getUnsafe");
                    inst = getU.invoke(null);
                } catch (Throwable ignored) {
                }
                if (inst == null) {
                    try {
                        Field f = cls.getDeclaredField("theUnsafe");
                        f.setAccessible(true);
                        inst = f.get(null);
                    } catch (Throwable ignored) {
                    }
                }
                if (inst == null) {
                    try {
                        Field f = cls.getDeclaredField("THE_ONE");
                        f.setAccessible(true);
                        inst = f.get(null);
                    } catch (Throwable ignored) {
                    }
                }
                if (inst == null) continue;

                Method mBase = null;
                Method mOff = null;
                Method mObjOff = null;
                try { mBase = cls.getMethod("staticFieldBase", Field.class); } catch (Throwable ignored) {}
                try { mOff = cls.getMethod("staticFieldOffset", Field.class); } catch (Throwable ignored) {}
                try { mObjOff = cls.getMethod("objectFieldOffset", Field.class); } catch (Throwable ignored) {}

                Method mPutObj = null;
                try { mPutObj = cls.getMethod("putReference", Object.class, long.class, Object.class); } catch (Throwable ignored) {}
                if (mPutObj == null) {
                    try { mPutObj = cls.getMethod("putObject", Object.class, long.class, Object.class); } catch (Throwable ignored) {}
                }
                Method mPutInt = null;
                try { mPutInt = cls.getMethod("putInt", Object.class, long.class, int.class); } catch (Throwable ignored) {}

                boolean canLocate = (mBase != null && mOff != null) || (mObjOff != null);
                if (canLocate && mPutObj != null) {
                    sUnsafeInst = inst;
                    sStaticFieldBase = mBase;
                    sStaticFieldOffset = mOff;
                    sObjectFieldOffset = mObjOff;
                    sPutObj = mPutObj;
                    sPutInt = mPutInt;
                    return;
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static boolean tryWriteObjViaReflect(Field f, Object value) {
        try {
            f.setAccessible(true);
            f.set(null, value);
            Object check = f.get(null);
            return value.equals(check);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean tryWriteObjViaUnsafe(Class<?> targetClass, Field f, Object value) {
        try {
            initUnsafeOnce();
            if (sUnsafeInst == null || sPutObj == null) return false;
            Object base;
            long off;
            if (sStaticFieldBase != null && sStaticFieldOffset != null) {
                base = sStaticFieldBase.invoke(sUnsafeInst, f);
                off = ((Long) sStaticFieldOffset.invoke(sUnsafeInst, f)).longValue();
            } else if (sObjectFieldOffset != null) {
                base = targetClass;
                off = ((Long) sObjectFieldOffset.invoke(sUnsafeInst, f)).longValue();
            } else {
                return false;
            }
            sPutObj.invoke(sUnsafeInst, base, off, value);
            f.setAccessible(true);
            Object check = f.get(null);
            return value.equals(check);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean tryWriteIntViaReflect(Field f, int value) {
        try {
            f.setAccessible(true);
            f.setInt(null, value);
            return f.getInt(null) == value;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean tryWriteIntViaUnsafe(Class<?> targetClass, Field f, int value) {
        try {
            initUnsafeOnce();
            if (sUnsafeInst == null || sPutInt == null) return false;
            Object base;
            long off;
            if (sStaticFieldBase != null && sStaticFieldOffset != null) {
                base = sStaticFieldBase.invoke(sUnsafeInst, f);
                off = ((Long) sStaticFieldOffset.invoke(sUnsafeInst, f)).longValue();
            } else if (sObjectFieldOffset != null) {
                base = targetClass;
                off = ((Long) sObjectFieldOffset.invoke(sUnsafeInst, f)).longValue();
            } else {
                return false;
            }
            sPutInt.invoke(sUnsafeInst, base, off, value);
            f.setAccessible(true);
            return f.getInt(null) == value;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setStaticObjectField(Class<?> targetClass, String fieldName, Object value) {
        if (targetClass == null || fieldName == null || value == null) return false;
        try {
            Field f = targetClass.getDeclaredField(fieldName);
            // Android 12-15 (API <= 35): standard reflection first; Android 16-17 (API >= 36): Unsafe first
            if (REAL_SDK_INT <= 35) {
                if (tryWriteObjViaReflect(f, value)) return true;
                return tryWriteObjViaUnsafe(targetClass, f, value);
            } else {
                if (tryWriteObjViaUnsafe(targetClass, f, value)) return true;
                return tryWriteObjViaReflect(f, value);
            }
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setStaticIntField(Class<?> targetClass, String fieldName, int value) {
        if (targetClass == null || fieldName == null) return false;
        try {
            Field f = targetClass.getDeclaredField(fieldName);
            if (REAL_SDK_INT <= 35) {
                if (tryWriteIntViaReflect(f, value)) return true;
                return tryWriteIntViaUnsafe(targetClass, f, value);
            } else {
                if (tryWriteIntViaUnsafe(targetClass, f, value)) return true;
                return tryWriteIntViaReflect(f, value);
            }
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean setBuildString(String fieldName, String value) {
        return setStaticObjectField(Build.class, fieldName, value);
    }

    public static boolean setVersionString(String fieldName, String value) {
        return setStaticObjectField(Build.VERSION.class, fieldName, value);
    }

    public static boolean setVersionInt(String fieldName, int value) {
        return setStaticIntField(Build.VERSION.class, fieldName, value);
    }

    // -----------------------------------------------------------------------
    // Full PIF Applier (Build + Build.VERSION + SystemProperties Map)
    // -----------------------------------------------------------------------

    public static boolean applyPifJson(String rawJson) {
        return applyPifJson(null, rawJson, false);
    }

    public static boolean applyPifJson(String rawJson, boolean spoofNativeProps) {
        return applyPifJson(null, rawJson, spoofNativeProps);
    }

    public static boolean applyPifJson(Context ctx, String rawJson, boolean spoofNativeProps) {
        try {
            ContentResolver cr = (ctx != null) ? ctx.getContentResolver() : null;
            if (cr == null) {
                Application app = getCurrentApplication();
                if (app != null) cr = app.getContentResolver();
            }
            String src = (rawJson != null && rawJson.trim().length() > 2) ? rawJson.trim() : DEFAULT_PIF_JSON;
            JSONObject obj = new JSONObject(src);

            String fp = obj.optString("FINGERPRINT", "").trim();
            String brand = obj.optString("BRAND", "").trim();
            String product = obj.optString("PRODUCT", "").trim();
            String device = obj.optString("DEVICE", "").trim();
            String release = obj.optString("RELEASE", "").trim();
            String id = obj.optString("ID", "").trim();
            String inc = obj.optString("INCREMENTAL", "").trim();
            String type = obj.optString("TYPE", "").trim();
            String tags = obj.optString("TAGS", "").trim();
            String model = obj.optString("MODEL", "").trim();
            String mfr = obj.optString("MANUFACTURER", "").trim();
            String patch = obj.optString("SECURITY_PATCH", "").trim();

            if (!fp.isEmpty()) {
                String[] colon = fp.split(":");
                if (colon.length >= 3) {
                    String[] left = colon[0].split("/");
                    if (left.length >= 3) {
                        if (brand.isEmpty()) brand = left[0];
                        if (product.isEmpty()) product = left[1];
                        if (device.isEmpty()) device = left[2];
                    }
                    String[] mid = colon[1].split("/");
                    if (mid.length >= 1 && release.isEmpty()) release = mid[0];
                    if (mid.length >= 2 && id.isEmpty()) id = mid[1];
                    if (mid.length >= 3 && inc.isEmpty()) inc = mid[2];
                    String[] right = colon[2].split("/");
                    if (right.length >= 2) {
                        if (type.isEmpty()) type = right[0];
                        if (tags.isEmpty()) tags = right[1];
                    }
                }
            }

            if (mfr.isEmpty()) mfr = "Google";
            if (type.isEmpty()) type = "user";
            if (tags.isEmpty()) tags = "release-keys";
            if (!release.isEmpty() && !Character.isDigit(release.charAt(0))) {
                if (id.startsWith("DP")) release = "17";
                else if (id.startsWith("ZP") || id.startsWith("BP")) release = "16";
                else if (REAL_RELEASE != null && !REAL_RELEASE.isEmpty() && Character.isDigit(REAL_RELEASE.charAt(0))) {
                    release = REAL_RELEASE;
                } else {
                    release = "16";
                }
            }

            boolean kbActive = isKeyboxActiveNow(cr);
            int firstApi = obj.optInt("DEVICE_INITIAL_SDK_INT", 0);
            if (firstApi <= 0) firstApi = obj.optInt("FIRST_API_LEVEL", 0);
            boolean hasExplicitApiSplit = obj.has("ro.product.first_api_level")
                    || obj.has("RO.PRODUCT.FIRST_API_LEVEL")
                    || obj.has("ro.board.first_api_level")
                    || obj.has("RO.BOARD.FIRST_API_LEVEL");
            if (!kbActive && !hasExplicitApiSplit && REAL_SDK_INT > 0 && firstApi > Math.min(REAL_SDK_INT, 32)) {
                firstApi = Math.min(REAL_SDK_INT, 32);
            }
            int productFirstApi = obj.optInt("ro.product.first_api_level",
                    obj.optInt("RO.PRODUCT.FIRST_API_LEVEL", firstApi));
            int boardFirstApi = obj.optInt("ro.board.first_api_level",
                    obj.optInt("RO.BOARD.FIRST_API_LEVEL", firstApi > 32 ? 32 : firstApi));

            // 1. PIFork-exact Build fields (never touch BOARD / HARDWARE)
            if (!mfr.isEmpty()) setBuildString("MANUFACTURER", mfr);
            if (!brand.isEmpty()) setBuildString("BRAND", brand);
            if (!product.isEmpty()) setBuildString("PRODUCT", product);
            if (!device.isEmpty()) setBuildString("DEVICE", device);
            if (!model.isEmpty()) setBuildString("MODEL", model);
            if (!fp.isEmpty()) setBuildString("FINGERPRINT", fp);
            if (!id.isEmpty()) {
                setBuildString("ID", id);
                setBuildString("DISPLAY", id);
            }
            if (!type.isEmpty()) setBuildString("TYPE", type);
            if (!tags.isEmpty()) setBuildString("TAGS", tags);

            // 2. PIFork-exact Build.VERSION fields (RELEASE matches FINGERPRINT; never touch RELEASE_OR_CODENAME)
            if (!release.isEmpty()) setVersionString("RELEASE", release);
            if (!patch.isEmpty()) setVersionString("SECURITY_PATCH", patch);
            if (!inc.isEmpty()) setVersionString("INCREMENTAL", inc);
            if (firstApi > 0) setVersionInt("DEVICE_INITIAL_SDK_INT", firstApi);

            // 3. Full Play Integrity SystemProperties (all partition fingerprints, product props, patch, split first_api_level)
            HashMap<String, String> strMap = new HashMap<>(64);
            HashMap<String, Integer> intMap = new HashMap<>(8);

            if (!fp.isEmpty()) {
                strMap.put("ro.build.fingerprint", fp);
                strMap.put("ro.system.build.fingerprint", fp);
                strMap.put("ro.system_ext.build.fingerprint", fp);
                strMap.put("ro.product.build.fingerprint", fp);
                strMap.put("ro.vendor.build.fingerprint", fp);
                strMap.put("ro.odm.build.fingerprint", fp);
                strMap.put("ro.bootimage.build.fingerprint", fp);
            }
            if (!id.isEmpty()) {
                strMap.put("ro.build.id", id);
                strMap.put("ro.system.build.id", id);
                strMap.put("ro.vendor.build.id", id);
            }
            if (!device.isEmpty()) {
                strMap.put("ro.product.device", device);
                strMap.put("ro.product.system.device", device);
                strMap.put("ro.product.vendor.device", device);
                strMap.put("ro.build.product", device);
            }
            if (!product.isEmpty()) {
                strMap.put("ro.product.name", product);
                strMap.put("ro.product.system.name", product);
                strMap.put("ro.product.vendor.name", product);
            }
            if (!model.isEmpty()) {
                strMap.put("ro.product.model", model);
                strMap.put("ro.product.system.model", model);
                strMap.put("ro.product.vendor.model", model);
            }
            if (!brand.isEmpty()) {
                strMap.put("ro.product.brand", brand);
                strMap.put("ro.product.system.brand", brand);
                strMap.put("ro.product.vendor.brand", brand);
            }
            if (!mfr.isEmpty()) {
                strMap.put("ro.product.manufacturer", mfr);
                strMap.put("ro.product.system.manufacturer", mfr);
                strMap.put("ro.product.vendor.manufacturer", mfr);
            }
            if (!release.isEmpty()) strMap.put("ro.build.version.release", release);
            if (!inc.isEmpty()) strMap.put("ro.build.version.incremental", inc);
            if (!type.isEmpty()) strMap.put("ro.build.type", type);
            if (!tags.isEmpty()) strMap.put("ro.build.tags", tags);
            if (!patch.isEmpty()) {
                strMap.put("ro.build.version.security_patch", patch);
                strMap.put("ro.vendor.build.security_patch", patch);
            }
            if (productFirstApi > 0) {
                strMap.put("ro.product.first_api_level", String.valueOf(productFirstApi));
                intMap.put("ro.product.first_api_level", productFirstApi);
            }
            if (boardFirstApi > 0) {
                String bStr = String.valueOf(boardFirstApi);
                strMap.put("ro.board.first_api_level", bStr);
                strMap.put("ro.board.api_level", bStr);
                strMap.put("ro.vendor.api_level", bStr);
                intMap.put("ro.board.first_api_level", boardFirstApi);
                intMap.put("ro.board.api_level", boardFirstApi);
                intMap.put("ro.vendor.api_level", boardFirstApi);
            }
            // Forward any explicit ro.* entries from imported .pif.prop / JSON
            java.util.Iterator<String> it = obj.keys();
            while (it.hasNext()) {
                String k = it.next();
                if (k != null && k.toLowerCase(Locale.ROOT).startsWith("ro.")) {
                    String lk = k.toLowerCase(Locale.ROOT);
                    String v = obj.optString(k, "").trim();
                    if (!v.isEmpty()) {
                        strMap.put(lk, v);
                        try {
                            intMap.put(lk, Integer.parseInt(v));
                        } catch (Throwable ignored) {
                        }
                    }
                }
            }

            sPifStrProps = strMap;
            sPifIntProps = intMap;

            // 4. Native C++ libsuslabs_prop.so hook ONLY inside gms.unstable AND ONLY when suslabs_pif_props=1
            String procName = "";
            try {
                String pn = Application.getProcessName();
                if (pn != null) procName = pn;
            } catch (Throwable ignored) {
            }
            if ("com.google.android.gms.unstable".equals(procName)
                    && (spoofNativeProps || isNativePropsEnabled(cr))
                    && !strMap.isEmpty()) {
                pushPropsToNative(strMap);
            }
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isNativePropsEnabled(ContentResolver cr) {
        try {
            if (cr == null) {
                Application app = getCurrentApplication();
                if (app != null) cr = app.getContentResolver();
            }
            if (cr == null) return false;
            return Settings.Global.getInt(cr, SETTING_PIF_PROPS, 1) != 0;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isKeyboxActiveNow(ContentResolver cr) {
        try {
            if (cr == null) {
                Application app = getCurrentApplication();
                if (app != null) cr = app.getContentResolver();
            }
            if (cr == null) return false;
            if (Settings.Global.getInt(cr, SETTING_KEYBOX_ENABLED, 1) == 0) return false;
            String raw = Settings.Global.getString(cr, SETTING_KEYBOX_XML);
            return raw != null && raw.trim().length() >= 32;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static void rescanNativeProps() {
        rescanNativePropsIfLoaded(true);
    }

    private static void rescanNativePropsIfLoaded() {
        rescanNativePropsIfLoaded(true);
    }

    private static void rescanNativePropsIfLoaded(boolean force) {
        if (!sNativeLoaded) return;
        try {
            long now = SystemClock.uptimeMillis();
            if (!force && (now - sLastNativeRescanMs) < 500L) return;
            sLastNativeRescanMs = now;
            nativeRescanProps();
        } catch (Throwable ignored) {
        }
    }

    private static void ensureNativeLoaded() {
        if (sNativeAttempted) return;
        sNativeAttempted = true;
        String[] paths = {
            "/system/lib64/libsuslabs_prop.so",
            "/system_ext/lib64/libsuslabs_prop.so",
            "/system/lib/libsuslabs_prop.so",
            "/system_ext/lib/libsuslabs_prop.so"
        };
        for (String path : paths) {
            try {
                if (new java.io.File(path).exists()) {
                    System.load(path);
                    sNativeLoaded = true;
                    return;
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static void pushPropsToNative(HashMap<String, String> map) {
        if (map == null || map.isEmpty()) return;
        try {
            ensureNativeLoaded();
            if (!sNativeLoaded) return;
            int n = map.size();
            String[] keys = new String[n];
            String[] vals = new String[n];
            int idx = 0;
            for (Map.Entry<String, String> e : map.entrySet()) {
                keys[idx] = e.getKey();
                vals[idx] = e.getValue();
                idx++;
            }
            nativeApplyProps(keys, vals);
        } catch (Throwable ignored) {
        }
    }

    public static String spoofPifProp(String key) {
        HashMap<String, String> map = sPifStrProps;
        if (map == null || key == null) return null;
        rescanNativePropsIfLoaded(false);
        return map.get(key);
    }

    public static int spoofPifPropInt(String key) {
        HashMap<String, Integer> map = sPifIntProps;
        if (map == null || key == null) return -1;
        rescanNativePropsIfLoaded(false);
        Integer v = map.get(key);
        return v != null ? v.intValue() : -1;
    }

    public static long spoofPifPropLong(String key) {
        HashMap<String, Integer> map = sPifIntProps;
        if (map == null || key == null) return -1L;
        rescanNativePropsIfLoaded(false);
        Integer v = map.get(key);
        return v != null ? v.longValue() : -1L;
    }

    // -----------------------------------------------------------------------
    // KeyStore Attestation Chain Forging (Keymaster 3/4 & KeyMint 1-4)
    // -----------------------------------------------------------------------

    public static Certificate[] hackCertificateChain(Certificate[] chain) {
        try {
            if (Process.myUid() < 10000) return chain;
            rescanNativePropsIfLoaded();
            if (chain == null || chain.length == 0) return chain;
            if (!(chain[0] instanceof X509Certificate)) return chain;

            X509Certificate origLeaf = (X509Certificate) chain[0];
            if (chain.length == 1
                    && origLeaf.getIssuerX500Principal() != null
                    && origLeaf.getSubjectX500Principal() != null
                    && !origLeaf.getIssuerX500Principal().equals(origLeaf.getSubjectX500Principal())) {
                return chain;
            }
            byte[] origAttestExt = origLeaf.getExtensionValue(ATTESTATION_OID);
            if (origAttestExt == null || origAttestExt.length < 8) {
                return chain;
            }

            Application app = getCurrentApplication();
            if (app == null) return chain;
            ContentResolver cr = app.getContentResolver();
            if (cr == null) return chain;

            if (Settings.Global.getInt(cr, SETTING_KEYBOX_ENABLED, 1) == 0) {
                return chain;
            }
            String rawXml = Settings.Global.getString(cr, SETTING_KEYBOX_XML);
            if (rawXml == null || rawXml.trim().length() < 32) {
                return chain;
            }

            ensureKeyboxLoaded(rawXml);

            String pubAlg = origLeaf.getPublicKey() != null ? origLeaf.getPublicKey().getAlgorithm() : "";
            boolean wantEc = "EC".equalsIgnoreCase(pubAlg) || "ECDSA".equalsIgnoreCase(pubAlg);
            KeyboxEntry kb = wantEc ? sCachedEc : sCachedRsa;
            if (kb == null) {
                kb = wantEc ? sCachedRsa : sCachedEc;
            }
            if (kb == null || kb.privateKey == null || kb.chain == null || kb.chain.length == 0) {
                return chain;
            }

            String pifPatch = extractPifSecurityPatch(cr);
            byte[] patchedKeyDesc = patchKeyDescription(origAttestExt, pifPatch, kb);
            if (patchedKeyDesc == null) {
                return chain;
            }

            X509Certificate forgedLeaf = buildAndSignLeaf(origLeaf, kb, patchedKeyDesc);
            if (forgedLeaf == null) {
                return chain;
            }

            Certificate[] out = new Certificate[1 + kb.chain.length];
            out[0] = forgedLeaf;
            System.arraycopy(kb.chain, 0, out, 1, kb.chain.length);
            return out;
        } catch (Throwable ignored) {
            return chain;
        }
    }

    private static Application getCurrentApplication() {
        try {
            Class<?> at = Class.forName("android.app.ActivityThread");
            Method m = at.getMethod("currentApplication");
            return (Application) m.invoke(null);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static String getSystemProp(String key, String def) {
        try {
            Class<?> sp = Class.forName("android.os.SystemProperties");
            Method m = sp.getMethod("get", String.class, String.class);
            String val = (String) m.invoke(null, key, def);
            return (val == null || val.isEmpty()) ? def : val;
        } catch (Throwable ignored) {
            return def;
        }
    }

    private static String extractPifSecurityPatch(ContentResolver cr) {
        try {
            String raw = Settings.Global.getString(cr, SETTING_PIF_JSON);
            if (raw != null && raw.trim().length() > 2) {
                JSONObject obj = new JSONObject(raw);
                String sp = obj.optString("SECURITY_PATCH", "").trim();
                if (!sp.isEmpty()) return sp;
            }
        } catch (Throwable ignored) {
        }
        return "2026-11-05";
    }

    private static void ensureKeyboxLoaded(String rawXml) {
        int h = rawXml.hashCode();
        int l = rawXml.length();
        synchronized (CACHE_LOCK) {
            if (sCachedXmlHash == h && sCachedXmlLen == l && (sCachedEc != null || sCachedRsa != null)) {
                return;
            }
            sCachedEc = null;
            sCachedRsa = null;
            sCachedXmlHash = h;
            sCachedXmlLen = l;

            try {
                String cleanXml = rawXml.trim();
                if (cleanXml.startsWith("\uFEFF")) {
                    cleanXml = cleanXml.substring(1).trim();
                }
                XmlPullParser p = Xml.newPullParser();
                p.setInput(new StringReader(cleanXml));

                String currentAlg = null;
                String currentPrivPem = null;
                List<String> currentCertsPem = new ArrayList<>();

                int ev = p.getEventType();
                while (ev != XmlPullParser.END_DOCUMENT) {
                    if (ev == XmlPullParser.START_TAG) {
                        String tag = p.getName();
                        if ("Key".equalsIgnoreCase(tag)) {
                            String alg = p.getAttributeValue(null, "algorithm");
                            if (alg != null) {
                                String low = alg.toLowerCase(Locale.ROOT);
                                if (low.contains("ec")) currentAlg = "EC";
                                else if (low.contains("rsa")) currentAlg = "RSA";
                                else currentAlg = null;
                            } else {
                                currentAlg = null;
                            }
                            currentPrivPem = null;
                            currentCertsPem.clear();
                        } else if ("PrivateKey".equalsIgnoreCase(tag) && currentAlg != null) {
                            currentPrivPem = p.nextText();
                        } else if ("Certificate".equalsIgnoreCase(tag) && currentAlg != null) {
                            String certPem = p.nextText();
                            if (certPem != null && !certPem.trim().isEmpty()) {
                                currentCertsPem.add(certPem);
                            }
                        }
                    } else if (ev == XmlPullParser.END_TAG) {
                        if ("Key".equalsIgnoreCase(p.getName()) && currentAlg != null) {
                            if (currentPrivPem != null && !currentCertsPem.isEmpty()) {
                                KeyboxEntry entry = buildKeyboxEntry(currentAlg, currentPrivPem, currentCertsPem);
                                if (entry != null) {
                                    if ("EC".equals(currentAlg) && sCachedEc == null) {
                                        sCachedEc = entry;
                                    } else if ("RSA".equals(currentAlg) && sCachedRsa == null) {
                                        sCachedRsa = entry;
                                    }
                                }
                            }
                            currentAlg = null;
                            currentPrivPem = null;
                            currentCertsPem.clear();
                        }
                    }
                    ev = p.next();
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static KeyboxEntry buildKeyboxEntry(String alg, String privPem, List<String> certsPem) {
        try {
            PrivateKey pk = parsePrivateKey(alg, privPem);
            if (pk == null) return null;
            CertificateFactory cf = CertificateFactory.getInstance("X.509");
            List<X509Certificate> certList = new ArrayList<>(certsPem.size());
            for (String cpem : certsPem) {
                byte[] der = decodePemBody(cpem);
                if (der == null || der.length < 32) continue;
                X509Certificate cert = (X509Certificate) cf.generateCertificate(new ByteArrayInputStream(der));
                if (cert != null) certList.add(cert);
            }
            if (certList.isEmpty()) return null;
            return new KeyboxEntry(pk, certList.toArray(new X509Certificate[0]));
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static byte[] decodePemBody(String pem) {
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

    private static PrivateKey parsePrivateKey(String alg, String pem) {
        try {
            byte[] der = decodePemBody(pem);
            if (der == null || der.length < 16) return null;
            String upper = pem.toUpperCase(Locale.ROOT);
            KeyFactory kf = KeyFactory.getInstance(alg);

            if (upper.contains("BEGIN EC PRIVATE KEY")) {
                byte[] pkcs8 = wrapSec1EcToPkcs8(der);
                return kf.generatePrivate(new PKCS8EncodedKeySpec(pkcs8));
            }
            if (upper.contains("BEGIN RSA PRIVATE KEY")) {
                byte[] pkcs8 = wrapPkcs1RsaToPkcs8(der);
                return kf.generatePrivate(new PKCS8EncodedKeySpec(pkcs8));
            }
            try {
                return kf.generatePrivate(new PKCS8EncodedKeySpec(der));
            } catch (Throwable firstErr) {
                if ("EC".equals(alg)) {
                    return kf.generatePrivate(new PKCS8EncodedKeySpec(wrapSec1EcToPkcs8(der)));
                }
                return kf.generatePrivate(new PKCS8EncodedKeySpec(wrapPkcs1RsaToPkcs8(der)));
            }
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static byte[] wrapSec1EcToPkcs8(byte[] sec1Der) {
        byte[] curveOid = derOid("1.2.840.10045.3.1.7");
        byte[] cleanSec1 = sec1Der;
        try {
            List<DerNode> outer = parseDerElements(sec1Der);
            if (!outer.isEmpty()) {
                List<DerNode> fields = parseDerElements(outer.get(0).content);
                ByteArrayOutputStream stripped = new ByteArrayOutputStream();
                boolean hadParams = false;
                for (DerNode f : fields) {
                    if (f.tagClass == 2 && f.tagNum == 0 && f.content.length > 2) {
                        curveOid = f.content;
                        hadParams = true;
                        continue; // RFC 5915: move curve OID to PKCS#8 AlgorithmIdentifier only
                    }
                    stripped.write(f.raw, 0, f.raw.length);
                }
                if (hadParams && stripped.size() > 0) {
                    cleanSec1 = derTlv(new byte[]{0x30}, stripped.toByteArray());
                }
            }
        } catch (Throwable ignored) {
        }
        return derSeq(
                derInt(0),
                derSeq(derOid("1.2.840.10045.2.1"), curveOid),
                derOctet(cleanSec1)
        );
    }

    private static byte[] wrapPkcs1RsaToPkcs8(byte[] pkcs1Der) {
        return derSeq(
                derInt(0),
                derSeq(derOid("1.2.840.113549.1.1.1"), new byte[]{0x05, 0x00}),
                derOctet(pkcs1Der)
        );
    }

    private static int parseDerIntValue(byte[] content, int defVal) {
        try {
            if (content == null || content.length == 0 || content.length > 4) return defVal;
            return new BigInteger(content).intValue();
        } catch (Throwable ignored) {
            return defVal;
        }
    }

    private static boolean isStrongBoxChain(KeyboxEntry kb) {
        if (kb == null || kb.chain == null) return false;
        for (X509Certificate cert : kb.chain) {
            if (cert == null) continue;
            try {
                String subj = cert.getSubjectX500Principal() != null ? cert.getSubjectX500Principal().getName() : "";
                String iss = cert.getIssuerX500Principal() != null ? cert.getIssuerX500Principal().getName() : "";
                if (subj.contains("StrongBox") || iss.contains("StrongBox")) {
                    return true;
                }
            } catch (Throwable ignored) {
            }
        }
        return false;
    }

    private static boolean isAllZero(byte[] arr) {
        if (arr == null || arr.length == 0) return true;
        for (byte b : arr) {
            if (b != 0) return false;
        }
        return true;
    }

    private static byte[] forceLockedRootOfTrust(byte[] rotOuter, int attestVer, byte[] fallbackVbKey) {
        try {
            List<DerNode> seq = parseDerElements(rotOuter);
            if (seq.isEmpty()) return null;
            List<DerNode> fields = parseDerElements(seq.get(0).content);
            if (fields.size() < 3) return null;
            byte[] vbKey = fields.get(0).content;
            if (vbKey == null || vbKey.length != 32 || isAllZero(vbKey)) {
                vbKey = (fallbackVbKey != null && fallbackVbKey.length == 32 && !isAllZero(fallbackVbKey))
                        ? fallbackVbKey
                        : sha256("suslabs_vbkey_" + Build.FINGERPRINT);
            }
            if (attestVer <= 2 || fields.size() < 4) {
                return derSeq(derOctet(vbKey), derBool(true), derEnum(0));
            }
            byte[] vbHash = fields.get(3).content;
            if (vbHash == null || vbHash.length != 32 || isAllZero(vbHash)) {
                vbHash = resolveVerifiedBootHash();
            }
            return derSeq(derOctet(vbKey), derBool(true), derEnum(0), derOctet(vbHash));
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static byte[] patchKeyDescription(byte[] extValueDer, String securityPatch, KeyboxEntry kb) {
        try {
            List<DerNode> extWrap = parseDerElements(extValueDer);
            if (extWrap.isEmpty()) return null;
            byte[] kdBytes = extWrap.get(0).content;

            List<DerNode> kdOuter = parseDerElements(kdBytes);
            if (kdOuter.isEmpty()) return null;
            List<DerNode> kdFields = parseDerElements(kdOuter.get(0).content);
            if (kdFields.size() < 8) return null;

            // Check if kb.chain[0] is an RKP ATTEST_KEY (contains its own 1.3.6.1.4.1.11129.2.1.17 extension).
            // When present, inherit its version, SecurityLevel (StrongBox=2 / TEE=1), RootOfTrust, osVersion
            // and patch levels so the forged leaf matches the donor StrongBox/TEE ATTEST_KEY exactly.
            boolean strongBox = isStrongBoxChain(kb);
            byte[] outAttestVerRaw = kdFields.get(0).raw;
            byte[] outKmVerRaw = kdFields.get(2).raw;
            int outAttestVer = parseDerIntValue(kdFields.get(0).content, 100);
            int outSecLevel = strongBox ? 2 : 1;
            int outKmSecLevel = strongBox ? 2 : 1;

            TreeMap<Integer, byte[]> teeMap = new TreeMap<>();
            List<DerNode> teeNodes = parseDerElements(kdFields.get(7).content);
            byte[] existingVbKey = null;
            for (DerNode n : teeNodes) {
                if (n.tagClass == 2) {
                    teeMap.put(n.tagNum, n.raw);
                    if (n.tagNum == 704) {
                        existingVbKey = extractNonZeroVbKey(n.content);
                    }
                }
            }

            byte[] parentRotRaw = null;
            byte[] parentOsVerRaw = null;
            byte[] parentOsPatchRaw = null;
            byte[] parentVendorPatchRaw = null;
            byte[] parentBootPatchRaw = null;

            if (kb != null && kb.chain != null && kb.chain.length > 0 && kb.chain[0] != null) {
                byte[] parentExt = kb.chain[0].getExtensionValue(ATTESTATION_OID);
                if (parentExt != null && parentExt.length >= 8) {
                    try {
                        List<DerNode> pWrap = parseDerElements(parentExt);
                        if (!pWrap.isEmpty()) {
                            List<DerNode> pOuter = parseDerElements(pWrap.get(0).content);
                            if (!pOuter.isEmpty()) {
                                List<DerNode> pFields = parseDerElements(pOuter.get(0).content);
                                if (pFields.size() >= 8) {
                                    outAttestVerRaw = pFields.get(0).raw;
                                    outAttestVer = parseDerIntValue(pFields.get(0).content, outAttestVer);
                                    int pAttSec = parseDerIntValue(pFields.get(1).content, outSecLevel);
                                    outKmVerRaw = pFields.get(2).raw;
                                    int pKmSec = parseDerIntValue(pFields.get(3).content, outKmSecLevel);
                                    if (pAttSec >= 1 && pAttSec <= 2) outSecLevel = pAttSec;
                                    if (pKmSec >= 1 && pKmSec <= 2) outKmSecLevel = pKmSec;

                                    List<DerNode> pTeeNodes = parseDerElements(pFields.get(7).content);
                                    for (DerNode pn : pTeeNodes) {
                                        if (pn.tagClass != 2) continue;
                                        if (pn.tagNum == 704) {
                                            byte[] cleanRot = forceLockedRootOfTrust(pn.content, outAttestVer, existingVbKey);
                                            if (cleanRot != null) {
                                                parentRotRaw = derCtxExplicit(704, cleanRot);
                                            }
                                        } else if (pn.tagNum == 705) {
                                            parentOsVerRaw = pn.raw;
                                        } else if (pn.tagNum == 706) {
                                            parentOsPatchRaw = pn.raw;
                                        } else if (pn.tagNum == 718) {
                                            parentVendorPatchRaw = pn.raw;
                                        } else if (pn.tagNum == 719) {
                                            parentBootPatchRaw = pn.raw;
                                        }
                                    }
                                }
                            }
                        }
                    } catch (Throwable ignored) {
                    }
                }
            }

            if (parentRotRaw != null) {
                teeMap.put(704, parentRotRaw);
            } else {
                byte[] vbKey = (existingVbKey != null) ? existingVbKey : sha256("suslabs_vbkey_" + Build.FINGERPRINT);
                byte[] patchedRot;
                if (outAttestVer <= 2) {
                    patchedRot = derSeq(derOctet(vbKey), derBool(true), derEnum(0));
                } else {
                    byte[] vbHash = resolveVerifiedBootHash();
                    patchedRot = derSeq(derOctet(vbKey), derBool(true), derEnum(0), derOctet(vbHash));
                }
                teeMap.put(704, derCtxExplicit(704, patchedRot));
            }

            if (parentOsVerRaw != null) {
                teeMap.put(705, parentOsVerRaw);
            } else {
                int osVer = resolveRealOsVersionInt();
                if (osVer > 0) {
                    teeMap.put(705, derCtxExplicit(705, derInt(osVer)));
                }
            }

            int[] patchLevels = parsePatchLevels(securityPatch);
            if (parentOsPatchRaw != null) {
                teeMap.put(706, parentOsPatchRaw);
            } else if (patchLevels != null) {
                teeMap.put(706, derCtxExplicit(706, derInt(patchLevels[0])));
            }

            if (parentVendorPatchRaw != null) {
                teeMap.put(718, parentVendorPatchRaw);
            } else if (patchLevels != null && (outAttestVer >= 4 || REAL_SDK_INT >= 33 || teeMap.containsKey(718))) {
                teeMap.put(718, derCtxExplicit(718, derInt(patchLevels[1])));
            }

            if (parentBootPatchRaw != null) {
                teeMap.put(719, parentBootPatchRaw);
            } else if (patchLevels != null && (outAttestVer >= 4 || REAL_SDK_INT >= 33 || teeMap.containsKey(719))) {
                teeMap.put(719, derCtxExplicit(719, derInt(patchLevels[1])));
            }

            ByteArrayOutputStream teeOut = new ByteArrayOutputStream();
            for (Map.Entry<Integer, byte[]> e : teeMap.entrySet()) {
                byte[] v = e.getValue();
                teeOut.write(v, 0, v.length);
            }
            byte[] newTeeSeq = derTlv(new byte[]{0x30}, teeOut.toByteArray());

            return derSeq(
                    outAttestVerRaw,
                    derEnum(outSecLevel),
                    outKmVerRaw,
                    derEnum(outKmSecLevel),
                    kdFields.get(4).raw,
                    kdFields.get(5).raw,
                    kdFields.get(6).raw,
                    newTeeSeq
            );
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static byte[] extractNonZeroVbKey(byte[] rotOuter) {
        try {
            List<DerNode> seq = parseDerElements(rotOuter);
            if (seq.isEmpty()) return null;
            List<DerNode> fields = parseDerElements(seq.get(0).content);
            if (fields.isEmpty()) return null;
            byte[] k = fields.get(0).content;
            if (k.length == 32) {
                for (byte b : k) {
                    if (b != 0) return k;
                }
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static byte[] resolveVerifiedBootHash() {
        try {
            String hex = getSystemProp("ro.boot.vbmeta.digest", "").trim();
            if (hex.length() == 64) {
                byte[] out = new byte[32];
                for (int i = 0; i < 32; i++) {
                    int hi = Character.digit(hex.charAt(i * 2), 16);
                    int lo = Character.digit(hex.charAt(i * 2 + 1), 16);
                    if (hi < 0 || lo < 0) return sha256("suslabs_vbhash_" + Build.FINGERPRINT);
                    out[i] = (byte) ((hi << 4) | lo);
                }
                return out;
            }
        } catch (Throwable ignored) {
        }
        return sha256("suslabs_vbhash_" + Build.FINGERPRINT);
    }

    /**
     * Returns exact Android OS version integer (120000 for A12 ... 170000 for A17)
     * using REAL_RELEASE / REAL_SDK_INT captured before PIF spoofing mutates Build.VERSION.
     */
    private static int resolveRealOsVersionInt() {
        try {
            if (REAL_RELEASE != null && !REAL_RELEASE.isEmpty()) {
                String[] parts = REAL_RELEASE.trim().split("\\.");
                String majStr = parts.length > 0 ? parts[0].replaceAll("[^0-9]", "") : "";
                if (!majStr.isEmpty()) {
                    int major = Integer.parseInt(majStr);
                    int minor = 0;
                    int patch = 0;
                    if (parts.length > 1) {
                        String minStr = parts[1].replaceAll("[^0-9]", "");
                        if (!minStr.isEmpty()) minor = Integer.parseInt(minStr);
                    }
                    if (parts.length > 2) {
                        String patStr = parts[2].replaceAll("[^0-9]", "");
                        if (!patStr.isEmpty()) patch = Integer.parseInt(patStr);
                    }
                    if (major >= 11 && major <= 25) {
                        return major * 10000 + minor * 100 + patch;
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        switch (REAL_SDK_INT) {
            case 31:
            case 32: return 120000;
            case 33: return 130000;
            case 34: return 140000;
            case 35: return 150000;
            case 36: return 160000;
            case 37: return 170000;
            default: return Math.max(12, REAL_SDK_INT - 20) * 10000;
        }
    }

    private static int[] parsePatchLevels(String sp) {
        try {
            if (sp == null) return null;
            String digits = sp.replaceAll("[^0-9]", "");
            if (digits.length() >= 8) {
                int yyyymm = Integer.parseInt(digits.substring(0, 6));
                int yyyymmdd = Integer.parseInt(digits.substring(0, 8));
                return new int[]{yyyymm, yyyymmdd};
            }
            if (digits.length() == 6) {
                int yyyymm = Integer.parseInt(digits);
                return new int[]{yyyymm, yyyymm * 100 + 5};
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static byte[] sha256(String input) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            return md.digest(input.getBytes(StandardCharsets.UTF_8));
        } catch (Throwable ignored) {
            byte[] fallback = new byte[32];
            for (int i = 0; i < 32; i++) fallback[i] = (byte) (i + 1);
            return fallback;
        }
    }

    private static X509Certificate buildAndSignLeaf(X509Certificate origLeaf, KeyboxEntry kb, byte[] patchedKeyDesc) {
        try {
            boolean isEc = "EC".equalsIgnoreCase(kb.privateKey.getAlgorithm());
            String sigOid = "1.2.840.10045.4.3.2";
            String jcaAlg = "SHA256withECDSA";
            if (isEc) {
                int fieldBits = 256;
                try {
                    if (kb.privateKey instanceof ECPrivateKey) {
                        fieldBits = ((ECPrivateKey) kb.privateKey).getParams().getCurve().getField().getFieldSize();
                    }
                } catch (Throwable ignored) {
                }
                if (fieldBits >= 512) {
                    sigOid = "1.2.840.10045.4.3.4";
                    jcaAlg = "SHA512withECDSA";
                } else if (fieldBits >= 384) {
                    sigOid = "1.2.840.10045.4.3.3";
                    jcaAlg = "SHA384withECDSA";
                }
            } else {
                jcaAlg = "SHA256withRSA";
            }
            byte[] sigAlgId = isEc
                    ? derSeq(derOid(sigOid))
                    : derSeq(derOid("1.2.840.113549.1.1.11"), new byte[]{0x05, 0x00});

            BigInteger serial = origLeaf.getSerialNumber();
            if (serial == null || serial.signum() <= 0) {
                serial = BigInteger.ONE;
            }
            BigInteger parentSerial = kb.chain[0].getSerialNumber();
            if (parentSerial != null && serial.equals(parentSerial)) {
                serial = BigInteger.valueOf((System.currentTimeMillis() & 0x7FFFFFFFL) | 2L);
            }

            byte[] issuerDer = kb.chain[0].getSubjectX500Principal().getEncoded();
            byte[] subjectDer = origLeaf.getSubjectX500Principal().getEncoded();
            byte[] spkiDer = origLeaf.getPublicKey().getEncoded();

            Date parentNb = kb.chain[0].getNotBefore();
            Date parentNa = kb.chain[0].getNotAfter();
            Date notBefore = origLeaf.getNotBefore();
            Date notAfter = origLeaf.getNotAfter();
            long nowMs = System.currentTimeMillis();
            if (notBefore == null) notBefore = new Date(nowMs - 60000L);
            if (parentNb != null && notBefore.before(parentNb)) {
                notBefore = parentNb;
            }
            if (notAfter == null) {
                notAfter = parentNa != null ? parentNa : new Date(nowMs + 31536000000L);
            }
            if (parentNa != null && notAfter.after(parentNa)) {
                notAfter = parentNa;
            }
            if (notAfter.before(notBefore)) {
                notBefore = parentNb != null ? parentNb : new Date(nowMs - 60000L);
                notAfter = parentNa != null ? parentNa : new Date(nowMs + 86400000L);
            }
            byte[] validity = derSeq(derTime(notBefore), derTime(notAfter));

            byte[] kuVal = origLeaf.getExtensionValue(KEY_USAGE_OID);
            byte[] kuExt = (kuVal != null && kuVal.length > 2)
                    ? derSeq(derOid(KEY_USAGE_OID), derBool(true), kuVal)
                    : derSeq(derOid(KEY_USAGE_OID), derBool(true), derOctet(derBitString(new byte[]{(byte) 0x80}, 7)));

            byte[] bcVal = origLeaf.getExtensionValue(BASIC_CONSTRAINTS_OID);
            byte[] bcExt = (bcVal != null && bcVal.length > 2)
                    ? derSeq(derOid(BASIC_CONSTRAINTS_OID), derBool(true), bcVal)
                    : null;

            byte[] attExt = derSeq(derOid(ATTESTATION_OID), derOctet(patchedKeyDesc));
            byte[] extensions = derCtxExplicit(3, derSeq(bcExt, kuExt, attExt));

            byte[] tbs = derSeq(
                    derCtxExplicit(0, derInt(2)),
                    derBigInt(serial),
                    sigAlgId,
                    issuerDer,
                    validity,
                    subjectDer,
                    spkiDer,
                    extensions
            );

            Signature signer = Signature.getInstance(jcaAlg);
            signer.initSign(kb.privateKey);
            signer.update(tbs);
            byte[] sigBytes = signer.sign();

            byte[] certDer = derSeq(tbs, sigAlgId, derBitString(sigBytes, 0));
            CertificateFactory cf = CertificateFactory.getInstance("X.509");
            return (X509Certificate) cf.generateCertificate(new ByteArrayInputStream(certDer));
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static List<DerNode> parseDerElements(byte[] buf) {
        List<DerNode> out = new ArrayList<>();
        int pos = 0;
        int n = buf.length;
        while (pos < n) {
            int start = pos;
            int b0 = buf[pos++] & 0xFF;
            int tagClass = (b0 >> 6) & 0x03;
            int low = b0 & 0x1F;
            int tagNum;
            if (low == 0x1F) {
                tagNum = 0;
                while (pos < n) {
                    int b = buf[pos++] & 0xFF;
                    tagNum = (tagNum << 7) | (b & 0x7F);
                    if ((b & 0x80) == 0) break;
                }
            } else {
                tagNum = low;
            }
            if (pos >= n) break;
            int lb = buf[pos++] & 0xFF;
            int len;
            if (lb < 0x80) {
                len = lb;
            } else {
                int cnt = lb & 0x7F;
                if (cnt == 0 || pos + cnt > n) break;
                len = 0;
                for (int k = 0; k < cnt; k++) {
                    len = (len << 8) | (buf[pos++] & 0xFF);
                }
            }
            if (len < 0 || pos + len > n) break;
            byte[] content = new byte[len];
            System.arraycopy(buf, pos, content, 0, len);
            pos += len;
            byte[] raw = new byte[pos - start];
            System.arraycopy(buf, start, raw, 0, raw.length);
            out.add(new DerNode(tagClass, tagNum, raw, content));
        }
        return out;
    }

    private static byte[] derTlv(byte[] tag, byte[] content) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        out.write(tag, 0, tag.length);
        int len = content.length;
        if (len < 0x80) {
            out.write(len);
        } else if (len < 0x100) {
            out.write(0x81);
            out.write(len);
        } else if (len < 0x10000) {
            out.write(0x82);
            out.write((len >> 8) & 0xFF);
            out.write(len & 0xFF);
        } else {
            out.write(0x83);
            out.write((len >> 16) & 0xFF);
            out.write((len >> 8) & 0xFF);
            out.write(len & 0xFF);
        }
        out.write(content, 0, content.length);
        return out.toByteArray();
    }

    private static byte[] derSeq(byte[]... items) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (byte[] it : items) {
            if (it != null) out.write(it, 0, it.length);
        }
        return derTlv(new byte[]{0x30}, out.toByteArray());
    }

    private static byte[] derInt(int val) {
        return derBigInt(BigInteger.valueOf(val));
    }

    private static byte[] derBigInt(BigInteger val) {
        return derTlv(new byte[]{0x02}, val.toByteArray());
    }

    private static byte[] derEnum(int val) {
        return derTlv(new byte[]{0x0A}, new byte[]{(byte) val});
    }

    private static byte[] derBool(boolean val) {
        return derTlv(new byte[]{0x01}, new byte[]{(byte) (val ? 0xFF : 0x00)});
    }

    private static byte[] derOctet(byte[] data) {
        return derTlv(new byte[]{0x04}, data);
    }

    private static byte[] derBitString(byte[] data, int unusedBits) {
        byte[] payload = new byte[1 + data.length];
        payload[0] = (byte) unusedBits;
        System.arraycopy(data, 0, payload, 1, data.length);
        return derTlv(new byte[]{0x03}, payload);
    }

    private static byte[] derOid(String oidStr) {
        String[] parts = oidStr.split("\\.");
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        int first = Integer.parseInt(parts[0]) * 40 + Integer.parseInt(parts[1]);
        out.write(first);
        for (int i = 2; i < parts.length; i++) {
            int p = Integer.parseInt(parts[i]);
            if (p == 0) {
                out.write(0);
            } else {
                byte[] tmp = new byte[5];
                int idx = 0;
                while (p > 0) {
                    tmp[idx++] = (byte) (p & 0x7F);
                    p >>>= 7;
                }
                for (int k = idx - 1; k >= 0; k--) {
                    out.write((tmp[k] & 0x7F) | (k > 0 ? 0x80 : 0));
                }
            }
        }
        return derTlv(new byte[]{0x06}, out.toByteArray());
    }

    private static byte[] derCtxExplicit(int tagNum, byte[] inner) {
        byte[] tagBytes;
        if (tagNum < 31) {
            tagBytes = new byte[]{(byte) (0xA0 | tagNum)};
        } else {
            byte[] tmp = new byte[5];
            int idx = 0;
            int v = tagNum;
            while (v > 0) {
                tmp[idx++] = (byte) (v & 0x7F);
                v >>>= 7;
            }
            tagBytes = new byte[1 + idx];
            tagBytes[0] = (byte) 0xBF;
            for (int k = 0; k < idx; k++) {
                int src = idx - 1 - k;
                tagBytes[1 + k] = (byte) ((tmp[src] & 0x7F) | (src > 0 ? 0x80 : 0));
            }
        }
        return derTlv(tagBytes, inner);
    }

    private static byte[] derTime(Date date) {
        Calendar cal = Calendar.getInstance(TimeZone.getTimeZone("UTC"), Locale.US);
        cal.setTime(date);
        int year = cal.get(Calendar.YEAR);
        if (year >= 1950 && year <= 2049) {
            SimpleDateFormat sdf = new SimpleDateFormat("yyMMddHHmmss'Z'", Locale.US);
            sdf.setTimeZone(TimeZone.getTimeZone("UTC"));
            return derTlv(new byte[]{0x17}, sdf.format(date).getBytes(StandardCharsets.US_ASCII));
        } else {
            SimpleDateFormat sdf = new SimpleDateFormat("yyyyMMddHHmmss'Z'", Locale.US);
            sdf.setTimeZone(TimeZone.getTimeZone("UTC"));
            return derTlv(new byte[]{0x18}, sdf.format(date).getBytes(StandardCharsets.US_ASCII));
        }
    }
}

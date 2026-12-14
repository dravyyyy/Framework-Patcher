package com.internal;

import android.app.Application;
import android.content.ContentResolver;
import android.os.Build;
import android.os.Process;
import android.provider.Settings;
import android.util.Base64;
import android.util.Xml;

import org.json.JSONObject;
import org.xmlpull.v1.XmlPullParser;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.StringReader;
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
import java.security.spec.PKCS8EncodedKeySpec;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;
import java.util.TreeMap;

/**
 * Pure-Java Keybox Attestation Engine for framework.jar (zero native .so, zero hidden BouncyCastle APIs).
 * Intercepts AndroidKeyStoreSpi.engineGetCertificateChain() return values for attestation keys
 * containing OID 1.3.6.1.4.1.11129.2.1.17, patches RootOfTrust (locked + verified) and patch levels,
 * and re-signs the leaf certificate with the user's loaded keybox.xml EC/RSA key + certificate chain.
 */
public final class KeyboxEngine {

    private static final String ATTESTATION_OID = "1.3.6.1.4.1.11129.2.1.17";
    private static final String KEY_USAGE_OID = "2.5.29.15";
    private static final String SETTING_KEYBOX_ENABLED = "suslabs_keybox_enabled";
    private static final String SETTING_KEYBOX_XML = "suslabs_keybox_xml";
    private static final String SETTING_PIF_JSON = "suslabs_pif_json";

    private static final Object CACHE_LOCK = new Object();
    private static int sCachedXmlHash = 0;
    private static int sCachedXmlLen = 0;
    private static KeyboxEntry sCachedEc = null;
    private static KeyboxEntry sCachedRsa = null;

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

    public static Certificate[] hackCertificateChain(Certificate[] chain) {
        try {
            if (Process.myUid() < 10000) return chain;
            if (chain == null || chain.length == 0) return chain;
            if (!(chain[0] instanceof X509Certificate)) return chain;

            X509Certificate origLeaf = (X509Certificate) chain[0];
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
            byte[] patchedKeyDesc = patchKeyDescription(origAttestExt, pifPatch);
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
        return Build.VERSION.SECURITY_PATCH != null ? Build.VERSION.SECURITY_PATCH : "";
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
        StringBuilder sb = new StringBuilder();
        String[] lines = pem.split("\\r?\\n");
        for (String line : lines) {
            String t = line.trim();
            if (t.isEmpty() || t.startsWith("-----")) continue;
            sb.append(t);
        }
        if (sb.length() == 0) return null;
        return Base64.decode(sb.toString(), Base64.DEFAULT);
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
        try {
            List<DerNode> outer = parseDerElements(sec1Der);
            if (!outer.isEmpty()) {
                List<DerNode> fields = parseDerElements(outer.get(0).content);
                for (DerNode f : fields) {
                    if (f.tagClass == 2 && f.tagNum == 0 && f.content.length > 2) {
                        curveOid = f.content;
                        break;
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return derSeq(
                derInt(0),
                derSeq(derOid("1.2.840.10045.2.1"), curveOid),
                derOctet(sec1Der)
        );
    }

    private static byte[] wrapPkcs1RsaToPkcs8(byte[] pkcs1Der) {
        return derSeq(
                derInt(0),
                derSeq(derOid("1.2.840.113549.1.1.1"), new byte[]{0x05, 0x00}),
                derOctet(pkcs1Der)
        );
    }

    private static byte[] patchKeyDescription(byte[] extValueDer, String securityPatch) {
        try {
            List<DerNode> extWrap = parseDerElements(extValueDer);
            if (extWrap.isEmpty()) return null;
            byte[] kdBytes = extWrap.get(0).content;

            List<DerNode> kdOuter = parseDerElements(kdBytes);
            if (kdOuter.isEmpty()) return null;
            List<DerNode> kdFields = parseDerElements(kdOuter.get(0).content);
            if (kdFields.size() < 8) return null;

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

            byte[] vbKey = (existingVbKey != null) ? existingVbKey : sha256("suslabs_vbkey_" + Build.FINGERPRINT);
            byte[] vbHash = resolveVerifiedBootHash();
            byte[] patchedRot = derSeq(
                    derOctet(vbKey),
                    derBool(true),
                    derEnum(0),
                    derOctet(vbHash)
            );
            teeMap.put(704, derCtxExplicit(704, patchedRot));

            int osVer = parseOsVersionInt();
            if (osVer > 0) {
                teeMap.put(705, derCtxExplicit(705, derInt(osVer)));
            }
            int[] patchLevels = parsePatchLevels(securityPatch);
            if (patchLevels != null) {
                teeMap.put(706, derCtxExplicit(706, derInt(patchLevels[0])));
                teeMap.put(718, derCtxExplicit(718, derInt(patchLevels[1])));
                teeMap.put(719, derCtxExplicit(719, derInt(patchLevels[1])));
            }

            ByteArrayOutputStream teeOut = new ByteArrayOutputStream();
            for (Map.Entry<Integer, byte[]> e : teeMap.entrySet()) {
                byte[] v = e.getValue();
                teeOut.write(v, 0, v.length);
            }
            byte[] newTeeSeq = derTlv(new byte[]{0x30}, teeOut.toByteArray());

            return derSeq(
                    kdFields.get(0).raw,
                    derEnum(1),
                    kdFields.get(2).raw,
                    derEnum(1),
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

    private static int parseOsVersionInt() {
        try {
            String rel = Build.VERSION.RELEASE != null ? Build.VERSION.RELEASE.trim() : "";
            String[] parts = rel.split("\\.");
            int major = parts.length > 0 ? Integer.parseInt(parts[0].replaceAll("[^0-9]", "")) : 15;
            int minor = (parts.length > 1 && !parts[1].isEmpty()) ? Integer.parseInt(parts[1].replaceAll("[^0-9]", "")) : 0;
            int patch = (parts.length > 2 && !parts[2].isEmpty()) ? Integer.parseInt(parts[2].replaceAll("[^0-9]", "")) : 0;
            return major * 10000 + minor * 100 + patch;
        } catch (Throwable ignored) {
            return 160000;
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
            byte[] sigAlgId = isEc
                    ? derSeq(derOid("1.2.840.10045.4.3.2"))
                    : derSeq(derOid("1.2.840.113549.1.1.11"), new byte[]{0x05, 0x00});

            BigInteger serial = origLeaf.getSerialNumber();
            if (serial == null || serial.signum() <= 0) {
                serial = BigInteger.ONE;
            }

            byte[] issuerDer = kb.chain[0].getSubjectX500Principal().getEncoded();
            byte[] subjectDer = origLeaf.getSubjectX500Principal().getEncoded();
            byte[] spkiDer = origLeaf.getPublicKey().getEncoded();

            Date notBefore = origLeaf.getNotBefore();
            Date notAfter = origLeaf.getNotAfter();
            if (notBefore == null) notBefore = new Date(System.currentTimeMillis() - 86400000L);
            if (notAfter == null) notAfter = new Date(System.currentTimeMillis() + 31536000000L);
            byte[] validity = derSeq(derTime(notBefore), derTime(notAfter));

            byte[] kuVal = origLeaf.getExtensionValue(KEY_USAGE_OID);
            byte[] kuExt = (kuVal != null && kuVal.length > 2)
                    ? derSeq(derOid(KEY_USAGE_OID), derBool(true), kuVal)
                    : derSeq(derOid(KEY_USAGE_OID), derBool(true), derOctet(derBitString(new byte[]{(byte) 0x80}, 7)));

            byte[] attExt = derSeq(derOid(ATTESTATION_OID), derOctet(patchedKeyDesc));
            byte[] extensions = derCtxExplicit(3, derSeq(kuExt, attExt));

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

            Signature signer = Signature.getInstance(isEc ? "SHA256withECDSA" : "SHA256withRSA");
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

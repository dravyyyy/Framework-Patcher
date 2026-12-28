package android.security.spoof;

import android.os.Build;
import android.os.SystemProperties;
import android.util.Base64;
import android.util.Log;

import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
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
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;

import javax.xml.parsers.DocumentBuilder;
import javax.xml.parsers.DocumentBuilderFactory;

/**
 * Pure-Java X.509 v3 Leaf Attestation Forger & Cryptographic Signer (Android 12-17).
 * Uses only standard java.security.* APIs and a self-contained ASN.1 DER engine so
 * Strong Integrity works natively inside framework.jar with zero BouncyCastle version
 * conflicts, zero Tricky Store dependency, and zero root module service scripts.
 */
public final class KeyboxAttestationForger {
    private static final String TAG = "NativeSpoofHook";
    public static final String ATTESTATION_OID = "1.3.6.1.4.1.11129.2.1.17";

    // DER-encoded OID 1.3.6.1.4.1.11129.2.1.17
    private static final byte[] ATTESTATION_OID_DER = new byte[] {
        0x06, 0x0a, 0x2b, 0x06, 0x01, 0x04, 0x01, (byte) 0xd6, 0x79, 0x02, 0x01, 0x11
    };

    // AlgorithmIdentifier SEQUENCE { OID ecdsa-with-SHA256 (1.2.840.10045.4.3.2) }
    private static final byte[] ALG_ECDSA_SHA256 = new byte[] {
        0x30, 0x0a, 0x06, 0x08, 0x2a, (byte) 0x86, 0x48, (byte) 0xce, 0x3d, 0x04, 0x03, 0x02
    };

    // AlgorithmIdentifier SEQUENCE { OID sha256WithRSAEncryption (1.2.840.113549.1.1.11), NULL }
    private static final byte[] ALG_RSA_SHA256 = new byte[] {
        0x30, 0x0d, 0x06, 0x09, 0x2a, (byte) 0x86, 0x48, (byte) 0x86, (byte) 0xf7, 0x0d, 0x01, 0x01, 0x0b, 0x05, 0x00
    };

    // AlgorithmIdentifier SEQUENCE { OID rsaEncryption (1.2.840.113549.1.1.1), NULL }
    private static final byte[] PKCS8_RSA_ALG = new byte[] {
        0x30, 0x0d, 0x06, 0x09, 0x2a, (byte) 0x86, 0x48, (byte) 0x86, (byte) 0xf7, 0x0d, 0x01, 0x01, 0x01, 0x05, 0x00
    };

    // OIDs for SEC1 -> PKCS#8 EC wrapping
    private static final byte[] OID_ID_EC_PUBLIC_KEY = new byte[] {
        0x06, 0x07, 0x2a, (byte) 0x86, 0x48, (byte) 0xce, 0x3d, 0x02, 0x01
    };
    private static final byte[] OID_SECP256R1 = new byte[] {
        0x06, 0x08, 0x2a, (byte) 0x86, 0x48, (byte) 0xce, 0x3d, 0x03, 0x01, 0x07
    };
    private static final byte[] OID_SECP384R1 = new byte[] {
        0x06, 0x05, 0x2b, (byte) 0x81, 0x04, 0x00, 0x22
    };

    public static final class KeyboxEntry {
        public final String algorithm; // "EC" or "RSA"
        public final PrivateKey privateKey;
        public final X509Certificate[] certChain;

        public KeyboxEntry(String algorithm, PrivateKey privateKey, X509Certificate[] certChain) {
            this.algorithm = algorithm;
            this.privateKey = privateKey;
            this.certChain = certChain;
        }
    }

    public static final class ParsedKeybox {
        public final KeyboxEntry ecKey;
        public final KeyboxEntry rsaKey;

        public ParsedKeybox(KeyboxEntry ecKey, KeyboxEntry rsaKey) {
            this.ecKey = ecKey;
            this.rsaKey = rsaKey;
        }

        public KeyboxEntry pickFor(String leafKeyAlg) {
            if (leafKeyAlg != null && leafKeyAlg.toUpperCase(Locale.US).contains("RSA")) {
                return rsaKey != null ? rsaKey : ecKey;
            }
            return ecKey != null ? ecKey : rsaKey;
        }

        public boolean isValid() {
            return ecKey != null || rsaKey != null;
        }
    }

    private static volatile String sCachedXmlHash = null;
    private static volatile ParsedKeybox sCachedKeybox = null;
    private static volatile java.security.KeyPair sSoftAttestKeyPair = null;

    private static java.security.KeyPair getOrCreateSoftAttestKeyPair() throws Exception {
        if (sSoftAttestKeyPair == null) {
            synchronized (KeyboxAttestationForger.class) {
                if (sSoftAttestKeyPair == null) {
                    java.security.KeyPairGenerator kpg = java.security.KeyPairGenerator.getInstance("EC");
                    kpg.initialize(new java.security.spec.ECGenParameterSpec("secp256r1"));
                    sSoftAttestKeyPair = kpg.generateKeyPair();
                }
            }
        }
        return sSoftAttestKeyPair;
    }

    private KeyboxAttestationForger() {}

    public static boolean hasAttestationExtension(Certificate[] chain) {
        if (chain == null || chain.length == 0 || !(chain[0] instanceof X509Certificate)) {
            return false;
        }
        try {
            byte[] ext = ((X509Certificate) chain[0]).getExtensionValue(ATTESTATION_OID);
            return ext != null && ext.length > 0;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static ParsedKeybox parseKeyboxXml(String xmlContent) {
        if (xmlContent == null || xmlContent.trim().isEmpty()) {
            return null;
        }
        String hash = sha256Hex(xmlContent.getBytes(StandardCharsets.UTF_8));
        if (hash != null && hash.equals(sCachedXmlHash) && sCachedKeybox != null) {
            return sCachedKeybox;
        }
        try {
            DocumentBuilderFactory dbFactory = DocumentBuilderFactory.newInstance();
            DocumentBuilder dBuilder = dbFactory.newDocumentBuilder();
            Document doc = dBuilder.parse(new ByteArrayInputStream(xmlContent.getBytes(StandardCharsets.UTF_8)));
            doc.getDocumentElement().normalize();

            NodeList keyNodes = doc.getElementsByTagName("Key");
            KeyboxEntry ecEntry = null;
            KeyboxEntry rsaEntry = null;
            CertificateFactory cf = CertificateFactory.getInstance("X.509");

            for (int i = 0; i < keyNodes.getLength(); i++) {
                if (!(keyNodes.item(i) instanceof Element)) continue;
                Element keyEl = (Element) keyNodes.item(i);
                String algAttr = keyEl.getAttribute("algorithm");
                String normAlg = (algAttr != null && algAttr.toLowerCase(Locale.US).contains("rsa")) ? "RSA" : "EC";

                NodeList privNodes = keyEl.getElementsByTagName("PrivateKey");
                if (privNodes.getLength() == 0) continue;
                String privPem = privNodes.item(0).getTextContent();
                PrivateKey privKey = parsePrivateKeyPem(privPem, normAlg);
                if (privKey == null) continue;

                NodeList certNodes = keyEl.getElementsByTagName("Certificate");
                List<X509Certificate> certs = new ArrayList<>();
                for (int c = 0; c < certNodes.getLength(); c++) {
                    String certPem = certNodes.item(c).getTextContent().trim();
                    if (certPem.contains("-----BEGIN CERTIFICATE-----")) {
                        Certificate cert = cf.generateCertificate(
                                new ByteArrayInputStream(certPem.getBytes(StandardCharsets.UTF_8)));
                        if (cert instanceof X509Certificate) {
                            certs.add((X509Certificate) cert);
                        }
                    }
                }
                if (certs.isEmpty()) continue;

                KeyboxEntry entry = new KeyboxEntry(normAlg, privKey, certs.toArray(new X509Certificate[0]));
                if ("RSA".equals(normAlg)) {
                    if (rsaEntry == null) rsaEntry = entry;
                } else {
                    if (ecEntry == null) ecEntry = entry;
                }
            }

            ParsedKeybox parsed = new ParsedKeybox(ecEntry, rsaEntry);
            if (parsed.isValid()) {
                sCachedXmlHash = hash;
                sCachedKeybox = parsed;
                Log.i(TAG, "Keybox parsed cleanly (EC=" + (ecEntry != null ? ecEntry.certChain.length + " certs" : "none")
                        + ", RSA=" + (rsaEntry != null ? rsaEntry.certChain.length + " certs" : "none") + ")");
                return parsed;
            }
        } catch (Throwable t) {
            Log.e(TAG, "Failed parsing keybox XML with PrivateKey: " + t.getMessage());
        }
        return null;
    }

    public static Certificate[] forgeChain(
            Certificate[] origChain,
            String keyboxXml,
            String spoofRelease,
            String spoofSecurityPatch) {
        if (origChain == null || origChain.length == 0 || !(origChain[0] instanceof X509Certificate)) {
            return null;
        }
        ParsedKeybox kb = parseKeyboxXml(keyboxXml);
        if (kb == null || !kb.isValid()) {
            return null;
        }

        try {
            X509Certificate origLeaf = (X509Certificate) origChain[0];
            String leafAlg = origLeaf.getPublicKey() != null ? origLeaf.getPublicKey().getAlgorithm() : "EC";
            KeyboxEntry entry = kb.pickFor(leafAlg);
            if (entry == null || entry.privateKey == null || entry.certChain == null || entry.certChain.length == 0) {
                return null;
            }

            String subjName = origLeaf.getSubjectX500Principal() != null ? origLeaf.getSubjectX500Principal().getName() : "";
            String issName  = origLeaf.getIssuerX500Principal()  != null ? origLeaf.getIssuerX500Principal().getName()  : "";
            boolean isInnerAttestLeaf = (origChain.length == 1) && !issName.isEmpty() && !issName.equals(subjName);
            boolean isAppAttestKey = (origChain.length >= 2)
                    && (subjName.contains("App Attest Key") || origLeaf.getBasicConstraints() >= 0);

            java.security.KeyPair softKp = (isInnerAttestLeaf || isAppAttestKey) ? getOrCreateSoftAttestKeyPair() : null;
            boolean isRsaSigner = !isInnerAttestLeaf && "RSA".equals(entry.algorithm);
            byte[] sigAlgDer = isRsaSigner ? ALG_RSA_SHA256 : ALG_ECDSA_SHA256;
            String jcaSigAlg = isRsaSigner ? "SHA256withRSA" : "SHA256withECDSA";
            PrivateKey signingKey = isInnerAttestLeaf ? softKp.getPrivate() : entry.privateKey;

            byte[] leafDer = origLeaf.getEncoded();
            DerNode certSeq = readTlv(leafDer, 0);
            List<DerNode> certChildren = readChildren(certSeq.val);
            if (certChildren.isEmpty()) return null;

            List<DerNode> tbsChildren = readChildren(certChildren.get(0).val);
            if (tbsChildren.size() < 6) return null;

            int idx = 0;
            List<byte[]> newTbsFields = new ArrayList<>();
            if (tbsChildren.get(0).tagClass == 2 && tbsChildren.get(0).tagNum == 0) {
                newTbsFields.add(tbsChildren.get(0).raw); // version [0]
                idx = 1;
            } else {
                newTbsFields.add(derCtxExplicit(0, derInt(2))); // force v3
            }

            if (tbsChildren.size() < idx + 6) return null;

            newTbsFields.add(tbsChildren.get(idx).raw);                                  // serialNumber
            newTbsFields.add(sigAlgDer);                                                 // signature AlgorithmIdentifier
            newTbsFields.add(isInnerAttestLeaf
                    ? tbsChildren.get(idx + 2).raw
                    : entry.certChain[0].getSubjectX500Principal().getEncoded());         // issuer
            newTbsFields.add(tbsChildren.get(idx + 3).raw);                              // validity
            newTbsFields.add(tbsChildren.get(idx + 4).raw);                              // subject
            newTbsFields.add(isAppAttestKey
                    ? softKp.getPublic().getEncoded()
                    : origLeaf.getPublicKey().getEncoded());                             // public key

            int osVerInt = (android.os.Build.VERSION.SDK_INT < 33) ? 120000 : (parseOsVersionInt(spoofRelease));
            int osPatchYm = parsePatchYm(spoofSecurityPatch);
            int fullPatchYmd = parsePatchYmd(spoofSecurityPatch);

            boolean patchedAttest = false;
            for (int i = idx + 6; i < tbsChildren.size(); i++) {
                DerNode child = tbsChildren.get(i);
                if (child.tagClass == 2 && child.tagNum == 3) {
                    DerNode extSeq = readTlv(child.val, 0);
                    List<DerNode> exts = readChildren(extSeq.val);
                    List<byte[]> rebuiltExts = new ArrayList<>();
                    for (DerNode ext : exts) {
                        List<DerNode> extParts = readChildren(ext.val);
                        if (!extParts.isEmpty() && Arrays.equals(extParts.get(0).raw, ATTESTATION_OID_DER)) {
                            byte[] patchedExt = patchAttestationExtension(extParts, osVerInt, osPatchYm, fullPatchYmd);
                            rebuiltExts.add(patchedExt != null ? patchedExt : ext.raw);
                            patchedAttest = (patchedExt != null);
                        } else {
                            rebuiltExts.add(ext.raw);
                        }
                    }
                    newTbsFields.add(derCtxExplicit(3, derSeq(rebuiltExts)));
                } else {
                    newTbsFields.add(child.raw);
                }
            }

            byte[] newTbsDer = derSeq(newTbsFields);
            Signature signer = Signature.getInstance(jcaSigAlg);
            signer.initSign(signingKey);
            signer.update(newTbsDer);
            byte[] sigBytes = signer.sign();

            byte[] bitStringBody = new byte[sigBytes.length + 1];
            bitStringBody[0] = 0x00;
            System.arraycopy(sigBytes, 0, bitStringBody, 1, sigBytes.length);

            List<byte[]> finalCertParts = new ArrayList<>(3);
            finalCertParts.add(newTbsDer);
            finalCertParts.add(sigAlgDer);
            finalCertParts.add(derTlv(0x03, bitStringBody));
            byte[] finalCertDer = derSeq(finalCertParts);

            CertificateFactory cf = CertificateFactory.getInstance("X.509");
            X509Certificate forgedLeaf = (X509Certificate) cf.generateCertificate(new ByteArrayInputStream(finalCertDer));

            Certificate[] outChain;
            if (isInnerAttestLeaf) {
                outChain = new Certificate[] { forgedLeaf };
            } else {
                outChain = new Certificate[entry.certChain.length + 1];
                outChain[0] = forgedLeaf;
                System.arraycopy(entry.certChain, 0, outChain, 1, entry.certChain.length);
            }

            Log.i(TAG, "Forged & signed leaf cert with keybox " + entry.algorithm
                    + " key (attestPatched=" + patchedAttest + ", osVer=" + osVerInt
                    + ", patch=" + fullPatchYmd + ", chainLen=" + outChain.length + ")");
            return outChain;
        } catch (Throwable t) {
            Log.e(TAG, "Leaf certificate forging failed: " + t.getMessage(), t);
            return null;
        }
    }

    private static byte[] patchAttestationExtension(
            List<DerNode> extParts, int osVerInt, int osPatchYm, int fullPatchYmd) {
        try {
            DerNode octNode = extParts.get(extParts.size() - 1);
            DerNode kdSeq = readTlv(octNode.val, 0);
            List<DerNode> kd = readChildren(kdSeq.val);
            if (kd.size() < 8) return null;

            List<DerNode> teeChildren = readChildren(kd.get(7).val);
            TreeMap<Integer, byte[]> teeMap = new TreeMap<>();
            for (DerNode c : teeChildren) {
                if (c.tagClass == 2) {
                    if (c.tagNum == 704 || c.tagNum == 705 || c.tagNum == 706 || c.tagNum == 718 || c.tagNum == 719) {
                        continue;
                    }
                    teeMap.put(c.tagNum, c.raw);
                }
            }

            byte[] verifiedBootKey = buildVerifiedBootKey();
            byte[] verifiedBootHash = buildVerifiedBootHash();
            List<byte[]> rotParts = new ArrayList<>(4);
            rotParts.add(derOctets(verifiedBootKey));
            rotParts.add(derBool(true));          // deviceLocked = TRUE
            rotParts.add(derEnum(0));             // verifiedBootState = 0 (VERIFIED / GREEN)
            rotParts.add(derOctets(verifiedBootHash));
            teeMap.put(704, derCtxExplicit(704, derSeq(rotParts)));

            if (osVerInt > 0) teeMap.put(705, derCtxExplicit(705, derInt(osVerInt)));
            if (osPatchYm > 0) teeMap.put(706, derCtxExplicit(706, derInt(osPatchYm)));
            if (fullPatchYmd > 0) {
                teeMap.put(718, derCtxExplicit(718, derInt(fullPatchYmd)));
                teeMap.put(719, derCtxExplicit(719, derInt(fullPatchYmd)));
            }

            List<byte[]> sortedTee = new ArrayList<>(teeMap.size());
            for (Map.Entry<Integer, byte[]> e : teeMap.entrySet()) {
                sortedTee.add(e.getValue());
            }

            byte[] attVerRaw = (osVerInt >= 140000) ? derInt(300) : kd.get(0).raw;
            byte[] kmVerRaw  = (osVerInt >= 140000) ? derInt(300) : kd.get(2).raw;
            List<byte[]> newKd = new ArrayList<>(8);
            newKd.add(attVerRaw);          // attestationVersion
            newKd.add(derEnum(1));         // attestationSecurityLevel = TEE
            newKd.add(kmVerRaw);           // keymasterVersion
            newKd.add(derEnum(1));         // keymasterSecurityLevel = TEE
            newKd.add(kd.get(4).raw);      // attestationChallenge (PRESERVED VERBATIM)
            newKd.add(kd.get(5).raw);      // uniqueId
            newKd.add(kd.get(6).raw);      // softwareEnforced
            newKd.add(derSeq(sortedTee));  // teeEnforced

            List<byte[]> rebuiltExt = new ArrayList<>(extParts.size());
            for (int i = 0; i < extParts.size() - 1; i++) {
                rebuiltExt.add(extParts.get(i).raw);
            }
            rebuiltExt.add(derOctets(derSeq(newKd)));
            return derSeq(rebuiltExt);
        } catch (Throwable t) {
            Log.e(TAG, "Failed patching attestation extension: " + t.getMessage());
            return null;
        }
    }

    private static PrivateKey parsePrivateKeyPem(String pem, String expectedAlg) {
        if (pem == null) return null;
        try {
            String trimmed = pem.trim();
            boolean isPkcs1Rsa = trimmed.contains("BEGIN RSA PRIVATE KEY");
            boolean isSec1Ec = trimmed.contains("BEGIN EC PRIVATE KEY");

            String b64 = trimmed
                    .replaceAll("-----BEGIN [A-Z0-9 ]+-----", "")
                    .replaceAll("-----END [A-Z0-9 ]+-----", "")
                    .replaceAll("\\s+", "");
            if (b64.isEmpty()) return null;

            byte[] raw = Base64.decode(b64, Base64.DEFAULT);
            byte[] pkcs8;
            if (isPkcs1Rsa) {
                pkcs8 = wrapPkcs1RsaToPkcs8(raw);
                expectedAlg = "RSA";
            } else if (isSec1Ec) {
                pkcs8 = wrapSec1EcToPkcs8(raw);
                expectedAlg = "EC";
            } else {
                pkcs8 = raw;
            }

            try {
                return KeyFactory.getInstance(expectedAlg).generatePrivate(new PKCS8EncodedKeySpec(pkcs8));
            } catch (Throwable firstErr) {
                String alt = "RSA".equals(expectedAlg) ? "EC" : "RSA";
                return KeyFactory.getInstance(alt).generatePrivate(new PKCS8EncodedKeySpec(pkcs8));
            }
        } catch (Throwable t) {
            Log.e(TAG, "Failed parsing PrivateKey (" + expectedAlg + "): " + t.getMessage());
            return null;
        }
    }

    private static byte[] wrapPkcs1RsaToPkcs8(byte[] pkcs1) {
        List<byte[]> parts = new ArrayList<>(3);
        parts.add(derInt(0));
        parts.add(PKCS8_RSA_ALG);
        parts.add(derOctets(pkcs1));
        return derSeq(parts);
    }

    private static byte[] wrapSec1EcToPkcs8(byte[] sec1) {
        byte[] curveOid = containsSubarray(sec1, OID_SECP384R1) ? OID_SECP384R1 : OID_SECP256R1;
        List<byte[]> algParts = new ArrayList<>(2);
        algParts.add(OID_ID_EC_PUBLIC_KEY);
        algParts.add(curveOid);
        List<byte[]> parts = new ArrayList<>(3);
        parts.add(derInt(0));
        parts.add(derSeq(algParts));
        parts.add(derOctets(sec1));
        return derSeq(parts);
    }

    private static boolean containsSubarray(byte[] haystack, byte[] needle) {
        if (haystack == null || needle == null || needle.length == 0 || haystack.length < needle.length) return false;
        outer:
        for (int i = 0; i <= haystack.length - needle.length; i++) {
            for (int j = 0; j < needle.length; j++) {
                if (haystack[i + j] != needle[j]) continue outer;
            }
            return true;
        }
        return false;
    }

    private static byte[] buildVerifiedBootKey() {
        String seed = "vbk:" + Build.FINGERPRINT + ":" + Build.DEVICE;
        return sha256Bytes(seed.getBytes(StandardCharsets.UTF_8));
    }

    private static byte[] buildVerifiedBootHash() {
        String digestHex = SystemProperties.get("ro.boot.vbmeta.digest", "").trim();
        if (digestHex.length() == 64) {
            byte[] parsed = hexToBytes(digestHex);
            if (parsed != null && parsed.length == 32) {
                boolean allZero = true;
                for (byte b : parsed) {
                    if (b != 0) {
                        allZero = false;
                        break;
                    }
                }
                if (!allZero) return parsed;
            }
        }
        String seed = "vbh:" + Build.FINGERPRINT + ":" + Build.ID;
        return sha256Bytes(seed.getBytes(StandardCharsets.UTF_8));
    }

    private static int parseOsVersionInt(String rel) {
        String s = (rel != null && !rel.trim().isEmpty()) ? rel.trim() : Build.VERSION.RELEASE;
        if (s == null || s.isEmpty()) return Build.VERSION.SDK_INT >= 37 ? 170000 : 160000;
        String[] parts = s.replaceAll("[^0-9.]", "").split("\\.");
        int major = 0, minor = 0, patch = 0;
        try {
            if (parts.length > 0 && !parts[0].isEmpty()) major = Integer.parseInt(parts[0]);
            if (parts.length > 1 && !parts[1].isEmpty()) minor = Integer.parseInt(parts[1]);
            if (parts.length > 2 && !parts[2].isEmpty()) patch = Integer.parseInt(parts[2]);
        } catch (Throwable ignored) {}
        if (major <= 0) major = (Build.VERSION.SDK_INT >= 37 ? 17 : 16);
        return major * 10000 + minor * 100 + patch;
    }

    private static int parsePatchYm(String patch) {
        String p = (patch != null && !patch.trim().isEmpty()) ? patch.trim() : Build.VERSION.SECURITY_PATCH;
        if (p == null) return 202611;
        String digits = p.replaceAll("[^0-9]", "");
        if (digits.length() >= 6) {
            try { return Integer.parseInt(digits.substring(0, 6)); } catch (Throwable ignored) {}
        }
        return 202611;
    }

    private static int parsePatchYmd(String patch) {
        String p = (patch != null && !patch.trim().isEmpty()) ? patch.trim() : Build.VERSION.SECURITY_PATCH;
        if (p == null) return 20261105;
        String digits = p.replaceAll("[^0-9]", "");
        if (digits.length() >= 8) {
            try { return Integer.parseInt(digits.substring(0, 8)); } catch (Throwable ignored) {}
        } else if (digits.length() == 6) {
            try { return Integer.parseInt(digits + "05"); } catch (Throwable ignored) {}
        }
        return 20261105;
    }

    private static byte[] sha256Bytes(byte[] data) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(data);
        } catch (Throwable t) {
            byte[] fallback = new byte[32];
            for (int i = 0; i < 32; i++) fallback[i] = (byte) (i * 7 + 3);
            return fallback;
        }
    }

    private static String sha256Hex(byte[] data) {
        byte[] d = sha256Bytes(data);
        StringBuilder sb = new StringBuilder(d.length * 2);
        for (byte b : d) sb.append(String.format(Locale.US, "%02x", b & 0xFF));
        return sb.toString();
    }

    private static byte[] hexToBytes(String hex) {
        if (hex == null || (hex.length() & 1) != 0) return null;
        int len = hex.length() / 2;
        byte[] out = new byte[len];
        for (int i = 0; i < len; i++) {
            int hi = Character.digit(hex.charAt(i * 2), 16);
            int lo = Character.digit(hex.charAt(i * 2 + 1), 16);
            if (hi < 0 || lo < 0) return null;
            out[i] = (byte) ((hi << 4) | lo);
        }
        return out;
    }

    private static final class DerNode {
        final int tagClass;
        final int tagNum;
        final int end;
        final byte[] raw;
        final byte[] val;

        DerNode(int tagClass, int tagNum, int end, byte[] raw, byte[] val) {
            this.tagClass = tagClass;
            this.tagNum = tagNum;
            this.end = end;
            this.raw = raw;
            this.val = val;
        }
    }

    private static DerNode readTlv(byte[] buf, int pos) {
        int start = pos;
        int b0 = buf[pos++] & 0xFF;
        int tagClass = (b0 >> 6) & 0x03;
        int tagNum = b0 & 0x1F;
        if (tagNum == 0x1F) {
            tagNum = 0;
            while (true) {
                int nb = buf[pos++] & 0xFF;
                tagNum = (tagNum << 7) | (nb & 0x7F);
                if ((nb & 0x80) == 0) break;
            }
        }
        int lb = buf[pos++] & 0xFF;
        int length;
        if (lb < 0x80) {
            length = lb;
        } else {
            int nbytes = lb & 0x7F;
            length = 0;
            for (int i = 0; i < nbytes; i++) length = (length << 8) | (buf[pos++] & 0xFF);
        }
        int valStart = pos;
        int valEnd = pos + length;
        return new DerNode(
                tagClass, tagNum, valEnd,
                Arrays.copyOfRange(buf, start, valEnd),
                Arrays.copyOfRange(buf, valStart, valEnd));
    }

    private static List<DerNode> readChildren(byte[] seqVal) {
        List<DerNode> out = new ArrayList<>();
        int pos = 0;
        while (pos < seqVal.length) {
            DerNode node = readTlv(seqVal, pos);
            out.add(node);
            pos = node.end;
        }
        return out;
    }

    private static byte[] derLen(int n) {
        if (n < 0x80) return new byte[] { (byte) n };
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        int tmp = n;
        byte[] rev = new byte[4];
        int cnt = 0;
        while (tmp > 0) {
            rev[cnt++] = (byte) (tmp & 0xFF);
            tmp >>>= 8;
        }
        baos.write(0x80 | cnt);
        for (int i = cnt - 1; i >= 0; i--) baos.write(rev[i]);
        return baos.toByteArray();
    }

    private static byte[] derTlv(int tagByte, byte[] body) {
        byte[] len = derLen(body.length);
        byte[] out = new byte[1 + len.length + body.length];
        out[0] = (byte) tagByte;
        System.arraycopy(len, 0, out, 1, len.length);
        System.arraycopy(body, 0, out, 1 + len.length, body.length);
        return out;
    }

    private static byte[] derCtxExplicit(int tagNum, byte[] inner) {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        if (tagNum < 31) {
            baos.write(0xA0 | tagNum);
        } else {
            baos.write(0xBF);
            byte[] rev = new byte[5];
            int cnt = 0;
            int v = tagNum;
            rev[cnt++] = (byte) (v & 0x7F);
            v >>>= 7;
            while (v > 0) {
                rev[cnt++] = (byte) ((v & 0x7F) | 0x80);
                v >>>= 7;
            }
            for (int i = cnt - 1; i >= 0; i--) baos.write(rev[i]);
        }
        byte[] len = derLen(inner.length);
        baos.write(len, 0, len.length);
        baos.write(inner, 0, inner.length);
        return baos.toByteArray();
    }

    private static byte[] derInt(int val) {
        return derTlv(0x02, BigInteger.valueOf(val).toByteArray());
    }

    private static byte[] derEnum(int val) {
        return derTlv(0x0A, BigInteger.valueOf(val).toByteArray());
    }

    private static byte[] derBool(boolean val) {
        return new byte[] { 0x01, 0x01, (byte) (val ? 0xFF : 0x00) };
    }

    private static byte[] derOctets(byte[] data) {
        return derTlv(0x04, data);
    }

    private static byte[] derSeq(List<byte[]> items) {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        for (byte[] it : items) baos.write(it, 0, it.length);
        return derTlv(0x30, baos.toByteArray());
    }
}

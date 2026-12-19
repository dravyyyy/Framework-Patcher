# Framework-Patcher audit notes

Audit date: 2026-12-20

## Changes made in this pass

- Reject browser-originated cross-origin POST requests before consuming APK/JAR upload bodies. This supplements CORS; CORS by itself is not a CSRF defense.
- Replaced the hard-coded default `suslabs123` keystore password with a process-local cryptographically random password. Set `SUSLABS_KS_PASS` when a stable password is intentionally required across server restarts.
- Added regression tests for the localhost origin allowlist and explicit allowed origins.

## Validation performed

- `python -m pytest -q`: 6 tests passed.
- `python -m compileall -q server.py ffp_bridge.py`: passed.
- All `patches/*.json` profiles parsed successfully.
- Bundled `tools/APKEditor-1.4.9.jar` passed ZIP CRC validation.

## Remaining security and integrity risks

1. **Device-integrity semantics:** this project intentionally contains Play Integrity/attestation spoofing, root concealment, APK signature-verification bypass, and `FLAG_SECURE` disabling functionality. These are not integrity-hardening features; they weaken or circumvent platform security controls. This audit did not modify or extend those mechanisms.
2. **Unauthenticated network service:** the Python server defaults to loopback, but setting `HOST=0.0.0.0` exposes powerful APK/JAR processing endpoints without user authentication. Do not expose it directly to an untrusted network. Use a trusted reverse proxy with authentication and TLS, or keep it bound to loopback.
3. **CI supply-chain pinning:** GitHub Actions dependencies use version tags (for example `actions/checkout@v4`) and the FrameworkForgePatcher fallback clones the upstream default branch at build time. Pin actions to reviewed commit SHAs and vendor/clone the upstream project at a reviewed immutable commit to make builds reproducible and reduce supply-chain risk.
4. **Release permissions:** the workflow has `contents: write` because it publishes releases. Separate build and publish jobs, and grant write permission only to the publish job if the pipeline is refactored.
5. **Signing trust:** the generated Sus Labs keystore is self-signed and is not an Android platform signing key. A successful APK signature check does not make the APK trusted by the OS or preserve the original platform signature.
6. **Scope of testing:** this pass is a static and regression-test audit, not a full Android device/ROM integration test. Successful Python tests do not prove that every generated framework JAR/APK will boot on every ROM/API combination.

## Recommended next verification

Run the build against clean, legally obtained stock images for each supported Android API/ROM family, install only on a recoverable test device, and verify boot, package-manager behavior, SELinux denials, DEX checksums, ZIP alignment, and rollback. Review upstream source changes before updating vendored code.

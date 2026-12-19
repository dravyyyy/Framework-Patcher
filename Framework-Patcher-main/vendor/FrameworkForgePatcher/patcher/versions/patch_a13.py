"""Per-version patch profile for Android 13 (API 33 / MIUI 14)."""

PROFILE = {
    "sdk_key": "a13",
    "api_level": 33,
    "label": "Android 13 (API 33 / MIUI 14)",
    "dex_version": "035",
    "dex_header_bytes": 112,
    "axml_root_pref": "preference-headers",
    "supports_keystore2": True,
    "supports_screen_capture_internal": False,
    "supports_screen_capture_params": False,
    "embed_in_suslabs": True,
    "enable_flag_secure": False,
}


def apply_version_profile(patcher_cfg: dict) -> dict:
    merged = dict(patcher_cfg)
    merged.update(PROFILE)
    return merged

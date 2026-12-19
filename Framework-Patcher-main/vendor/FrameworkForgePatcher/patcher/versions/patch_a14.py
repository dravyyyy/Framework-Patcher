"""Per-version patch profile for Android 14 (API 34 / HyperOS 1)."""

PROFILE = {
    "sdk_key": "a14",
    "api_level": 34,
    "label": "Android 14 (API 34 / HyperOS 1)",
    "dex_version": "035",
    "dex_header_bytes": 112,
    "axml_root_pref": "PreferenceScreen",
    "supports_keystore2": True,
    "supports_screen_capture_internal": False,
    "supports_screen_capture_params": True,
    "embed_in_suslabs": True,
    "enable_flag_secure": False,
}


def apply_version_profile(patcher_cfg: dict) -> dict:
    merged = dict(patcher_cfg)
    merged.update(PROFILE)
    return merged

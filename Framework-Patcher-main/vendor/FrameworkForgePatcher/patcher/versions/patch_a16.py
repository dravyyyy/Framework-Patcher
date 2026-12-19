"""Per-version patch profile for Android 16 (API 36 / HyperOS 3)."""

PROFILE = {
    "sdk_key": "a16",
    "api_level": 36,
    "label": "Android 16 (API 36 / HyperOS 3)",
    "dex_version": "035",
    "dex_header_bytes": 112,
    "axml_root_pref": "PreferenceScreen",
    "supports_keystore2": True,
    "supports_screen_capture_internal": True,
    "supports_screen_capture_params": True,
    "embed_in_suslabs": True,
    "enable_flag_secure": False,
}


def apply_version_profile(patcher_cfg: dict) -> dict:
    merged = dict(patcher_cfg)
    merged.update(PROFILE)
    return merged

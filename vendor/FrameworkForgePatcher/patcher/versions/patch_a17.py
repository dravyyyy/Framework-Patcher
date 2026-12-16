"""Per-version patch profile for Android 17 (API 37 / HyperOS 4)."""

PROFILE = {
    "sdk_key": "a17",
    "api_level": 37,
    "label": "Android 17 (API 37 / HyperOS 4)",
    "dex_version": "041",
    "dex_header_bytes": 120,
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

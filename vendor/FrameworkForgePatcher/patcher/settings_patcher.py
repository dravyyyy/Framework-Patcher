import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

from .common import assemble_smali, disassemble_dex, run_cmd, sha256_file
try:
    from .common import sanitize_smali_dir
except ImportError:
    def sanitize_smali_dir(_smali_dir: Path) -> None:
        return None


def _load_server_module():
    candidates = []
    for env_key in ("FRAMEWORK_PATCHER_ROOT", "GITHUB_WORKSPACE"):
        val = os.environ.get(env_key)
        if val:
            candidates.append(Path(val))
    candidates.append(Path.cwd())
    candidates.extend(Path(__file__).resolve().parents)
    candidates.append(Path.home() / "Framework-Patcher")

    seen = set()
    for base in candidates:
        bstr = str(base)
        if bstr in seen:
            continue
        seen.add(bstr)
        if (base / "server.py").is_file():
            if bstr not in sys.path:
                sys.path.insert(0, bstr)
            import server
            return server
    raise RuntimeError("Could not locate server.py for pure-Python BinaryAxml Settings.apk patching")


def _inject_fragment_axml(
    server_mod, xml_bytes: bytes, frag_cls: str, key: str, title: str, summary: str
) -> tuple[bytes, bool]:
    axml = server_mod.BinaryAxml(xml_bytes)
    if frag_cls in axml.strings:
        return xml_bytes, False

    root = axml.root_tag()
    if root not in ("preference-headers", "PreferenceScreen"):
        return xml_bytes, False

    insert_idx = -1
    for idx, (t, _) in enumerate(axml.chunks):
        if t == server_mod.RES_XML_START_ELEMENT_TYPE:
            insert_idx = idx + 1
            break
    if insert_idx < 0:
        return xml_bytes, False

    icon_rid = server_mod._extract_native_icon_res_id(axml)

    axml.ensure_attr_name("icon", server_mod.ATTR_ICON)
    axml.ensure_attr_name("title", server_mod.ATTR_TITLE)
    axml.ensure_attr_name("summary", server_mod.ATTR_SUMMARY)
    axml.ensure_attr_name("fragment", server_mod.ATTR_FRAGMENT)
    if root == "PreferenceScreen":
        axml.ensure_attr_name("key", server_mod.ATTR_KEY)
    ns_idx = axml.get_android_ns_idx()

    if root == "preference-headers":
        new_chunks = [
            axml.make_start_element(
                "header",
                [
                    (ns_idx, "icon", server_mod.ATTR_ICON, server_mod.TYPE_REFERENCE, icon_rid),
                    (ns_idx, "title", server_mod.ATTR_TITLE, server_mod.TYPE_STRING, title),
                    (ns_idx, "summary", server_mod.ATTR_SUMMARY, server_mod.TYPE_STRING, summary),
                    (ns_idx, "fragment", server_mod.ATTR_FRAGMENT, server_mod.TYPE_STRING, frag_cls),
                ],
            ),
            axml.make_end_element("header"),
        ]
    else:
        existing_tags = axml.element_tags()
        pref_tag = "Preference"
        for candidate_tag in (
            "com.android.settingslib.miuisettings.preference.ValuePreference",
            "androidx.preference.Preference",
            "com.android.settings.widget.HomepagePreference",
        ):
            if candidate_tag in existing_tags:
                pref_tag = candidate_tag
                break
        new_chunks = [
            axml.make_start_element(
                pref_tag,
                [
                    (ns_idx, "icon", server_mod.ATTR_ICON, server_mod.TYPE_REFERENCE, icon_rid),
                    (ns_idx, "title", server_mod.ATTR_TITLE, server_mod.TYPE_STRING, title),
                    (ns_idx, "key", server_mod.ATTR_KEY, server_mod.TYPE_STRING, key),
                    (ns_idx, "summary", server_mod.ATTR_SUMMARY, server_mod.TYPE_STRING, summary),
                    (ns_idx, "fragment", server_mod.ATTR_FRAGMENT, server_mod.TYPE_STRING, frag_cls),
                ],
            ),
            axml.make_end_element(pref_tag),
        ]

    axml.chunks[insert_idx:insert_idx] = new_chunks
    return axml.to_bytes(), True


def _pick_target_xml(server_mod, zin: zipfile.ZipFile, preferred_paths: list[str]) -> str:
    names = set(zin.namelist())
    for p in preferred_paths:
        if p in names:
            try:
                root = server_mod.BinaryAxml(zin.read(p)).root_tag()
                if root in ("preference-headers", "PreferenceScreen"):
                    return p
            except Exception:
                pass
    return server_mod._find_settings_headers_entry(zin) or server_mod._find_advance_settings_entry(zin)


def _assemble_ui_dex(
    smali_sources: list[tuple[Path, str]], seed_dex: Path, work_dir: Path, out_dex: Path
) -> None:
    stage = work_dir / "ui_smali_stage"
    if stage.exists():
        shutil.rmtree(stage)
    disassemble_dex(seed_dex, stage)
    smali_root = stage / "smali"
    if smali_root.exists():
        shutil.rmtree(smali_root)
    smali_root.mkdir(parents=True, exist_ok=True)
    for src_dir, rel_pkg in smali_sources:
        dst_dir = smali_root / rel_pkg
        dst_dir.mkdir(parents=True, exist_ok=True)
        for sf in sorted(src_dir.glob("*.smali")):
            shutil.copy2(sf, dst_dir / sf.name)
    sanitize_smali_dir(smali_root)
    assemble_smali(stage, out_dex)


def patch_settings(
    settings_in: Path,
    settings_out: Path,
    spoof_dir: Path,
    notif_dir: Path,
    patches_dir: Path,
    work_dir: Path,
    include_spoof_ui: bool = True,
    include_notif_ui: bool = True,
):
    labels = (["SPOOF UI"] if include_spoof_ui else []) + (["CN NOTIF FIX UI"] if include_notif_ui else [])
    if not labels:
        print("[i] Skipping Settings.apk (no UI features selected).")
        return

    print("\n" + "=" * 65)
    print(f">>> PATCHING SETTINGS.APK [A12-A17 RESOURCE-FREE AXML] ({' + '.join(labels)})")
    print("=" * 65)

    server_mod = _load_server_module()
    settings_work = work_dir / "settings"
    if settings_work.exists():
        shutil.rmtree(settings_work)
    settings_work.mkdir(parents=True, exist_ok=True)

    smali_sources: list[tuple[Path, str]] = []
    marker_classes: set[str] = set()
    if include_spoof_ui:
        smali_sources.append((spoof_dir / "smali/com/android/settings/spoof", "com/android/settings/spoof"))
        marker_classes.add("Lcom/android/settings/spoof/SpoofSettingsFragment;")
    if include_notif_ui:
        smali_sources.append((notif_dir / "smali/com/android/settings/notiffix", "com/android/settings/notiffix"))
        marker_classes.add("Lcom/android/settings/notiffix/NotifFixSettingsFragment;")

    seed_dex = spoof_dir / "bin/classes.dex"
    if not seed_dex.is_file():
        raise RuntimeError(f"Seed classes.dex not found at {seed_dex}")

    ui_dex = settings_work / "ffp_ui.dex"
    print("[*] Assembling FFP Settings UI Smali into standalone DEX...")
    _assemble_ui_dex(smali_sources, seed_dex, settings_work, ui_dex)
    dex_bytes = ui_dex.read_bytes()
    print(f"[+] Built UI DEX ({len(dex_bytes)} bytes, SHA-256: {sha256_file(ui_dex)})")

    unaligned = settings_work / "Settings_unaligned.apk"
    patched_xml_map: dict[str, bytes] = {}

    with zipfile.ZipFile(settings_in, "r") as zin:
        names = zin.namelist()
        if "AndroidManifest.xml" not in names:
            raise RuntimeError("AndroidManifest.xml not found inside Settings.apk")

        entries_to_add = []
        if include_spoof_ui:
            xml_path = _pick_target_xml(
                server_mod,
                zin,
                ["res/xml/other_personal_settings.xml", "res/xml/additional_settings.xml"],
            )
            if not xml_path:
                raise RuntimeError("Could not locate any target Settings menu XML in Settings.apk")
            entries_to_add.append((
                xml_path,
                "com.android.settings.spoof.SpoofSettingsFragment",
                "device_spoof_pif_settings",
                "Spoofing & integrity",
                "Play Integrity, keybox, app spoofing & FLAG_SECURE",
            ))

        if include_notif_ui:
            xml_path = _pick_target_xml(
                server_mod,
                zin,
                ["res/xml/notification_status_bar_settings.xml", "res/xml/other_personal_settings.xml"],
            )
            if not xml_path:
                raise RuntimeError("Could not locate any target Notification Settings XML in Settings.apk")
            entries_to_add.append((
                xml_path,
                "com.android.settings.notiffix.NotifFixSettingsFragment",
                "cn_notif_fix_settings",
                "CN notification fix",
                "Keep GMS/FCM push alive without switching ROM to Global",
            ))

        for xml_path, frag_cls, key, title, summary in entries_to_add:
            cur_bytes = patched_xml_map.get(xml_path) or zin.read(xml_path)
            new_bytes, changed = _inject_fragment_axml(server_mod, cur_bytes, frag_cls, key, title, summary)
            patched_xml_map[xml_path] = new_bytes
            status = "injected" if changed else "already present"
            print(f"[+] AXML {xml_path}: {frag_cls} ({status})")

        existing_dexes = [n for n in names if re.match(r"^classes\d*\.dex$", n)]
        replace_dex_name = ""
        for dname in existing_dexes:
            try:
                _, classes = server_mod.dex_info(zin.read(dname))
            except Exception:
                classes = set()
            if classes & marker_classes:
                replace_dex_name = dname
                break

        if replace_dex_name:
            target_dex_name = replace_dex_name
            print(f"[*] Updating existing FFP UI DEX slot: {target_dex_name}")
        else:
            next_idx = (max(server_mod.dex_sort_key(n) for n in existing_dexes) + 1) if existing_dexes else 2
            target_dex_name = "classes.dex" if not existing_dexes else f"classes{next_idx}.dex"
            print(f"[+] Appending FFP UI DEX as: {target_dex_name}")

        with zipfile.ZipFile(unaligned, "w") as zout:
            for info in zin.infolist():
                fn = info.filename
                if info.is_dir():
                    continue
                if fn in patched_xml_map:
                    data = patched_xml_map[fn]
                elif replace_dex_name and fn == target_dex_name:
                    data = dex_bytes
                else:
                    data = zin.read(fn)

                zi = zipfile.ZipInfo(fn)
                zi.date_time = info.date_time
                zi.compress_type = (
                    zipfile.ZIP_STORED
                    if (fn == target_dex_name or fn == "resources.arsc" or fn.endswith(".so"))
                    else info.compress_type
                )
                zi.external_attr = info.external_attr
                zout.writestr(zi, data, compress_type=zi.compress_type)

            if not replace_dex_name:
                zi = zipfile.ZipInfo(target_dex_name)
                zi.compress_type = zipfile.ZIP_STORED
                zout.writestr(zi, dex_bytes, compress_type=zipfile.ZIP_STORED)

    settings_out.parent.mkdir(parents=True, exist_ok=True)
    print(f"[*] Zipaligning Settings.apk -> {settings_out}...")
    run_cmd(["zipalign", "-f", "-p", "4", str(unaligned), str(settings_out)])
    print(
        f"[+] Generated Settings.apk ({settings_out.stat().st_size / 1024 / 1024:.2f} MB, SHA-256: {sha256_file(settings_out)})"
    )

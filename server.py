#!/usr/bin/env python3
"""
CorePatch Studio — APKEditor-backed DEX patching backend
Directly patches framework DEX files and rebuilds Android 17 outputs as DEX 041
(120-byte headers), then repacks with uncompressed STORE + exact 4-byte ZipAlign.

Zero external Python dependencies (Python standard library + Java + bundled APKEditor).
Run locally:  python3 server.py
GitHub Actions: python3 server.py --inject input.jar output.jar --kit gphotos --api 37
"""

import hashlib
import json
import os
import re
import shutil
import secrets
import struct
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.parse
import urllib.request
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TOOLS_DIR = Path(os.environ.get("TOOLS_DIR", str(BASE_DIR / "tools"))).resolve()
APKEDITOR_VERSION = "1.4.9"
APKEDITOR_JAR = TOOLS_DIR / f"APKEditor-{APKEDITOR_VERSION}.jar"
# Use a dedicated writable temp work directory for APKEditor projects/archives.
APKEDITOR_WORK_DIR = Path(
    os.environ.get("APKEDITOR_WORK_DIR", str(Path(tempfile.gettempdir()) / "corepatch-apkeditor-work"))
).resolve()

HOST = os.environ.get("HOST", "127.0.0.1")  # set HOST=0.0.0.0 explicitly to expose on the LAN
PORT = int(os.environ.get("PORT", "8080"))
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "250")) * 1024 * 1024
APKEDITOR_XMX = os.environ.get("APKEDITOR_XMX", os.environ.get("SMALI_XMX", "1536m")).strip() or "1536m"
# APKEditor is memory-hungry on framework DEX files; two concurrent workers
# keep parallelism without multiplying JVM heaps beyond common CI limits.
DEX_MAX_WORKERS = max(1, min(4, int(os.environ.get("DEX_MAX_WORKERS", str(os.cpu_count() or 4)))))
_TOOLS_LOCK = threading.Lock()
MAX_CONCURRENT_JOBS = max(1, int(os.environ.get("MAX_CONCURRENT_JOBS", "2")))
_JOB_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_JOBS)
EXTRA_ALLOWED_ORIGINS = {o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()}
APKEDITOR_DECODE_TIMEOUT = max(60, int(os.environ.get("APKEDITOR_DECODE_TIMEOUT", "600")))


def _origin_allowed(origin: str) -> bool:
    if not origin:
        return False
    o = origin.rstrip("/")
    if o in EXTRA_ALLOWED_ORIGINS:
        return True
    return re.fullmatch(r"https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?", o) is not None

INST_DESC = "Landroid/app/Instrumentation;"
APM_DESC = "Landroid/app/ApplicationPackageManager;"
SYSPROP_DESC = "Landroid/os/SystemProperties;"
SETTINGS_GLOBAL_DESC = "Landroid/provider/Settings$Global;"
SETTINGS_SECURE_DESC = "Landroid/provider/Settings$Secure;"
PPU_DESC = "Lcom/internal/PixelPropsUtils;"
RHU_DESC = "Lcom/internal/RootHideUtils;"

VALID_KITS = (
    "gphotos",
    "gphotos_120fps",
    "root_hide",
    "gphotos+root_hide",
    "gphotos_120fps+root_hide",
    "suslabs_framework",
    "ffp_pif",
    "ffp_pif+root_hide",
    "ffp_pif+gphotos_120fps",
    "ffp_pif+gphotos_120fps+root_hide",
)


PATCH_PROFILES_DIR = BASE_DIR / "patches"


def api_to_android_version(requested_api: int) -> int:
    if requested_api <= 32:
        return 12
    if requested_api == 33:
        return 13
    if requested_api == 34:
        return 14
    if requested_api == 35:
        return 15
    if requested_api == 36:
        return 16
    return 17


def load_android_patch_profile(requested_api: int) -> tuple[str, dict]:
    ver = api_to_android_version(requested_api)
    pf = PATCH_PROFILES_DIR / f"android_{ver}.json"
    if pf.exists():
        return pf.name, json.loads(pf.read_text(encoding="utf-8"))
    return f"builtin_android_{ver}", {
        "android_version": ver,
        "dex_api": max(requested_api, 29),
        "framework": {"ffp_pif": ver >= 13, "hook_sysprops": True, "hook_settings": True},
        "services": [],
        "miui-services": [],
    }


DEX_VERSION_TO_API = {
    "035": 23,
    "037": 24,
    "038": 26,
    "039": 28,
    "040": 30,
    "041": 35,
}


# ---------------------------------------------------------------------------
# Smali Templates (Android 17 / HyperOS 4 Safe — Zero A14 GMS Spoofing)
# ---------------------------------------------------------------------------

def build_pixel_props_smali(include_120fps: bool, suslabs_toggles: bool = True) -> str:
    header = """.class public Lcom/internal/PixelPropsUtils;
.super Ljava/lang/Object;

# 0 = unknown, 1 = spoof active, -1 = spoof disabled via Sus Labs
.field private static volatile sPhotosState:I

.method public constructor <init>()V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method private static isSettingEnabled(Landroid/content/Context;Ljava/lang/String;I)Z
    .locals 2

    :try_start_0
    if-eqz p0, :cond_ret_def
    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;
    move-result-object v0
    if-eqz v0, :cond_ret_def
    invoke-static {v0, p1, p2}, Landroid/provider/Settings$Global;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I
    move-result v0
    if-eqz v0, :cond_ret_false
    const/4 v0, 0x1
    return v0

    :cond_ret_false
    const/4 v0, 0x0
    return v0
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :catch_0

    :catch_0
    :cond_ret_def
    if-eqz p2, :cond_def_false
    const/4 v0, 0x1
    return v0

    :cond_def_false
    const/4 v0, 0x0
    return v0
.end method

.method private static setPropValue(Ljava/lang/String;Ljava/lang/Object;)V
    .locals 7

    :try_start_0
    const-class v0, Landroid/os/Build;
    invoke-virtual {v0, p0}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;
    move-result-object v0

    const/4 v1, 0x1
    invoke-virtual {v0, v1}, Ljava/lang/reflect/Field;->setAccessible(Z)V

    :try_end_0a
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0a} :catch_0
    :try_start_ref
    const/4 v1, 0x0
    invoke-virtual {v0, v1, p1}, Ljava/lang/reflect/Field;->set(Ljava/lang/Object;Ljava/lang/Object;)V
    invoke-virtual {v0, v1}, Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v1
    if-eqz v1, :cond_try_unsafe
    invoke-virtual {v1, p1}, Ljava/lang/Object;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_try_unsafe
    return-void
    :try_end_ref
    .catch Ljava/lang/Throwable; {:try_start_ref .. :try_end_ref} :cond_try_unsafe
    :try_start_0b

    :cond_try_unsafe
    const-string v1, "jdk.internal.misc.Unsafe"
    invoke-static {v1}, Ljava/lang/Class;->forName(Ljava/lang/String;)Ljava/lang/Class;
    move-result-object v1

    const-string v2, "THE_ONE"
    invoke-virtual {v1, v2}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;
    move-result-object v2
    const/4 v3, 0x1
    invoke-virtual {v2, v3}, Ljava/lang/reflect/Field;->setAccessible(Z)V
    const/4 v3, 0x0
    invoke-virtual {v2, v3}, Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v2

    const/4 v3, 0x1
    new-array v3, v3, [Ljava/lang/Class;
    const/4 v4, 0x0
    const-class v5, Ljava/lang/reflect/Field;
    aput-object v5, v3, v4

    const/4 v4, 0x1
    new-array v4, v4, [Ljava/lang/Object;
    const/4 v5, 0x0
    aput-object v0, v4, v5

    const-string v5, "staticFieldBase"
    invoke-virtual {v1, v5, v3}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;
    move-result-object v5
    invoke-virtual {v5, v2, v4}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v5

    const-string v6, "staticFieldOffset"
    invoke-virtual {v1, v6, v3}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;
    move-result-object v6
    invoke-virtual {v6, v2, v4}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v6

    const/4 v3, 0x3
    new-array v3, v3, [Ljava/lang/Class;
    const/4 v4, 0x0
    const-class v0, Ljava/lang/Object;
    aput-object v0, v3, v4
    const/4 v4, 0x1
    sget-object v0, Ljava/lang/Long;->TYPE:Ljava/lang/Class;
    aput-object v0, v3, v4
    const/4 v4, 0x2
    const-class v0, Ljava/lang/Object;
    aput-object v0, v3, v4

    const-string v0, "putReference"
    invoke-virtual {v1, v0, v3}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;
    move-result-object v0

    const/4 v4, 0x3
    new-array v4, v4, [Ljava/lang/Object;
    const/4 v1, 0x0
    aput-object v5, v4, v1
    const/4 v1, 0x1
    aput-object v6, v4, v1
    const/4 v1, 0x2
    aput-object p1, v4, v1
    invoke-virtual {v0, v2, v4}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0b .. :try_end_0} :catch_0

    :catch_0
    return-void
.end method
"""

    game_toggle_guard = ""
    if suslabs_toggles:
        game_toggle_guard = """    const-string v0, "suslabs_120fps"
    const/4 v1, 0x1
    invoke-static {p0, v0, v1}, Lcom/internal/PixelPropsUtils;->isSettingEnabled(Landroid/content/Context;Ljava/lang/String;I)Z
    move-result v0
    if-eqz v0, :cond_no_mod

"""

    game_helper = ""
    game_branches = ""
    if include_120fps:
        game_helper = f"""
.method private static setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    .locals 2

{game_toggle_guard}    if-eqz p1, :cond_no_brand
    const-string v0, "BRAND"
    invoke-static {{v0, p1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    :cond_no_brand
    if-eqz p2, :cond_no_mfr
    const-string v0, "MANUFACTURER"
    invoke-static {{v0, p2}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    :cond_no_mfr
    if-eqz p3, :cond_no_dev
    const-string v0, "DEVICE"
    invoke-static {{v0, p3}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    :cond_no_dev
    if-eqz p4, :cond_no_mod
    const-string v0, "MODEL"
    invoke-static {{v0, p4}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    :cond_no_mod
    return-void
.end method
"""
        game_branches = """
    # ASUS ROG Phone 8 Pro (CODM, Arena Breakout, FIFA, Asphalt, BDM)
    const-string v1, "com.activision.callofduty.shooter"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.garena.game.codm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.tencent.tmgp.kr.codm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.vng.codmvn"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.proximabeta.mf.uamo"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.ea.gp.fifamobile"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.gameloft.android.ANMP.GloftA9HM"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.madfingergames.legends"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.pearlabyss.blackdesertm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog8
    const-string v1, "com.pearlabyss.blackdesertm.gl"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_iqoo13

    :cond_rog8
    const-string v0, "asus"
    const-string v1, "asus"
    const-string v2, "AI2401"
    const-string v3, "ASUS_AI2401"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # iQOO 13 (BGMI, PUBG Global/KR/VN/TW/CN 120 FPS)
    :cond_chk_iqoo13
    const-string v1, "com.pubg.imobile"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_iqoo13
    const-string v1, "com.tencent.ig"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_iqoo13
    const-string v1, "com.pubg.krmobile"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_iqoo13
    const-string v1, "com.rekoo.pubgm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_iqoo13
    const-string v1, "com.tencent.tmgp.pubgmhd"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_iqoo13
    const-string v1, "com.vng.pubgmobile"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_rm9p

    :cond_iqoo13
    const-string v0, "vivo"
    const-string v1, "vivo"
    const-string v2, "PD2408"
    const-string v3, "V2408A"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # RedMagic 9 Pro (Genshin, Wuthering Waves, HSR, ZZZ, ToF)
    :cond_chk_rm9p
    const-string v1, "com.miHoYo.GenshinImpact"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rm9p
    const-string v1, "com.kurogame.wutheringwaves.global"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rm9p
    const-string v1, "com.HoYoverse.hkrpgoversea"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rm9p
    const-string v1, "com.HoYoverse.Nap"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rm9p
    const-string v1, "com.levelinfinite.hotta.gp"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_s25u

    :cond_rm9p
    const-string v0, "nubia"
    const-string v1, "nubia"
    const-string v2, "NX769J"
    const-string v3, "NX769J"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # Galaxy S25 Ultra (Wild Rift, TFT, NetEase)
    :cond_chk_s25u
    const-string v1, "com.riotgames.league.wildrift"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s25u
    const-string v1, "com.riotgames.league.wildrifttw"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s25u
    const-string v1, "com.riotgames.league.wildriftvn"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s25u
    const-string v1, "com.riotgames.league.teamfighttactics"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s25u
    const-string v1, "com.riotgames.league.teamfighttacticstw"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s25u
    const-string v1, "com.riotgames.league.teamfighttacticsvn"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s25u
    const-string v1, "com.netease.lztgglobal"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_op13

    :cond_s25u
    const-string v0, "samsung"
    const-string v1, "samsung"
    const-string v2, "pa3q"
    const-string v3, "SM-S938B"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # OnePlus 13 (Fortnite, Free Fire, MLBB, LoLM)
    :cond_chk_op13
    const-string v1, "com.epicgames.fortnite"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_op13
    const-string v1, "com.epicgames.portal"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_op13
    const-string v1, "com.tencent.lolm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_op13
    const-string v1, "com.dts.freefiremax"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_op13
    const-string v1, "com.dts.freefireth"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_op13
    const-string v1, "com.mobile.legends"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_op13
    const-string v1, "com.vng.mlbbvn"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_mi15

    :cond_op13
    const-string v0, "OnePlus"
    const-string v1, "OnePlus"
    const-string v2, "OP5D0DL1"
    const-string v3, "CPH2653"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # Xiaomi 15 (Supercell, Honor of Kings)
    :cond_chk_mi15
    const-string v1, "com.supercell.clashofclans"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_mi15
    const-string v1, "com.supercell.clashroyale"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_mi15
    const-string v1, "com.supercell.brawlstars"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_mi15
    const-string v1, "com.levelinfinite.sgameGlobal"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_mi15
    const-string v1, "com.tencent.tmgp.sgame"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_done

    :cond_mi15
    const-string v0, "Xiaomi"
    const-string v1, "Xiaomi"
    const-string v2, "dada"
    const-string v3, "24129PN74C"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void
"""

    photos_toggle_guard = ""
    override_toggle_check = """    const/4 v0, 0x1
    sput v0, Lcom/internal/PixelPropsUtils;->sPhotosState:I"""
    if suslabs_toggles:
        photos_toggle_guard = """    const-string v0, "suslabs_gphotos"
    const/4 v1, 0x1
    invoke-static {p0, v0, v1}, Lcom/internal/PixelPropsUtils;->isSettingEnabled(Landroid/content/Context;Ljava/lang/String;I)Z
    move-result v0
    if-eqz v0, :cond_photos_off
"""
        override_toggle_check = """    invoke-static {}, Landroid/app/ActivityThread;->currentApplication()Landroid/app/Application;
    move-result-object v0
    const-string v1, "suslabs_gphotos"
    const/4 v2, 0x1
    invoke-static {v0, v1, v2}, Lcom/internal/PixelPropsUtils;->isSettingEnabled(Landroid/content/Context;Ljava/lang/String;I)Z
    move-result v0
    if-eqz v0, :cond_feat_photos_off
    const/4 v0, 0x1
    sput v0, Lcom/internal/PixelPropsUtils;->sPhotosState:I"""

    locals_count = 4 if include_120fps else 2
    body = f"""
.method public static setProps(Landroid/content/Context;)V
    .locals {locals_count}

    if-nez p0, :cond_ctx_ok
    return-void

    :cond_ctx_ok
    invoke-virtual {{p0}}, Landroid/content/Context;->getPackageName()Ljava/lang/String;
    move-result-object v0
    if-eqz v0, :cond_done

    const-string v1, "com.google.android.apps.photos"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_not_photos

{photos_toggle_guard}    const/4 v0, 0x1
    sput v0, Lcom/internal/PixelPropsUtils;->sPhotosState:I

    const-string v0, "BRAND"
    const-string v1, "google"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "MANUFACTURER"
    const-string v1, "Google"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "DEVICE"
    const-string v1, "marlin"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "PRODUCT"
    const-string v1, "marlin"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "HARDWARE"
    const-string v1, "marlin"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "MODEL"
    const-string v1, "Pixel XL"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "ID"
    const-string v1, "QP1A.191005.007.A3"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "TYPE"
    const-string v1, "user"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "TAGS"
    const-string v1, "release-keys"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V

    const-string v0, "FINGERPRINT"
    const-string v1, "google/marlin/marlin:10/QP1A.191005.007.A3/5972272:user/release-keys"
    invoke-static {{v0, v1}}, Lcom/internal/PixelPropsUtils;->setPropValue(Ljava/lang/String;Ljava/lang/Object;)V
    return-void

    :cond_photos_off
    const/4 v0, -0x1
    sput v0, Lcom/internal/PixelPropsUtils;->sPhotosState:I
    return-void

    :cond_not_photos
{game_branches}
    :cond_done
    return-void
.end method

.method public static overrideFeature(Ljava/lang/String;)I
    .locals 3

    if-eqz p0, :cond_pass

    sget v0, Lcom/internal/PixelPropsUtils;->sPhotosState:I
    if-ltz v0, :cond_pass
    if-gtz v0, :cond_is_photos

    invoke-static {{}}, Landroid/app/ActivityThread;->currentPackageName()Ljava/lang/String;
    move-result-object v0
    if-eqz v0, :cond_pass
    const-string v1, "com.google.android.apps.photos"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_pass
{override_toggle_check}
    goto :cond_is_photos

    :cond_feat_photos_off
    const/4 v0, -0x1
    sput v0, Lcom/internal/PixelPropsUtils;->sPhotosState:I
    return v0

    :cond_is_photos
    const-string v0, "com.google.android.apps.photos.NEXUS_PRELOAD"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_true

    const-string v0, "com.google.android.apps.photos.nexus_preload"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_true

    const-string v0, "com.google.android.feature.PIXEL_EXPERIENCE"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_true

    const-string v0, "com.google.android.feature.GOOGLE_BUILD"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_true

    const-string v0, "com.google.android.feature.GOOGLE_EXPERIENCE"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_true

    const-string v0, "PIXEL_20"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v0
    if-eqz v0, :cond_pass

    const-string v0, "PIXEL_2016"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v0
    if-nez v0, :cond_true

    const/4 v0, 0x0
    return v0

    :cond_true
    const/4 v0, 0x1
    return v0

    :cond_pass
    const/4 v0, -0x1
    return v0
.end method
"""
    return header + game_helper + body

def _emit_string_eq_chain(values: list[str], target_label: str, reg_in: str = "p0", reg_tmp: str = "v0") -> str:
    lines = []
    for val in values:
        lines.append(f'    const-string {reg_tmp}, "{val}"')
        lines.append(f"    invoke-virtual {{{reg_in}, {reg_tmp}}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z")
        lines.append(f"    move-result {reg_tmp}")
        lines.append(f"    if-nez {reg_tmp}, :{target_label}")
    return "\n".join(lines)


def _emit_string_contains_chain(values: list[str], target_label: str, reg_in: str = "v1", reg_tmp: str = "v0") -> str:
    lines = []
    for val in values:
        lines.append(f'    const-string {reg_tmp}, "{val}"')
        lines.append(f"    invoke-virtual {{{reg_in}, {reg_tmp}}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z")
        lines.append(f"    move-result {reg_tmp}")
        lines.append(f"    if-nez {reg_tmp}, :{target_label}")
    return "\n".join(lines)


def build_root_hide_smali(requested_api: int = 37) -> str:
    """Boot-safe v2.1 Android 12-17 Lcom/internal/RootHideUtils;.

    Boot-safety invariants (proven on MIUI 13 / Android 12 through HyperOS 4 / Android 17):
      1. sHideState defaults to 0 (inactive) in Zygote, system_server, and early init.
      2. Every hot hook (spoofProp, spoofPropInt, spoofSetting, isHiddenPackage, filterResolveInfo,
         filterList, filterStringArray, shouldHide) checks ONLY `sget v0, sHideState` and returns
         immediately when <= 0 — ZERO Process/ActivityThread/Settings calls during Zygote/SystemServer boot.
      3. Only Instrumentation.newApplication(Context) activates sHideState=1 for uid >= 10000
         non-exempt user apps (before Application.<init>, attachBaseContext, or ContentProviders run).
      4. Uses exact AOSP declaring class PackageItemInfo->packageName and non-aliased array
         registers in filterStringArray for strict ART dex2oat verification.
    """
    exempt_pkgs = [
        "android",
        "com.android.systemui",
        "com.android.settings",
        "com.android.shell",
        "com.android.mtp",
        "com.android.packageinstaller",
        "com.google.android.packageinstaller",
        "com.android.permissioncontroller",
        "com.google.android.permissioncontroller",
        "com.termux",
        "com.termux.api",
        "com.termux.boot",
        "bin.mt.plus",
        "bin.mt.plus.canary",
        "moe.shizuku.privileged.api",
        "com.topjohnwu.magisk",
        "io.github.vvb2060.magisk",
        "io.github.huskydg.magisk",
        "io.github.huskydg.magisk.delta",
        "com.kitsune.magisk",
        "me.weishu.kernelsu",
        "com.rifsxd.ksunext",
        "com.shirkneko.ksunext",
        "com.sukisu.ultra",
        "com.resukisu.ultra",
        "me.bmax.apatch",
        "org.lsposed.manager",
        "io.github.lsposed.manager",
        "org.lsposed.lspatch",
        "io.github.a13e300.ksuwebui",
        "com.dergoogler.mmrl",
        "com.dergoogler.mmrl.wx",
        "com.tsng.hidemyapplist",
        "com.google.android.hmal",
        "com.fox2code.mmm",
        "com.fox2code.mmm.fdroid",
    ]
    root_pkgs = [
        "com.topjohnwu.magisk",
        "io.github.vvb2060.magisk",
        "io.github.huskydg.magisk",
        "io.github.huskydg.magisk.delta",
        "com.kitsune.magisk",
        "me.weishu.kernelsu",
        "com.rifsxd.ksunext",
        "com.shirkneko.ksunext",
        "com.sukisu.ultra",
        "com.resukisu.ultra",
        "me.bmax.apatch",
        "org.lsposed.manager",
        "io.github.lsposed.manager",
        "org.lsposed.lspatch",
        "de.robv.android.xposed.installer",
        "org.meowcat.edxposed.manager",
        "com.solohsu.android.edxp.manager",
        "com.tsng.hidemyapplist",
        "com.google.android.hmal",
        "io.github.a13e300.ksuwebui",
        "com.dergoogler.mmrl",
        "com.dergoogler.mmrl.wx",
        "com.fox2code.mmm",
        "com.fox2code.mmm.fdroid",
        "eu.chainfire.supersu",
        "com.noshufou.android.su",
        "com.noshufou.android.su.elite",
        "com.koushikdutta.superuser",
        "com.thirdparty.superuser",
        "com.yellowes.su",
        "me.phh.superuser",
        "com.kingroot.kinguser",
        "com.kingo.root",
        "com.smedialink.oneclickroot",
        "com.zhiqupk.root.global",
        "com.alephzain.framaroot",
        "com.devadvance.rootcloak",
        "com.devadvance.rootcloak2",
        "com.amphoras.hidemyroot",
        "com.amphoras.hidemyrootadfree",
        "com.formyhm.hideroot",
        "com.formyhm.hiderootPremium",
        "com.saurik.substrate",
        "com.ramdroid.appquarantine",
        "com.zachspong.temprootremovejb",
        "stericson.busybox",
        "stericson.busybox.donate",
        "com.keramidas.TitaniumBackup",
        "com.koushikdutta.rommanager",
        "com.koushikdutta.rommanager.license",
        "com.chelpus.lackypatch",
        "com.dimonvideo.luckypatcher",
        "com.forpda.lp",
        "com.android.vending.billing.InAppBillingService.COIN",
        "com.android.vending.billing.InAppBillingService.LUCK",
        "com.termux",
        "com.termux.api",
        "com.termux.boot",
        "bin.mt.plus",
        "bin.mt.plus.canary",
        "moe.shizuku.privileged.api",
        "rikka.shizuku",
        "com.draco.ladb",
        "com.cgutman.androidremotedebugger",
        "com.catchingnow.icebox",
        "com.oasisfeng.greenify",
        "eu.darken.sdmse",
        "com.jrummy.root.browserfree",
        "com.speedsoftware.rootexplorer",
        "com.rifsxd.ksunext.debug",
    ]
    root_pkg_keywords = [
        "kernelsu",
        "ksunext",
        "sukisu",
        "resukisu",
        ".apatch",
        "lsposed",
        "edxposed",
        "magisk",
        "supersu",
        "hidemyapplist",
        "rootcloak",
        "luckypatcher",
        "xposed.installer",
    ]

    tag_props = [
        "ro.build.tags",
        "ro.build.keys",
        "ro.system.build.tags",
        "ro.vendor.build.tags",
        "ro.product.build.tags",
        "ro.system_ext.build.tags",
        "ro.odm.build.tags",
    ]
    type_props = [
        "ro.build.type",
        "ro.system.build.type",
        "ro.vendor.build.type",
        "ro.product.build.type",
        "ro.system_ext.build.type",
        "ro.odm.build.type",
    ]
    if requested_api >= 33:
        tag_props.extend([
            "ro.system_dlkm.build.tags",
            "ro.vendor_dlkm.build.tags",
            "ro.odm_dlkm.build.tags",
        ])
        type_props.extend([
            "ro.system_dlkm.build.type",
            "ro.vendor_dlkm.build.type",
            "ro.odm_dlkm.build.type",
        ])
    if requested_api >= 34:
        tag_props.append("ro.bootimage.build.tags")
        type_props.append("ro.bootimage.build.type")

    zero_str_props = [
        "ro.debuggable",
        "ro.boot.warranty_bit",
        "ro.vendor.boot.warranty_bit",
        "ro.warranty_bit",
        "ro.oem_unlock_supported",
        "ro.boot.oem_unlock_support",
        "sys.oem_unlock_allowed",
        "service.adb.root",
        "persist.sys.adb.enabled",
        "persist.service.adb.enable",
        "persist.service.debuggable",
        "sys.usb.ffs.ready",
        "ro.kernel.qemu",
        "ro.boot.qemu",
    ]
    one_str_props = [
        "ro.boot.flash.locked",
        "ro.secure",
        "ro.adb.secure",
        "ro.boot.secureboot",
        "ro.boot.secure_boot",
    ]
    locked_str_props = [
        "ro.boot.vbmeta.device_state",
        "ro.secureboot.lockstate",
        "ro.boot.lockstate",
    ]
    enforcing_str_props = [
        "ro.boot.veritymode",
        "ro.boot.selinux",
    ]
    none_str_props = [
        "sys.usb.config",
        "sys.usb.state",
        "persist.sys.usb.config",
    ]
    yes_str_props = [
        "ro.boot.veritymode.managed",
        "ro.boot.vbmeta.invalidate_on_error",
    ]

    zero_settings = [
        "adb_enabled",
        "adb_wifi_enabled",
        "development_settings_enabled",
        "mock_location",
        "usb_mass_storage_enabled",
        "adb_allowed_connection_time",
        "install_non_market_apps",
        "stay_on_while_plugged_in",
    ]
    one_settings = [
        "verifier_verify_adb_installs",
        "package_verifier_enable",
    ]

    exempt_chain = _emit_string_eq_chain(exempt_pkgs, "cond_exempt_true", "p0", "v0")
    root_pkg_chain = _emit_string_eq_chain(root_pkgs, "cond_root_true", "p0", "v0")
    root_kw_chain = _emit_string_contains_chain(root_pkg_keywords, "cond_root_true", "v1", "v0")
    zero_prop_chain = _emit_string_eq_chain(zero_str_props, "cond_ret_zero", "p0", "v0")
    one_prop_chain = _emit_string_eq_chain(one_str_props, "cond_ret_one", "p0", "v0")
    locked_prop_chain = _emit_string_eq_chain(locked_str_props, "cond_ret_locked", "p0", "v0")
    enforcing_prop_chain = _emit_string_eq_chain(enforcing_str_props, "cond_ret_enforcing", "p0", "v0")
    none_prop_chain = _emit_string_eq_chain(none_str_props, "cond_ret_none", "p0", "v0")
    yes_prop_chain = _emit_string_eq_chain(yes_str_props, "cond_ret_yes", "p0", "v0")
    tag_prop_chain = _emit_string_eq_chain(tag_props, "cond_ret_relkeys", "p0", "v0")
    type_prop_chain = _emit_string_eq_chain(type_props, "cond_ret_user", "p0", "v0")
    int_zero_chain = _emit_string_eq_chain(zero_str_props, "cond_int_zero", "p0", "v0")
    int_one_chain = _emit_string_eq_chain(one_str_props, "cond_int_one", "p0", "v0")
    zero_set_chain = _emit_string_eq_chain(zero_settings, "cond_set_zero", "p0", "v0")
    one_set_chain = _emit_string_eq_chain(one_settings, "cond_set_one", "p0", "v0")

    return f""".class public Lcom/internal/RootHideUtils;
.super Ljava/lang/Object;

# 0 = inactive (Zygote / system_server / pre-bind), 1 = active user app, -1 = exempt or disabled
.field private static volatile sHideState:I
.field private static volatile sBuildPatched:Z
.field private static volatile sCustomHiddenApps:Ljava/lang/String;
.field private static volatile sSelfPackage:Ljava/lang/String;

.method public constructor <init>()V
    .locals 0
    invoke-direct {{p0}}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method private static isExemptCaller(Ljava/lang/String;)Z
    .locals 1

    if-eqz p0, :cond_exempt_true

    invoke-virtual {{p0}}, Ljava/lang/String;->length()I
    move-result v0
    if-eqz v0, :cond_exempt_true

    const-string v0, "com.miui."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_exempt_true

    const-string v0, "com.xiaomi."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_exempt_true

    const-string v0, "com.android.providers."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_exempt_true

{exempt_chain}

    const/4 v0, 0x0
    return v0

    :cond_exempt_true
    const/4 v0, 0x1
    return v0
.end method

.method public static shouldHide()Z
    .locals 1

    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_ret_false
    const/4 v0, 0x1
    return v0

    :cond_ret_false
    const/4 v0, 0x0
    return v0
.end method

.method private static setBuildField(Ljava/lang/String;Ljava/lang/String;)V
    .locals 7

    :try_start_0
    const-class v0, Landroid/os/Build;
    invoke-virtual {{v0, p0}}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;
    move-result-object v0

    const/4 v1, 0x1
    invoke-virtual {{v0, v1}}, Ljava/lang/reflect/Field;->setAccessible(Z)V

    :try_end_0a
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0a}} :catch_0
    :try_start_ref
    const/4 v1, 0x0
    invoke-virtual {{v0, v1, p1}}, Ljava/lang/reflect/Field;->set(Ljava/lang/Object;Ljava/lang/Object;)V
    invoke-virtual {{v0, v1}}, Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v1
    if-eqz v1, :cond_try_unsafe
    invoke-virtual {{v1, p1}}, Ljava/lang/Object;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_try_unsafe
    return-void
    :try_end_ref
    .catch Ljava/lang/Throwable; {{:try_start_ref .. :try_end_ref}} :cond_try_unsafe
    :try_start_0b

    :cond_try_unsafe
    const-string v1, "jdk.internal.misc.Unsafe"
    invoke-static {{v1}}, Ljava/lang/Class;->forName(Ljava/lang/String;)Ljava/lang/Class;
    move-result-object v1

    const-string v2, "THE_ONE"
    invoke-virtual {{v1, v2}}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;
    move-result-object v2
    const/4 v3, 0x1
    invoke-virtual {{v2, v3}}, Ljava/lang/reflect/Field;->setAccessible(Z)V
    const/4 v3, 0x0
    invoke-virtual {{v2, v3}}, Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v2

    const/4 v3, 0x1
    new-array v3, v3, [Ljava/lang/Class;
    const/4 v4, 0x0
    const-class v5, Ljava/lang/reflect/Field;
    aput-object v5, v3, v4

    const/4 v4, 0x1
    new-array v4, v4, [Ljava/lang/Object;
    const/4 v5, 0x0
    aput-object v0, v4, v5

    const-string v5, "staticFieldBase"
    invoke-virtual {{v1, v5, v3}}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;
    move-result-object v5
    invoke-virtual {{v5, v2, v4}}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v5

    const-string v6, "staticFieldOffset"
    invoke-virtual {{v1, v6, v3}}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;
    move-result-object v6
    invoke-virtual {{v6, v2, v4}}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v6

    const/4 v3, 0x3
    new-array v3, v3, [Ljava/lang/Class;
    const/4 v4, 0x0
    const-class v0, Ljava/lang/Object;
    aput-object v0, v3, v4
    const/4 v4, 0x1
    sget-object v0, Ljava/lang/Long;->TYPE:Ljava/lang/Class;
    aput-object v0, v3, v4
    const/4 v4, 0x2
    const-class v0, Ljava/lang/Object;
    aput-object v0, v3, v4

    const-string v0, "putReference"
    invoke-virtual {{v1, v0, v3}}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;
    move-result-object v0

    const/4 v4, 0x3
    new-array v4, v4, [Ljava/lang/Object;
    const/4 v1, 0x0
    aput-object v5, v4, v1
    const/4 v1, 0x1
    aput-object v6, v4, v1
    const/4 v1, 0x2
    aput-object p1, v4, v1
    invoke-virtual {{v0, v2, v4}}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0b .. :try_end_0}} :catch_0

    :catch_0
    return-void
.end method

.method private static patchBuildFields()V
    .locals 3

    sget-boolean v0, Lcom/internal/RootHideUtils;->sBuildPatched:Z
    if-nez v0, :cond_already

    const/4 v0, 0x1
    sput-boolean v0, Lcom/internal/RootHideUtils;->sBuildPatched:Z

    :try_start_0
    sget-object v0, Landroid/os/Build;->TAGS:Ljava/lang/String;
    if-eqz v0, :cond_chk_type
    const-string v1, "test-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v1
    if-nez v1, :cond_fix_tags
    const-string v1, "dev-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v1
    if-eqz v1, :cond_chk_type

    :cond_fix_tags
    const-string v0, "TAGS"
    const-string v1, "release-keys"
    invoke-static {{v0, v1}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V

    :cond_chk_type
    sget-object v0, Landroid/os/Build;->TYPE:Ljava/lang/String;
    if-eqz v0, :cond_chk_fp
    const-string v1, "userdebug"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_fix_type
    const-string v1, "eng"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_fp

    :cond_fix_type
    const-string v0, "TYPE"
    const-string v1, "user"
    invoke-static {{v0, v1}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V

    :cond_chk_fp
    sget-object v0, Landroid/os/Build;->FINGERPRINT:Ljava/lang/String;
    if-eqz v0, :cond_chk_disp
    const-string v1, "test-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v2
    if-eqz v2, :cond_fp_dev
    const-string v2, "release-keys"
    invoke-virtual {{v0, v1, v2}}, Ljava/lang/String;->replace(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;
    move-result-object v0
    const-string v1, "FINGERPRINT"
    invoke-static {{v1, v0}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V
    goto :cond_chk_disp

    :cond_fp_dev
    const-string v1, "dev-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v2
    if-eqz v2, :cond_chk_disp
    const-string v2, "release-keys"
    invoke-virtual {{v0, v1, v2}}, Ljava/lang/String;->replace(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;
    move-result-object v0
    const-string v1, "FINGERPRINT"
    invoke-static {{v1, v0}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V

    :cond_chk_disp
    sget-object v0, Landroid/os/Build;->DISPLAY:Ljava/lang/String;
    if-eqz v0, :cond_done
    const-string v1, "test-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v2
    if-eqz v2, :cond_disp_dev
    const-string v2, "release-keys"
    invoke-virtual {{v0, v1, v2}}, Ljava/lang/String;->replace(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;
    move-result-object v0
    const-string v1, "DISPLAY"
    invoke-static {{v1, v0}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V
    goto :cond_done

    :cond_disp_dev
    const-string v1, "dev-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v2
    if-eqz v2, :cond_done
    const-string v2, "release-keys"
    invoke-virtual {{v0, v1, v2}}, Ljava/lang/String;->replace(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;
    move-result-object v0
    const-string v1, "DISPLAY"
    invoke-static {{v1, v0}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
    :cond_done
    :cond_already
    return-void
.end method

.method public static hideBuildTags(Landroid/content/Context;)V
    .locals 3

    :try_start_0
    invoke-static {{}}, Landroid/os/Process;->myUid()I
    move-result v0
    const/16 v1, 0x2710
    if-ge v0, v1, :cond_uid_ok
    return-void

    :cond_uid_ok
    if-eqz p0, :cond_done
    invoke-virtual {{p0}}, Landroid/content/Context;->getPackageName()Ljava/lang/String;
    move-result-object v0
    if-eqz v0, :cond_done
    sput-object v0, Lcom/internal/RootHideUtils;->sSelfPackage:Ljava/lang/String;

    invoke-static {{v0}}, Lcom/internal/RootHideUtils;->isExemptCaller(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :cond_mark_hide
    const/4 v0, -0x1
    sput v0, Lcom/internal/RootHideUtils;->sHideState:I
    return-void

    :cond_mark_hide
    :try_end_0a
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0a}} :catch_0
    :try_start_sl
    invoke-virtual {{p0}}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;
    move-result-object v0
    if-eqz v0, :cond_sl_rh_on
    const-string v1, "suslabs_roothide"
    const/4 v2, 0x1
    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$Global;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I
    move-result v0
    if-nez v0, :cond_sl_rh_on
    const/4 v0, -0x1
    sput v0, Lcom/internal/RootHideUtils;->sHideState:I
    return-void
    :try_end_sl
    .catch Ljava/lang/Throwable; {{:try_start_sl .. :try_end_sl}} :cond_sl_rh_on

    :cond_sl_rh_on
    :try_start_ha
    invoke-virtual {{p0}}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;
    move-result-object v0
    if-eqz v0, :cond_ha_done
    const-string v1, "suslabs_hidden_apps"
    invoke-static {{v0, v1}}, Landroid/provider/Settings$Global;->getString(Landroid/content/ContentResolver;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    if-eqz v0, :cond_ha_done
    invoke-virtual {{v0}}, Ljava/lang/String;->length()I
    move-result v1
    if-lez v1, :cond_ha_done
    new-instance v1, Ljava/lang/StringBuilder;
    invoke-direct {{v1}}, Ljava/lang/StringBuilder;-><init>()V
    const-string v2, ","
    invoke-virtual {{v1, v2}}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {{v1, v0}}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {{v1, v2}}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {{v1}}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;
    move-result-object v0
    sput-object v0, Lcom/internal/RootHideUtils;->sCustomHiddenApps:Ljava/lang/String;
    :try_end_ha
    .catch Ljava/lang/Throwable; {{:try_start_ha .. :try_end_ha}} :cond_ha_done
    :try_start_0c

    :cond_ha_done
    const/4 v0, 0x1
    sput v0, Lcom/internal/RootHideUtils;->sHideState:I
    invoke-static {{}}, Lcom/internal/RootHideUtils;->patchBuildFields()V
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0c .. :try_end_0}} :catch_0

    :catch_0
    :cond_done
    return-void
.end method

.method public static spoofProp(Ljava/lang/String;)Ljava/lang/String;
    .locals 1

    # Strict zero-call fast-exit when inactive (Zygote / system_server / exempt apps)
    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_null
    if-eqz p0, :cond_null

    const-string v0, "ro."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_prefix_ok

    const-string v0, "sys."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_prefix_ok

    const-string v0, "persist.sys."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_prefix_ok

    const-string v0, "persist.service."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_prefix_ok

    const-string v0, "init.svc."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_prefix_ok

    const-string v0, "service.adb."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :cond_null

    :cond_prefix_ok
    const-string v0, "ro.boot.verifiedbootstate"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_chk_adbd
    const-string v0, "green"
    return-object v0

    :cond_chk_adbd
    const-string v0, "init.svc.adbd"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_chk_tcp
    const-string v0, "stopped"
    return-object v0

    :cond_chk_tcp
    const-string v0, "service.adb.tcp.port"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_chk_hashalg
    const-string v0, "-1"
    return-object v0

    :cond_chk_hashalg
    const-string v0, "ro.boot.vbmeta.hash_alg"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_chk_groups
    const-string v0, "sha256"
    return-object v0

    :cond_chk_groups
{locked_prop_chain}

{enforcing_prop_chain}

{none_prop_chain}

{yes_prop_chain}

{zero_prop_chain}

{one_prop_chain}

{tag_prop_chain}

{type_prop_chain}

    :cond_null
    const/4 v0, 0x0
    return-object v0

    :cond_ret_locked
    const-string v0, "locked"
    return-object v0

    :cond_ret_enforcing
    const-string v0, "enforcing"
    return-object v0

    :cond_ret_none
    const-string v0, "none"
    return-object v0

    :cond_ret_yes
    const-string v0, "yes"
    return-object v0

    :cond_ret_zero
    const-string v0, "0"
    return-object v0

    :cond_ret_one
    const-string v0, "1"
    return-object v0

    :cond_ret_relkeys
    const-string v0, "release-keys"
    return-object v0

    :cond_ret_user
    const-string v0, "user"
    return-object v0
.end method

.method public static spoofPropInt(Ljava/lang/String;)I
    .locals 1

    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_int_pass
    if-eqz p0, :cond_int_pass

{int_zero_chain}

{int_one_chain}

    :cond_int_pass
    const/4 v0, -0x1
    return v0

    :cond_int_zero
    const/4 v0, 0x0
    return v0

    :cond_int_one
    const/4 v0, 0x1
    return v0
.end method

.method public static spoofSetting(Ljava/lang/String;)Ljava/lang/String;
    .locals 1

    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_set_null
    if-eqz p0, :cond_set_null

{zero_set_chain}

{one_set_chain}

    :cond_set_null
    const/4 v0, 0x0
    return-object v0

    :cond_set_zero
    const-string v0, "0"
    return-object v0

    :cond_set_one
    const-string v0, "1"
    return-object v0
.end method

.method private static isRootPackageName(Ljava/lang/String;)Z
    .locals 2

    if-eqz p0, :cond_root_false

    sget-object v0, Lcom/internal/RootHideUtils;->sSelfPackage:Ljava/lang/String;
    if-eqz v0, :cond_not_self
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_root_false

    :cond_not_self

{root_pkg_chain}

    sget-object v0, Ljava/util/Locale;->ROOT:Ljava/util/Locale;
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->toLowerCase(Ljava/util/Locale;)Ljava/lang/String;
    move-result-object v1

{root_kw_chain}

    sget-object v0, Lcom/internal/RootHideUtils;->sCustomHiddenApps:Ljava/lang/String;
    if-eqz v0, :cond_root_false
    new-instance v1, Ljava/lang/StringBuilder;
    invoke-direct {{v1}}, Ljava/lang/StringBuilder;-><init>()V
    const-string v0, ","
    invoke-virtual {{v1, v0}}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {{v1, p0}}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {{v1, v0}}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {{v1}}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;
    move-result-object v1
    sget-object v0, Lcom/internal/RootHideUtils;->sCustomHiddenApps:Ljava/lang/String;
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v0
    if-nez v0, :cond_root_true

    :cond_root_false
    const/4 v0, 0x0
    return v0

    :cond_root_true
    const/4 v0, 0x1
    return v0
.end method

.method public static isHiddenPackage(Ljava/lang/String;)Z
    .locals 1

    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_hp_false
    if-eqz p0, :cond_hp_false

    invoke-static {{p0}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v0
    return v0

    :cond_hp_false
    const/4 v0, 0x0
    return v0
.end method

.method private static isHiddenResolveInfo(Landroid/content/pm/ResolveInfo;)Z
    .locals 2

    if-eqz p0, :cond_ri_false

    :try_start_0
    iget-object v0, p0, Landroid/content/pm/ResolveInfo;->resolvePackageName:Ljava/lang/String;
    invoke-static {{v0}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v1
    if-nez v1, :cond_ri_true

    iget-object v0, p0, Landroid/content/pm/ResolveInfo;->activityInfo:Landroid/content/pm/ActivityInfo;
    if-eqz v0, :cond_ri_chk_svc
    iget-object v0, v0, Landroid/content/pm/PackageItemInfo;->packageName:Ljava/lang/String;
    invoke-static {{v0}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v1
    if-nez v1, :cond_ri_true

    :cond_ri_chk_svc
    iget-object v0, p0, Landroid/content/pm/ResolveInfo;->serviceInfo:Landroid/content/pm/ServiceInfo;
    if-eqz v0, :cond_ri_chk_prv
    iget-object v0, v0, Landroid/content/pm/PackageItemInfo;->packageName:Ljava/lang/String;
    invoke-static {{v0}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v1
    if-nez v1, :cond_ri_true

    :cond_ri_chk_prv
    iget-object v0, p0, Landroid/content/pm/ResolveInfo;->providerInfo:Landroid/content/pm/ProviderInfo;
    if-eqz v0, :cond_ri_false
    iget-object v0, v0, Landroid/content/pm/PackageItemInfo;->packageName:Ljava/lang/String;
    invoke-static {{v0}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v1
    if-nez v1, :cond_ri_true
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :cond_ri_false

    :cond_ri_false
    const/4 v0, 0x0
    return v0

    :cond_ri_true
    const/4 v0, 0x1
    return v0
.end method

.method public static filterResolveInfo(Landroid/content/pm/ResolveInfo;)Landroid/content/pm/ResolveInfo;
    .locals 1

    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_fri_pass
    if-eqz p0, :cond_fri_pass

    invoke-static {{p0}}, Lcom/internal/RootHideUtils;->isHiddenResolveInfo(Landroid/content/pm/ResolveInfo;)Z
    move-result v0
    if-eqz v0, :cond_fri_pass

    const/4 v0, 0x0
    return-object v0

    :cond_fri_pass
    return-object p0
.end method

.method public static filterList(Ljava/util/List;)Ljava/util/List;
    .locals 4

    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_fl_pass
    if-eqz p0, :cond_fl_pass

    :try_start_0
    new-instance v0, Ljava/util/ArrayList;
    invoke-interface {{p0}}, Ljava/util/List;->size()I
    move-result v1
    invoke-direct {{v0, v1}}, Ljava/util/ArrayList;-><init>(I)V

    invoke-interface {{p0}}, Ljava/util/List;->iterator()Ljava/util/Iterator;
    move-result-object v1

    :cond_fl_loop
    invoke-interface {{v1}}, Ljava/util/Iterator;->hasNext()Z
    move-result v2
    if-eqz v2, :cond_fl_done

    invoke-interface {{v1}}, Ljava/util/Iterator;->next()Ljava/lang/Object;
    move-result-object v2
    if-eqz v2, :cond_fl_add

    instance-of v3, v2, Landroid/content/pm/PackageInfo;
    if-eqz v3, :cond_fl_chk_ai

    move-object v3, v2
    check-cast v3, Landroid/content/pm/PackageInfo;
    iget-object v3, v3, Landroid/content/pm/PackageInfo;->packageName:Ljava/lang/String;
    invoke-static {{v3}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v3
    if-nez v3, :cond_fl_loop
    goto :cond_fl_add

    :cond_fl_chk_ai
    instance-of v3, v2, Landroid/content/pm/ApplicationInfo;
    if-eqz v3, :cond_fl_chk_ri

    move-object v3, v2
    check-cast v3, Landroid/content/pm/ApplicationInfo;
    iget-object v3, v3, Landroid/content/pm/ApplicationInfo;->packageName:Ljava/lang/String;
    invoke-static {{v3}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v3
    if-nez v3, :cond_fl_loop
    goto :cond_fl_add

    :cond_fl_chk_ri
    instance-of v3, v2, Landroid/content/pm/ResolveInfo;
    if-eqz v3, :cond_fl_add

    move-object v3, v2
    check-cast v3, Landroid/content/pm/ResolveInfo;
    invoke-static {{v3}}, Lcom/internal/RootHideUtils;->isHiddenResolveInfo(Landroid/content/pm/ResolveInfo;)Z
    move-result v3
    if-nez v3, :cond_fl_loop

    :cond_fl_add
    invoke-virtual {{v0, v2}}, Ljava/util/ArrayList;->add(Ljava/lang/Object;)Z
    goto :cond_fl_loop

    :cond_fl_done
    return-object v0
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
    :cond_fl_pass
    return-object p0
.end method

.method public static filterStringArray([Ljava/lang/String;)[Ljava/lang/String;
    .locals 6

    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_fsa_pass
    if-eqz p0, :cond_fsa_pass

    :try_start_0
    array-length v0, p0
    if-eqz v0, :cond_fsa_pass

    const/4 v1, 0x0
    const/4 v2, 0x0

    :cond_fsa_cnt
    if-ge v2, v0, :cond_fsa_cnt_done
    aget-object v3, p0, v2
    invoke-static {{v3}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v4
    if-nez v4, :cond_fsa_cnt_next
    add-int/lit8 v1, v1, 0x1

    :cond_fsa_cnt_next
    add-int/lit8 v2, v2, 0x1
    goto :cond_fsa_cnt

    :cond_fsa_cnt_done
    if-eq v1, v0, :cond_fsa_pass
    if-nez v1, :cond_fsa_alloc
    const/4 v0, 0x0
    return-object v0

    :cond_fsa_alloc
    new-array v5, v1, [Ljava/lang/String;
    const/4 v2, 0x0
    const/4 v3, 0x0

    :cond_fsa_copy
    if-ge v2, v0, :cond_fsa_ret
    aget-object v4, p0, v2
    invoke-static {{v4}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
    move-result v4
    if-nez v4, :cond_fsa_copy_next
    aget-object v4, p0, v2
    aput-object v4, v5, v3
    add-int/lit8 v3, v3, 0x1

    :cond_fsa_copy_next
    add-int/lit8 v2, v2, 0x1
    goto :cond_fsa_copy

    :cond_fsa_ret
    return-object v5
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
    :cond_fsa_pass
    return-object p0
.end method
"""




# ---------------------------------------------------------------------------
# Fast Pure-Python DEX Scanner & 4-Byte ZipAlign Repacker
# ---------------------------------------------------------------------------

def dex_info(dex_bytes: bytes) -> tuple[str, set[str]]:
    """Return (dex_version_str, set_of_class_descriptors) without disassembling."""
    if len(dex_bytes) < 112 or dex_bytes[:4] != b"dex\n":
        return "", set()
    version = dex_bytes[4:7].decode("ascii", errors="ignore")
    string_ids_size, string_ids_off = struct.unpack_from("<II", dex_bytes, 56)
    type_ids_size, type_ids_off = struct.unpack_from("<II", dex_bytes, 64)
    class_defs_size, class_defs_off = struct.unpack_from("<II", dex_bytes, 96)

    def get_string(idx: int) -> str:
        if idx >= string_ids_size:
            return ""
        off = struct.unpack_from("<I", dex_bytes, string_ids_off + idx * 4)[0]
        if off == 0 or off >= len(dex_bytes):
            return ""
        p = off
        for _ in range(5):
            if p >= len(dex_bytes):
                return ""
            b = dex_bytes[p]
            p += 1
            if not (b & 0x80):
                break
        end = dex_bytes.find(b"\x00", p)
        if end == -1:
            return ""
        return dex_bytes[p:end].decode("utf-8", errors="ignore")

    classes = set()
    for c in range(class_defs_size):
        class_idx = struct.unpack_from("<I", dex_bytes, class_defs_off + c * 32)[0]
        if class_idx < type_ids_size:
            str_idx = struct.unpack_from("<I", dex_bytes, type_ids_off + class_idx * 4)[0]
            classes.add(get_string(str_idx))
    return version, classes


def require_dex_class(dex_bytes: bytes, class_desc: str, dex_name: str) -> None:
    """Fail closed if a rebuilt DEX is missing a class the pipeline promised to inject."""
    _, classes = dex_info(dex_bytes)
    if class_desc not in classes:
        raise RuntimeError(f"Rebuilt {dex_name} is missing required class {class_desc}.")


def build_zipaligned_jar(entries: list[tuple[str, bytes]]) -> bytes:
    """Repack entries uncompressed (STORE) with exact 4-byte local-header alignment."""
    local_chunks = []
    cd_chunks = []
    offset = 0
    for name, data in entries:
        name_bytes = name.encode("utf-8")
        crc = zlib.crc32(data) & 0xFFFFFFFF
        size = len(data)
        pad_len = (4 - ((offset + 30 + len(name_bytes)) % 4)) % 4
        lfh = (
            struct.pack(
                "<IHHHHHIIIHH",
                0x04034B50, 20, 0, 0, 0, 0x0021, crc, size, size, len(name_bytes), pad_len
            )
            + name_bytes
            + (b"\x00" * pad_len)
        )
        local_chunks.append(lfh)
        local_chunks.append(data)

        cdh = (
            struct.pack(
                "<IHHHHHHIIIHHHHHII",
                0x02014B50, 20, 20, 0, 0, 0, 0x0021, crc, size, size, len(name_bytes),
                0, 0, 0, 0, 0, offset
            )
            + name_bytes
        )
        cd_chunks.append(cdh)
        offset += len(lfh) + size

    cd_size = sum(len(c) for c in cd_chunks)
    eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(entries), len(entries), cd_size, offset, 0)
    return b"".join(local_chunks) + b"".join(cd_chunks) + eocd


def verify_zipalign_4(jar_bytes: bytes) -> tuple[bool, int]:
    pos = 0
    count = 0
    n = len(jar_bytes)
    while pos + 30 <= n:
        sig = struct.unpack_from("<I", jar_bytes, pos)[0]
        if sig != 0x04034B50:
            break
        comp_method, _, _, _, comp_sz, uncomp_sz, name_len, extra_len = struct.unpack_from("<HHHIIIHH", jar_bytes, pos + 8)
        data_off = pos + 30 + name_len + extra_len
        if comp_method != 0 or comp_sz != uncomp_sz or (data_off % 4 != 0):
            return False, count
        count += 1
        pos = data_off + comp_sz
    return count > 0, count


# ---------------------------------------------------------------------------
# Surgical Smali Hookers (Handles .locals & .registers, @Throws, @NonNull)
# ---------------------------------------------------------------------------

def insert_at_method_top(
    smali_text: str,
    signature: str,
    snippet: str,
    marker: str,
    min_locals: int = 0,
    param_regs: int = 0,
) -> tuple[str, bool]:
    """Insert `snippet` right after .locals/.registers/.param/.annotation/.prologue/.line."""
    lines = smali_text.splitlines(keepends=True)
    out = []
    i = 0
    hooked = False
    while i < len(lines):
        line = lines[i]
        out.append(line)
        if not hooked and line.lstrip().startswith(".method ") and f" {signature}" in line and " abstract " not in line and " native " not in line:
            i += 1
            in_annotation = False
            in_param = False
            inserted = False
            already_present = False
            method_lines = []
            while i < len(lines):
                cur = lines[i]
                method_lines.append(cur)
                if marker in cur:
                    already_present = True
                i += 1
                if cur.strip().startswith(".end method"):
                    break

            if already_present:
                out.extend(method_lines)
                hooked = True
                continue

            j = 0
            while j < len(method_lines):
                cur = method_lines[j]
                st = cur.strip()
                if st.startswith(".end method"):
                    if not inserted:
                        out.append(snippet + "\n")
                        inserted = True
                        hooked = True
                    out.append(cur)
                    j += 1
                    break

                if not inserted:
                    if in_annotation:
                        out.append(cur)
                        if st == ".end annotation":
                            in_annotation = False
                        j += 1
                        continue
                    if in_param:
                        out.append(cur)
                        if st == ".end param":
                            in_param = False
                        j += 1
                        continue
                    if st.startswith(".locals "):
                        if min_locals > 0:
                            m = re.match(r"^(\s*\.locals\s+)(\d+)(.*)$", cur.rstrip("\r\n"))
                            if m and int(m.group(2)) < min_locals:
                                cur = f"{m.group(1)}{min_locals}{m.group(3)}\n"
                        out.append(cur)
                        j += 1
                        continue
                    if st.startswith(".registers "):
                        if min_locals > 0:
                            min_total = param_regs + min_locals
                            m = re.match(r"^(\s*\.registers\s+)(\d+)(.*)$", cur.rstrip("\r\n"))
                            if m and int(m.group(2)) < min_total:
                                cur = f"{m.group(1)}{min_total}{m.group(3)}\n"
                        out.append(cur)
                        j += 1
                        continue
                    if st == "" or st.startswith("#") or st == ".prologue" or st.startswith(".line "):
                        out.append(cur)
                        j += 1
                        continue
                    if st.startswith(".annotation "):
                        in_annotation = True
                        out.append(cur)
                        j += 1
                        continue
                    if st.startswith(".param "):
                        out.append(cur)
                        # Only enter multi-line .param mode if a matching .end param actually closes this parameter block
                        has_end_param = False
                        ann_depth = 0
                        for k in range(j + 1, len(method_lines)):
                            kst = method_lines[k].strip()
                            if kst.startswith(".annotation "):
                                ann_depth += 1
                            elif kst == ".end annotation":
                                ann_depth = max(0, ann_depth - 1)
                            elif ann_depth == 0:
                                if kst == ".end param":
                                    has_end_param = True
                                    break
                                if kst != "" and not kst.startswith("#"):
                                    break
                        if has_end_param:
                            in_param = True
                        j += 1
                        continue
                    out.append(snippet + "\n\n")
                    inserted = True
                    hooked = True

                out.append(cur)
                j += 1
            continue
        i += 1
    return "".join(out), hooked


def insert_before_return_object(
    smali_text: str,
    signature: str,
    helper_call: str,
    marker: str,
) -> tuple[str, bool]:
    """Wrap every `return-object <reg>` inside matching method with a static filter call."""
    lines = smali_text.splitlines(keepends=True)
    out = []
    i = 0
    hooked = False
    while i < len(lines):
        line = lines[i]
        out.append(line)
        if not hooked and line.lstrip().startswith(".method ") and f" {signature}" in line and " abstract " not in line and " native " not in line:
            i += 1
            already_present = False
            method_lines = []
            while i < len(lines):
                cur = lines[i]
                method_lines.append(cur)
                if marker in cur:
                    already_present = True
                i += 1
                if cur.strip().startswith(".end method"):
                    break

            if already_present:
                out.extend(method_lines)
                hooked = True
                continue

            patched_any = False
            for cur in method_lines:
                m = re.match(r"^(\s*)return-object\s+([vp]\d+)\s*$", cur)
                if m:
                    indent, reg = m.group(1), m.group(2)
                    out.append(f"{indent}invoke-static/range {{{reg} .. {reg}}}, {helper_call}\n")
                    out.append(f"{indent}move-result-object {reg}\n")
                    patched_any = True
                out.append(cur)
            if patched_any:
                hooked = True
            continue
        i += 1
    return "".join(out), hooked


def hook_instrumentation_smali(text: str, include_ppu: bool = True, include_root_hide: bool = False) -> tuple[str, int, int]:
    ppu_count = 0
    rh_count = 0
    if include_ppu:
        text, h1 = insert_at_method_top(
            text,
            "newApplication(Ljava/lang/ClassLoader;Ljava/lang/String;Landroid/content/Context;)Landroid/app/Application;",
            "    invoke-static/range {p3 .. p3}, Lcom/internal/PixelPropsUtils;->setProps(Landroid/content/Context;)V",
            "Lcom/internal/PixelPropsUtils;->setProps(Landroid/content/Context;)V",
        )
        if h1:
            ppu_count += 1
        text, h2 = insert_at_method_top(
            text,
            "newApplication(Ljava/lang/Class;Landroid/content/Context;)Landroid/app/Application;",
            "    invoke-static/range {p1 .. p1}, Lcom/internal/PixelPropsUtils;->setProps(Landroid/content/Context;)V",
            "Lcom/internal/PixelPropsUtils;->setProps(Landroid/content/Context;)V",
        )
        if h2:
            ppu_count += 1
    if include_root_hide:
        text, r1 = insert_at_method_top(
            text,
            "newApplication(Ljava/lang/ClassLoader;Ljava/lang/String;Landroid/content/Context;)Landroid/app/Application;",
            "    invoke-static/range {p3 .. p3}, Lcom/internal/RootHideUtils;->hideBuildTags(Landroid/content/Context;)V",
            "Lcom/internal/RootHideUtils;->hideBuildTags(Landroid/content/Context;)V",
        )
        if r1:
            rh_count += 1
        text, r2 = insert_at_method_top(
            text,
            "newApplication(Ljava/lang/Class;Landroid/content/Context;)Landroid/app/Application;",
            "    invoke-static/range {p1 .. p1}, Lcom/internal/RootHideUtils;->hideBuildTags(Landroid/content/Context;)V",
            "Lcom/internal/RootHideUtils;->hideBuildTags(Landroid/content/Context;)V",
        )
        if r2:
            rh_count += 1
    return text, ppu_count, rh_count


def hook_apm_smali(text: str, include_ppu: bool = True, include_root_hide: bool = False) -> tuple[str, bool, int]:
    feat_ok = False
    rh_pkg_hooks = 0
    if include_ppu:
        feat_hook = (
            "    invoke-static/range {p1 .. p1}, Lcom/internal/PixelPropsUtils;->overrideFeature(Ljava/lang/String;)I\n"
            "    move-result v0\n"
            "    if-ltz v0, :cond_gp_skip\n"
            "    if-eqz v0, :cond_gp_false\n"
            "    const/4 v0, 0x1\n"
            "    return v0\n"
            "    :cond_gp_false\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            "    :cond_gp_skip"
        )
        text, feat_ok = insert_at_method_top(
            text,
            "hasSystemFeature(Ljava/lang/String;I)Z",
            feat_hook,
            "Lcom/internal/PixelPropsUtils;->overrideFeature(Ljava/lang/String;)I",
            min_locals=1,
            param_regs=3,
        )

    if include_root_hide:
        # 1. Direct package queries -> throw NameNotFoundException if hidden root manager
        nnf_hook = (
            "    invoke-static/range {p1 .. p1}, Lcom/internal/RootHideUtils;->isHiddenPackage(Ljava/lang/String;)Z\n"
            "    move-result v0\n"
            "    if-eqz v0, :cond_rh_pkg_ok\n"
            "    new-instance v0, Landroid/content/pm/PackageManager$NameNotFoundException;\n"
            "    move-object/from16 v1, p1\n"
            "    invoke-direct {v0, v1}, Landroid/content/pm/PackageManager$NameNotFoundException;-><init>(Ljava/lang/String;)V\n"
            "    throw v0\n"
            "    :cond_rh_pkg_ok"
        )
        for sig, pregs in (
            ("getPackageInfoAsUser(Ljava/lang/String;II)Landroid/content/pm/PackageInfo;", 4),
            ("getPackageInfoAsUser(Ljava/lang/String;Landroid/content/pm/PackageManager$PackageInfoFlags;I)Landroid/content/pm/PackageInfo;", 4),
            ("getApplicationInfoAsUser(Ljava/lang/String;II)Landroid/content/pm/ApplicationInfo;", 4),
            ("getApplicationInfoAsUser(Ljava/lang/String;Landroid/content/pm/PackageManager$ApplicationInfoFlags;I)Landroid/content/pm/ApplicationInfo;", 4),
            ("getPackageUidAsUser(Ljava/lang/String;II)I", 4),
            ("getPackageUidAsUser(Ljava/lang/String;Landroid/content/pm/PackageManager$PackageInfoFlags;I)I", 4),
            ("getPackageUidAsUser(Ljava/lang/String;I)I", 3),
            ("getPackageGids(Ljava/lang/String;I)[I", 3),
            ("getPackageGids(Ljava/lang/String;Landroid/content/pm/PackageManager$PackageInfoFlags;)[I", 3),
            ("getInstallSourceInfo(Ljava/lang/String;)Landroid/content/pm/InstallSourceInfo;", 2),
        ):
            text, ok = insert_at_method_top(
                text,
                sig,
                nnf_hook,
                "Lcom/internal/RootHideUtils;->isHiddenPackage(Ljava/lang/String;)Z",
                min_locals=2,
                param_regs=pregs,
            )
            if ok:
                rh_pkg_hooks += 1

        # 2. Launch intent & installer queries -> return null for hidden root managers
        null_pkg_hook = (
            "    invoke-static/range {p1 .. p1}, Lcom/internal/RootHideUtils;->isHiddenPackage(Ljava/lang/String;)Z\n"
            "    move-result v0\n"
            "    if-eqz v0, :cond_rh_li_ok\n"
            "    const/4 v0, 0x0\n"
            "    return-object v0\n"
            "    :cond_rh_li_ok"
        )
        for sig in (
            "getLaunchIntentForPackage(Ljava/lang/String;)Landroid/content/Intent;",
            "getLeanbackLaunchIntentForPackage(Ljava/lang/String;)Landroid/content/Intent;",
            "getInstallerPackageName(Ljava/lang/String;)Ljava/lang/String;",
        ):
            text, ok = insert_at_method_top(
                text,
                sig,
                null_pkg_hook,
                "Lcom/internal/RootHideUtils;->isHiddenPackage(Ljava/lang/String;)Z",
                min_locals=1,
                param_regs=2,
            )
            if ok:
                rh_pkg_hooks += 1

        # 3. UID reverse lookup -> filter String[] array
        text, ok = insert_before_return_object(
            text,
            "getPackagesForUid(I)[Ljava/lang/String;",
            "Lcom/internal/RootHideUtils;->filterStringArray([Ljava/lang/String;)[Ljava/lang/String;",
            "Lcom/internal/RootHideUtils;->filterStringArray([Ljava/lang/String;)[Ljava/lang/String;",
        )
        if ok:
            rh_pkg_hooks += 1

        # 4. List queries: installed packages/apps AND intent queries (activities/services/receivers/providers)
        for sig in (
            "getInstalledPackagesAsUser(II)Ljava/util/List;",
            "getInstalledPackagesAsUser(Landroid/content/pm/PackageManager$PackageInfoFlags;I)Ljava/util/List;",
            "getInstalledApplicationsAsUser(II)Ljava/util/List;",
            "getInstalledApplicationsAsUser(Landroid/content/pm/PackageManager$ApplicationInfoFlags;I)Ljava/util/List;",
            "queryIntentActivitiesAsUser(Landroid/content/Intent;II)Ljava/util/List;",
            "queryIntentActivitiesAsUser(Landroid/content/Intent;Landroid/content/pm/PackageManager$ResolveInfoFlags;I)Ljava/util/List;",
            "queryIntentServicesAsUser(Landroid/content/Intent;II)Ljava/util/List;",
            "queryIntentServicesAsUser(Landroid/content/Intent;Landroid/content/pm/PackageManager$ResolveInfoFlags;I)Ljava/util/List;",
            "queryBroadcastReceiversAsUser(Landroid/content/Intent;II)Ljava/util/List;",
            "queryBroadcastReceiversAsUser(Landroid/content/Intent;Landroid/content/pm/PackageManager$ResolveInfoFlags;I)Ljava/util/List;",
            "queryIntentContentProvidersAsUser(Landroid/content/Intent;II)Ljava/util/List;",
            "queryIntentContentProvidersAsUser(Landroid/content/Intent;Landroid/content/pm/PackageManager$ResolveInfoFlags;I)Ljava/util/List;",
        ):
            text, ok = insert_before_return_object(
                text,
                sig,
                "Lcom/internal/RootHideUtils;->filterList(Ljava/util/List;)Ljava/util/List;",
                "Lcom/internal/RootHideUtils;->filterList(Ljava/util/List;)Ljava/util/List;",
            )
            if ok:
                rh_pkg_hooks += 1

        # 5. Single ResolveInfo queries -> return null if resolved component belongs to hidden package
        for sig in (
            "resolveActivityAsUser(Landroid/content/Intent;II)Landroid/content/pm/ResolveInfo;",
            "resolveActivityAsUser(Landroid/content/Intent;Landroid/content/pm/PackageManager$ResolveInfoFlags;I)Landroid/content/pm/ResolveInfo;",
            "resolveServiceAsUser(Landroid/content/Intent;II)Landroid/content/pm/ResolveInfo;",
            "resolveServiceAsUser(Landroid/content/Intent;Landroid/content/pm/PackageManager$ResolveInfoFlags;I)Landroid/content/pm/ResolveInfo;",
        ):
            text, ok = insert_before_return_object(
                text,
                sig,
                "Lcom/internal/RootHideUtils;->filterResolveInfo(Landroid/content/pm/ResolveInfo;)Landroid/content/pm/ResolveInfo;",
                "Lcom/internal/RootHideUtils;->filterResolveInfo(Landroid/content/pm/ResolveInfo;)Landroid/content/pm/ResolveInfo;",
            )
            if ok:
                rh_pkg_hooks += 1

    return text, feat_ok, rh_pkg_hooks


def hook_sysprops_smali(text: str) -> tuple[str, int]:
    hooks = 0
    str_hook = (
        "    invoke-static/range {p0 .. p0}, Lcom/internal/RootHideUtils;->spoofProp(Ljava/lang/String;)Ljava/lang/String;\n"
        "    move-result-object v0\n"
        "    if-eqz v0, :cond_rh_prop_skip\n"
        "    return-object v0\n"
        "    :cond_rh_prop_skip"
    )
    for sig, pregs in (
        ("get(Ljava/lang/String;)Ljava/lang/String;", 1),
        ("get(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", 2),
    ):
        text, ok = insert_at_method_top(
            text,
            sig,
            str_hook,
            "Lcom/internal/RootHideUtils;->spoofProp(Ljava/lang/String;)Ljava/lang/String;",
            min_locals=1,
            param_regs=pregs,
        )
        if ok:
            hooks += 1

    int_hook = (
        "    invoke-static/range {p0 .. p0}, Lcom/internal/RootHideUtils;->spoofPropInt(Ljava/lang/String;)I\n"
        "    move-result v0\n"
        "    if-ltz v0, :cond_rh_int_skip\n"
        "    return v0\n"
        "    :cond_rh_int_skip"
    )
    text, ok = insert_at_method_top(
        text,
        "getInt(Ljava/lang/String;I)I",
        int_hook,
        "Lcom/internal/RootHideUtils;->spoofPropInt(Ljava/lang/String;)I",
        min_locals=1,
        param_regs=2,
    )
    if ok:
        hooks += 1

    # ART verifier requires Boolean (const/4 0 or 1), NOT raw Integer, for Z return type
    bool_hook = (
        "    invoke-static/range {p0 .. p0}, Lcom/internal/RootHideUtils;->spoofPropInt(Ljava/lang/String;)I\n"
        "    move-result v0\n"
        "    if-ltz v0, :cond_rh_bool_skip\n"
        "    if-eqz v0, :cond_rh_bool_false\n"
        "    const/4 v0, 0x1\n"
        "    return v0\n"
        "    :cond_rh_bool_false\n"
        "    const/4 v0, 0x0\n"
        "    return v0\n"
        "    :cond_rh_bool_skip"
    )
    text, ok = insert_at_method_top(
        text,
        "getBoolean(Ljava/lang/String;Z)Z",
        bool_hook,
        "Lcom/internal/RootHideUtils;->spoofPropInt(Ljava/lang/String;)I",
        min_locals=1,
        param_regs=2,
    )
    if ok:
        hooks += 1

    return text, hooks


def hook_settings_smali(text: str) -> tuple[str, bool]:
    set_hook = (
        "    invoke-static/range {p1 .. p1}, Lcom/internal/RootHideUtils;->spoofSetting(Ljava/lang/String;)Ljava/lang/String;\n"
        "    move-result-object v0\n"
        "    if-eqz v0, :cond_rh_set_skip\n"
        "    return-object v0\n"
        "    :cond_rh_set_skip"
    )
    return insert_at_method_top(
        text,
        "getStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;I)Ljava/lang/String;",
        set_hook,
        "Lcom/internal/RootHideUtils;->spoofSetting(Ljava/lang/String;)Ljava/lang/String;",
        min_locals=1,
        param_regs=3,
    )



# ---------------------------------------------------------------------------
# Tool Management & Injection Pipeline
# ---------------------------------------------------------------------------

def ensure_tools() -> tuple[bool, str]:
    """Check the bundled APKEditor backend and Java runtime."""
    if not shutil.which("java"):
        return False, "Java runtime ('java') not found in PATH. Install OpenJDK 17 or newer."
    if not APKEDITOR_JAR.is_file() or APKEDITOR_JAR.stat().st_size < 1_000_000:
        return False, (
            f"APKEditor {APKEDITOR_VERSION} is missing or incomplete: {APKEDITOR_JAR}. "
            "Restore the bundled tools/APKEditor-1.4.9.jar file."
        )
    if not zipfile.is_zipfile(APKEDITOR_JAR):
        return False, f"APKEditor JAR is not a valid ZIP/JAR archive: {APKEDITOR_JAR}"
    return True, "ok"


def run_cmd(cmd: list[str], timeout: int | None = None) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Command timed out after {timeout}s ({' '.join(cmd[:6])})") from exc
    combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({' '.join(cmd[:6])}): {combined[:1200]}")
    return combined


def dex_version_for_api(api_level: int, source_version: str | int | None = None) -> int:
    """Choose a DEX format, promoting Android 17 output to DEX 041 while preserving stock 039/040."""
    try:
        existing = int(source_version) if source_version is not None else 0
    except (TypeError, ValueError):
        existing = 0

    if api_level >= 37:
        return max(existing, 41)
    # Preserve stock DEX version on Android 12-16 (e.g. MIUI 13 stock DEX 039) so APKEditor
    # does not unnecessarily promote 039 -> 040 and misalign hiddenapi class data.
    if existing >= 35:
        return existing
    if api_level >= 33:
        return 40
    if api_level >= 28:
        return 39
    if api_level >= 26:
        return 38
    if api_level >= 24:
        return 37
    return 35


def validate_rebuilt_dex(dex_bytes: bytes, expected_version: int, dex_name: str) -> None:
    """Reject malformed DEX headers/checksums before replacing the source entry."""
    expected_header_size = 120 if expected_version >= 41 else 112
    if len(dex_bytes) < expected_header_size or dex_bytes[:4] != b"dex\n":
        raise RuntimeError(f"APKEditor produced an invalid or truncated DEX for {dex_name}.")

    version = dex_bytes[4:7].decode("ascii", errors="ignore")
    if version != f"{expected_version:03d}":
        raise RuntimeError(
            f"APKEditor emitted DEX {version} for {dex_name}; expected {expected_version:03d}."
        )

    file_size = struct.unpack_from("<I", dex_bytes, 32)[0]
    header_size = struct.unpack_from("<I", dex_bytes, 36)[0]
    if file_size != len(dex_bytes):
        raise RuntimeError(
            f"Malformed {dex_name}: file_size={file_size}, actual={len(dex_bytes)}."
        )
    if header_size != expected_header_size:
        raise RuntimeError(
            f"Malformed {dex_name}: DEX {version} header is {header_size} bytes; "
            f"expected {expected_header_size}."
        )

    if expected_version >= 41:
        container_size, header_offset = struct.unpack_from("<II", dex_bytes, 112)
        if container_size != len(dex_bytes) or header_offset != 0:
            raise RuntimeError(
                f"Malformed DEX 041 container in {dex_name}: "
                f"container_size={container_size}, header_offset={header_offset}."
            )

    expected_sha1 = hashlib.sha1(dex_bytes[32:]).digest()
    if dex_bytes[12:32] != expected_sha1:
        raise RuntimeError(f"DEX SHA-1 signature validation failed for {dex_name}.")
    expected_adler = zlib.adler32(dex_bytes[12:]) & 0xFFFFFFFF
    actual_adler = struct.unpack_from("<I", dex_bytes, 8)[0]
    if actual_adler != expected_adler:
        raise RuntimeError(f"DEX Adler-32 checksum validation failed for {dex_name}.")



def _count_proto_param_regs(params_str: str) -> int:
    count = 0
    i = 0
    n = len(params_str)
    while i < n:
        c = params_str[i]
        if c == "[":
            i += 1
            while i < n and params_str[i] == "[":
                i += 1
            if i < n and params_str[i] == "L":
                end = params_str.find(";", i)
                i = (end + 1) if end != -1 else n
            else:
                i += 1
            count += 1
        elif c == "L":
            end = params_str.find(";", i)
            i = (end + 1) if end != -1 else n
            count += 1
        elif c in ("J", "D"):
            count += 2
            i += 1
        else:
            count += 1
            i += 1
    return count


def _fix_apkeditor_polymorphic_ranges(smali_dir: Path) -> int:
    """Work around APKEditor 1.4.9 (ARSCLib 1.3.9) Ins4rcc decode bug where
    invoke-polymorphic/range adds the start register twice to the end register."""
    fixed_files = 0
    poly_re = re.compile(
        r"^(\s*invoke-polymorphic/range\s+\{)([vp])(\d+)\s*\.\.\s*([vp])(\d+)(\},\s*[^,]+,\s*\()([^)]*)(\).*)$"
    )
    for sf in smali_dir.rglob("*.smali"):
        txt = sf.read_text(encoding="utf-8")
        if "invoke-polymorphic/range" not in txt:
            continue
        lines = txt.splitlines(keepends=True)
        out = []
        changed = False
        cur_locals = None
        for ln in lines:
            st = ln.strip()
            if st.startswith(".method "):
                cur_locals = None
            elif st.startswith(".locals "):
                m_loc = re.match(r"^\.locals\s+(\d+)", st)
                if m_loc:
                    cur_locals = int(m_loc.group(1))
            elif st.startswith(".registers "):
                cur_locals = None
            elif "invoke-polymorphic/range" in ln:
                m = poly_re.match(ln.rstrip("\r\n"))
                if m:
                    prefix, s_kind, s_num_s, e_kind, e_num_s, mid, proto_params, suffix = m.groups()
                    s_num, e_num = int(s_num_s), int(e_num_s)
                    if cur_locals is not None:
                        s_abs = (cur_locals + s_num) if s_kind == "p" else s_num
                        e_abs = (cur_locals + e_num) if e_kind == "p" else e_num
                    else:
                        s_abs, e_abs = s_num, e_num
                    expected_regs = 1 + _count_proto_param_regs(proto_params)
                    real_end_abs = s_abs + expected_regs - 1
                    if e_abs != real_end_abs and real_end_abs >= s_abs:
                        if cur_locals is not None and real_end_abs >= cur_locals:
                            new_end = f"p{real_end_abs - cur_locals}"
                        else:
                            new_end = f"v{real_end_abs}"
                        eol = "\r\n" if ln.endswith("\r\n") else ("\n" if ln.endswith("\n") else "")
                        ln = f"{prefix}{s_kind}{s_num} .. {new_end}{mid}{proto_params}{suffix}{eol}"
                        changed = True
            out.append(ln)
        if changed:
            sf.write_text("".join(out), encoding="utf-8")
            fixed_files += 1
    return fixed_files


def apkeditor_decode_dex(dex_bytes: bytes, dex_name: str, workspace: Path) -> Path:
    """Decode one DEX through APKEditor's internal DEX backend.

    A one-entry JAR wrapper keeps memory bounded and avoids decoding unrelated
    DEX files. The returned path is the actual smali/classesN directory.
    """
    if not re.fullmatch(r"classes\d*\.dex", dex_name):
        raise RuntimeError(f"Unsafe or unsupported DEX entry name: {dex_name}")
    workspace.mkdir(parents=True, exist_ok=True)
    input_archive = workspace / f"apkeditor_input_{dex_name}.jar"
    project_dir = workspace / f"apkeditor_decoded_{Path(dex_name).stem}"
    if project_dir.exists():
        shutil.rmtree(project_dir)

    with zipfile.ZipFile(input_archive, "w", compression=zipfile.ZIP_STORED) as zout:
        zout.writestr(dex_name, dex_bytes, compress_type=zipfile.ZIP_STORED)

    run_cmd([
        "java", "-Xms128m", f"-Xmx{APKEDITOR_XMX}", "-XX:+UseParallelGC",
        "-XX:+TieredCompilation", "-XX:TieredStopAtLevel=1",
        "-jar", str(APKEDITOR_JAR), "d",
        "-i", str(input_archive), "-o", str(project_dir),
        "-no-cache", "-load-dex", "1", "-dex-lib", "internal",
        "-comment-level", "off",
    ], timeout=APKEDITOR_DECODE_TIMEOUT)

    smali_dir = project_dir / "smali" / Path(dex_name).stem
    if not smali_dir.is_dir() or not any(smali_dir.rglob("*.smali")):
        raise RuntimeError(
            f"APKEditor did not produce smali files for {dex_name} "
            f"(expected {smali_dir})."
        )
    # Fast pre-check: invoke-polymorphic/range only exists in DEX files referencing MethodHandle or VarHandle
    if b"Ljava/lang/invoke/MethodHandle;" in dex_bytes or b"Ljava/lang/invoke/VarHandle;" in dex_bytes:
        fixed_poly = _fix_apkeditor_polymorphic_ranges(smali_dir)
        if fixed_poly:
            print(f"[apkeditor] Repaired invoke-polymorphic/range in {fixed_poly} smali file(s) of {dex_name}", flush=True)
    return smali_dir


def _create_minimal_apkeditor_project(project_dir: Path, smali_dir: Path, dex_name: str) -> Path:
    """Create an APKEditor project around newly generated helper smali."""
    target_smali = project_dir / "smali" / Path(dex_name).stem
    target_smali.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(smali_dir, target_smali, dirs_exist_ok=True)

    (project_dir / "AndroidManifest.xml").write_text(
        "<?xml version='1.0' encoding='utf-8' ?>\n<x />\n", encoding="utf-8"
    )
    (project_dir / "archive-info.json").write_text(
        json.dumps({"dos_time": 0, "ceh_version_made_by": 20, "lfh_version_made_by": 20, "version_extract": 20}),
        encoding="utf-8",
    )
    (project_dir / "uncompressed-files.json").write_text(
        json.dumps({"extensions": [], "paths": [dex_name, "resources.arsc"]}),
        encoding="utf-8",
    )
    (project_dir / "path-map.json").write_text("[]", encoding="utf-8")
    public_xml = project_dir / "resources" / "package_1" / "res" / "values" / "public.xml"
    public_xml.parent.mkdir(parents=True, exist_ok=True)
    public_xml.write_text(
        "<?xml version='1.0' encoding='utf-8' ?>\n"
        '<resources package="empty-package" null-table="true">\n</resources>\n',
        encoding="utf-8",
    )
    (project_dir / "root").mkdir(parents=True, exist_ok=True)
    return target_smali



def _fix_dex_polymorphic_range_counts(dex_bytes: bytes, dex_name: str) -> bytes:
    """Fix APKEditor 1.4.9 (ARSCLib 1.3.9) Ins4rcc encoder bug where
    invoke-polymorphic/range (0xFB) writes AA = end_reg + 1 instead of
    AA = (end_reg - start_reg + 1). Recomputes exact register count from
    proto_ids and refreshes DEX SHA-1 + Adler-32 if any instruction is patched."""
    if len(dex_bytes) < 112:
        return dex_bytes
    buf = bytearray(dex_bytes)

    def _read_uleb(pos: int) -> tuple[int, int]:
        res = shift = 0
        while True:
            b = buf[pos]
            pos += 1
            res |= (b & 0x7F) << shift
            if not (b & 0x80):
                return res, pos
            shift += 7

    str_cnt, str_off = struct.unpack_from("<II", buf, 56)
    typ_cnt, typ_off = struct.unpack_from("<II", buf, 64)
    pro_cnt, pro_off = struct.unpack_from("<II", buf, 72)
    cls_cnt, cls_off = struct.unpack_from("<II", buf, 96)
    if cls_cnt == 0 or cls_off == 0 or pro_cnt == 0 or pro_off == 0:
        return dex_bytes

    proto_reg_cache: dict[int, int] = {}

    def _proto_expected_regs(pidx: int) -> int | None:
        if pidx in proto_reg_cache:
            return proto_reg_cache[pidx]
        if pidx >= pro_cnt:
            return None
        params_off = struct.unpack_from("<I", buf, pro_off + pidx * 12 + 8)[0]
        regs = 1  # receiver (MethodHandle / VarHandle)
        if params_off != 0:
            plen = struct.unpack_from("<I", buf, params_off)[0]
            for j in range(plen):
                tidx = struct.unpack_from("<H", buf, params_off + 4 + j * 2)[0]
                if tidx >= typ_cnt:
                    return None
                sidx = struct.unpack_from("<I", buf, typ_off + tidx * 4)[0]
                if sidx >= str_cnt:
                    return None
                soff = struct.unpack_from("<I", buf, str_off + sidx * 4)[0]
                _, sp = _read_uleb(soff)
                first_ch = buf[sp]
                regs += 2 if first_ch in (ord("J"), ord("D")) else 1
        proto_reg_cache[pidx] = regs
        return regs

    # Dalvik instruction width table (in 16-bit code units) for walking code_items safely
    # Format lengths: 1, 2, 3, 4, or 5 code units; payloads (0x0100, 0x0200, 0x0300) handled specially.
    _OP_LEN = [
        1,1,2,3,1,2,3,1,2,3,1,1,1,1,1,1,  # 0x00..0x0f
        1,1,1,2,3,2,2,3,5,2,2,3,2,1,1,2,  # 0x10..0x1f
        2,1,2,2,3,3,3,1,1,2,3,3,3,2,2,2,  # 0x20..0x2f
        2,2,2,2,2,2,2,2,2,2,2,2,2,2,1,1,  # 0x30..0x3f
        1,1,1,1,2,2,2,2,2,2,2,2,2,2,2,2,  # 0x40..0x4f
        2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,  # 0x50..0x5f
        2,2,2,2,2,2,2,2,2,2,2,2,2,2,3,3,  # 0x60..0x6f
        3,3,3,1,3,3,3,3,3,1,1,1,1,1,1,1,  # 0x70..0x7f
        1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,  # 0x80..0x8f
        2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,  # 0x90..0x9f
        2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,  # 0xa0..0xaf
        1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,  # 0xb0..0xbf
        1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,  # 0xc0..0xcf
        2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,  # 0xd0..0xdf
        2,2,2,1,1,1,1,1,1,1,1,1,1,1,1,1,  # 0xe0..0xef
        1,1,1,1,1,1,1,1,1,1,4,4,3,3,2,2,  # 0xf0..0xff (0xfa=45cc, 0xfb=4rcc)
    ]

    patched = 0
    seen_code_offs: set[int] = set()
    for ci in range(cls_cnt):
        cd_off = struct.unpack_from("<I", buf, cls_off + ci * 32 + 24)[0]
        if not cd_off:
            continue
        p = cd_off
        sf, p = _read_uleb(p)
        if_, p = _read_uleb(p)
        dm, p = _read_uleb(p)
        vm, p = _read_uleb(p)
        for _ in range(sf + if_):
            _, p = _read_uleb(p)
            _, p = _read_uleb(p)
        for count in (dm, vm):
            for _ in range(count):
                _, p = _read_uleb(p)
                _, p = _read_uleb(p)
                coff, p = _read_uleb(p)
                if not coff or coff in seen_code_offs:
                    continue
                seen_code_offs.add(coff)
                insns_size = struct.unpack_from("<I", buf, coff + 12)[0]
                insns_start = coff + 16
                pc = 0
                while pc < insns_size:
                    w0 = struct.unpack_from("<H", buf, insns_start + pc * 2)[0]
                    op = w0 & 0xFF
                    if op == 0x00 and w0 != 0x0000:
                        if w0 == 0x0100:  # packed-switch-payload
                            sz = struct.unpack_from("<H", buf, insns_start + (pc + 1) * 2)[0]
                            pc += 4 + sz * 2
                            continue
                        elif w0 == 0x0200:  # sparse-switch-payload
                            sz = struct.unpack_from("<H", buf, insns_start + (pc + 1) * 2)[0]
                            pc += 2 + sz * 4
                            continue
                        elif w0 == 0x0300:  # fill-array-data-payload
                            ew = struct.unpack_from("<H", buf, insns_start + (pc + 1) * 2)[0]
                            sz = struct.unpack_from("<I", buf, insns_start + (pc + 2) * 2)[0]
                            pc += 4 + (sz * ew + 1) // 2
                            continue
                    if op == 0xFB and pc + 4 <= insns_size:
                        aa = (w0 >> 8) & 0xFF
                        hhhh = struct.unpack_from("<H", buf, insns_start + (pc + 3) * 2)[0]
                        exp = _proto_expected_regs(hhhh)
                        if exp is not None and 0 < exp <= 255 and aa != exp:
                            struct.pack_into("<H", buf, insns_start + pc * 2, (exp << 8) | 0xFB)
                            patched += 1
                    pc += _OP_LEN[op]

    if patched > 0:
        # Refresh DEX SHA-1 (bytes 12..32) and Adler-32 (bytes 8..12)
        sha1 = hashlib.sha1(buf[32:]).digest()
        buf[12:32] = sha1
        adler = zlib.adler32(buf[12:]) & 0xFFFFFFFF
        struct.pack_into("<I", buf, 8, adler)
        print(f"[apkeditor] Patched {patched} invoke-polymorphic/range (0xFB) register count(s) in {dex_name}", flush=True)
        return bytes(buf)
    return dex_bytes


def strip_hiddenapi_section(dex_bytes: bytes, dex_name: str = "classes.dex") -> bytes:
    """Remove misaligned 0xF000 hiddenapi_class_data_item emitted by APKEditor on DEX <= 040."""
    if len(dex_bytes) < 112 or not dex_bytes.startswith(b"dex\n") or dex_bytes[4:7] >= b"041":
        return dex_bytes
    buf = bytearray(dex_bytes)
    map_off = struct.unpack_from("<I", buf, 0x34)[0]
    data_off = struct.unpack_from("<I", buf, 0x6C)[0]
    if map_off == 0 or map_off + 4 > len(buf):
        return dex_bytes
    count = struct.unpack_from("<I", buf, map_off)[0]
    if map_off + 4 + count * 12 > len(buf):
        return dex_bytes
    items = [struct.unpack_from("<HHII", buf, map_off + 4 + i * 12) for i in range(count)]
    hidden = [it for it in items if it[0] == 0xF000]
    if not hidden:
        return dex_bytes

    h_off = hidden[0][3]
    after = [it for it in items if it[3] > h_off]
    if len(after) == 1 and after[0][0] == 0x1000:
        kept = [(t, u, s, (h_off if t == 0x1000 else o)) for (t, u, s, o) in items if t != 0xF000]
        new_map = struct.pack("<I", len(kept)) + b"".join(struct.pack("<HHII", *it) for it in kept)
        buf = buf[:h_off] + new_map
        struct.pack_into("<I", buf, 0x20, len(buf))             # file_size
        struct.pack_into("<I", buf, 0x34, h_off)                # map_off
        struct.pack_into("<I", buf, 0x68, len(buf) - data_off)  # data_size
    else:
        class_defs_size = struct.unpack_from("<I", buf, 0x60)[0]
        end_off = h_off + 4 + class_defs_size * 4
        if end_off <= len(buf):
            buf[h_off + 4 : end_off] = b"\x00" * (class_defs_size * 4)

    buf[12:32] = hashlib.sha1(buf[32:]).digest()
    struct.pack_into("<I", buf, 8, zlib.adler32(buf[12:]) & 0xFFFFFFFF)
    print(f"[dex] Stripped 0xF000 hiddenapi section from {dex_name} ({len(dex_bytes)} -> {len(buf)} bytes)", flush=True)
    return bytes(buf)


def apkeditor_build_dex(project_dir: Path, built_archive: Path, dex_name: str, dex_version: int) -> bytes:
    """Build one DEX with APKEditor and validate the completed archive.

    Use a normal bounded subprocess run instead of polling the output ZIP while
    APKEditor is still writing it. The latter can race the ZIP central directory
    and is unnecessary: APKEditor exits cleanly after its archive is saved.
    """
    built_archive.parent.mkdir(parents=True, exist_ok=True)
    log_path = built_archive.with_suffix(built_archive.suffix + ".log")
    cmd = [
        "java", "-Xms128m", f"-Xmx{APKEDITOR_XMX}", "-XX:+UseParallelGC",
        "-XX:+TieredCompilation", "-XX:TieredStopAtLevel=1",
        "-jar", str(APKEDITOR_JAR), "b",
        "-i", str(project_dir), "-o", str(built_archive),
        "-no-cache", "-dex-lib", "internal",
    ]
    timeout_seconds = max(60, int(os.environ.get("APKEDITOR_BUILD_TIMEOUT", "600")))
    try:
        with log_path.open("w", encoding="utf-8") as log_file:
            proc = subprocess.run(
                cmd, stdout=log_file, stderr=subprocess.STDOUT,
                text=True, timeout=timeout_seconds, check=False,
            )
    except subprocess.TimeoutExpired as exc:
        log_text = log_path.read_text(encoding="utf-8", errors="replace")[-5000:]
        raise RuntimeError(
            f"APKEditor build timed out after {timeout_seconds}s for {dex_name}. {log_text}"
        ) from exc

    log_text = log_path.read_text(encoding="utf-8", errors="replace")[-5000:]
    if proc.returncode != 0 and "Short value out of range" in log_text and "const-string " in log_text:
        upgraded = 0
        for sf in project_dir.rglob("*.smali"):
            txt = sf.read_text(encoding="utf-8")
            if "const-string " in txt:
                new_txt = txt.replace("const-string ", "const-string/jumbo ")
                if new_txt != txt:
                    sf.write_text(new_txt, encoding="utf-8")
                    upgraded += 1
        if upgraded > 0:
            print(f"[apkeditor] {dex_name} exceeded 65535 strings; upgraded const-string -> const-string/jumbo in {upgraded} smali file(s) and retrying...", flush=True)
            with log_path.open("w", encoding="utf-8") as log_file:
                proc = subprocess.run(
                    cmd, stdout=log_file, stderr=subprocess.STDOUT,
                    text=True, timeout=timeout_seconds, check=False,
                )
            log_text = log_path.read_text(encoding="utf-8", errors="replace")[-5000:]
    if proc.returncode != 0:
        err_lines = [
            ln for ln in log_text.splitlines()
            if any(k in ln for k in ("Exception", "Error", "[line=", ".smali", "Register ", "Unexpected", "expecting"))
        ]
        summary = "\n".join(err_lines[:15])
        raise RuntimeError(f"APKEditor build failed for {dex_name}:\n{log_text}\n=== SMALI ERROR SUMMARY ===\n{summary}")
    if not built_archive.is_file() or not zipfile.is_zipfile(built_archive):
        raise RuntimeError(
            f"APKEditor did not produce a valid output archive for {dex_name}. {log_text}"
        )

    try:
        with zipfile.ZipFile(built_archive, "r") as zin:
            bad_member = zin.testzip()
            if bad_member is not None:
                raise RuntimeError(f"APKEditor output ZIP failed CRC validation at {bad_member}")
            if dex_name not in zin.namelist():
                raise RuntimeError(f"APKEditor output is missing {dex_name}")
            rebuilt = zin.read(dex_name)
    except (OSError, zipfile.BadZipFile) as exc:
        raise RuntimeError(f"APKEditor produced an unreadable archive for {dex_name}: {exc}") from exc

    rebuilt = _fix_dex_polymorphic_range_counts(rebuilt, dex_name)
    rebuilt = strip_hiddenapi_section(rebuilt, dex_name)
    validate_rebuilt_dex(rebuilt, dex_version, dex_name)
    return rebuilt


def assemble_smali_dir(
    smali_dir: Path,
    out_dex: Path,
    api_level: int,
    jobs: int = 0,
    dex_name: str = "classes.dex",
    dex_version: int | None = None,
) -> None:
    """Build one DEX with APKEditor and validate its header/checksums."""
    if out_dex.exists():
        out_dex.unlink()
    out_dex.parent.mkdir(parents=True, exist_ok=True)

    smali_files = list(smali_dir.rglob("*.smali"))
    if not smali_files:
        raise RuntimeError(f"No .smali files found in {smali_dir.name} (APKEditor decode produced empty output).")

    if not re.fullmatch(r"classes\d*\.dex", dex_name):
        raise RuntimeError(f"Unsafe or unsupported output DEX name: {dex_name}")

    # Reuse decoded APKEditor projects for source DEX files. Keep helper-only
    # projects in the stable APKEditor work directory so request-scoped source
    # workspaces stay limited to their input archive and decoded smali tree.
    build_temp = None
    if smali_dir.parent.name == "smali" and (smali_dir.parent.parent / "archive-info.json").is_file():
        project_dir = smali_dir.parent.parent
        target_smali_dir = smali_dir
    else:
        APKEDITOR_WORK_DIR.mkdir(parents=True, exist_ok=True)
        build_temp = tempfile.TemporaryDirectory(prefix="apkeditor_project_", dir=str(APKEDITOR_WORK_DIR))
        project_dir = Path(build_temp.name) / "project"
        project_dir.mkdir(parents=True, exist_ok=True)
        target_smali_dir = _create_minimal_apkeditor_project(project_dir, smali_dir, dex_name)

    try:
        metadata_path = target_smali_dir / "dex-file.json"
        metadata = {}
        if metadata_path.is_file():
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise RuntimeError(f"Invalid APKEditor DEX metadata in {metadata_path}: {exc}") from exc

        if dex_version is None:
            dex_version = dex_version_for_api(api_level, metadata.get("version"))
        metadata["version"] = int(dex_version)
        # D8 build markers are compiler diagnostics, not runtime bytecode. Their
        # embedded digest describes the original DEX, so do not carry stale
        # markers into a rebuilt file. Leave all non-D8 markers untouched.
        markers = metadata.get("markers")
        if isinstance(markers, list):
            markers = [m for m in markers if not (isinstance(m, str) and m.startswith("~~D8{"))]
            if markers:
                metadata["markers"] = markers
            else:
                metadata.pop("markers", None)
        metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

        # Stage the rebuilt APKEditor archive in the stable work directory,
        # separate from the request-scoped source project. Use a unique name so
        # parallel DEX builds cannot collide.
        APKEDITOR_WORK_DIR.mkdir(parents=True, exist_ok=True)
        safe_stem = re.sub(r"[^A-Za-z0-9_.-]", "_", dex_name)
        built_archive = APKEDITOR_WORK_DIR / (
            f"{os.getpid()}_{threading.get_ident()}_{time.time_ns()}_{safe_stem}.apkeditor.jar"
        )
        rebuilt = apkeditor_build_dex(project_dir, built_archive, dex_name, int(dex_version))
        out_dex.parent.mkdir(parents=True, exist_ok=True)
        out_dex.write_bytes(rebuilt)
    finally:
        if build_temp is not None:
            build_temp.cleanup()
        if "built_archive" in locals():
            built_archive.unlink(missing_ok=True)
            built_archive.with_suffix(built_archive.suffix + ".log").unlink(missing_ok=True)

def dex_sort_key(name: str) -> int:
    if name == "classes.dex":
        return 1
    m = re.match(r"^classes(\d+)\.dex$", name)
    return int(m.group(1)) if m else 9999


def inject_framework_jar(
    jar_bytes: bytes,
    kit: str,
    requested_api: int,
    extra_dex_bytes: bytes | None = None,
    native_lib64_bytes: bytes | None = None,
    native_lib32_bytes: bytes | None = None,
) -> tuple[bytes, dict]:
    if kit not in VALID_KITS:
        raise RuntimeError(f"Unsupported kit: {kit}")

    use_ffp_pif = kit.startswith("ffp_pif")
    ffp_meta: dict = {}
    if use_ffp_pif and requested_api <= 32:
        print("[i] Android 12 (API <= 32): skipping Play Integrity (FrameworkForge)"); use_ffp_pif = False
    if use_ffp_pif:
        import ffp_bridge
        jar_bytes, ffp_meta = ffp_bridge.patch_framework_with_ffp(jar_bytes, api_level=requested_api)

    include_ppu = kit in (
        "gphotos", "gphotos_120fps", "gphotos+root_hide", "gphotos_120fps+root_hide",
        "ffp_pif+gphotos_120fps", "ffp_pif+gphotos_120fps+root_hide",
    )
    include_120fps = kit in (
        "gphotos_120fps", "gphotos_120fps+root_hide",
        "ffp_pif+gphotos_120fps", "ffp_pif+gphotos_120fps+root_hide",
    )
    include_root_hide = kit in (
        "root_hide", "gphotos+root_hide", "gphotos_120fps+root_hide", "suslabs_framework",
        "ffp_pif+root_hide", "ffp_pif+gphotos_120fps+root_hide",
    )

    if use_ffp_pif and not include_ppu and not include_root_hide:
        ok_align, aligned_cnt = verify_zipalign_4(jar_bytes)
        if not ok_align:
            raise RuntimeError("FFP-patched framework.jar failed zipalign -c 4 verification.")
        return jar_bytes, {
            "kit": kit,
            "class": "",
            "ppu_dex": "",
            "inst_hooks": 0,
            "feat_hook": False,
            "root_hide": False,
            "rhu_class": "",
            "rhu_dex": "",
            "rh_inst_hooks": 0,
            "rh_prop_hooks": 0,
            "rh_settings_hooks": 0,
            "rh_pkg_hooks": 0,
            "rh_debug_hooks": 0,
            "aligned_entries": aligned_cnt,
            "dex_api": max(requested_api, 29),
            "ffp_pif": True,
            "ffp_native_libs": ffp_meta.get("native_libs", []),
        }

    ok, msg = ensure_tools()
    if not ok:
        raise RuntimeError(msg)

    with tempfile.TemporaryDirectory(prefix="corepatch_fw_") as td:
        tmp_dir = Path(td)
        src_jar = tmp_dir / "input.jar"
        src_jar.write_bytes(jar_bytes)

        entries: list[tuple[str, bytes]] = []
        dex_meta: dict[str, tuple[str, set[str]]] = {}
        dex_names: list[str] = []

        with zipfile.ZipFile(src_jar, "r") as zin:
            for info in zin.infolist():
                if info.is_dir():
                    continue
                data = zin.read(info.filename)
                entries.append((info.filename, data))
                if re.match(r"^classes\d*\.dex$", info.filename):
                    ver, classes = dex_info(data)
                    dex_meta[info.filename] = (ver, classes)
                    dex_names.append(info.filename)

        if not dex_names:
            raise RuntimeError("No classes*.dex found in framework.jar (archive may be odexed/empty).")

        dex_names.sort(key=dex_sort_key)

        inst_dex = next((n for n in dex_names if INST_DESC in dex_meta[n][1]), None)
        apm_dex = next((n for n in dex_names if APM_DESC in dex_meta[n][1]), None)
        sysprop_dex = next((n for n in dex_names if SYSPROP_DESC in dex_meta[n][1]), None)
        s_global_dex = next((n for n in dex_names if SETTINGS_GLOBAL_DESC in dex_meta[n][1]), None)
        s_secure_dex = next((n for n in dex_names if SETTINGS_SECURE_DESC in dex_meta[n][1]), None)
        existing_ppu_dex = next((n for n in dex_names if PPU_DESC in dex_meta[n][1]), None)
        existing_rhu_dex = next((n for n in dex_names if RHU_DESC in dex_meta[n][1]), None)

        if not inst_dex:
            raise RuntimeError("Landroid/app/Instrumentation; not found in framework.jar.")
        if not apm_dex:
            raise RuntimeError("Landroid/app/ApplicationPackageManager; not found in framework.jar.")
        if include_root_hide and not sysprop_dex:
            raise RuntimeError("Landroid/os/SystemProperties; not found in framework.jar.")

        profile_name, profile_cfg = load_android_patch_profile(requested_api)
        fw_cfg = profile_cfg.get("framework", {})
        primary_ver = dex_meta[inst_dex][0]
        target_dex_api = int(profile_cfg.get("dex_api", max(requested_api, 29)))
        compile_api = max(DEX_VERSION_TO_API.get(primary_ver, target_dex_api), target_dex_api)

        dexes_to_patch = {inst_dex, apm_dex}
        if include_root_hide:
            if sysprop_dex and fw_cfg.get("hook_sysprops", True):
                dexes_to_patch.add(sysprop_dex)
            if s_global_dex and fw_cfg.get("hook_settings", True):
                dexes_to_patch.add(s_global_dex)
            if s_secure_dex and fw_cfg.get("hook_settings", True):
                dexes_to_patch.add(s_secure_dex)

        # If a previously injected helper sits inside a multi-class DEX, patch it in-place to avoid duplicates
        if include_ppu and existing_ppu_dex and len(dex_meta[existing_ppu_dex][1]) > 1:
            dexes_to_patch.add(existing_ppu_dex)
        if include_root_hide and existing_rhu_dex and len(dex_meta[existing_rhu_dex][1]) > 1:
            dexes_to_patch.add(existing_rhu_dex)

        entry_map = {name: data for name, data in entries}
        inst_hooks_applied = 0
        rh_inst_hooks_applied = 0
        feat_hook_applied = False
        rh_pkg_hooks_applied = 0
        rh_prop_hooks_applied = 0
        rh_settings_hooks_applied = 0
        rh_debug_hooks_applied = 0
        ppu_updated_inplace = False
        rhu_updated_inplace = False

        # Decode all target DEX files before rebuilding any of them. APKEditor
        # can retain sizeable native/heap state in a JVM after a large build;
        # front-loading decode avoids starting another decode after a rebuild.
        sorted_fw_decode = sorted(dexes_to_patch, key=dex_sort_key)
        if DEX_MAX_WORKERS > 1 and len(sorted_fw_decode) > 1:
            with ThreadPoolExecutor(max_workers=min(DEX_MAX_WORKERS, len(sorted_fw_decode))) as _dpool:
                decoded_fw_smali = dict(zip(
                    sorted_fw_decode,
                    _dpool.map(lambda n: apkeditor_decode_dex(entry_map[n], n, tmp_dir), sorted_fw_decode),
                ))
        else:
            decoded_fw_smali = {
                name: apkeditor_decode_dex(entry_map[name], name, tmp_dir)
                for name in sorted_fw_decode
            }

        def _patch_one_fw_dex(dex_name: str):
            dex_ver = dex_meta[dex_name][0]
            dex_api = max(DEX_VERSION_TO_API.get(dex_ver, compile_api), compile_api)
            smali_out = decoded_fw_smali[dex_name]

            l_inst = 0
            l_rh_inst = 0
            l_feat = False
            l_rh_pkg = 0
            l_rh_prop = 0
            l_rh_set = 0
            l_rh_dbg = 0
            l_ppu_ip = False
            l_rhu_ip = False

            if dex_name == inst_dex:
                inst_smali = smali_out / "android" / "app" / "Instrumentation.smali"
                if not inst_smali.exists():
                    raise RuntimeError("APKEditor did not produce android/app/Instrumentation.smali")
                patched_text, ppu_cnt, rh_cnt = hook_instrumentation_smali(
                    inst_smali.read_text(encoding="utf-8"),
                    include_ppu=include_ppu,
                    include_root_hide=include_root_hide,
                )
                if include_ppu and ppu_cnt == 0:
                    raise RuntimeError("Could not match Instrumentation.newApplication() for PixelPropsUtils.")
                if include_root_hide and rh_cnt == 0:
                    raise RuntimeError("Could not match Instrumentation.newApplication() for RootHideUtils.")
                inst_smali.write_text(patched_text, encoding="utf-8")
                l_inst = ppu_cnt
                l_rh_inst = rh_cnt

            if dex_name == apm_dex:
                apm_smali = smali_out / "android" / "app" / "ApplicationPackageManager.smali"
                if not apm_smali.exists():
                    raise RuntimeError("APKEditor did not produce android/app/ApplicationPackageManager.smali")
                patched_text, ok_feat, rh_pkg_cnt = hook_apm_smali(
                    apm_smali.read_text(encoding="utf-8"),
                    include_ppu=include_ppu,
                    include_root_hide=include_root_hide,
                )
                if include_ppu and not ok_feat:
                    raise RuntimeError("Could not match ApplicationPackageManager.hasSystemFeature(String, int)Z.")
                if include_root_hide and rh_pkg_cnt == 0:
                    raise RuntimeError("Could not match ApplicationPackageManager package methods for RootHideUtils.")
                apm_smali.write_text(patched_text, encoding="utf-8")
                l_feat = ok_feat
                l_rh_pkg = rh_pkg_cnt

            if include_root_hide and dex_name == sysprop_dex:
                sp_smali = smali_out / "android" / "os" / "SystemProperties.smali"
                if not sp_smali.exists():
                    raise RuntimeError("APKEditor did not produce android/os/SystemProperties.smali")
                patched_text, sp_cnt = hook_sysprops_smali(sp_smali.read_text(encoding="utf-8"))
                if sp_cnt == 0:
                    raise RuntimeError("Could not match SystemProperties.get() methods for RootHideUtils.")
                sp_smali.write_text(patched_text, encoding="utf-8")
                l_rh_prop = sp_cnt

            if include_root_hide and dex_name == s_global_dex:
                sg_smali = smali_out / "android" / "provider" / "Settings$Global.smali"
                if sg_smali.exists():
                    patched_text, ok_sg = hook_settings_smali(sg_smali.read_text(encoding="utf-8"))
                    if ok_sg:
                        sg_smali.write_text(patched_text, encoding="utf-8")
                        l_rh_set += 1

            if include_root_hide and dex_name == s_secure_dex:
                ss_smali = smali_out / "android" / "provider" / "Settings$Secure.smali"
                if ss_smali.exists():
                    patched_text, ok_ss = hook_settings_smali(ss_smali.read_text(encoding="utf-8"))
                    if ok_ss:
                        ss_smali.write_text(patched_text, encoding="utf-8")
                        l_rh_set += 1

            if include_ppu and dex_name == existing_ppu_dex:
                ppu_path = smali_out / "com" / "internal" / "PixelPropsUtils.smali"
                ppu_path.parent.mkdir(parents=True, exist_ok=True)
                ppu_path.write_text(build_pixel_props_smali(include_120fps), encoding="utf-8")
                l_ppu_ip = True

            if include_root_hide and dex_name == existing_rhu_dex:
                rhu_path = smali_out / "com" / "internal" / "RootHideUtils.smali"
                rhu_path.parent.mkdir(parents=True, exist_ok=True)
                rhu_path.write_text(build_root_hide_smali(requested_api), encoding="utf-8")
                l_rhu_ip = True

            dex_rebuilt = tmp_dir / f"rebuilt_{dex_name}"
            assemble_smali_dir(
                smali_out, dex_rebuilt, dex_api,
                dex_name=dex_name,
                dex_version=dex_version_for_api(requested_api, dex_ver),
            )
            return dex_name, dex_rebuilt.read_bytes(), l_inst, l_rh_inst, l_feat, l_rh_pkg, l_rh_prop, l_rh_set, l_rh_dbg, l_ppu_ip, l_rhu_ip

        sorted_fw_dexes = sorted(dexes_to_patch, key=dex_sort_key)
        if DEX_MAX_WORKERS > 1 and len(sorted_fw_dexes) > 1:
            with ThreadPoolExecutor(max_workers=min(DEX_MAX_WORKERS, len(sorted_fw_dexes))) as pool:
                fw_results = list(pool.map(_patch_one_fw_dex, sorted_fw_dexes))
        else:
            fw_results = [_patch_one_fw_dex(d) for d in sorted_fw_dexes]

        for dex_name, rebuilt_bytes, l_inst, l_rh_inst, l_feat, l_rh_pkg, l_rh_prop, l_rh_set, l_rh_dbg, l_ppu_ip, l_rhu_ip in fw_results:
            entry_map[dex_name] = rebuilt_bytes
            if l_inst:
                inst_hooks_applied = l_inst
            if l_rh_inst:
                rh_inst_hooks_applied = l_rh_inst
            if l_feat:
                feat_hook_applied = True
            if l_rh_pkg:
                rh_pkg_hooks_applied = l_rh_pkg
            if l_rh_prop:
                rh_prop_hooks_applied = l_rh_prop
            rh_settings_hooks_applied += l_rh_set
            rh_debug_hooks_applied += l_rh_dbg
            if l_ppu_ip:
                ppu_updated_inplace = True
            if l_rhu_ip:
                rhu_updated_inplace = True

        # Compile helper class(es) not updated in-place into clean dedicated classesN.dex file(s)
        added_dexes: list[str] = []
        next_idx = max(dex_sort_key(n) for n in dex_names) + 1
        ppu_target_dex = existing_ppu_dex if (include_ppu and ppu_updated_inplace) else ""
        rhu_target_dex = existing_rhu_dex if (include_root_hide and rhu_updated_inplace) else ""

        need_ppu_compile = include_ppu and not ppu_updated_inplace
        need_rhu_compile = include_root_hide and not rhu_updated_inplace

        # Check if both helpers can be compiled cleanly into one shared new DEX (or reused single-class DEX)
        can_reuse_ppu = bool(existing_ppu_dex and existing_ppu_dex not in dexes_to_patch and len(dex_meta[existing_ppu_dex][1]) == 1)
        can_reuse_rhu = bool(existing_rhu_dex and existing_rhu_dex not in dexes_to_patch and len(dex_meta[existing_rhu_dex][1]) == 1)

        if need_ppu_compile and need_rhu_compile and not can_reuse_ppu and not can_reuse_rhu:
            shared_dir = tmp_dir / "smali_helpers"
            (shared_dir / "com" / "internal").mkdir(parents=True, exist_ok=True)
            (shared_dir / "com" / "internal" / "PixelPropsUtils.smali").write_text(build_pixel_props_smali(include_120fps), encoding="utf-8")
            (shared_dir / "com" / "internal" / "RootHideUtils.smali").write_text(build_root_hide_smali(requested_api), encoding="utf-8")
            shared_dex = f"classes{next_idx}.dex"
            next_idx += 1
            out_dex = tmp_dir / f"rebuilt_{shared_dex}"
            assemble_smali_dir(shared_dir, out_dex, compile_api, dex_name=shared_dex, dex_version=39)
            entry_map[shared_dex] = out_dex.read_bytes()
            added_dexes.append(shared_dex)
            ppu_target_dex = shared_dex
            rhu_target_dex = shared_dex
        else:
            if need_ppu_compile:
                ppu_dir = tmp_dir / "smali_ppu"
                (ppu_dir / "com" / "internal").mkdir(parents=True, exist_ok=True)
                (ppu_dir / "com" / "internal" / "PixelPropsUtils.smali").write_text(build_pixel_props_smali(include_120fps), encoding="utf-8")
                if can_reuse_ppu:
                    ppu_target_dex = existing_ppu_dex
                else:
                    ppu_target_dex = f"classes{next_idx}.dex"
                    next_idx += 1
                    added_dexes.append(ppu_target_dex)
                out_dex = tmp_dir / f"rebuilt_{ppu_target_dex}"
                assemble_smali_dir(ppu_dir, out_dex, compile_api, dex_name=ppu_target_dex, dex_version=39)
                entry_map[ppu_target_dex] = out_dex.read_bytes()

            if need_rhu_compile:
                rhu_dir = tmp_dir / "smali_rhu"
                (rhu_dir / "com" / "internal").mkdir(parents=True, exist_ok=True)
                (rhu_dir / "com" / "internal" / "RootHideUtils.smali").write_text(build_root_hide_smali(requested_api), encoding="utf-8")
                if can_reuse_rhu:
                    rhu_target_dex = existing_rhu_dex
                else:
                    rhu_target_dex = f"classes{next_idx}.dex"
                    next_idx += 1
                    added_dexes.append(rhu_target_dex)
                out_dex = tmp_dir / f"rebuilt_{rhu_target_dex}"
                assemble_smali_dir(rhu_dir, out_dex, compile_api, dex_name=rhu_target_dex, dex_version=39)
                entry_map[rhu_target_dex] = out_dex.read_bytes()

        # Verify that helper classes survived APKEditor assembly before packaging.
        if include_ppu and (not ppu_target_dex or ppu_target_dex not in entry_map):
            raise RuntimeError("PixelPropsUtils helper DEX was not produced.")
        if include_ppu:
            require_dex_class(entry_map[ppu_target_dex], PPU_DESC, ppu_target_dex)
        if include_root_hide and (not rhu_target_dex or rhu_target_dex not in entry_map):
            raise RuntimeError("RootHideUtils helper DEX was not produced.")
        if include_root_hide:
            require_dex_class(entry_map[rhu_target_dex], RHU_DESC, rhu_target_dex)

        # Preserve original entry order (including any FFP embedded libnativespoof.so) + append new classesN.dex
        final_entries: list[tuple[str, bytes]] = []
        seen = set()
        for name, _ in entries:
            final_entries.append((name, entry_map[name]))
            seen.add(name)
        for extra_dex in added_dexes:
            if extra_dex not in seen:
                final_entries.append((extra_dex, entry_map[extra_dex]))
                seen.add(extra_dex)

        aligned_bytes = build_zipaligned_jar(final_entries)
        ok_align, aligned_cnt = verify_zipalign_4(aligned_bytes)
        if not ok_align:
            raise RuntimeError("Internal zipalign -c 4 verification failed.")

        meta = {
            "kit": kit,
            "class": PPU_DESC if include_ppu else "",
            "ppu_dex": ppu_target_dex,
            "inst_hooks": inst_hooks_applied,
            "feat_hook": feat_hook_applied,
            "root_hide": include_root_hide,
            "rhu_class": RHU_DESC if include_root_hide else "",
            "rhu_dex": rhu_target_dex,
            "rh_inst_hooks": rh_inst_hooks_applied,
            "rh_prop_hooks": rh_prop_hooks_applied,
            "rh_settings_hooks": rh_settings_hooks_applied,
            "rh_pkg_hooks": rh_pkg_hooks_applied,
            "rh_debug_hooks": rh_debug_hooks_applied,
            "aligned_entries": aligned_cnt,
            "dex_api": compile_api,
            "ffp_pif": use_ffp_pif,
            "ffp_native_libs": ffp_meta.get("native_libs", []),
        }
        return aligned_bytes, meta




# ---------------------------------------------------------------------------
# Sus Labs Native Settings.apk + System Server Integration (Zero Extra APK)
# ---------------------------------------------------------------------------

SUSLABS_SVC_FLAGS_DESC = "Lcom/internal/SusLabsSvcFlags;"
SUSLABS_MIUI_FLAGS_DESC = "Lcom/internal/SusLabsMiuiFlags;"
def build_suslabs_server_flags_smali(class_desc: str) -> str:
    """Self-contained boot-safe Settings.Global cache (2s TTL) for system_server JARs.
    Returns true during boot until sys.boot_completed=1 so re-signed Settings.apk always loads safely.
    """
    return f""".class public {class_desc}
.super Ljava/lang/Object;

.field private static volatile sBootDone:Z
.field private static volatile sLastRefreshMs:J
.field private static volatile sFlagSecure:Z
.field private static volatile sCorePatch:Z
.field private static volatile sCnNotif:Z

.method static constructor <clinit>()V
    .locals 1

    const/4 v0, 0x1
    sput-boolean v0, {class_desc}->sFlagSecure:Z
    sput-boolean v0, {class_desc}->sCorePatch:Z
    sput-boolean v0, {class_desc}->sCnNotif:Z
    return-void
.end method

.method public constructor <init>()V
    .locals 0
    invoke-direct {{p0}}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method private static maybeRefresh()V
    .locals 8

    sget-boolean v0, {class_desc}->sBootDone:Z
    if-nez v0, :cond_boot_ok

    :try_start_boot
    const-string v0, "sys.boot_completed"
    const-string v1, "0"
    invoke-static {{v0, v1}}, Landroid/os/SystemProperties;->get(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    const-string v1, "1"
    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_early_exit
    const/4 v0, 0x1
    sput-boolean v0, {class_desc}->sBootDone:Z
    :try_end_boot
    .catch Ljava/lang/Throwable; {{:try_start_boot .. :try_end_boot}} :cond_early_exit

    :cond_boot_ok
    invoke-static {{}}, Landroid/os/SystemClock;->uptimeMillis()J
    move-result-wide v0
    sget-wide v2, {class_desc}->sLastRefreshMs:J
    sub-long v4, v0, v2
    const-wide/16 v6, 0x7d0
    cmp-long v6, v4, v6
    if-gez v6, :cond_do_refresh
    const-wide/16 v6, 0x0
    cmp-long v6, v4, v6
    if-ltz v6, :cond_do_refresh
    return-void

    :cond_do_refresh
    sput-wide v0, {class_desc}->sLastRefreshMs:J

    :try_start_0
    invoke-static {{}}, Landroid/app/ActivityThread;->currentActivityThread()Landroid/app/ActivityThread;
    move-result-object v0
    if-eqz v0, :cond_early_exit
    invoke-virtual {{v0}}, Landroid/app/ActivityThread;->getSystemContext()Landroid/app/ContextImpl;
    move-result-object v0
    if-eqz v0, :cond_early_exit
    invoke-virtual {{v0}}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;
    move-result-object v0
    if-eqz v0, :cond_early_exit

    const-string v1, "suslabs_flag_secure"
    const/4 v2, 0x1
    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$Global;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I
    move-result v1
    if-eqz v1, :cond_fs_false
    const/4 v1, 0x1
    goto :cond_fs_set
    :cond_fs_false
    const/4 v1, 0x0
    :cond_fs_set
    sput-boolean v1, {class_desc}->sFlagSecure:Z

    const-string v1, "suslabs_corepatch"
    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$Global;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I
    move-result v1
    if-eqz v1, :cond_cp_false
    const/4 v1, 0x1
    goto :cond_cp_set
    :cond_cp_false
    const/4 v1, 0x0
    :cond_cp_set
    sput-boolean v1, {class_desc}->sCorePatch:Z

    const-string v1, "suslabs_cn_notif"
    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$Global;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I
    move-result v1
    if-eqz v1, :cond_cn_false
    const/4 v1, 0x1
    goto :cond_cn_set
    :cond_cn_false
    const/4 v1, 0x0
    :cond_cn_set
    sput-boolean v1, {class_desc}->sCnNotif:Z
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :cond_early_exit

    :cond_early_exit
    return-void
.end method

.method public static isFlagSecureDisabled()Z
    .locals 1
    invoke-static {{}}, {class_desc}->maybeRefresh()V
    sget-boolean v0, {class_desc}->sFlagSecure:Z
    return v0
.end method

.method public static isCorePatchEnabled()Z
    .locals 1
    invoke-static {{}}, {class_desc}->maybeRefresh()V
    sget-boolean v0, {class_desc}->sCorePatch:Z
    return v0
.end method

.method public static isCnNotifEnabled()Z
    .locals 1
    invoke-static {{}}, {class_desc}->maybeRefresh()V
    sget-boolean v0, {class_desc}->sCnNotif:Z
    return v0
.end method

.method public static fixSettingsSeInfo(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    .locals 2

    if-eqz p0, :cond_pass
    if-eqz p1, :cond_pass

    const-string v0, "com.android.settings"
    invoke-virtual {{v0, p0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_pass

    const-string v0, "default:"
    invoke-virtual {{p1, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :cond_chk_exact

    const/16 v0, 0x8
    invoke-virtual {{p1, v0}}, Ljava/lang/String;->substring(I)Ljava/lang/String;
    move-result-object v0
    const-string v1, "platform:"
    invoke-virtual {{v1, v0}}, Ljava/lang/String;->concat(Ljava/lang/String;)Ljava/lang/String;
    move-result-object p1
    return-object p1

    :cond_chk_exact
    const-string v0, "default"
    invoke-virtual {{v0, p1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_pass
    const-string p1, "platform"

    :cond_pass
    return-object p1
.end method
"""


def insert_toggle_hook_for_overloads(
    smali_text: str,
    method_names: list[str],
    return_type: str,
    flag_call: str,
    return_kind: str,
    label_prefix: str = "cond_sl_orig",
) -> tuple[str, int]:
    """Insert a toggle-guarded early return at the top of every concrete overload matching method_names + return_type."""
    lines = smali_text.splitlines(keepends=True)
    out = []
    i = 0
    hooked_count = 0
    name_set = set(method_names)

    while i < len(lines):
        line = lines[i]
        out.append(line)
        stripped = line.lstrip()
        if stripped.startswith(".method ") and " abstract " not in line and " native " not in line:
            m_sig = re.search(r"\s([^\s(]+)\([^)]*\)" + re.escape(return_type) + r"\s*$", line.rstrip("\r\n"))
            if m_sig and m_sig.group(1) in name_set:
                i += 1
                method_lines = []
                already_present = False
                while i < len(lines):
                    cur = lines[i]
                    method_lines.append(cur)
                    if flag_call in cur:
                        already_present = True
                    i += 1
                    if cur.strip().startswith(".end method"):
                        break

                if already_present:
                    out.extend(method_lines)
                    continue

                lbl = f":{label_prefix}_{hooked_count}"
                if return_kind == "false":
                    ret_block = "    const/4 v0, 0x0\n    return v0"
                elif return_kind == "true":
                    ret_block = "    const/4 v0, 0x1\n    return v0"
                elif return_kind == "void":
                    ret_block = "    return-void"
                elif return_kind == "null":
                    ret_block = "    const/4 v0, 0x0\n    return-object v0"
                else:
                    raise ValueError(f"Unsupported return_kind: {return_kind}")

                snippet = (
                    f"    invoke-static {{}}, {flag_call}\n"
                    f"    move-result v0\n"
                    f"    if-eqz v0, {lbl}\n"
                    f"{ret_block}\n"
                    f"    {lbl}"
                )

                in_annotation = False
                in_param = False
                inserted = False
                j = 0
                while j < len(method_lines):
                    cur = method_lines[j]
                    st = cur.strip()
                    if st.startswith(".end method"):
                        if not inserted:
                            out.append(snippet + "\n")
                            inserted = True
                            hooked_count += 1
                        out.append(cur)
                        j += 1
                        break

                    if not inserted:
                        if in_annotation:
                            out.append(cur)
                            if st == ".end annotation":
                                in_annotation = False
                            j += 1
                            continue
                        if in_param:
                            out.append(cur)
                            if st == ".end param":
                                in_param = False
                            j += 1
                            continue
                        if st.startswith(".locals "):
                            m_loc = re.match(r"^(\s*\.locals\s+)(\d+)(.*)$", cur.rstrip("\r\n"))
                            if m_loc and int(m_loc.group(2)) < 1:
                                cur = f"{m_loc.group(1)}1{m_loc.group(3)}\n"
                            out.append(cur)
                            j += 1
                            continue
                        if st.startswith(".registers "):
                            m_reg = re.match(r"^(\s*\.registers\s+)(\d+)(.*)$", cur.rstrip("\r\n"))
                            if m_reg and int(m_reg.group(2)) < 1:
                                cur = f"{m_reg.group(1)}1{m_reg.group(3)}\n"
                            out.append(cur)
                            j += 1
                            continue
                        if st == "" or st.startswith("#") or st == ".prologue" or st.startswith(".line "):
                            out.append(cur)
                            j += 1
                            continue
                        if st.startswith(".annotation "):
                            in_annotation = True
                            out.append(cur)
                            j += 1
                            continue
                        if st.startswith(".param "):
                            out.append(cur)
                            has_end_param = False
                            ann_depth = 0
                            for k in range(j + 1, len(method_lines)):
                                kst = method_lines[k].strip()
                                if kst.startswith(".annotation "):
                                    ann_depth += 1
                                elif kst == ".end annotation":
                                    ann_depth = max(0, ann_depth - 1)
                                elif ann_depth == 0:
                                    if kst == ".end param":
                                        has_end_param = True
                                        break
                                    if kst != "" and not kst.startswith("#"):
                                        break
                            if has_end_param:
                                in_param = True
                            j += 1
                            continue
                        out.append(snippet + "\n\n")
                        inserted = True
                        hooked_count += 1

                    out.append(cur)
                    j += 1
                continue
        i += 1
    return "".join(out), hooked_count



def _parse_smali_param_types(params_str: str) -> list[str]:
    """Parse Dalvik method descriptor parameter list into individual type descriptors."""
    res: list[str] = []
    i = 0
    n = len(params_str)
    while i < n:
        start = i
        while i < n and params_str[i] == "[":
            i += 1
        if i < n and params_str[i] == "L":
            end = params_str.find(";", i)
            if end < 0:
                break
            res.append(params_str[start : end + 1])
            i = end + 1
        elif i < n:
            res.append(params_str[start : i + 1])
            i += 1
    return res


def hook_selinux_mmac_smali(smali_text: str, flags_desc: str) -> tuple[str, int]:
    """Ensure re-signed com.android.settings always keeps seinfo='platform:...' across A12-A17."""
    marker = f"{flags_desc}->fixSettingsSeInfo(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;"
    lines = smali_text.splitlines(keepends=True)
    out: list[str] = []
    i = 0
    hooked = 0

    while i < len(lines):
        line = lines[i]
        out.append(line)
        stripped = line.lstrip()
        if stripped.startswith(".method ") and " abstract " not in line and " native " not in line:
            m_sig = re.search(r"\sgetSeInfo\(([^)]*)\)Ljava/lang/String;\s*$", line.rstrip("\r\n"))
            if m_sig:
                params = _parse_smali_param_types(m_sig.group(1))
                is_static = " static " in line
                reg_idx = 0 if is_static else 1
                pkg_reg = None
                pkg_type = None
                for pt in params:
                    if pt.endswith("AndroidPackage;"):
                        pkg_reg = f"p{reg_idx}"
                        pkg_type = pt
                        break
                    reg_idx += 2 if pt in ("J", "D") else 1

                if pkg_reg and pkg_type:
                    i += 1
                    method_lines: list[str] = []
                    already_present = False
                    while i < len(lines):
                        cur = lines[i]
                        method_lines.append(cur)
                        if marker in cur:
                            already_present = True
                        i += 1
                        if cur.strip().startswith(".end method"):
                            break

                    if already_present:
                        out.extend(method_lines)
                        continue

                    locals_idx = -1
                    orig_locals = -1
                    for idx_ml, ml in enumerate(method_lines):
                        m_loc = re.match(r"^(\s*\.locals\s+)(\d+)(.*)$", ml.rstrip("\r\n"))
                        if m_loc:
                            locals_idx = idx_ml
                            orig_locals = int(m_loc.group(2))
                            break

                    if locals_idx >= 0 and orig_locals + 2 <= 240:
                        r_pkg = f"v{orig_locals}"
                        r_ret = f"v{orig_locals + 1}"
                        lbl_null = f":cond_sl_seinfo_null_{hooked}"
                        top_snippet = (
                            f"    const {r_pkg}, 0x0\n"
                            f"    if-eqz {pkg_reg}, {lbl_null}\n"
                            f"    invoke-interface/range {{{pkg_reg} .. {pkg_reg}}}, {pkg_type}->getPackageName()Ljava/lang/String;\n"
                            f"    move-result-object {r_pkg}\n"
                            f"    {lbl_null}"
                        )

                        in_annotation = False
                        in_param = False
                        inserted_top = False
                        patched_ret = False
                        for j, cur in enumerate(method_lines):
                            st = cur.strip()
                            if j == locals_idx:
                                m_loc = re.match(r"^(\s*\.locals\s+)(\d+)(.*)$", cur.rstrip("\r\n"))
                                out.append(f"{m_loc.group(1)}{orig_locals + 2}{m_loc.group(3)}\n")
                                continue
                            if not inserted_top and not st.startswith(".end method"):
                                if in_annotation:
                                    out.append(cur)
                                    if st == ".end annotation":
                                        in_annotation = False
                                    continue
                                if in_param:
                                    out.append(cur)
                                    if st == ".end param":
                                        in_param = False
                                    continue
                                if st == "" or st.startswith("#") or st == ".prologue" or st.startswith(".line "):
                                    out.append(cur)
                                    continue
                                if st.startswith(".annotation "):
                                    in_annotation = True
                                    out.append(cur)
                                    continue
                                if st.startswith(".param "):
                                    out.append(cur)
                                    has_end_param = False
                                    ann_depth = 0
                                    for k in range(j + 1, len(method_lines)):
                                        kst = method_lines[k].strip()
                                        if kst.startswith(".annotation "):
                                            ann_depth += 1
                                        elif kst == ".end annotation":
                                            ann_depth = max(0, ann_depth - 1)
                                        elif ann_depth == 0:
                                            if kst == ".end param":
                                                has_end_param = True
                                                break
                                            if kst != "" and not kst.startswith("#"):
                                                break
                                    if has_end_param:
                                        in_param = True
                                    continue
                                out.append(top_snippet + "\n\n")
                                inserted_top = True

                            m_ret = re.match(r"^(\s*)return-object\s+([vp]\d+)\s*$", cur)
                            if m_ret and inserted_top:
                                indent, reg = m_ret.group(1), m_ret.group(2)
                                out.append(f"{indent}move-object/from16 {r_ret}, {reg}\n")
                                out.append(f"{indent}invoke-static/range {{{r_pkg} .. {r_ret}}}, {marker}\n")
                                out.append(f"{indent}move-result-object {reg}\n")
                                patched_ret = True
                            out.append(cur)

                        if patched_ret:
                            hooked += 1
                        continue
                    else:
                        out.extend(method_lines)
                        continue
        i += 1
    return "".join(out), hooked


def _desc_to_rel_smali(class_desc: str) -> Path:
    inner = class_desc[1:-1] if (class_desc.startswith("L") and class_desc.endswith(";")) else class_desc
    return Path(*inner.split("/")).with_suffix(".smali")


def patch_system_jar_suslabs(jar_bytes: bytes, mode: str, requested_api: int) -> tuple[bytes, dict]:
    """Patch services.jar or miui-services.jar with live Sus Labs Settings.Global toggles."""
    ok, msg = ensure_tools()
    if not ok:
        raise RuntimeError(msg)

    if mode == "services":
        flags_desc = SUSLABS_SVC_FLAGS_DESC
    elif mode == "miui-services":
        flags_desc = SUSLABS_MIUI_FLAGS_DESC
    else:
        raise RuntimeError(f"Unsupported Sus Labs server mode: {mode}")

    profile_name, profile_cfg = load_android_patch_profile(requested_api)
    raw_rules = profile_cfg.get(mode, [])
    rules = [
        (r["class"], list(r["methods"]), r["ret"], f"{flags_desc}->{r['flag']}()Z", r["result"], r["bucket"])
        for r in raw_rules
    ]
    if not rules:
        raise RuntimeError(f"Patch profile {profile_name} has no rules for mode={mode}")

    with tempfile.TemporaryDirectory(prefix=f"suslabs_{mode}_") as td:
        tmp_dir = Path(td)
        src_jar = tmp_dir / "input.jar"
        src_jar.write_bytes(jar_bytes)

        entries: list[tuple[str, bytes]] = []
        dex_meta: dict[str, tuple[str, set[str]]] = {}
        dex_names: list[str] = []

        with zipfile.ZipFile(src_jar, "r") as zin:
            for info in zin.infolist():
                if info.is_dir():
                    continue
                data = zin.read(info.filename)
                entries.append((info.filename, data))
                if re.match(r"^classes\d*\.dex$", info.filename):
                    ver, classes = dex_info(data)
                    dex_meta[info.filename] = (ver, classes)
                    dex_names.append(info.filename)

        if not dex_names:
            raise RuntimeError(f"No classes*.dex found in {mode}.jar (archive may be odexed/empty).")

        dex_names.sort(key=dex_sort_key)
        entry_map = {name: data for name, data in entries}
        primary_ver = dex_meta[dex_names[0]][0]
        target_dex_api = max(requested_api, 29)
        compile_api = max(DEX_VERSION_TO_API.get(primary_ver, target_dex_api), target_dex_api)

        rules_by_class: dict[str, list[tuple]] = {}
        for r in rules:
            rules_by_class.setdefault(r[0], []).append(r)

        selinux_mmac_desc = "Lcom/android/server/pm/SELinuxMMAC;"
        dexes_to_patch: set[str] = set()
        existing_flags_dex = next((n for n in dex_names if flags_desc in dex_meta[n][1]), None)
        for dname in dex_names:
            if dex_meta[dname][1].intersection(rules_by_class.keys()):
                dexes_to_patch.add(dname)
            if mode == "services" and selinux_mmac_desc in dex_meta[dname][1]:
                dexes_to_patch.add(dname)
        if existing_flags_dex and len(dex_meta[existing_flags_dex][1]) > 1:
            dexes_to_patch.add(existing_flags_dex)

        counts = {"flag_secure": 0, "corepatch": 0, "cn_notif": 0}
        hooked_details: list[str] = []
        flags_updated_inplace = False

        sorted_sys_decode = sorted(dexes_to_patch, key=dex_sort_key)
        if DEX_MAX_WORKERS > 1 and len(sorted_sys_decode) > 1:
            with ThreadPoolExecutor(max_workers=min(DEX_MAX_WORKERS, len(sorted_sys_decode))) as _spool:
                decoded_sys_smali = dict(zip(
                    sorted_sys_decode,
                    _spool.map(lambda n: apkeditor_decode_dex(entry_map[n], n, tmp_dir), sorted_sys_decode),
                ))
        else:
            decoded_sys_smali = {
                name: apkeditor_decode_dex(entry_map[name], name, tmp_dir)
                for name in sorted_sys_decode
            }

        def _patch_one_sys_dex(dname: str):
            dex_ver = dex_meta[dname][0]
            d_api = max(DEX_VERSION_TO_API.get(dex_ver, compile_api), compile_api)
            smali_out = decoded_sys_smali[dname]

            local_counts = {"flag_secure": 0, "corepatch": 0, "cn_notif": 0}
            local_details: list[str] = []
            local_flags_inplace = False

            for cdesc, c_rules in rules_by_class.items():
                if cdesc not in dex_meta[dname][1]:
                    continue
                sfile = smali_out / _desc_to_rel_smali(cdesc)
                if not sfile.exists():
                    continue
                text = sfile.read_text(encoding="utf-8")
                file_changed = False
                for r_idx, (_, mnames, rtype, fcall, rkind, bucket) in enumerate(c_rules):
                    text, cnt = insert_toggle_hook_for_overloads(
                        text, mnames, rtype, fcall, rkind, label_prefix=f"cond_sl_{bucket}_{r_idx}"
                    )
                    if cnt > 0:
                        local_counts[bucket] += cnt
                        file_changed = True
                        local_details.append(f"{cdesc}->{'/'.join(mnames)} ({cnt})")
                if file_changed:
                    sfile.write_text(text, encoding="utf-8")

            if mode == "services" and selinux_mmac_desc in dex_meta[dname][1]:
                mmac_file = smali_out / _desc_to_rel_smali(selinux_mmac_desc)
                if mmac_file.exists():
                    mmac_text, mmac_cnt = hook_selinux_mmac_smali(mmac_file.read_text(encoding="utf-8"), flags_desc)
                    if mmac_cnt > 0:
                        mmac_file.write_text(mmac_text, encoding="utf-8")
                        local_counts["corepatch"] += mmac_cnt
                        local_details.append(f"{selinux_mmac_desc}->getSeInfo ({mmac_cnt})")

            if dname == existing_flags_dex:
                fpath = smali_out / _desc_to_rel_smali(flags_desc)
                fpath.parent.mkdir(parents=True, exist_ok=True)
                fpath.write_text(build_suslabs_server_flags_smali(flags_desc), encoding="utf-8")
                local_flags_inplace = True

            dex_rebuilt = tmp_dir / f"rebuilt_{dname}"
            assemble_smali_dir(
                smali_out, dex_rebuilt, d_api,
                dex_name=dname,
                dex_version=dex_version_for_api(requested_api, dex_ver),
            )
            return dname, dex_rebuilt.read_bytes(), local_counts, local_details, local_flags_inplace

        sorted_sys_dexes = sorted(dexes_to_patch, key=dex_sort_key)
        if DEX_MAX_WORKERS > 1 and len(sorted_sys_dexes) > 1:
            with ThreadPoolExecutor(max_workers=min(DEX_MAX_WORKERS, len(sorted_sys_dexes))) as pool:
                sys_results = list(pool.map(_patch_one_sys_dex, sorted_sys_dexes))
        else:
            sys_results = [_patch_one_sys_dex(d) for d in sorted_sys_dexes]

        for dname, rebuilt_bytes, lcounts, ldetails, lflags in sys_results:
            entry_map[dname] = rebuilt_bytes
            for bk, bv in lcounts.items():
                counts[bk] += bv
            hooked_details.extend(ldetails)
            if lflags:
                flags_updated_inplace = True

        added_dexes: list[str] = []
        flags_dex = existing_flags_dex if flags_updated_inplace else ""
        if not flags_updated_inplace:
            fdir = tmp_dir / "smali_suslabs_flags"
            fpath = fdir / _desc_to_rel_smali(flags_desc)
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_text(build_suslabs_server_flags_smali(flags_desc), encoding="utf-8")
            can_reuse = bool(existing_flags_dex and existing_flags_dex not in dexes_to_patch and len(dex_meta[existing_flags_dex][1]) == 1)
            if can_reuse:
                flags_dex = existing_flags_dex
            else:
                next_idx = max(dex_sort_key(n) for n in dex_names) + 1
                flags_dex = f"classes{next_idx}.dex"
                added_dexes.append(flags_dex)
            out_dex = tmp_dir / f"rebuilt_{flags_dex}"
            assemble_smali_dir(fdir, out_dex, compile_api, dex_name=flags_dex, dex_version=dex_version_for_api(requested_api, dex_meta[flags_dex][0] if flags_dex in dex_meta else None))
            entry_map[flags_dex] = out_dex.read_bytes()

        if not flags_dex or flags_dex not in entry_map:
            raise RuntimeError(f"{mode} flags helper DEX was not produced.")
        require_dex_class(entry_map[flags_dex], flags_desc, flags_dex)

        final_entries: list[tuple[str, bytes]] = []
        seen = set()
        for name, _ in entries:
            final_entries.append((name, entry_map[name]))
            seen.add(name)
        for extra_dex in added_dexes:
            if extra_dex not in seen:
                final_entries.append((extra_dex, entry_map[extra_dex]))
                seen.add(extra_dex)

        if sum(counts.values()) == 0:
            raise RuntimeError(
                f"No {mode}.jar hooks matched for API {requested_api} (profile {profile_name}). "
                f"The ROM's classes/methods differ from the patch profile; refusing to emit an unpatched jar."
            )

        aligned_bytes = build_zipaligned_jar(final_entries)
        ok_align, aligned_cnt = verify_zipalign_4(aligned_bytes)
        if not ok_align:
            raise RuntimeError("Internal zipalign -c 4 verification failed.")

        meta = {
            "mode": mode,
            "flags_class": flags_desc,
            "flags_dex": flags_dex,
            "counts": counts,
            "total_hooks": sum(counts.values()),
            "hooked": hooked_details,
            "aligned_entries": aligned_cnt,
            "dex_api": compile_api,
        }
        return aligned_bytes, meta


# ---------------------------------------------------------------------------
# Pure-Python Android Binary XML (AXML) Editor — Zero Apktool Required
# Works on MIUI 12-14 & HyperOS 1-4 Settings.apk (even with 0x11xxxxxx MIUI
# framework-ext-res IDs and aapt2 shortened res/*.xml paths) in ~2 seconds.
# ---------------------------------------------------------------------------

ANDROID_NS_URI = "http://schemas.android.com/apk/res/android"
NO_INDEX = 0xFFFFFFFF

RES_XML_TYPE = 0x0003
RES_STRING_POOL_TYPE = 0x0001
RES_XML_RESOURCE_MAP_TYPE = 0x0180
RES_XML_START_NAMESPACE_TYPE = 0x0100
RES_XML_END_NAMESPACE_TYPE = 0x0101
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
RES_XML_CDATA_TYPE = 0x0104

TYPE_REFERENCE = 0x01
TYPE_STRING = 0x03
TYPE_INT_BOOLEAN = 0x12

ATTR_THEME = 0x01010000
ATTR_LABEL = 0x01010001
ATTR_ICON = 0x01010002
ATTR_NAME = 0x01010003
ATTR_EXPORTED = 0x01010010
ATTR_TARGET_PACKAGE = 0x01010021
ATTR_ACTION = 0x0101002D
ATTR_TARGET_CLASS = 0x0101002F
ATTR_TITLE = 0x010101E1
ATTR_KEY = 0x010101E8
ATTR_SUMMARY = 0x010101E9
ATTR_FRAGMENT = 0x010102E3

STYLE_THEME_DEVICEDEFAULT_NOACTIONBAR = 0x01030129
DRAWABLE_IC_MENU_PREFERENCES = 0x01080049


def _decode_utf8_len(buf: bytes, pos: int) -> tuple[int, int]:
    b = buf[pos]
    if b & 0x80:
        return ((b & 0x7F) << 8) | buf[pos + 1], pos + 2
    return b, pos + 1


def _encode_utf8_len(val: int) -> bytes:
    if val >= 0x80:
        return bytes([0x80 | ((val >> 8) & 0x7F), val & 0xFF])
    return bytes([val])


def _decode_utf16_len(buf: bytes, pos: int) -> tuple[int, int]:
    w = struct.unpack_from("<H", buf, pos)[0]
    if w & 0x8000:
        w2 = struct.unpack_from("<H", buf, pos + 2)[0]
        return ((w & 0x7FFF) << 16) | w2, pos + 4
    return w, pos + 2


def _encode_utf16_len(val: int) -> bytes:
    if val >= 0x8000:
        return struct.pack("<HH", 0x8000 | ((val >> 16) & 0x7FFF), val & 0xFFFF)
    return struct.pack("<H", val)


class BinaryAxml:
    """In-place spec-compliant Android Binary XML (ResXMLTree) editor."""

    def __init__(self, data: bytes):
        if len(data) < 8:
            raise ValueError("AXML buffer too short")
        ctype, hdr_sz, total_sz = struct.unpack_from("<HHI", data, 0)
        if ctype != RES_XML_TYPE or hdr_sz != 8:
            raise ValueError(f"Not a binary AXML file (type=0x{ctype:04x}, hdr={hdr_sz})")

        self.strings: list[str] = []
        self.sp_flags: int = 0x100
        self.style_count: int = 0
        self.style_offsets: list[int] = []
        self.style_data: bytearray = bytearray()
        self.res_map: list[int] = []
        self.has_res_map: bool = False
        self.chunks: list[tuple[int, bytearray]] = []

        pos = hdr_sz
        end = min(total_sz, len(data))
        while pos + 8 <= end:
            t, hsz, sz = struct.unpack_from("<HHI", data, pos)
            if sz < 8 or pos + sz > end:
                break
            chunk = data[pos : pos + sz]
            if t == RES_STRING_POOL_TYPE and not self.strings:
                self._parse_string_pool(chunk)
            elif t == RES_XML_RESOURCE_MAP_TYPE and not self.has_res_map:
                self.has_res_map = True
                cnt = (sz - hsz) // 4
                self.res_map = list(struct.unpack_from(f"<{cnt}I", chunk, hsz))
            else:
                self.chunks.append((t, bytearray(chunk)))
            pos += sz

    def _parse_string_pool(self, chunk: bytes) -> None:
        _, hsz, sz, str_cnt, sty_cnt, flags, str_start, sty_start = struct.unpack_from("<HHIIIIII", chunk, 0)
        self.sp_flags = flags
        self.style_count = sty_cnt
        is_utf8 = bool(flags & 0x100)
        str_offs = struct.unpack_from(f"<{str_cnt}I", chunk, hsz) if str_cnt else ()
        sty_off_pos = hsz + str_cnt * 4
        self.style_offsets = list(struct.unpack_from(f"<{sty_cnt}I", chunk, sty_off_pos)) if sty_cnt else []

        strs: list[str] = []
        for off in str_offs:
            p = str_start + off
            if is_utf8:
                _, p = _decode_utf8_len(chunk, p)
                blen, p = _decode_utf8_len(chunk, p)
                strs.append(chunk[p : p + blen].decode("utf-8", errors="replace"))
            else:
                clen, p = _decode_utf16_len(chunk, p)
                strs.append(chunk[p : p + clen * 2].decode("utf-16-le", errors="replace"))
        self.strings = strs
        if sty_cnt > 0 and sty_start > 0 and sty_start < sz:
            self.style_data = bytearray(chunk[sty_start:sz])

    def _remap_indices_from(self, insert_pos: int) -> None:
        """Shift all string pool indices >= insert_pos by +1 across all XML chunks and style spans."""
        def bump(idx: int) -> int:
            return (idx + 1) if (idx != NO_INDEX and idx >= insert_pos) else idx

        # Remap style spans if present
        if self.style_count > 0 and self.style_data:
            p = 0
            n = len(self.style_data)
            while p + 4 <= n:
                name_idx = struct.unpack_from("<I", self.style_data, p)[0]
                if name_idx == NO_INDEX:
                    p += 4
                elif p + 12 <= n:
                    struct.pack_into("<I", self.style_data, p, bump(name_idx))
                    p += 12
                else:
                    break

        for t, buf in self.chunks:
            if t in (RES_XML_START_NAMESPACE_TYPE, RES_XML_END_NAMESPACE_TYPE, RES_XML_END_ELEMENT_TYPE):
                for off in (12, 16, 20):
                    if off + 4 <= len(buf):
                        val = struct.unpack_from("<I", buf, off)[0]
                        struct.pack_into("<I", buf, off, bump(val))
            elif t == RES_XML_START_ELEMENT_TYPE:
                hsz = struct.unpack_from("<H", buf, 2)[0]
                for off in (12, 16, 20):
                    val = struct.unpack_from("<I", buf, off)[0]
                    struct.pack_into("<I", buf, off, bump(val))
                attr_start, attr_size, attr_cnt = struct.unpack_from("<HHH", buf, 24)
                base = hsz + attr_start
                for k in range(attr_cnt):
                    aoff = base + k * attr_size
                    if aoff + 20 > len(buf):
                        break
                    a_ns, a_name, a_raw = struct.unpack_from("<III", buf, aoff)
                    struct.pack_into("<III", buf, aoff, bump(a_ns), bump(a_name), bump(a_raw))
                    val_type = buf[aoff + 15]
                    if val_type == TYPE_STRING:
                        vdata = struct.unpack_from("<I", buf, aoff + 16)[0]
                        struct.pack_into("<I", buf, aoff + 16, bump(vdata))
            elif t == RES_XML_CDATA_TYPE:
                for off in (12, 16):
                    val = struct.unpack_from("<I", buf, off)[0]
                    struct.pack_into("<I", buf, off, bump(val))
                if len(buf) >= 28 and buf[23] == TYPE_STRING:
                    vdata = struct.unpack_from("<I", buf, 24)[0]
                    struct.pack_into("<I", buf, 24, bump(vdata))

    def ensure_string(self, text: str) -> int:
        """Return existing string index or append new string at end of pool."""
        try:
            return self.strings.index(text)
        except ValueError:
            self.sp_flags &= ~0x01  # clear SORTED_FLAG
            idx = len(self.strings)
            self.strings.append(text)
            return idx

    def ensure_attr_name(self, attr_name: str, res_id: int) -> int:
        """Ensure an attribute name exists inside the resource-mapped prefix with exact res_id."""
        if res_id in self.res_map:
            return self.res_map.index(res_id)
        self.has_res_map = True
        self.sp_flags &= ~0x01  # clear SORTED_FLAG
        insert_pos = len(self.res_map)
        self.res_map.append(res_id)
        if insert_pos < len(self.strings):
            self.strings.insert(insert_pos, attr_name)
            self._remap_indices_from(insert_pos)
        else:
            self.strings.append(attr_name)
        return insert_pos

    def get_str(self, idx: int) -> str:
        if idx == NO_INDEX or idx >= len(self.strings):
            return ""
        return self.strings[idx]

    def get_android_ns_idx(self) -> int:
        """Return string pool index of android namespace URI, adding START/END_NAMESPACE if missing."""
        for t, buf in self.chunks:
            if t == RES_XML_START_NAMESPACE_TYPE:
                uri = self.get_str(struct.unpack_from("<I", buf, 20)[0])
                if uri == ANDROID_NS_URI:
                    return struct.unpack_from("<I", buf, 20)[0]
        prefix_idx = self.ensure_string("android")
        uri_idx = self.ensure_string(ANDROID_NS_URI)
        start_ns = bytearray(struct.pack("<HHIIIII", RES_XML_START_NAMESPACE_TYPE, 16, 24, 0, NO_INDEX, prefix_idx, uri_idx))
        end_ns = bytearray(struct.pack("<HHIIIII", RES_XML_END_NAMESPACE_TYPE, 16, 24, 0, NO_INDEX, prefix_idx, uri_idx))
        self.chunks.insert(0, (RES_XML_START_NAMESPACE_TYPE, start_ns))
        self.chunks.append((RES_XML_END_NAMESPACE_TYPE, end_ns))
        return uri_idx

    def make_start_element(self, tag_name: str, attrs: list[tuple[int, str, int, int, object]]) -> tuple[int, bytearray]:
        """Build a RES_XML_START_ELEMENT chunk.
        attrs: list of (ns_idx, attr_name, res_id, val_type, val) where:
          - TYPE_STRING: val is str
          - TYPE_REFERENCE / TYPE_INT_BOOLEAN: val is uint32 int
        """
        tag_idx = self.ensure_string(tag_name)
        prepared = []
        for ns_idx, aname, rid, vtype, val in attrs:
            name_idx = self.ensure_attr_name(aname, rid) if rid else self.ensure_string(aname)
            if vtype == TYPE_STRING:
                s_idx = self.ensure_string(str(val))
                raw_idx = s_idx
                data_val = s_idx
            else:
                raw_idx = NO_INDEX
                data_val = int(val) & 0xFFFFFFFF
            prepared.append((rid if rid else 0xFFFFFFFF, ns_idx, name_idx, raw_idx, vtype, data_val))

        # Android AssetManager requires attributes sorted ascending by resource ID
        prepared.sort(key=lambda x: x[0])

        attr_cnt = len(prepared)
        chunk_sz = 36 + attr_cnt * 20
        out = bytearray()
        out.extend(struct.pack("<HHIII", RES_XML_START_ELEMENT_TYPE, 16, chunk_sz, 0, NO_INDEX))
        out.extend(struct.pack("<IIHHHHHH", NO_INDEX, tag_idx, 20, 20, attr_cnt, 0, 0, 0))
        for _, ns_idx, name_idx, raw_idx, vtype, data_val in prepared:
            out.extend(struct.pack("<IIIHBBI", ns_idx, name_idx, raw_idx, 8, 0, vtype, data_val))
        return (RES_XML_START_ELEMENT_TYPE, out)

    def make_end_element(self, tag_name: str) -> tuple[int, bytearray]:
        tag_idx = self.ensure_string(tag_name)
        out = bytearray(struct.pack("<HHIIIII", RES_XML_END_ELEMENT_TYPE, 16, 24, 0, NO_INDEX, NO_INDEX, tag_idx))
        return (RES_XML_END_ELEMENT_TYPE, out)

    def root_tag(self) -> str:
        for t, buf in self.chunks:
            if t == RES_XML_START_ELEMENT_TYPE:
                return self.get_str(struct.unpack_from("<I", buf, 20)[0])
        return ""

    def element_tags(self) -> set[str]:
        tags = set()
        for t, buf in self.chunks:
            if t == RES_XML_START_ELEMENT_TYPE:
                tags.add(self.get_str(struct.unpack_from("<I", buf, 20)[0]))
        return tags

    def to_bytes(self) -> bytes:
        is_utf8 = bool(self.sp_flags & 0x100)
        str_offsets: list[int] = []
        str_blob = bytearray()
        for s in self.strings:
            str_offsets.append(len(str_blob))
            if is_utf8:
                u16_len = len(s.encode("utf-16-le")) // 2
                u8_bytes = s.encode("utf-8")
                str_blob.extend(_encode_utf8_len(u16_len))
                str_blob.extend(_encode_utf8_len(len(u8_bytes)))
                str_blob.extend(u8_bytes)
                str_blob.append(0)
            else:
                u16_bytes = s.encode("utf-16-le")
                u16_len = len(u16_bytes) // 2
                str_blob.extend(_encode_utf16_len(u16_len))
                str_blob.extend(u16_bytes)
                str_blob.extend(b"\x00\x00")
        while len(str_blob) % 4 != 0:
            str_blob.append(0)

        sty_blob = bytearray(self.style_data)
        while len(sty_blob) % 4 != 0:
            sty_blob.append(0)

        strings_start = 28 + len(self.strings) * 4 + len(self.style_offsets) * 4
        styles_start = (strings_start + len(str_blob)) if (self.style_count > 0 and sty_blob) else 0
        sp_size = strings_start + len(str_blob) + (len(sty_blob) if styles_start else 0)

        sp_chunk = bytearray()
        sp_chunk.extend(struct.pack(
            "<HHIIIIII",
            RES_STRING_POOL_TYPE, 28, sp_size,
            len(self.strings), self.style_count, self.sp_flags,
            strings_start, styles_start,
        ))
        if str_offsets:
            sp_chunk.extend(struct.pack(f"<{len(str_offsets)}I", *str_offsets))
        if self.style_offsets:
            sp_chunk.extend(struct.pack(f"<{len(self.style_offsets)}I", *self.style_offsets))
        sp_chunk.extend(str_blob)
        if styles_start:
            sp_chunk.extend(sty_blob)

        body = bytearray(sp_chunk)
        if self.has_res_map and self.res_map:
            rm_sz = 8 + len(self.res_map) * 4
            body.extend(struct.pack("<HHI", RES_XML_RESOURCE_MAP_TYPE, 8, rm_sz))
            body.extend(struct.pack(f"<{len(self.res_map)}I", *self.res_map))

        for _, buf in self.chunks:
            body.extend(buf)

        total_sz = 8 + len(body)
        return struct.pack("<HHI", RES_XML_TYPE, 8, total_sz) + bytes(body)


def patch_manifest_axml(manifest_bytes: bytes) -> tuple[bytes, bool]:
    """Register com.android.settings.suslabs.SusLabsActivity directly in binary AndroidManifest.xml."""
    axml = BinaryAxml(manifest_bytes)
    if "com.android.settings.suslabs.SusLabsActivity" in axml.strings:
        return manifest_bytes, False

    ns_idx = axml.get_android_ns_idx()

    # Locate matching </application>
    depth = 0
    app_depth = -1
    insert_idx = -1
    for idx, (t, buf) in enumerate(axml.chunks):
        if t == RES_XML_START_ELEMENT_TYPE:
            tag = axml.get_str(struct.unpack_from("<I", buf, 20)[0])
            depth += 1
            if tag == "application" and app_depth < 0:
                app_depth = depth
        elif t == RES_XML_END_ELEMENT_TYPE:
            tag = axml.get_str(struct.unpack_from("<I", buf, 20)[0])
            if tag == "application" and depth == app_depth:
                insert_idx = idx
                break
            depth = max(0, depth - 1)

    if insert_idx < 0:
        raise RuntimeError("Could not locate </application> in binary AndroidManifest.xml")

    # Pre-register all attribute names (so any index shifts happen BEFORE building new chunks)
    axml.ensure_attr_name("theme", ATTR_THEME)
    axml.ensure_attr_name("label", ATTR_LABEL)
    axml.ensure_attr_name("name", ATTR_NAME)
    axml.ensure_attr_name("exported", ATTR_EXPORTED)
    ns_idx = axml.get_android_ns_idx()

    new_chunks = [
        axml.make_start_element("activity", [
            (ns_idx, "theme", ATTR_THEME, TYPE_REFERENCE, STYLE_THEME_DEVICEDEFAULT_NOACTIONBAR),
            (ns_idx, "label", ATTR_LABEL, TYPE_STRING, "Sus Labs"),
            (ns_idx, "name", ATTR_NAME, TYPE_STRING, "com.android.settings.suslabs.SusLabsActivity"),
            (ns_idx, "exported", ATTR_EXPORTED, TYPE_INT_BOOLEAN, 0xFFFFFFFF),
        ]),
        axml.make_start_element("intent-filter", []),
        axml.make_start_element("action", [
            (ns_idx, "name", ATTR_NAME, TYPE_STRING, "com.android.settings.SUS_LABS"),
        ]),
        axml.make_end_element("action"),
        axml.make_start_element("category", [
            (ns_idx, "name", ATTR_NAME, TYPE_STRING, "android.intent.category.DEFAULT"),
        ]),
        axml.make_end_element("category"),
        axml.make_end_element("intent-filter"),
        axml.make_end_element("activity"),
    ]

    axml.chunks[insert_idx:insert_idx] = new_chunks
    return axml.to_bytes(), True


def _extract_native_icon_res_id(axml: BinaryAxml) -> int:
    """Reuse an existing native icon resource ID from settings_headers.xml if available."""
    icon_name_idx = axml.res_map.index(ATTR_ICON) if ATTR_ICON in axml.res_map else -1
    if icon_name_idx < 0:
        return DRAWABLE_IC_MENU_PREFERENCES
    for t, buf in axml.chunks:
        if t != RES_XML_START_ELEMENT_TYPE:
            continue
        hsz = struct.unpack_from("<H", buf, 2)[0]
        attr_start, attr_size, attr_cnt = struct.unpack_from("<HHH", buf, 24)
        base = hsz + attr_start
        for k in range(attr_cnt):
            aoff = base + k * attr_size
            if aoff + 20 > len(buf):
                break
            _, a_name, _ = struct.unpack_from("<III", buf, aoff)
            if a_name == icon_name_idx and buf[aoff + 15] == TYPE_REFERENCE:
                rid = struct.unpack_from("<I", buf, aoff + 16)[0]
                if rid >= 0x01000000:
                    return rid
    return DRAWABLE_IC_MENU_PREFERENCES


def patch_headers_axml(xml_bytes: bytes) -> tuple[bytes, bool]:
    """Insert a native Sus Labs Fragment entry into binary settings_headers.xml / top_level_settings.xml.
    Uses android:fragment="com.android.settings.suslabs.SusLabsFragment" (MMETMA-style) so
    AndroidManifest.xml and resources.arsc remain 100% untouched.
    """
    axml = BinaryAxml(xml_bytes)
    frag_cls = "com.android.settings.suslabs.SusLabsFragment"
    if frag_cls in axml.strings or "com.android.settings.suslabs.SusLabsActivity" in axml.strings:
        return xml_bytes, False

    root = axml.root_tag()
    if root not in ("preference-headers", "PreferenceScreen"):
        return xml_bytes, False

    # Find index immediately after root START_ELEMENT
    root_start_idx = -1
    for idx, (t, _) in enumerate(axml.chunks):
        if t == RES_XML_START_ELEMENT_TYPE:
            root_start_idx = idx
            break
    if root_start_idx < 0:
        return xml_bytes, False

    insert_idx = root_start_idx + 1
    if root == "preference-headers":
        # On HyperOS 3/4 MiuiSettings, index 0 sits in the special top account/device card area.
        # Place Sus Labs immediately after the first top-level <header>...</header> block so it
        # renders cleanly on the Settings main page right below My Device / Xiaomi Account.
        depth = 0
        for idx in range(root_start_idx + 1, len(axml.chunks)):
            t, buf = axml.chunks[idx]
            if t == RES_XML_START_ELEMENT_TYPE:
                depth += 1
            elif t == RES_XML_END_ELEMENT_TYPE:
                if depth == 1:
                    tag = axml.get_str(struct.unpack_from("<I", buf, 20)[0])
                    if tag == "header":
                        insert_idx = idx + 1
                        break
                depth = max(0, depth - 1)

    icon_rid = _extract_native_icon_res_id(axml)

    # Pre-register all attribute names BEFORE building chunks
    axml.ensure_attr_name("icon", ATTR_ICON)
    axml.ensure_attr_name("title", ATTR_TITLE)
    axml.ensure_attr_name("summary", ATTR_SUMMARY)
    axml.ensure_attr_name("fragment", ATTR_FRAGMENT)
    if root == "PreferenceScreen":
        axml.ensure_attr_name("key", ATTR_KEY)
    ns_idx = axml.get_android_ns_idx()

    if root == "preference-headers":
        new_chunks = [
            axml.make_start_element("header", [
                (ns_idx, "icon", ATTR_ICON, TYPE_REFERENCE, icon_rid),
                (ns_idx, "title", ATTR_TITLE, TYPE_STRING, "Sus Labs"),
                (ns_idx, "summary", ATTR_SUMMARY, TYPE_STRING, "Spoofing, FLAG_SECURE, CorePatch & CN tweaks"),
                (ns_idx, "fragment", ATTR_FRAGMENT, TYPE_STRING, frag_cls),
            ]),
            axml.make_end_element("header"),
        ]
    else:
        existing_tags = axml.element_tags()
        pref_tag = "Preference"
        for candidate_tag in (
            "com.android.settingslib.miuisettings.preference.Preference",
            "com.android.settingslib.miuisettings.preference.ValuePreference",
            "androidx.preference.Preference",
            "com.android.settings.widget.HomepagePreference",
        ):
            if candidate_tag in existing_tags:
                pref_tag = candidate_tag
                break
        new_chunks = [
            axml.make_start_element(pref_tag, [
                (ns_idx, "icon", ATTR_ICON, TYPE_REFERENCE, icon_rid),
                (ns_idx, "title", ATTR_TITLE, TYPE_STRING, "Sus Labs"),
                (ns_idx, "key", ATTR_KEY, TYPE_STRING, "sus_labs_entry"),
                (ns_idx, "summary", ATTR_SUMMARY, TYPE_STRING, "Spoofing, FLAG_SECURE, CorePatch & CN tweaks"),
                (ns_idx, "fragment", ATTR_FRAGMENT, TYPE_STRING, frag_cls),
            ]),
            axml.make_end_element(pref_tag),
        ]

    axml.chunks[insert_idx:insert_idx] = new_chunks
    return axml.to_bytes(), True


def _find_settings_headers_entry(zin: zipfile.ZipFile) -> str:
    """Locate the main Settings headers binary XML inside Settings.apk (supports standard & shortened res/ paths)."""
    names = set(zin.namelist())
    preferred = [
        "res/xml/settings_headers.xml",
        "res/xml/miui_settings_headers.xml",
        "res/xml/top_level_settings.xml",
        "res/xml/top_level_settings_v2.xml",
    ]
    for p in preferred:
        if p in names:
            raw = zin.read(p)
            if len(raw) >= 8 and struct.unpack_from("<HH", raw, 0) == (RES_XML_TYPE, 8):
                try:
                    root = BinaryAxml(raw).root_tag()
                    if root in ("preference-headers", "PreferenceScreen"):
                        return p
                except Exception:
                    pass

    # Fallback: scan all binary AXML res/**/*.xml files (handles aapt2 --shorten-resource-paths like res/4q.xml)
    best_name = ""
    best_score = 0
    header_markers = {
        "wifi_settings", "bluetooth_settings", "my_device", "about_settings",
        "display_settings", "sound_settings", "system_settings", "more_settings",
        "top_level_network", "top_level_connected_devices", "top_level_apps",
        "top_level_display", "top_level_battery", "top_level_about_device",
        "com.android.settings",
    }
    for info in zin.infolist():
        fn = info.filename
        if info.is_dir() or not fn.startswith("res/") or not fn.endswith(".xml"):
            continue
        if info.file_size < 128 or info.file_size > 262144:
            continue
        raw = zin.read(fn)
        if len(raw) < 8 or struct.unpack_from("<HH", raw, 0) != (RES_XML_TYPE, 8):
            continue
        try:
            axml = BinaryAxml(raw)
        except Exception:
            continue
        root = axml.root_tag()
        if root not in ("preference-headers", "PreferenceScreen"):
            continue
        str_set = set(axml.strings)
        score = len(str_set.intersection(header_markers)) * 10
        if root == "preference-headers":
            score += 25
        if "settings_headers" in fn or "top_level_settings" in fn:
            score += 40
        if score > best_score and score >= 20:
            best_score = score
            best_name = fn

    return best_name




def _find_all_settings_headers_entries(zin: zipfile.ZipFile) -> list[str]:
    """Locate ALL main Settings header XMLs inside Settings.apk (handles HyperOS CN/Global variants
    and aapt2 --shorten-resource-paths like res/4q.xml)."""
    results: list[str] = []
    preferred = [
        "res/xml/settings_headers.xml",
        "res/xml/miui_settings_headers.xml",
        "res/xml/top_level_settings.xml",
        "res/xml/top_level_settings_v2.xml",
    ]
    names = set(zin.namelist())
    for p in preferred:
        if p in names:
            raw = zin.read(p)
            if len(raw) >= 8 and struct.unpack_from("<HH", raw, 0) == (RES_XML_TYPE, 8):
                try:
                    if BinaryAxml(raw).root_tag() in ("preference-headers", "PreferenceScreen"):
                        results.append(p)
                except Exception:
                    pass

    header_markers = {
        "wifi_settings", "bluetooth_settings", "my_device", "about_settings",
        "display_settings", "sound_settings", "system_settings", "more_settings",
        "top_level_network", "top_level_connected_devices", "top_level_apps",
        "top_level_display", "top_level_battery", "top_level_about_device",
        "com.android.settings",
    }
    scored: list[tuple[int, str]] = []
    for info in zin.infolist():
        fn = info.filename
        if fn in results or info.is_dir() or not fn.startswith("res/") or not fn.endswith(".xml"):
            continue
        if info.file_size < 128 or info.file_size > 262144:
            continue
        raw = zin.read(fn)
        if len(raw) < 8 or struct.unpack_from("<HH", raw, 0) != (RES_XML_TYPE, 8):
            continue
        try:
            axml = BinaryAxml(raw)
        except Exception:
            continue
        root = axml.root_tag()
        if root not in ("preference-headers", "PreferenceScreen"):
            continue
        str_set = set(axml.strings)
        marker_hits = len(str_set.intersection(header_markers))
        score = marker_hits * 10
        if root == "preference-headers":
            score += 25
        if "settings_headers" in fn or "top_level_settings" in fn:
            score += 40
        if (root == "preference-headers" and marker_hits >= 1) or score >= 30:
            scored.append((score, fn))

    scored.sort(key=lambda x: -x[0])
    for _, fn in scored:
        if fn not in results:
            results.append(fn)
    return results


def _find_advance_settings_entry(zin: zipfile.ZipFile) -> str:
    """Locate a binary AXML PreferenceScreen for Additional / Advanced Settings inside Settings.apk."""
    names = set(zin.namelist())
    preferred = [
        "res/xml/other_personal_settings.xml",
        "res/xml/additional_settings.xml",
        "res/xml/additional_prefs.xml",
        "res/xml/miui_additional_settings.xml",
        "res/xml/development_settings.xml",
        "res/xml/system_dashboard_fragment.xml",
    ]
    for p in preferred:
        if p in names:
            raw = zin.read(p)
            if len(raw) >= 8 and struct.unpack_from("<HH", raw, 0) == (RES_XML_TYPE, 8):
                try:
                    ax = BinaryAxml(raw)
                    if ax.root_tag() == "PreferenceScreen":
                        return p
                except Exception:
                    pass

    best_name = ""
    best_score = 0
    advance_markers = {
        "other_personal_settings", "special_feature_category", "miui_special_feature",
        "locale_settings", "game_booster", "additional_settings", "development_settings",
        "backup_and_reset", "reset_dashboard_fragment", "system_dashboard",
        "date_time_settings", "language_settings", "gesture_settings", "miui_additional_settings",
    }
    for info in zin.infolist():
        fn = info.filename
        if info.is_dir() or not fn.startswith("res/") or not fn.endswith(".xml"):
            continue
        if info.file_size < 96 or info.file_size > 262144:
            continue
        raw = zin.read(fn)
        if len(raw) < 8 or struct.unpack_from("<HH", raw, 0) != (RES_XML_TYPE, 8):
            continue
        try:
            ax = BinaryAxml(raw)
        except Exception:
            continue
        if ax.root_tag() != "PreferenceScreen":
            continue
        str_set = set(ax.strings)
        score = len(str_set.intersection(advance_markers)) * 12
        if "additional" in fn or "advance" in fn or "development" in fn:
            score += 35
        if score > best_score and score >= 12:
            best_score = score
            best_name = fn

    return best_name



def _patch_dex_mmetma_fold_hooks(dex_bytes: bytes) -> tuple[bytes, list[str]]:
    """Pure-Python binary DEX patcher for @MMETMA's HyperOS Settings main-page hook:
      1. isSupportFoldScreenSettings()Z -> const/4 v0, 0x1; return v0
      2. Lcom/android/settings/foldSettings/MiuiFoldScreenSettings;->displayResourceTilesToScreen(Landroidx/preference/PreferenceScreen;)V -> return-void
    Runs in-place in milliseconds with zero APKEditor overhead and refreshes DEX SHA-1 + Adler-32.
    """
    if (
        len(dex_bytes) < 112
        or (b"isSupportFoldScreenSettings" not in dex_bytes and b"MiuiFoldScreenSettings" not in dex_bytes)
    ):
        return dex_bytes, []

    buf = bytearray(dex_bytes)

    def _read_uleb(pos: int) -> tuple[int, int]:
        res = shift = 0
        while True:
            b = buf[pos]
            pos += 1
            res |= (b & 0x7F) << shift
            if not (b & 0x80):
                return res, pos
            shift += 7

    str_cnt, str_off = struct.unpack_from("<II", buf, 56)
    typ_cnt, typ_off = struct.unpack_from("<II", buf, 64)
    pro_cnt, pro_off = struct.unpack_from("<II", buf, 72)
    mth_cnt, mth_off = struct.unpack_from("<II", buf, 88)
    cls_cnt, cls_off = struct.unpack_from("<II", buf, 96)

    def _get_str(sidx: int) -> str:
        if sidx >= str_cnt:
            return ""
        soff = struct.unpack_from("<I", buf, str_off + sidx * 4)[0]
        _, sp = _read_uleb(soff)
        end = buf.find(0, sp)
        return buf[sp:end].decode("utf-8", errors="replace") if end >= 0 else ""

    def _get_type(tidx: int) -> str:
        if tidx >= typ_cnt:
            return ""
        return _get_str(struct.unpack_from("<I", buf, typ_off + tidx * 4)[0])

    # Identify target method_idx values
    fold_support_mids: set[int] = set()
    fold_tiles_mids: set[int] = set()
    for mid in range(mth_cnt):
        c_idx, p_idx, n_idx = struct.unpack_from("<HHI", buf, mth_off + mid * 8)
        mname = _get_str(n_idx)
        if mname == "isSupportFoldScreenSettings":
            # Check return type Z and 0 params
            if p_idx < pro_cnt:
                _, ret_tidx, params_off = struct.unpack_from("<III", buf, pro_off + p_idx * 12)
                if _get_type(ret_tidx) == "Z" and params_off == 0:
                    fold_support_mids.add(mid)
        elif mname == "displayResourceTilesToScreen":
            if _get_type(c_idx) == "Lcom/android/settings/foldSettings/MiuiFoldScreenSettings;":
                if p_idx < pro_cnt:
                    _, ret_tidx, _ = struct.unpack_from("<III", buf, pro_off + p_idx * 12)
                    if _get_type(ret_tidx) == "V":
                        fold_tiles_mids.add(mid)

    if not fold_support_mids and not fold_tiles_mids:
        return dex_bytes, []

    patched_names: list[str] = []
    for ci in range(cls_cnt):
        cd_off = struct.unpack_from("<I", buf, cls_off + ci * 32 + 24)[0]
        if not cd_off:
            continue
        p = cd_off
        sf, p = _read_uleb(p)
        if_, p = _read_uleb(p)
        dm, p = _read_uleb(p)
        vm, p = _read_uleb(p)
        for _ in range(sf + if_):
            _, p = _read_uleb(p)
            _, p = _read_uleb(p)
        for count in (dm, vm):
            mid = 0
            for _ in range(count):
                diff, p = _read_uleb(p)
                mid += diff
                _, p = _read_uleb(p)
                coff, p = _read_uleb(p)
                if not coff:
                    continue
                if mid in fold_support_mids:
                    regs_sz, ins_sz, outs_sz, tries_sz, _, insns_sz = struct.unpack_from("<HHHHII", buf, coff)
                    if regs_sz >= 1 and insns_sz >= 2:
                        # Zero tries_size & debug_info_off, write const/4 v0, 0x1; return v0; pad with nop
                        struct.pack_into("<HHI", buf, coff + 4, 0, 0, 0)
                        struct.pack_into("<HH", buf, coff + 16, 0x1012, 0x000F)
                        for k in range(2, insns_sz):
                            struct.pack_into("<H", buf, coff + 16 + k * 2, 0x0000)
                        patched_names.append("isSupportFoldScreenSettings()Z")
                elif mid in fold_tiles_mids:
                    regs_sz, ins_sz, outs_sz, tries_sz, _, insns_sz = struct.unpack_from("<HHHHII", buf, coff)
                    if insns_sz >= 1:
                        # Zero tries_size & debug_info_off, write return-void; pad with nop
                        struct.pack_into("<HHI", buf, coff + 4, 0, 0, 0)
                        struct.pack_into("<H", buf, coff + 16, 0x000E)
                        for k in range(1, insns_sz):
                            struct.pack_into("<H", buf, coff + 16 + k * 2, 0x0000)
                        patched_names.append("MiuiFoldScreenSettings.displayResourceTilesToScreen")

    if patched_names:
        sha1 = hashlib.sha1(buf[32:]).digest()
        buf[12:32] = sha1
        adler = zlib.adler32(buf[12:]) & 0xFFFFFFFF
        struct.pack_into("<I", buf, 8, adler)
        return bytes(buf), patched_names
    return dex_bytes, []


def _hijack_fold_header_axml(xml_bytes: bytes) -> tuple[bytes, bool]:
    """Redirect the native MiuiFoldScreenSettings main-page <header> directly to Sus Labs."""
    axml = BinaryAxml(xml_bytes)
    fold_cls = "com.android.settings.foldSettings.MiuiFoldScreenSettings"
    if fold_cls not in axml.strings:
        return xml_bytes, False

    frag_cls = "com.android.settings.suslabs.SusLabsFragment"
    axml.ensure_attr_name("title", ATTR_TITLE)
    axml.ensure_attr_name("summary", ATTR_SUMMARY)
    axml.ensure_attr_name("fragment", ATTR_FRAGMENT)

    frag_name_idx = axml.res_map.index(ATTR_FRAGMENT)
    title_name_idx = axml.res_map.index(ATTR_TITLE)
    fold_str_idx = axml.strings.index(fold_cls)
    sus_frag_idx = axml.ensure_string(frag_cls)
    sus_title_idx = axml.ensure_string("Sus Labs")

    changed = False
    for t, buf in axml.chunks:
        if t != RES_XML_START_ELEMENT_TYPE:
            continue
        tag = axml.get_str(struct.unpack_from("<I", buf, 20)[0])
        if tag != "header":
            continue
        hsz = struct.unpack_from("<H", buf, 2)[0]
        attr_start, attr_size, attr_cnt = struct.unpack_from("<HHH", buf, 24)
        base = hsz + attr_start
        is_fold_header = False
        for k in range(attr_cnt):
            aoff = base + k * attr_size
            _, aname, araw = struct.unpack_from("<III", buf, aoff)
            if aname == frag_name_idx and buf[aoff + 15] == TYPE_STRING:
                if struct.unpack_from("<I", buf, aoff + 16)[0] == fold_str_idx:
                    is_fold_header = True
                    break
        if not is_fold_header:
            continue
        for k in range(attr_cnt):
            aoff = base + k * attr_size
            _, aname, _ = struct.unpack_from("<III", buf, aoff)
            if aname == frag_name_idx:
                struct.pack_into("<I", buf, aoff + 8, sus_frag_idx)
                buf[aoff + 15] = TYPE_STRING
                struct.pack_into("<I", buf, aoff + 16, sus_frag_idx)
                changed = True
            elif aname == title_name_idx:
                struct.pack_into("<I", buf, aoff + 8, sus_title_idx)
                buf[aoff + 15] = TYPE_STRING
                struct.pack_into("<I", buf, aoff + 16, sus_title_idx)
                changed = True

    return (axml.to_bytes(), True) if changed else (xml_bytes, False)


def _find_fold_screen_settings_entry(zin: zipfile.ZipFile) -> str:
    """Locate res/xml/fold_screen_settings.xml (or shortened equivalent) inside Settings.apk."""
    names = set(zin.namelist())
    if "res/xml/fold_screen_settings.xml" in names:
        return "res/xml/fold_screen_settings.xml"
    for info in zin.infolist():
        fn = info.filename
        if info.is_dir() or not fn.startswith("res/") or not fn.endswith(".xml"):
            continue
        if info.file_size < 64 or info.file_size > 131072:
            continue
        raw = zin.read(fn)
        if b"fold_screen_settings" in raw or "fold_screen_settings".encode("utf-16le") in raw:
            try:
                if BinaryAxml(raw).root_tag() == "PreferenceScreen":
                    return fn
            except Exception:
                pass
    return ""


def patch_settings_apk_suslabs(apk_path: Path, dex_path: Path, out_apk_path: Path) -> dict:
    """Integrate SusLabsFragment directly into Settings.apk (MMETMA-style android:fragment hook):
      - Zero AndroidManifest.xml modifications (prevents manifest parse/bootloop issues)
      - Zero resources.arsc modifications (zero hardcoded 0x7fxxxxxx ID collisions)
      - Preserves original META-INF v1 Xiaomi platform signature when present (so android.uid.system
        and SELinux seinfo=platform stay 100% native under CorePatch/DSV with zero re-signing)
    """
    dex_bytes = dex_path.read_bytes()
    if len(dex_bytes) < 112 or dex_bytes[:4] != b"dex\n":
        raise RuntimeError(f"Invalid DEX file: {dex_path}")

    with zipfile.ZipFile(apk_path, "r") as zin:
        names = zin.namelist()
        if "AndroidManifest.xml" not in names:
            raise RuntimeError("AndroidManifest.xml not found inside Settings.apk")

        has_v1_sig = any(
            n.startswith("META-INF/") and n.upper().endswith((".RSA", ".DSA", ".EC"))
            for n in names
        )

        # Main-page Settings integration (@MMETMA Fold Screen slot + main-page settings_headers.xml).
        # No Additional settings (other_personal_settings.xml) duplicate.
        headers_xmls = _find_all_settings_headers_entries(zin)
        fold_xml = _find_fold_screen_settings_entry(zin)
        target_xmls: list[str] = list(headers_xmls)
        if fold_xml and fold_xml not in target_xmls:
            target_xmls.append(fold_xml)
        if not target_xmls:
            raise RuntimeError("Could not locate settings_headers.xml or fold_screen_settings.xml in Settings.apk")

        patched_xml_map: dict[str, bytes] = {}
        for xml_fn in target_xmls:
            raw_xml = zin.read(xml_fn)
            # First try hijacking the native MiuiFoldScreenSettings main-page header directly to Sus Labs
            hj_bytes, hj_ok = _hijack_fold_header_axml(raw_xml)
            if hj_ok:
                patched_xml_map[xml_fn] = hj_bytes
            else:
                p_bytes, p_ok = patch_headers_axml(raw_xml)
                if p_ok:
                    patched_xml_map[xml_fn] = p_bytes
        target_xml = ", ".join(target_xmls)
        headers_patched = bool(patched_xml_map)

        existing_dexes = [n for n in names if re.match(r"^classes\d*\.dex$", n)]
        already_has_suslabs = False
        target_dex_name = ""
        patched_dex_map: dict[str, bytes] = {}
        mmetma_hooks_applied: list[str] = []
        for dname in existing_dexes:
            dbytes = zin.read(dname)
            _, classes = dex_info(dbytes)
            if (
                "Lcom/android/settings/suslabs/SusLabsFragment;" in classes
                or "Lcom/android/settings/suslabs/SusLabsActivity;" in classes
            ):
                already_has_suslabs = True
                target_dex_name = dname
            else:
                new_dbytes, hooks = _patch_dex_mmetma_fold_hooks(dbytes)
                if hooks:
                    patched_dex_map[dname] = new_dbytes
                    mmetma_hooks_applied.extend(hooks)

        if not already_has_suslabs:
            next_idx = (max(dex_sort_key(n) for n in existing_dexes) + 1) if existing_dexes else 2
            target_dex_name = "classes.dex" if not existing_dexes else f"classes{next_idx}.dex"

        out_apk_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_apk_path, "w") as zout:
            for info in zin.infolist():
                fn = info.filename
                if info.is_dir():
                    continue
                # Keep original META-INF intact when v1 cert is present (original platform cert preserved via DSV);
                # preserve original platform META-INF signature for CorePatch/DSV.
                if not has_v1_sig and fn.startswith("META-INF/") and (
                    fn == "META-INF/MANIFEST.MF"
                    or fn.endswith((".SF", ".RSA", ".DSA", ".EC"))
                ):
                    continue

                if fn in patched_xml_map:
                    data = patched_xml_map[fn]
                elif fn in patched_dex_map:
                    data = patched_dex_map[fn]
                elif already_has_suslabs and fn == target_dex_name:
                    data = dex_bytes
                else:
                    data = zin.read(fn)

                zi = zipfile.ZipInfo(fn)
                zi.date_time = info.date_time
                zi.compress_type = zipfile.ZIP_STORED if (fn == target_dex_name or fn == "resources.arsc" or fn.endswith(".so")) else info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data, compress_type=zi.compress_type)

            if not already_has_suslabs:
                zi = zipfile.ZipInfo(target_dex_name)
                zi.compress_type = zipfile.ZIP_STORED
                zout.writestr(zi, dex_bytes, compress_type=zipfile.ZIP_STORED)

    return {
        "engine": "pure-python-axml-fragment",
        "placement": "settings_headers_fragment",
        "manifest_patched": False,
        "preserve_signature": has_v1_sig,
        "headers_xml": target_xml,
        "headers_patched": headers_patched,
        "mmetma_fold_hooks": mmetma_hooks_applied,
        "injected_dex": target_dex_name,
        "output_apk": str(out_apk_path),
        "note": "Original platform META-INF preserved (zipalign only, no re-sign needed under CorePatch/DSV)."
        if has_v1_sig
        else "No v1 META-INF cert found; zipaligned without re-signing.",
    }


# ---------------------------------------------------------------------------
# HTTP Server (Serves index.html + /api/health + /api/inject-framework)
# ---------------------------------------------------------------------------

class CorePatchHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send_cors_headers(self):
        origin = self.headers.get("Origin", "")
        if _origin_allowed(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, POST, OPTIONS")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Kit, X-Api-Level")
        self.send_header(
            "Access-Control-Expose-Headers",
            "X-Spoof-Class, X-Spoof-Inst-Hooks, X-Spoof-Feat-Hook, X-Spoof-Kit, X-Spoof-Dex, X-RootHide-Class, X-RootHide-Dex, X-RootHide-Props, X-RootHide-Settings, X-RootHide-Pkgs, X-RootHide-Inst, X-RootHide-Debug, X-ZipAlign-Entries, X-SusLabs-Hooks, X-SusLabs-Dex, X-SusLabs-Headers-Xml",
        )

    def send_json(self, code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        if code >= 400:
            # Request body may be unread; drop the keep-alive connection so it is not parsed as a new request.
            self.close_connection = True
            self.send_header("Connection", "close")
        self.send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html", "/api/health"):
            self.send_response(200)
            self.send_cors_headers()
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "application/json; charset=utf-8" if parsed.path == "/api/health" else "text/html; charset=utf-8")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(404)
        self.send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/health":
            java_ok = shutil.which("java") is not None
            tools_ready = APKEDITOR_JAR.is_file() and zipfile.is_zipfile(APKEDITOR_JAR)
            self.send_json(200, {
                "ok": java_ok,
                "engine": f"APKEditor {APKEDITOR_VERSION} (internal DEX)",
                "java": java_ok,
                "tools_ready": tools_ready,
            })
            return

        if parsed.path in ("/", "/index.html"):
            index_file = BASE_DIR / "index.html"
            if not index_file.exists():
                self.send_json(404, {"ok": False, "error": "index.html not found next to server.py"})
                return
            data = index_file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        self.send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        if not _JOB_SLOTS.acquire(blocking=False):
            self.send_json(503, {"ok": False, "error": f"Server busy (max {MAX_CONCURRENT_JOBS} concurrent jobs). Retry shortly."})
            return
        try:
            self._handle_post()
        finally:
            _JOB_SLOTS.release()

    def _handle_post(self):
        # CORS alone does not prevent cross-site requests from reaching a local
        # patching service. Reject browser-originated cross-site requests before
        # reading potentially large APK/JAR bodies. Requests from CLI clients
        # (which normally omit Origin and Fetch Metadata) remain supported.
        origin = self.headers.get("Origin", "").strip()
        fetch_site = self.headers.get("Sec-Fetch-Site", "").strip().lower()
        if (origin and not _origin_allowed(origin)) or (not origin and fetch_site == "cross-site"):
            self.send_json(403, {"ok": False, "error": "Cross-origin requests are not allowed."})
            return

        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/api/patch-services", "/api/patch-miui-services"):
            mode = "services" if parsed.path == "/api/patch-services" else "miui-services"
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                api_level = int(qs.get("api", [self.headers.get("X-Api-Level", "37")])[0])
            except ValueError:
                api_level = 37
            try:
                content_len = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                content_len = 0
            if content_len <= 0:
                self.send_json(400, {"ok": False, "error": f"Empty {mode}.jar payload."})
                return
            if content_len > MAX_UPLOAD_BYTES:
                self.send_json(413, {"ok": False, "error": f"Payload exceeds {MAX_UPLOAD_BYTES // (1024*1024)} MB limit."})
                return
            try:
                raw_jar = self.rfile.read(content_len)
                print(f"[suslabs] Patching {mode}.jar ({len(raw_jar)/(1024*1024):.2f} MB), api={api_level}", flush=True)
                patched_jar, meta = patch_system_jar_suslabs(raw_jar, mode=mode, requested_api=api_level)
                print(f"[suslabs] Success -> {meta}", flush=True)
                self.send_response(200)
                self.send_cors_headers()
                self.send_header("Content-Type", "application/java-archive")
                self.send_header("Content-Disposition", f'attachment; filename="{mode}.jar"')
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(patched_jar)))
                self.send_header("X-SusLabs-Hooks", str(meta["total_hooks"]))
                self.send_header("X-SusLabs-Dex", meta["flags_dex"])
                self.send_header("X-ZipAlign-Entries", str(meta["aligned_entries"]))
                self.end_headers()
                self.wfile.write(patched_jar)
            except Exception as exc:
                print(f"[suslabs] ERROR ({mode}): {exc}", flush=True)
                self.send_json(500, {"ok": False, "error": str(exc)})
            return

        if parsed.path == "/api/patch-settings":
            qs_st = urllib.parse.parse_qs(parsed.query)
            st_mode = (qs_st.get("mode", ["suslabs"])[0] or "suslabs").strip()
            try:
                st_api = int(qs_st.get("api", [self.headers.get("X-Api-Level", "37")])[0])
            except ValueError:
                st_api = 37
            try:
                content_len = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                content_len = 0
            if content_len <= 0:
                self.send_json(400, {"ok": False, "error": "Empty Settings.apk payload."})
                return
            if content_len > MAX_UPLOAD_BYTES:
                self.send_json(413, {"ok": False, "error": f"Payload exceeds {MAX_UPLOAD_BYTES // (1024*1024)} MB limit."})
                return
            try:
                raw_apk = self.rfile.read(content_len)
                print(f"[suslabs] Received Settings.apk ({len(raw_apk)/(1024*1024):.2f} MB), mode={st_mode}", flush=True)
                if st_mode in ("ffp", "both"):
                    import ffp_bridge
                    raw_apk, ffp_st_meta = ffp_bridge.patch_settings_with_ffp(
                        raw_apk, api_level=st_api, embed_in_suslabs=(st_mode == "both")
                    )
                    print(f"[ffp] Settings.apk spoof-ui -> {ffp_st_meta}", flush=True)
                    if st_mode == "ffp":
                        self.send_response(200)
                        self.send_cors_headers()
                        self.send_header("Content-Type", "application/vnd.android.package-archive")
                        self.send_header("Content-Disposition", 'attachment; filename="Settings.apk"')
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("Content-Length", str(len(raw_apk)))
                        self.send_header("X-SusLabs-Dex", "ffp-spoof-ui")
                        self.send_header("X-SusLabs-Headers-Xml", "FrameworkForgePatcher")
                        self.end_headers()
                        self.wfile.write(raw_apk)
                        return
                dex_candidate = TOOLS_DIR / "suslabs_classes.dex"
                with tempfile.TemporaryDirectory(prefix="suslabs_http_settings_") as td:
                    td_p = Path(td)
                    in_apk = td_p / "Settings.apk"
                    unsigned_apk = td_p / "Settings_unsigned.apk"
                    in_apk.write_bytes(raw_apk)

                    if not dex_candidate.exists():
                        sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
                        javac_bin = shutil.which("javac")
                        if not sdk_root or not javac_bin:
                            raise RuntimeError(
                                "Live Server needs tools/suslabs_classes.dex (or ANDROID_HOME + javac/d8). "
                                "Switch Smali Engine to GitHub Actions for zero-setup Settings.apk patching."
                            )
                        platforms = sorted((Path(sdk_root) / "platforms").glob("android-*/android.jar"))
                        bt_dirs = sorted((Path(sdk_root) / "build-tools").glob("*"))
                        if not platforms or not bt_dirs:
                            raise RuntimeError("ANDROID_HOME is missing platforms/android.jar or build-tools/d8.")
                        android_jar = platforms[-1]
                        d8_bin = bt_dirs[-1] / "d8"
                        stub_dir = td_p / "stub_classes"
                        cls_dir = td_p / "classes"
                        dex_dir = td_p / "dex"
                        stub_dir.mkdir()
                        cls_dir.mkdir()
                        dex_dir.mkdir()
                        stubs_root = BASE_DIR / "suslabs-settings" / "stubs"
                        src_dir = BASE_DIR / "suslabs-settings" / "src" / "com" / "android" / "settings" / "suslabs"
                        stub_srcs = [str(p) for p in sorted(stubs_root.rglob("*.java"))]
                        app_srcs = [str(p) for p in sorted(src_dir.glob("*.java")) if p.name != "SusLabsActivity.java"]
                        run_cmd([javac_bin, "--release", "11", "-cp", str(android_jar), "-d", str(stub_dir)] + stub_srcs)
                        run_cmd([javac_bin, "--release", "11", "-cp", f"{android_jar}{os.pathsep}{stub_dir}", "-d", str(cls_dir)] + app_srcs)
                        run_cmd([str(d8_bin), "--min-api", "31", "--lib", str(android_jar), "--lib", str(stub_dir), "--output", str(dex_dir)]
                                + [str(p) for p in cls_dir.rglob("*.class")])
                        dex_use = dex_dir / "classes.dex"
                    else:
                        dex_use = dex_candidate

                    meta = patch_settings_apk_suslabs(in_apk, dex_use, unsigned_apk)

                    # Zipalign Settings.apk (preserve original platform signature, no keystore/password)
                    sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
                    bt_dirs = sorted((Path(sdk_root) / "build-tools").glob("*")) if sdk_root else []
                    zipalign_bin = shutil.which("zipalign") or (str(bt_dirs[-1] / "zipalign") if bt_dirs and (bt_dirs[-1] / "zipalign").exists() else None)
                    work_apk = unsigned_apk
                    if zipalign_bin:
                        aligned_apk = td_p / "Settings_aligned.apk"
                        run_cmd([zipalign_bin, "-p", "-f", "4", str(work_apk), str(aligned_apk)])
                        work_apk = aligned_apk

                    out_bytes = work_apk.read_bytes()
                    print(f"[suslabs] Settings.apk patched -> {meta}", flush=True)
                    self.send_response(200)
                    self.send_cors_headers()
                    self.send_header("Content-Type", "application/vnd.android.package-archive")
                    self.send_header("Content-Disposition", 'attachment; filename="Settings.apk"')
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(out_bytes)))
                    self.send_header("X-SusLabs-Dex", meta["injected_dex"])
                    self.send_header("X-SusLabs-Headers-Xml", meta["headers_xml"])
                    self.end_headers()
                    self.wfile.write(out_bytes)
            except Exception as exc:
                print(f"[suslabs] ERROR (Settings.apk): {exc}", flush=True)
                self.send_json(500, {"ok": False, "error": str(exc)})
            return

        if parsed.path != "/api/inject-framework":
            self.send_json(404, {"ok": False, "error": "Unknown endpoint"})
            return

        qs = urllib.parse.parse_qs(parsed.query)
        kit = (qs.get("kit", [self.headers.get("X-Kit", "gphotos_120fps")])[0] or "gphotos_120fps").strip()
        if kit not in VALID_KITS:
            self.send_json(400, {"ok": False, "error": f"Unsupported kit: {kit}"})
            return

        try:
            api_level = int(qs.get("api", [self.headers.get("X-Api-Level", "37")])[0])
        except ValueError:
            api_level = 37

        try:
            content_len = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            content_len = 0

        if content_len <= 0:
            self.send_json(400, {"ok": False, "error": "Empty framework.jar payload."})
            return
        if content_len > MAX_UPLOAD_BYTES:
            self.send_json(413, {"ok": False, "error": f"Payload exceeds {MAX_UPLOAD_BYTES // (1024*1024)} MB limit."})
            return

        try:
            raw_jar = self.rfile.read(content_len)
            print(f"[inject] Received framework.jar ({len(raw_jar)/(1024*1024):.2f} MB), kit={kit}, api={api_level}", flush=True)
            patched_jar, meta = inject_framework_jar(
                raw_jar, kit=kit, requested_api=api_level,
            )
            print(f"[inject] Success -> {meta}", flush=True)

            self.send_response(200)
            self.send_cors_headers()
            self.send_header("Content-Type", "application/java-archive")
            self.send_header("Content-Disposition", "attachment; filename=\"framework.jar\"")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(patched_jar)))
            self.send_header("X-Spoof-Class", meta["class"])
            self.send_header("X-Spoof-Inst-Hooks", str(meta["inst_hooks"]))
            self.send_header("X-Spoof-Feat-Hook", "true" if meta["feat_hook"] else "false")
            self.send_header("X-Spoof-Kit", meta["kit"])
            self.send_header("X-Spoof-Dex", meta["ppu_dex"])
            self.send_header("X-RootHide-Class", meta["rhu_class"])
            self.send_header("X-RootHide-Dex", meta["rhu_dex"])
            self.send_header("X-RootHide-Props", str(meta["rh_prop_hooks"]))
            self.send_header("X-RootHide-Settings", str(meta["rh_settings_hooks"]))
            self.send_header("X-RootHide-Pkgs", str(meta["rh_pkg_hooks"]))
            self.send_header("X-RootHide-Inst", str(meta["rh_inst_hooks"]))
            self.send_header("X-RootHide-Debug", str(meta["rh_debug_hooks"]))
            self.send_header("X-ZipAlign-Entries", str(meta["aligned_entries"]))
            self.end_headers()
            self.wfile.write(patched_jar)
        except Exception as exc:
            print(f"[inject] ERROR: {exc}", flush=True)
            self.send_json(500, {"ok": False, "error": str(exc)})


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--patch-settings":
        import argparse
        parser = argparse.ArgumentParser(description="Integrate Sus Labs directly into Settings.apk")
        parser.add_argument("--patch-settings", action="store_true")
        parser.add_argument("input_apk", help="Path to input Settings.apk")
        parser.add_argument("output_apk", help="Path to write patched unsigned Settings.apk")
        parser.add_argument("--dex", required=True, help="Path to compiled suslabs.dex")
        args = parser.parse_args()
        meta = patch_settings_apk_suslabs(Path(args.input_apk), Path(args.dex), Path(args.output_apk))
        print("SUSLABS_SETTINGS_RESULT:", json.dumps(meta, indent=2), flush=True)
        return

    if len(sys.argv) >= 2 and sys.argv[1] in ("--patch-services", "--patch-miui-services"):
        import argparse
        mode = "services" if sys.argv[1] == "--patch-services" else "miui-services"
        parser = argparse.ArgumentParser(description=f"Patch {mode}.jar with Sus Labs live Settings.Global toggles")
        parser.add_argument(sys.argv[1], action="store_true")
        parser.add_argument("input_jar", help=f"Path to input {mode}.jar")
        parser.add_argument("output_jar", help=f"Path to write patched {mode}.jar")
        parser.add_argument("--api", type=int, default=37)
        args = parser.parse_args()
        raw = Path(args.input_jar).read_bytes()
        patched, meta = patch_system_jar_suslabs(raw, mode=mode, requested_api=args.api)
        Path(args.output_jar).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output_jar).write_bytes(patched)
        print("SUSLABS_PATCH_RESULT:", json.dumps(meta, indent=2), flush=True)
        return

    if len(sys.argv) >= 2 and sys.argv[1] == "--inject":
        import argparse
        parser = argparse.ArgumentParser(description="Inject PixelPropsUtils directly into framework.jar")
        parser.add_argument("--inject", action="store_true")
        parser.add_argument("input_jar", help="Path to input framework.jar")
        parser.add_argument("output_jar", help="Path to write patched framework.jar")
        parser.add_argument("--kit", default="gphotos_120fps", choices=list(VALID_KITS))
        parser.add_argument("--api", type=int, default=37)
        args = parser.parse_args()
        raw = Path(args.input_jar).read_bytes()
        patched, meta = inject_framework_jar(
            raw, kit=args.kit, requested_api=args.api,
        )
        Path(args.output_jar).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output_jar).write_bytes(patched)
        print("INJECTION_RESULT:", json.dumps(meta, indent=2), flush=True)
        return

    print(f"CorePatch Studio Smali Backend starting on http://{HOST}:{PORT}", flush=True)
    if shutil.which("java"):
        print("[init] Java detected. Tools dir:", TOOLS_DIR, flush=True)
    else:
        print("[WARN] 'java' not found in PATH — install OpenJDK 17+ before injecting.", flush=True)
    server = ThreadingHTTPServer((HOST, PORT), CorePatchHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()

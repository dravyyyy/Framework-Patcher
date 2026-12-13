#!/usr/bin/env python3
"""
CorePatch Studio — Lightweight Smali Backend
Directly compiles and injects Android 17 / HyperOS 4-safe PixelPropsUtils
(Google Photos Unlimited Pixel XL + optional 120FPS Game Spoofs) into framework.jar,
and repacks with uncompressed STORE + exact 4-byte ZipAlign.

Zero external Python dependencies (uses Python 3 standard library + Java + baksmali/smali).
Run locally:  python3 server.py
GitHub Actions: python3 server.py --inject input.jar output.jar --kit gphotos --api 37
"""

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TOOLS_DIR = Path(os.environ.get("TOOLS_DIR", str(BASE_DIR / "tools"))).resolve()
BAKSMALI_JAR = TOOLS_DIR / "baksmali.jar"
SMALI_JAR = TOOLS_DIR / "smali.jar"

SMALI_VERSION = "3.0.10"
BAKSMALI_URL = f"https://github.com/baksmali/smali/releases/download/{SMALI_VERSION}/baksmali-{SMALI_VERSION}-fat.jar"
SMALI_URL = f"https://github.com/baksmali/smali/releases/download/{SMALI_VERSION}/smali-{SMALI_VERSION}-fat.jar"

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "250")) * 1024 * 1024
SMALI_XMX = os.environ.get("SMALI_XMX", "1024m").strip() or "1024m"
_TOOLS_LOCK = threading.Lock()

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
)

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
    .locals 2

    :try_start_0
    const-class v0, Landroid/os/Build;
    invoke-virtual {v0, p0}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;
    move-result-object v0

    const/4 v1, 0x1
    invoke-virtual {v0, v1}, Ljava/lang/reflect/Field;->setAccessible(Z)V

    const/4 v1, 0x0
    invoke-virtual {v0, v1, p1}, Ljava/lang/reflect/Field;->set(Ljava/lang/Object;Ljava/lang/Object;)V

    const/4 v1, 0x0
    invoke-virtual {v0, v1}, Ljava/lang/reflect/Field;->setAccessible(Z)V
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :catch_0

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
    # ROG Phone 6
    const-string v1, "com.ea.gp.fifamobile"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog6
    const-string v1, "com.gameloft.android.ANMP.GloftA9HM"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog6
    const-string v1, "com.madfingergames.legends"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog6
    const-string v1, "com.pearlabyss.blackdesertm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_rog6
    const-string v1, "com.pearlabyss.blackdesertm.gl"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_y700

    :cond_rog6
    const-string v0, "asus"
    const-string v1, "asus"
    const-string v2, "AI2201"
    const-string v3, "ASUS_AI2201"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # Lenovo Y700
    :cond_chk_y700
    const-string v1, "com.activision.callofduty.shooter"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_y700
    const-string v1, "com.garena.game.codm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_y700
    const-string v1, "com.tencent.tmgp.kr.codm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_y700
    const-string v1, "com.vng.codmvn"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_s24u

    :cond_y700
    const/4 v0, 0x0
    const-string v1, "lenovo"
    const/4 v2, 0x0
    const-string v3, "Lenovo TB-9707F"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # Galaxy S24 Ultra
    :cond_chk_s24u
    const-string v1, "com.pubg.imobile"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.tencent.ig"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.pubg.krmobile"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.rekoo.pubgm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.tencent.tmgp.pubgmhd"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.vng.pubgmobile"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.netease.lztgglobal"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.riotgames.league.wildrift"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.riotgames.league.wildrifttw"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.riotgames.league.wildriftvn"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.riotgames.league.teamfighttactics"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.riotgames.league.teamfighttacticstw"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_s24u
    const-string v1, "com.riotgames.league.teamfighttacticsvn"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_op9p

    :cond_s24u
    const/4 v0, 0x0
    const-string v1, "Samsung"
    const/4 v2, 0x0
    const-string v3, "SM-S928B"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # OnePlus 9 Pro
    :cond_chk_op9p
    const-string v1, "com.epicgames.fortnite"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_op9p
    const-string v1, "com.epicgames.portal"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_op9p
    const-string v1, "com.tencent.lolm"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_mi11tp

    :cond_op9p
    const/4 v0, 0x0
    const-string v1, "OnePlus"
    const/4 v2, 0x0
    const-string v3, "LE2123"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # Xiaomi 11T Pro
    :cond_chk_mi11tp
    const-string v1, "com.supercell.clashofclans"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_mi11tp
    const-string v1, "com.ea.gp.apexlegendsmobilefps"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_mi11tp
    const-string v1, "com.levelinfinite.hotta.gp"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_mi11tp
    const-string v1, "com.vng.mlbbvn"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_mi13p

    :cond_mi11tp
    const/4 v0, 0x0
    const-string v1, "Xiaomi"
    const/4 v2, 0x0
    const-string v3, "2107113SI"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # Xiaomi 13 Pro
    :cond_chk_mi13p
    const-string v1, "com.levelinfinite.sgameGlobal"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_mi13p
    const-string v1, "com.tencent.tmgp.sgame"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_f5

    :cond_mi13p
    const-string v0, "Xiaomi"
    const-string v1, "Xiaomi"
    const/4 v2, 0x0
    const-string v3, "2210132C"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # POCO F5
    :cond_chk_f5
    const-string v1, "com.dts.freefiremax"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_f5
    const-string v1, "com.dts.freefireth"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_f5
    const-string v1, "com.mobile.legends"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_chk_bs4

    :cond_f5
    const/4 v0, 0x0
    const-string v1, "Xiaomi"
    const/4 v2, 0x0
    const-string v3, "23049PCD8G"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void

    # Black Shark 4
    :cond_chk_bs4
    const-string v1, "com.proximabeta.mf.uamo"
    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_done

    const/4 v0, 0x0
    const-string v1, "blackshark"
    const/4 v2, 0x0
    const-string v3, "2SM-X706B"
    invoke-static {p0, v0, v1, v2, v3}, Lcom/internal/PixelPropsUtils;->setGameProps(Landroid/content/Context;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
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


def build_root_hide_smali(requested_api: int = 37) -> str:
    """Build Android 12-17 boot-safe Lcom/internal/RootHideUtils; (zero .sh scripts).

    Boot-safety invariants:
      1. sHideState defaults to 0 (inactive) in Zygote, system_server, and early init.
      2. shouldHide() performs ONLY a single volatile int read (zero ActivityThread/Process calls),
         making SystemProperties / Settings / PackageManager hooks impossible to recurse or deadlock.
      3. Only Instrumentation.newApplication(Context) evaluates uid >= 10000 and caller package
         (after ActivityThread bind, before any app class loads) to activate hiding for that process.
    """
    exempt_pkgs = [
        "android",
        "com.android.systemui",
        "com.android.settings",
        "com.android.shell",
        "com.android.packageinstaller",
        "com.google.android.packageinstaller",
        "com.android.permissioncontroller",
        "com.google.android.permissioncontroller",
        "com.termux",
        "com.topjohnwu.magisk",
        "io.github.vvb2060.magisk",
        "io.github.huskydg.magisk",
        "me.weishu.kernelsu",
        "com.rifsxd.ksunext",
        "com.sukisu.ultra",
        "me.bmax.apatch",
        "org.lsposed.manager",
        "io.github.lsposed.manager",
        "io.github.a13e300.ksuwebui",
        "com.dergoogler.mmrl",
    ]
    root_pkgs = [
        "com.topjohnwu.magisk",
        "io.github.vvb2060.magisk",
        "io.github.huskydg.magisk",
        "me.weishu.kernelsu",
        "com.rifsxd.ksunext",
        "com.sukisu.ultra",
        "me.bmax.apatch",
        "org.lsposed.manager",
        "io.github.lsposed.manager",
        "de.robv.android.xposed.installer",
        "org.meowcat.edxposed.manager",
        "eu.chainfire.supersu",
        "com.noshufou.android.su",
        "com.koushikdutta.superuser",
        "com.kingroot.kinguser",
        "com.devadvance.rootcloak",
        "com.devadvance.rootcloak2",
        "com.saurik.substrate",
        "com.ramdroid.appquarantine",
        "com.zachspong.temprootremovejb",
        "io.github.a13e300.ksuwebui",
        "com.dergoogler.mmrl",
    ]

    tag_props = [
        "ro.build.tags",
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
        "sys.oem_unlock_allowed",
    ]
    one_str_props = [
        "ro.boot.flash.locked",
        "ro.secure",
        "ro.adb.secure",
    ]
    a13_vbmeta_block = ""
    a13_vbmeta_returns = ""
    if requested_api >= 33:
        a13_vbmeta_block = """
    const-string v0, "ro.boot.vbmeta.hash_alg"
    invoke-virtual {p0, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_ret_sha256
"""
        a13_vbmeta_returns = """
    :cond_ret_sha256
    const-string v0, "sha256"
    return-object v0
"""

    exempt_chain = _emit_string_eq_chain(exempt_pkgs, "cond_exempt_true", "p0", "v0")
    root_pkg_chain = _emit_string_eq_chain(root_pkgs, "cond_root_true", "p0", "v0")
    zero_prop_chain = _emit_string_eq_chain(zero_str_props, "cond_ret_zero", "p0", "v0")
    one_prop_chain = _emit_string_eq_chain(one_str_props, "cond_ret_one", "p0", "v0")
    tag_prop_chain = _emit_string_eq_chain(tag_props, "cond_ret_relkeys", "p0", "v0")
    type_prop_chain = _emit_string_eq_chain(type_props, "cond_ret_user", "p0", "v0")
    int_zero_chain = _emit_string_eq_chain(zero_str_props, "cond_int_zero", "p0", "v0")
    int_one_chain = _emit_string_eq_chain(one_str_props, "cond_int_one", "p0", "v0")

    return f""".class public Lcom/internal/RootHideUtils;
.super Ljava/lang/Object;

# 0 = inactive (Zygote / system_server / pre-bind), 1 = active user app, -1 = exempt app
.field private static volatile sHideState:I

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
    .locals 2

    :try_start_0
    const-class v0, Landroid/os/Build;
    invoke-virtual {{v0, p0}}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;
    move-result-object v0

    const/4 v1, 0x1
    invoke-virtual {{v0, v1}}, Ljava/lang/reflect/Field;->setAccessible(Z)V

    const/4 v1, 0x0
    invoke-virtual {{v0, v1, p1}}, Ljava/lang/reflect/Field;->set(Ljava/lang/Object;Ljava/lang/Object;)V

    const/4 v1, 0x0
    invoke-virtual {{v0, v1}}, Ljava/lang/reflect/Field;->setAccessible(Z)V
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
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

    invoke-static {{v0}}, Lcom/internal/RootHideUtils;->isExemptCaller(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :cond_mark_hide
    const/4 v0, -0x1
    sput v0, Lcom/internal/RootHideUtils;->sHideState:I
    return-void

    :cond_mark_hide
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
    const/4 v0, 0x1
    sput v0, Lcom/internal/RootHideUtils;->sHideState:I

    sget-object v0, Landroid/os/Build;->TAGS:Ljava/lang/String;
    if-eqz v0, :cond_check_type
    const-string v1, "test-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v1
    if-nez v1, :cond_fix_tags
    const-string v1, "dev-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v1
    if-eqz v1, :cond_check_type

    :cond_fix_tags
    const-string v0, "TAGS"
    const-string v1, "release-keys"
    invoke-static {{v0, v1}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V

    :cond_check_type
    sget-object v0, Landroid/os/Build;->TYPE:Ljava/lang/String;
    if-eqz v0, :cond_check_fp
    const-string v1, "userdebug"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-nez v1, :cond_fix_type
    const-string v1, "eng"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :cond_check_fp

    :cond_fix_type
    const-string v0, "TYPE"
    const-string v1, "user"
    invoke-static {{v0, v1}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V

    :cond_check_fp
    sget-object v0, Landroid/os/Build;->FINGERPRINT:Ljava/lang/String;
    if-eqz v0, :cond_done
    const-string v1, "test-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v2
    if-eqz v2, :cond_fp_dev
    const-string v2, "release-keys"
    invoke-virtual {{v0, v1, v2}}, Ljava/lang/String;->replace(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;
    move-result-object v0
    const-string v1, "FINGERPRINT"
    invoke-static {{v1, v0}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V
    return-void

    :cond_fp_dev
    const-string v1, "dev-keys"
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z
    move-result v2
    if-eqz v2, :cond_done
    const-string v2, "release-keys"
    invoke-virtual {{v0, v1, v2}}, Ljava/lang/String;->replace(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;
    move-result-object v0
    const-string v1, "FINGERPRINT"
    invoke-static {{v1, v0}}, Lcom/internal/RootHideUtils;->setBuildField(Ljava/lang/String;Ljava/lang/String;)V
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
    :cond_done
    return-void
.end method

.method public static spoofProp(Ljava/lang/String;)Ljava/lang/String;
    .locals 1

    # Fast-exit before any method calls when inactive (Zygote / system_server / exempt apps)
    sget v0, Lcom/internal/RootHideUtils;->sHideState:I
    if-lez v0, :cond_null
    if-eqz p0, :cond_null

    const-string v0, "ro."
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_prefix_ok

    const-string v0, "sys.oem"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :cond_prefix_ok

    const-string v0, "init.svc.adbd"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_null

    :cond_prefix_ok
    const-string v0, "ro.boot.verifiedbootstate"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_chk_devstate
    const-string v0, "green"
    return-object v0

    :cond_chk_devstate
    const-string v0, "ro.boot.vbmeta.device_state"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_chk_verity
    const-string v0, "locked"
    return-object v0

    :cond_chk_verity
    const-string v0, "ro.boot.veritymode"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_chk_adbd
    const-string v0, "enforcing"
    return-object v0

    :cond_chk_adbd
    const-string v0, "init.svc.adbd"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_chk_groups
    const-string v0, "stopped"
    return-object v0

    :cond_chk_groups
{zero_prop_chain}

{one_prop_chain}

{tag_prop_chain}

{type_prop_chain}
{a13_vbmeta_block}
    :cond_null
    const/4 v0, 0x0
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
{a13_vbmeta_returns}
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

    const-string v0, "adb_enabled"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_set_match

    const-string v0, "adb_wifi_enabled"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :cond_set_match

    const-string v0, "development_settings_enabled"
    invoke-virtual {{p0, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :cond_set_null

    :cond_set_match
    const-string v0, "0"
    return-object v0

    :cond_set_null
    const/4 v0, 0x0
    return-object v0
.end method

.method private static isRootPackageName(Ljava/lang/String;)Z
    .locals 1

    if-eqz p0, :cond_root_false

{root_pkg_chain}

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
    if-eqz v3, :cond_fl_add

    move-object v3, v2
    check-cast v3, Landroid/content/pm/ApplicationInfo;
    iget-object v3, v3, Landroid/content/pm/ApplicationInfo;->packageName:Ljava/lang/String;
    invoke-static {{v3}}, Lcom/internal/RootHideUtils;->isRootPackageName(Ljava/lang/String;)Z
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
        for sig in (
            "getPackageInfoAsUser(Ljava/lang/String;II)Landroid/content/pm/PackageInfo;",
            "getPackageInfoAsUser(Ljava/lang/String;Landroid/content/pm/PackageManager$PackageInfoFlags;I)Landroid/content/pm/PackageInfo;",
            "getApplicationInfoAsUser(Ljava/lang/String;II)Landroid/content/pm/ApplicationInfo;",
            "getApplicationInfoAsUser(Ljava/lang/String;Landroid/content/pm/PackageManager$ApplicationInfoFlags;I)Landroid/content/pm/ApplicationInfo;",
        ):
            text, ok = insert_at_method_top(
                text,
                sig,
                nnf_hook,
                "Lcom/internal/RootHideUtils;->isHiddenPackage(Ljava/lang/String;)Z",
                min_locals=2,
                param_regs=4,
            )
            if ok:
                rh_pkg_hooks += 1

        # 2. Launch intent check -> return null for hidden root managers
        launch_hook = (
            "    invoke-static/range {p1 .. p1}, Lcom/internal/RootHideUtils;->isHiddenPackage(Ljava/lang/String;)Z\n"
            "    move-result v0\n"
            "    if-eqz v0, :cond_rh_li_ok\n"
            "    const/4 v0, 0x0\n"
            "    return-object v0\n"
            "    :cond_rh_li_ok"
        )
        text, ok = insert_at_method_top(
            text,
            "getLaunchIntentForPackage(Ljava/lang/String;)Landroid/content/Intent;",
            launch_hook,
            "Lcom/internal/RootHideUtils;->isHiddenPackage(Ljava/lang/String;)Z",
            min_locals=1,
            param_regs=2,
        )
        if ok:
            rh_pkg_hooks += 1

        # 3. Installed packages / applications list filters (A12 int flags + A13-A17 Flags objects)
        for sig in (
            "getInstalledPackagesAsUser(II)Ljava/util/List;",
            "getInstalledPackagesAsUser(Landroid/content/pm/PackageManager$PackageInfoFlags;I)Ljava/util/List;",
            "getInstalledApplicationsAsUser(II)Ljava/util/List;",
            "getInstalledApplicationsAsUser(Landroid/content/pm/PackageManager$ApplicationInfoFlags;I)Ljava/util/List;",
        ):
            text, ok = insert_before_return_object(
                text,
                sig,
                "Lcom/internal/RootHideUtils;->filterList(Ljava/util/List;)Ljava/util/List;",
                "Lcom/internal/RootHideUtils;->filterList(Ljava/util/List;)Ljava/util/List;",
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
    java_bin = shutil.which("java")
    if not java_bin:
        return False, "Java runtime ('java') not found in PATH."
    with _TOOLS_LOCK:
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        for jar_path, url in [(BAKSMALI_JAR, BAKSMALI_URL), (SMALI_JAR, SMALI_URL)]:
            if not jar_path.exists() or jar_path.stat().st_size < 100_000 or jar_path.read_bytes()[:4] != b"PK\x03\x04":
                print(f"[tools] Downloading {jar_path.name} ({SMALI_VERSION})...", flush=True)
                req = urllib.request.Request(url, headers={"User-Agent": "CorePatch-Studio-Backend/1.0"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    tmp = jar_path.with_suffix(f".{os.getpid()}.tmp")
                    with open(tmp, "wb") as fout:
                        shutil.copyfileobj(resp, fout)
                    if tmp.read_bytes()[:4] != b"PK\x03\x04":
                        tmp.unlink(missing_ok=True)
                        raise RuntimeError(f"Downloaded {jar_path.name} from {url} is not a valid JAR archive.")
                    tmp.replace(jar_path)
    return True, "ok"


def run_cmd(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({' '.join(cmd[:6])}): {combined[:800]}")
    return combined


def assemble_smali_dir(smali_dir: Path, out_dex: Path, api_level: int) -> None:
    """Assemble a smali directory to a single DEX file with verbose diagnostics."""
    if out_dex.exists():
        out_dex.unlink()

    smali_files = list(smali_dir.rglob("*.smali"))
    if not smali_files:
        raise RuntimeError(f"No .smali files found in {smali_dir.name} (baksmali produced empty output).")

    # Place options (--api, -o) BEFORE positional input directory for strict jcommander CLI parsing
    cmd = [
        "java",
        "-XX:+TieredCompilation",
        "-XX:TieredStopAtLevel=1",
        f"-Xmx{SMALI_XMX}",
        "-jar",
        str(SMALI_JAR),
        "a",
        "--api",
        str(api_level),
        "-o",
        str(out_dex),
        str(smali_dir),
    ]
    out_log = run_cmd(cmd)

    if not out_dex.exists() or out_dex.stat().st_size < 112:
        siblings = sorted(p.name for p in out_dex.parent.iterdir())
        raise RuntimeError(
            f"smali {SMALI_VERSION} exited 0 without writing {out_dex.name} "
            f"(api={api_level}, smali_files={len(smali_files)}, dir={siblings}, out={out_log[:500]!r})"
        )


def dex_sort_key(name: str) -> int:
    if name == "classes.dex":
        return 1
    m = re.match(r"^classes(\d+)\.dex$", name)
    return int(m.group(1)) if m else 9999


def inject_framework_jar(jar_bytes: bytes, kit: str, requested_api: int) -> tuple[bytes, dict]:
    ok, msg = ensure_tools()
    if not ok:
        raise RuntimeError(msg)

    if kit not in VALID_KITS:
        raise RuntimeError(f"Unsupported kit: {kit}")

    include_ppu = kit in ("gphotos", "gphotos_120fps", "gphotos+root_hide", "gphotos_120fps+root_hide")
    include_120fps = kit in ("gphotos_120fps", "gphotos_120fps+root_hide")
    include_root_hide = kit in ("root_hide", "gphotos+root_hide", "gphotos_120fps+root_hide")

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

        primary_ver = dex_meta[inst_dex][0]
        # Android 12-17 framework DEXes often use DEX 039 headers while carrying Hidden API flags (requires API >= 29).
        target_dex_api = min(max(requested_api, 29), 35)
        compile_api = max(DEX_VERSION_TO_API.get(primary_ver, target_dex_api), target_dex_api)

        dexes_to_patch = {inst_dex, apm_dex}
        if include_root_hide:
            if sysprop_dex:
                dexes_to_patch.add(sysprop_dex)
            if s_global_dex:
                dexes_to_patch.add(s_global_dex)
            if s_secure_dex:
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
        ppu_updated_inplace = False
        rhu_updated_inplace = False

        for dex_name in sorted(dexes_to_patch, key=dex_sort_key):
            dex_in = tmp_dir / dex_name
            dex_in.write_bytes(entry_map[dex_name])
            smali_out = tmp_dir / f"smali_{dex_name}"
            dex_ver = dex_meta[dex_name][0]
            dex_api = max(DEX_VERSION_TO_API.get(dex_ver, compile_api), compile_api)

            run_cmd(["java", "-XX:+TieredCompilation", "-XX:TieredStopAtLevel=1", f"-Xmx{SMALI_XMX}", "-jar", str(BAKSMALI_JAR), "d", "--api", str(dex_api), "-o", str(smali_out), str(dex_in)])

            if dex_name == inst_dex:
                inst_smali = smali_out / "android" / "app" / "Instrumentation.smali"
                if not inst_smali.exists():
                    raise RuntimeError("baksmali did not produce android/app/Instrumentation.smali")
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
                inst_hooks_applied = ppu_cnt
                rh_inst_hooks_applied = rh_cnt

            if dex_name == apm_dex:
                apm_smali = smali_out / "android" / "app" / "ApplicationPackageManager.smali"
                if not apm_smali.exists():
                    raise RuntimeError("baksmali did not produce android/app/ApplicationPackageManager.smali")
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
                feat_hook_applied = ok_feat
                rh_pkg_hooks_applied = rh_pkg_cnt

            if include_root_hide and dex_name == sysprop_dex:
                sp_smali = smali_out / "android" / "os" / "SystemProperties.smali"
                if not sp_smali.exists():
                    raise RuntimeError("baksmali did not produce android/os/SystemProperties.smali")
                patched_text, sp_cnt = hook_sysprops_smali(sp_smali.read_text(encoding="utf-8"))
                if sp_cnt == 0:
                    raise RuntimeError("Could not match SystemProperties.get() methods for RootHideUtils.")
                sp_smali.write_text(patched_text, encoding="utf-8")
                rh_prop_hooks_applied = sp_cnt

            if include_root_hide and dex_name == s_global_dex:
                sg_smali = smali_out / "android" / "provider" / "Settings$Global.smali"
                if sg_smali.exists():
                    patched_text, ok_sg = hook_settings_smali(sg_smali.read_text(encoding="utf-8"))
                    if ok_sg:
                        sg_smali.write_text(patched_text, encoding="utf-8")
                        rh_settings_hooks_applied += 1

            if include_root_hide and dex_name == s_secure_dex:
                ss_smali = smali_out / "android" / "provider" / "Settings$Secure.smali"
                if ss_smali.exists():
                    patched_text, ok_ss = hook_settings_smali(ss_smali.read_text(encoding="utf-8"))
                    if ok_ss:
                        ss_smali.write_text(patched_text, encoding="utf-8")
                        rh_settings_hooks_applied += 1

            if include_ppu and dex_name == existing_ppu_dex:
                ppu_path = smali_out / "com" / "internal" / "PixelPropsUtils.smali"
                ppu_path.parent.mkdir(parents=True, exist_ok=True)
                ppu_path.write_text(build_pixel_props_smali(include_120fps), encoding="utf-8")
                ppu_updated_inplace = True

            if include_root_hide and dex_name == existing_rhu_dex:
                rhu_path = smali_out / "com" / "internal" / "RootHideUtils.smali"
                rhu_path.parent.mkdir(parents=True, exist_ok=True)
                rhu_path.write_text(build_root_hide_smali(requested_api), encoding="utf-8")
                rhu_updated_inplace = True

            dex_rebuilt = tmp_dir / f"rebuilt_{dex_name}"
            assemble_smali_dir(smali_out, dex_rebuilt, dex_api)
            entry_map[dex_name] = dex_rebuilt.read_bytes()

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
            assemble_smali_dir(shared_dir, out_dex, compile_api)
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
                assemble_smali_dir(ppu_dir, out_dex, compile_api)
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
                assemble_smali_dir(rhu_dir, out_dex, compile_api)
                entry_map[rhu_target_dex] = out_dex.read_bytes()

        # Preserve original entry order + append any new classesN.dex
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
            "aligned_entries": aligned_cnt,
            "dex_api": compile_api,
        }
        return aligned_bytes, meta




# ---------------------------------------------------------------------------
# Sus Labs Native Settings.apk + System Server Integration (Zero Extra APK)
# ---------------------------------------------------------------------------

SUSLABS_SVC_FLAGS_DESC = "Lcom/internal/SusLabsSvcFlags;"
SUSLABS_MIUI_FLAGS_DESC = "Lcom/internal/SusLabsMiuiFlags;"
APKTOOL_VERSION = "2.10.0"
APKTOOL_JAR = TOOLS_DIR / "apktool.jar"
APKTOOL_URL = f"https://github.com/iBotPeaches/Apktool/releases/download/v{APKTOOL_VERSION}/apktool_{APKTOOL_VERSION}.jar"


def ensure_apktool() -> tuple[bool, str]:
    java_bin = shutil.which("java")
    if not java_bin:
        return False, "Java runtime ('java') not found in PATH."
    with _TOOLS_LOCK:
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        if not APKTOOL_JAR.exists() or APKTOOL_JAR.stat().st_size < 100_000 or APKTOOL_JAR.read_bytes()[:4] != b"PK\x03\x04":
            print(f"[tools] Downloading apktool {APKTOOL_VERSION}...", flush=True)
            req = urllib.request.Request(APKTOOL_URL, headers={"User-Agent": "CorePatch-Studio-Backend/1.0"})
            with urllib.request.urlopen(req, timeout=90) as resp:
                tmp = APKTOOL_JAR.with_suffix(f".{os.getpid()}.tmp")
                with open(tmp, "wb") as fout:
                    shutil.copyfileobj(resp, fout)
                if tmp.read_bytes()[:4] != b"PK\x03\x04":
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError(f"Downloaded apktool.jar from {APKTOOL_URL} is not a valid JAR archive.")
                tmp.replace(APKTOOL_JAR)
    return True, "ok"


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
        rules = [
            ("Lcom/android/server/wm/WindowState;", ["isSecureLocked"], "Z", f"{flags_desc}->isFlagSecureDisabled()Z", "false", "flag_secure"),
            ("Lcom/android/server/wm/WindowManagerService;", ["isSecureLocked"], "Z", f"{flags_desc}->isFlagSecureDisabled()Z", "false", "flag_secure"),
            ("Lcom/android/server/pm/PackageManagerServiceUtils;", ["verifySignatures"], "Z", f"{flags_desc}->isCorePatchEnabled()Z", "false", "corepatch"),
            ("Lcom/android/server/pm/PackageManagerServiceUtils;", ["checkDowngrade"], "V", f"{flags_desc}->isCorePatchEnabled()Z", "void", "corepatch"),
            ("Lcom/android/server/pm/PackageManagerService;", ["checkDowngrade"], "V", f"{flags_desc}->isCorePatchEnabled()Z", "void", "corepatch"),
            ("Lcom/android/server/pm/PackageManagerServiceUtils;", ["canJoinSharedUserId"], "Z", f"{flags_desc}->isCorePatchEnabled()Z", "true", "corepatch"),
            ("Lcom/android/server/pm/KeySetManagerService;", ["checkUpgradeKeySetLocked"], "Z", f"{flags_desc}->isCorePatchEnabled()Z", "true", "corepatch"),
            ("Lcom/android/server/pm/InstallPackageHelper;", ["doesSignatureMatchForPermissions"], "Z", f"{flags_desc}->isCorePatchEnabled()Z", "true", "corepatch"),
            ("Lcom/android/server/pm/PackageManagerService;", ["doesSignatureMatchForPermissions"], "Z", f"{flags_desc}->isCorePatchEnabled()Z", "true", "corepatch"),
            ("Lcom/android/server/pm/permission/PermissionManagerService;", ["doesSignatureMatchForPermissions"], "Z", f"{flags_desc}->isCorePatchEnabled()Z", "true", "corepatch"),
            ("Lcom/android/server/pm/permission/PermissionManagerServiceImpl;", ["doesSignatureMatchForPermissions"], "Z", f"{flags_desc}->isCorePatchEnabled()Z", "true", "corepatch"),
        ]
    elif mode == "miui-services":
        flags_desc = SUSLABS_MIUI_FLAGS_DESC
        rules = [
            ("Lcom/android/server/wm/WindowManagerServiceImpl;", ["notAllowCaptureDisplay"], "Z", f"{flags_desc}->isFlagSecureDisabled()Z", "false", "flag_secure"),
            ("Lcom/miui/server/security/SecurityManagerService;", ["checkSysAppCrack"], "Z", f"{flags_desc}->isCorePatchEnabled()Z", "false", "corepatch"),
            ("Lcom/android/server/am/BroadcastQueueModernStubImpl;", ["checkApplicationAutoStart", "checkReceiverAppDealBroadcast"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "true", "cn_notif"),
            ("Lcom/android/server/am/BroadcastQueueImpl;", ["checkApplicationAutoStart", "checkReceiverAppDealBroadcast"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "true", "cn_notif"),
            ("Lcom/android/server/am/MiuiBroadcastQueueImpl;", ["checkApplicationAutoStart", "checkReceiverAppDealBroadcast"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "true", "cn_notif"),
            ("Lcom/android/server/am/BroadcastQueueModernStubImpl;", ["updateBlockBroadcast"], "V", f"{flags_desc}->isCnNotifEnabled()Z", "void", "cn_notif"),
            ("Lcom/android/server/am/BroadcastQueueImpl;", ["updateBlockBroadcast"], "V", f"{flags_desc}->isCnNotifEnabled()Z", "void", "cn_notif"),
            ("Lcom/android/server/am/MiuiBroadcastQueueImpl;", ["updateBlockBroadcast"], "V", f"{flags_desc}->isCnNotifEnabled()Z", "void", "cn_notif"),
            ("Lcom/android/server/am/AutoStartManagerServiceStubImpl;", ["isAllowStartService", "canRestartServiceLocked", "isAllowStartApp", "isAllowStartProcess", "isAllowRestartProcessLock"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "true", "cn_notif"),
            ("Lcom/miui/server/am/AutoStartManagerServiceStubImpl;", ["isAllowStartService", "canRestartServiceLocked", "isAllowStartApp", "isAllowStartProcess", "isAllowRestartProcessLock"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "true", "cn_notif"),
            ("Lcom/android/server/am/ProcessStarter;", ["isAllowStartService", "canRestartServiceLocked", "isAllowStartApp", "isAllowStartProcess", "isAllowRestartProcessLock"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "true", "cn_notif"),
            ("Lcom/android/server/am/ProcessManagerService;", ["isForceStopEnable"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "false", "cn_notif"),
            ("Lcom/miui/server/smartpower/SmartPowerPolicyManager;", ["shouldInterceptBroadcast", "shouldInterceptService", "shouldInterceptAlarm", "shouldInterceptProvider"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "false", "cn_notif"),
            ("Lcom/miui/server/greeze/GreezeManagerService;", ["isEnable", "isEnabled", "isGmsApp"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "false", "cn_notif"),
            ("Lcom/miui/server/smartpower/PowerFrozenManager;", ["isEnable", "isEnabled", "isGmsApp"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "false", "cn_notif"),
            ("Lcom/miui/server/greeze/AurogonImmobulusMode;", ["isEnable", "isEnabled", "isGmsApp"], "Z", f"{flags_desc}->isCnNotifEnabled()Z", "false", "cn_notif"),
            ("Lmiui/app/ActivitySecurityHelper;", ["getMalwareBlockingIntent", "getCheckStartActivityIntent"], "Landroid/content/Intent;", f"{flags_desc}->isCnNotifEnabled()Z", "null", "cn_notif"),
        ]
    else:
        raise RuntimeError(f"Unsupported Sus Labs server mode: {mode}")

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
        target_dex_api = min(max(requested_api, 29), 35)
        compile_api = max(DEX_VERSION_TO_API.get(primary_ver, target_dex_api), target_dex_api)

        rules_by_class: dict[str, list[tuple]] = {}
        for r in rules:
            rules_by_class.setdefault(r[0], []).append(r)

        dexes_to_patch: set[str] = set()
        existing_flags_dex = next((n for n in dex_names if flags_desc in dex_meta[n][1]), None)
        for dname in dex_names:
            if dex_meta[dname][1].intersection(rules_by_class.keys()):
                dexes_to_patch.add(dname)
        if existing_flags_dex and len(dex_meta[existing_flags_dex][1]) > 1:
            dexes_to_patch.add(existing_flags_dex)

        counts = {"flag_secure": 0, "corepatch": 0, "cn_notif": 0}
        hooked_details: list[str] = []
        flags_updated_inplace = False

        for dname in sorted(dexes_to_patch, key=dex_sort_key):
            dex_in = tmp_dir / dname
            dex_in.write_bytes(entry_map[dname])
            smali_out = tmp_dir / f"smali_{dname}"
            d_api = max(DEX_VERSION_TO_API.get(dex_meta[dname][0], compile_api), compile_api)
            run_cmd(["java", "-XX:+TieredCompilation", "-XX:TieredStopAtLevel=1", f"-Xmx{SMALI_XMX}", "-jar", str(BAKSMALI_JAR), "d", "--api", str(d_api), "-o", str(smali_out), str(dex_in)])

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
                        counts[bucket] += cnt
                        file_changed = True
                        hooked_details.append(f"{cdesc}->{'/'.join(mnames)} ({cnt})")
                if file_changed:
                    sfile.write_text(text, encoding="utf-8")

            if dname == existing_flags_dex:
                fpath = smali_out / _desc_to_rel_smali(flags_desc)
                fpath.parent.mkdir(parents=True, exist_ok=True)
                fpath.write_text(build_suslabs_server_flags_smali(flags_desc), encoding="utf-8")
                flags_updated_inplace = True

            dex_rebuilt = tmp_dir / f"rebuilt_{dname}"
            assemble_smali_dir(smali_out, dex_rebuilt, d_api)
            entry_map[dname] = dex_rebuilt.read_bytes()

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
            assemble_smali_dir(fdir, out_dex, compile_api)
            entry_map[flags_dex] = out_dex.read_bytes()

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


def patch_settings_manifest_xml(manifest_text: str) -> tuple[str, bool]:
    """Register com.android.settings.suslabs.SusLabsActivity inside Settings.apk AndroidManifest.xml."""
    if "com.android.settings.suslabs.SusLabsActivity" in manifest_text:
        return manifest_text, False
    activity_xml = (
        '        <activity android:name="com.android.settings.suslabs.SusLabsActivity"\n'
        '            android:exported="true"\n'
        '            android:label="Sus Labs"\n'
        '            android:theme="@android:style/Theme.DeviceDefault.NoActionBar">\n'
        '            <intent-filter>\n'
        '                <action android:name="com.android.settings.SUS_LABS" />\n'
        '                <category android:name="android.intent.category.DEFAULT" />\n'
        '            </intent-filter>\n'
        '        </activity>\n'
    )
    if "</application>" not in manifest_text:
        raise RuntimeError("Could not locate </application> in Settings.apk AndroidManifest.xml")
    return manifest_text.replace("</application>", activity_xml + "    </application>", 1), True


def patch_settings_headers_xml(xml_text: str) -> tuple[str, bool]:
    """Insert a Sus Labs menu item into MIUI/HyperOS settings_headers.xml or top_level_settings.xml."""
    if "com.android.settings.suslabs.SusLabsActivity" in xml_text:
        return xml_text, False

    if "<preference-headers" in xml_text:
        entry = (
            '\n    <header\n'
            '        android:icon="@android:drawable/ic_menu_preferences"\n'
            '        android:title="Sus Labs"\n'
            '        android:summary="Spoofing, FLAG_SECURE, CorePatch &amp; CN tweaks">\n'
            '        <intent\n'
            '            android:action="com.android.settings.SUS_LABS"\n'
            '            android:targetPackage="com.android.settings"\n'
            '            android:targetClass="com.android.settings.suslabs.SusLabsActivity" />\n'
            '    </header>\n'
        )
        m = re.search(r"<preference-headers\b[^>]*>", xml_text)
        if not m:
            raise RuntimeError("Malformed <preference-headers> tag")
        pos = m.end()
        return xml_text[:pos] + entry + xml_text[pos:], True

    if "<PreferenceScreen" in xml_text:
        # Match Preference tag style already used in this Settings.apk (Preference or androidx.preference.Preference)
        pref_tag = "Preference"
        if "<androidx.preference.Preference" in xml_text:
            pref_tag = "androidx.preference.Preference"
        elif "<com.android.settingslib.miuisettings.preference.ValuePreference" in xml_text:
            pref_tag = "com.android.settingslib.miuisettings.preference.ValuePreference"
        entry = (
            f'\n    <{pref_tag}\n'
            '        android:icon="@android:drawable/ic_menu_preferences"\n'
            '        android:key="sus_labs_entry"\n'
            '        android:title="Sus Labs"\n'
            '        android:summary="Spoofing, FLAG_SECURE, CorePatch &amp; CN tweaks">\n'
            '        <intent\n'
            '            android:action="com.android.settings.SUS_LABS"\n'
            '            android:targetPackage="com.android.settings"\n'
            '            android:targetClass="com.android.settings.suslabs.SusLabsActivity" />\n'
            f'    </{pref_tag}>\n'
        )
        m = re.search(r"<PreferenceScreen\b[^>]*>", xml_text)
        if not m:
            raise RuntimeError("Malformed <PreferenceScreen> tag")
        pos = m.end()
        return xml_text[:pos] + entry + xml_text[pos:], True

    return xml_text, False


def patch_settings_apk_suslabs(apk_path: Path, dex_path: Path, out_apk_path: Path) -> dict:
    """Integrate compiled SusLabs DEX directly into Settings.apk (resources + manifest + classesN.dex).
    Uses apktool --no-src so existing Settings.apk DEX files are untouched.
    """
    ok, msg = ensure_apktool()
    if not ok:
        raise RuntimeError(msg)

    dex_bytes = dex_path.read_bytes()
    if len(dex_bytes) < 112 or dex_bytes[:4] != b"dex\n":
        raise RuntimeError(f"Invalid DEX file: {dex_path}")

    with tempfile.TemporaryDirectory(prefix="suslabs_settings_") as td:
        tmp_dir = Path(td)
        decoded_dir = tmp_dir / "decoded"
        rebuilt_apk = tmp_dir / "rebuilt_unsigned.apk"

        run_cmd(["java", f"-Xmx{SMALI_XMX}", "-jar", str(APKTOOL_JAR), "d", "--no-src", "-f", "-o", str(decoded_dir), str(apk_path)])

        manifest_file = decoded_dir / "AndroidManifest.xml"
        if not manifest_file.exists():
            raise RuntimeError("apktool did not decode AndroidManifest.xml")
        new_manifest, manifest_changed = patch_settings_manifest_xml(manifest_file.read_text(encoding="utf-8"))
        if manifest_changed:
            manifest_file.write_text(new_manifest, encoding="utf-8")

        xml_dir = decoded_dir / "res" / "xml"
        candidates = [
            "settings_headers.xml",
            "miui_settings_headers.xml",
            "top_level_settings.xml",
            "top_level_settings_v2.xml",
        ]
        patched_xml_name = ""
        if xml_dir.exists():
            for cname in candidates:
                cfile = xml_dir / cname
                if cfile.exists():
                    new_xml, changed = patch_settings_headers_xml(cfile.read_text(encoding="utf-8"))
                    if changed or "com.android.settings.suslabs.SusLabsActivity" in new_xml:
                        cfile.write_text(new_xml, encoding="utf-8")
                        patched_xml_name = f"res/xml/{cname}"
                        break

        if not patched_xml_name:
            raise RuntimeError(
                "Could not find a supported main settings XML (checked settings_headers.xml, "
                "miui_settings_headers.xml, top_level_settings.xml)."
            )

        run_cmd(["java", f"-Xmx{SMALI_XMX}", "-jar", str(APKTOOL_JAR), "b", "-o", str(rebuilt_apk), str(decoded_dir)])

        # Append compiled SusLabs DEX as next available classesN.dex (STORE) without touching resources.arsc
        with zipfile.ZipFile(rebuilt_apk, "r") as zin:
            existing_dexes = [n for n in zin.namelist() if re.match(r"^classes\d*\.dex$", n)]
            already_has_suslabs = False
            for dname in existing_dexes:
                _, classes = dex_info(zin.read(dname))
                if "Lcom/android/settings/suslabs/SusLabsActivity;" in classes:
                    already_has_suslabs = True
                    target_dex_name = dname
                    break

        if not already_has_suslabs:
            next_idx = (max(dex_sort_key(n) for n in existing_dexes) + 1) if existing_dexes else 2
            target_dex_name = "classes.dex" if not existing_dexes else f"classes{next_idx}.dex"
            with zipfile.ZipFile(rebuilt_apk, "a", compression=zipfile.ZIP_STORED) as zapp:
                zapp.writestr(target_dex_name, dex_bytes)

        out_apk_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rebuilt_apk, out_apk_path)

        return {
            "manifest_patched": manifest_changed,
            "headers_xml": patched_xml_name,
            "injected_dex": target_dex_name,
            "output_apk": str(out_apk_path),
            "note": "Zipalign (-p -f 4) and sign with apksigner before flashing.",
        }


# ---------------------------------------------------------------------------
# HTTP Server (Serves index.html + /api/health + /api/inject-framework)
# ---------------------------------------------------------------------------

class CorePatchHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, POST, OPTIONS")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Kit, X-Api-Level")
        self.send_header(
            "Access-Control-Expose-Headers",
            "X-Spoof-Class, X-Spoof-Inst-Hooks, X-Spoof-Feat-Hook, X-Spoof-Kit, X-Spoof-Dex, X-RootHide-Class, X-RootHide-Dex, X-RootHide-Props, X-RootHide-Settings, X-RootHide-Pkgs, X-RootHide-Inst, X-ZipAlign-Entries, X-SusLabs-Hooks, X-SusLabs-Dex, X-SusLabs-Headers-Xml",
        )

    def send_json(self, code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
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
            tools_ready = BAKSMALI_JAR.exists() and SMALI_JAR.exists()
            self.send_json(200, {
                "ok": java_ok,
                "engine": f"baksmali/smali {SMALI_VERSION}",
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
                print(f"[suslabs] Received Settings.apk ({len(raw_apk)/(1024*1024):.2f} MB)", flush=True)
                dex_candidate = TOOLS_DIR / "suslabs_classes.dex"
                with tempfile.TemporaryDirectory(prefix="suslabs_http_settings_") as td:
                    td_p = Path(td)
                    in_apk = td_p / "Settings.apk"
                    unsigned_apk = td_p / "Settings_unsigned.apk"
                    final_apk = td_p / "Settings_signed.apk"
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
                        cls_dir = td_p / "classes"
                        dex_dir = td_p / "dex"
                        cls_dir.mkdir()
                        dex_dir.mkdir()
                        src_dir = BASE_DIR / "suslabs-settings" / "src" / "com" / "android" / "settings" / "suslabs"
                        run_cmd([javac_bin, "--release", "11", "-cp", str(android_jar), "-d", str(cls_dir),
                                 str(src_dir / "SusLabsStore.java"), str(src_dir / "SusLabsActivity.java")])
                        run_cmd([str(d8_bin), "--min-api", "31", "--lib", str(android_jar), "--output", str(dex_dir)]
                                + [str(p) for p in cls_dir.rglob("*.class")])
                        dex_use = dex_dir / "classes.dex"
                    else:
                        dex_use = dex_candidate

                    meta = patch_settings_apk_suslabs(in_apk, dex_use, unsigned_apk)

                    # Zipalign & sign if Android build-tools or apksigner/zipalign are installed
                    sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
                    bt_dirs = sorted((Path(sdk_root) / "build-tools").glob("*")) if sdk_root else []
                    zipalign_bin = shutil.which("zipalign") or (str(bt_dirs[-1] / "zipalign") if bt_dirs and (bt_dirs[-1] / "zipalign").exists() else None)
                    apksigner_bin = shutil.which("apksigner") or (str(bt_dirs[-1] / "apksigner") if bt_dirs and (bt_dirs[-1] / "apksigner").exists() else None)
                    keytool_bin = shutil.which("keytool")

                    work_apk = unsigned_apk
                    if zipalign_bin:
                        aligned_apk = td_p / "Settings_aligned.apk"
                        run_cmd([zipalign_bin, "-p", "-f", "4", str(work_apk), str(aligned_apk)])
                        work_apk = aligned_apk
                    if apksigner_bin and keytool_bin:
                        ks_path = TOOLS_DIR / "suslabs_settings.jks"
                        if not ks_path.exists():
                            TOOLS_DIR.mkdir(parents=True, exist_ok=True)
                            run_cmd([keytool_bin, "-genkeypair", "-keystore", str(ks_path), "-storetype", "PKCS12",
                                     "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
                                     "-storepass", "suslabs123", "-keypass", "suslabs123", "-alias", "suslabs",
                                     "-dname", "CN=Sus Labs, OU=ROM, O=susdraven, C=IN"])
                        run_cmd([apksigner_bin, "sign", "--ks", str(ks_path), "--ks-pass", "pass:suslabs123",
                                 "--key-pass", "pass:suslabs123", "--ks-key-alias", "suslabs",
                                 "--out", str(final_apk), str(work_apk)])
                        work_apk = final_apk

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
            patched_jar, meta = inject_framework_jar(raw_jar, kit=kit, requested_api=api_level)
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
        patched, meta = inject_framework_jar(raw, kit=args.kit, requested_api=args.api)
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

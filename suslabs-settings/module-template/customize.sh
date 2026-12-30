P_DSV="OFF"; P_COREPATCH="OFF"; P_SECURE="OFF"; P_CN_NOTIF="OFF"
P_GPHOTOS="OFF"; P_120FPS="OFF"; P_ROOTHIDE="OFF"; P_INTEGRITY="OFF"; P_SUSLABS="OFF"
[ -f "$MODPATH/patches.env" ] && . "$MODPATH/patches.env"

ui_print "**************************************"
ui_print "  Framework-Patcher v1.0.1"
ui_print "  Bootloop Guard: ENABLED"
ui_print "**************************************"
ui_print "  Patches in this build:"
ui_print "  - Framework DSV   : $P_DSV"
ui_print "  - CorePatch       : $P_COREPATCH"
ui_print "  - Secure Flag     : $P_SECURE"
ui_print "  - CN Notification : $P_CN_NOTIF"
ui_print "  - Google Photos   : $P_GPHOTOS"
ui_print "  - 120FPS Games    : $P_120FPS"
ui_print "  - Root Hiding     : $P_ROOTHIDE"
ui_print "  - Play Integrity  : $P_INTEGRITY"
ui_print "  - Sus Labs        : $P_SUSLABS"
ui_print "**************************************"

# 1. Auto-align miui-services.jar path (MIUI 13 /system/framework vs HyperOS /system/system_ext/framework)
if [ -f "$MODPATH/system/system_ext/framework/miui-services.jar" ] && [ ! -f "/system/system_ext/framework/miui-services.jar" ] && [ ! -f "/system_ext/framework/miui-services.jar" ] && [ -f "/system/framework/miui-services.jar" ]; then
  mkdir -p "$MODPATH/system/framework"
  mv -f "$MODPATH/system/system_ext/framework/miui-services.jar" "$MODPATH/system/framework/miui-services.jar"
  ui_print "Adjusted miui-services.jar -> /system/framework/"
elif [ -f "$MODPATH/system/framework/miui-services.jar" ] && [ ! -f "/system/framework/miui-services.jar" ] && { [ -f "/system/system_ext/framework/miui-services.jar" ] || [ -f "/system_ext/framework/miui-services.jar" ]; }; then
  mkdir -p "$MODPATH/system/system_ext/framework"
  mv -f "$MODPATH/system/framework/miui-services.jar" "$MODPATH/system/system_ext/framework/miui-services.jar"
  ui_print "Adjusted miui-services.jar -> /system/system_ext/framework/"
fi

# 2. Auto-align Settings.apk path (default /system/system_ext/priv-app/Settings for A12-A17)
if [ -f "$MODPATH/system/system_ext/priv-app/Settings/Settings.apk" ]; then
  if [ -f "/system/priv-app/Settings/Settings.apk" ] && [ ! -f "/system/system_ext/priv-app/Settings/Settings.apk" ] && [ ! -f "/system_ext/priv-app/Settings/Settings.apk" ]; then
    mkdir -p "$MODPATH/system/priv-app/Settings"
    mv -f "$MODPATH/system/system_ext/priv-app/Settings/Settings.apk" "$MODPATH/system/priv-app/Settings/Settings.apk"
    touch "$MODPATH/system/priv-app/Settings/.replace"
    rm -rf "$MODPATH/system/system_ext/priv-app/Settings" 2>/dev/null
    ui_print "Adjusted Settings.apk -> /system/priv-app/Settings/"
  else
    touch "$MODPATH/system/system_ext/priv-app/Settings/.replace"
    ui_print "Staged Settings.apk -> /system/system_ext/priv-app/Settings/"
  fi
elif [ -f "$MODPATH/system/priv-app/Settings/Settings.apk" ]; then
  if [ -f "/system/system_ext/priv-app/Settings/Settings.apk" ] || [ -f "/system_ext/priv-app/Settings/Settings.apk" ]; then
    mkdir -p "$MODPATH/system/system_ext/priv-app/Settings"
    mv -f "$MODPATH/system/priv-app/Settings/Settings.apk" "$MODPATH/system/system_ext/priv-app/Settings/Settings.apk"
    touch "$MODPATH/system/system_ext/priv-app/Settings/.replace"
    rm -rf "$MODPATH/system/priv-app/Settings" 2>/dev/null
    ui_print "Adjusted Settings.apk -> /system/system_ext/priv-app/Settings/"
  else
    touch "$MODPATH/system/priv-app/Settings/.replace"
    ui_print "Staged Settings.apk -> /system/priv-app/Settings/"
  fi
fi

for SDIR in /system/system_ext/priv-app/Settings /system/priv-app/Settings; do
  if [ -f "$MODPATH$SDIR/Settings.apk" ] && [ -f "$MODPATH$SDIR/.replace" ]; then
    STOCK_LIB="$SDIR/lib"
    [ ! -d "$STOCK_LIB" ] && [ "$SDIR" = "/system/system_ext/priv-app/Settings" ] && STOCK_LIB="/system_ext/priv-app/Settings/lib"
    if [ -d "$STOCK_LIB" ] && [ ! -d "$MODPATH$SDIR/lib" ]; then
      cp -a "$STOCK_LIB" "$MODPATH$SDIR/lib" 2>/dev/null
      ui_print "Preserved stock Settings native lib/ directory."
    fi
  fi
done

# Extract embedded FrameworkForgePatcher libnativespoof.so from framework.jar if bundled
if [ -f "$MODPATH/system/framework/framework.jar" ]; then
  if unzip -l "$MODPATH/system/framework/framework.jar" 2>/dev/null | grep -q "ffp/lib64/libnativespoof.so"; then
    mkdir -p "$MODPATH/system/lib64"
    unzip -p "$MODPATH/system/framework/framework.jar" "ffp/lib64/libnativespoof.so" > "$MODPATH/system/lib64/libnativespoof.so" 2>/dev/null
    chmod 0644 "$MODPATH/system/lib64/libnativespoof.so" 2>/dev/null
    ui_print "Staged native spoof lib -> /system/lib64/libnativespoof.so"
  fi
  if unzip -l "$MODPATH/system/framework/framework.jar" 2>/dev/null | grep -q "ffp/lib/libnativespoof.so"; then
    mkdir -p "$MODPATH/system/lib"
    unzip -p "$MODPATH/system/framework/framework.jar" "ffp/lib/libnativespoof.so" > "$MODPATH/system/lib/libnativespoof.so" 2>/dev/null
    chmod 0644 "$MODPATH/system/lib/libnativespoof.so" 2>/dev/null
    ui_print "Staged native spoof lib -> /system/lib/libnativespoof.so"
  fi
fi

set_perm_recursive "$MODPATH/system" 0 0 0755 0644

# Enforce system_lib_file SELinux label so gms.unstable can dlopen libnativespoof.so
for LIBF in "$MODPATH/system/lib64/libnativespoof.so" "$MODPATH/system/lib/libnativespoof.so"; do
  if [ -f "$LIBF" ]; then
    set_perm "$LIBF" 0 0 0644 u:object_r:system_lib_file:s0
    chcon u:object_r:system_lib_file:s0 "$LIBF" 2>/dev/null || true
  fi
done

# Use 0-byte regular files (0644) instead of c 0 0 whiteouts:
# Works reliably on HybridMount ext4 OverlayFS, KSU OverlayFS, APatch, and Magic Mount
# (prevents gson.odex / KeyChain.odex / location.provider.odex SIGBUS/SIGSEGV on A13+).
whiteout_file() {
  SRC="$1"
  [ -e "$SRC" ] || [ -L "$SRC" ] || return 0
  case "$SRC" in
    /system/*) DST="$MODPATH$SRC" ;;
    /system_ext/*|/product/*) DST="$MODPATH/system$SRC" ;;
    *) return 0 ;;
  esac
  APP_DIR=$(dirname "$(dirname "$(dirname "$DST")")")
  [ -f "$APP_DIR/.replace" ] && return 0
  mkdir -p "$(dirname "$DST")"
  rm -f "$DST" 2>/dev/null
  : > "$DST"
  chmod 0644 "$DST" 2>/dev/null
}

if [ -f "$MODPATH/system/framework/framework.jar" ]; then
  DEV_API=$(getprop ro.build.version.sdk 2>/dev/null)
  [ -z "$DEV_API" ] && DEV_API=33
  if [ "$DEV_API" -ge 33 ]; then
    for F in \
      /system/framework/boot-framework.vdex \
      /system/framework/arm64/boot-framework.vdex \
      /system/framework/arm/boot-framework.vdex \
      /system/framework/arm64/boot-*.art \
      /system/framework/arm64/boot-*.oat \
      /system/framework/arm/boot-*.art \
      /system/framework/arm/boot-*.oat; do
      whiteout_file "$F"
    done
  fi
  ODEX_CNT=0
  for F in \
    /system/framework/oat/*/*.odex /system/framework/oat/*/*.art \
    /system/priv-app/*/oat/*/*.odex /system/priv-app/*/oat/*/*.art \
    /system/app/*/oat/*/*.odex /system/app/*/oat/*/*.art \
    /system_ext/framework/oat/*/*.odex /system_ext/framework/oat/*/*.art \
    /system_ext/priv-app/*/oat/*/*.odex /system_ext/priv-app/*/oat/*/*.art \
    /system_ext/app/*/oat/*/*.odex /system_ext/app/*/oat/*/*.art \
    /product/framework/oat/*/*.odex /product/framework/oat/*/*.art \
    /product/priv-app/*/oat/*/*.odex /product/priv-app/*/oat/*/*.art \
    /product/app/*/oat/*/*.odex /product/app/*/oat/*/*.art \
    /system/operator/libs/oat/*/*.odex /system/operator/libs/oat/*/*.art; do
    if [ -e "$F" ] || [ -L "$F" ]; then
      whiteout_file "$F"
      ODEX_CNT=$((ODEX_CNT + 1))
    fi
  done
  touch "$MODPATH/.oat_masked_v3"
  ui_print "Masked stale boot-*.art/.oat & $ODEX_CNT prebuilt .odex/.art files with 0-byte stubs (kept .vdex)."
fi

if [ -f "$MODPATH/system/framework/services.jar" ]; then
  for F in /system/framework/oat/arm64/services.art /system/framework/oat/arm64/services.odex /system/framework/oat/arm64/services.vdex /system/framework/oat/arm/services.art /system/framework/oat/arm/services.odex /system/framework/oat/arm/services.vdex; do
    whiteout_file "$F"
  done
  ui_print "Disabled stale services.odex / services.vdex files."
fi

for MIUI_BASE in /system/framework /system/system_ext/framework; do
  if [ -f "$MODPATH$MIUI_BASE/miui-services.jar" ]; then
    for F in "$MIUI_BASE/oat/arm64/miui-services.art" "$MIUI_BASE/oat/arm64/miui-services.odex" "$MIUI_BASE/oat/arm64/miui-services.vdex" "$MIUI_BASE/oat/arm/miui-services.art" "$MIUI_BASE/oat/arm/miui-services.odex" "$MIUI_BASE/oat/arm/miui-services.vdex"; do
      whiteout_file "$F"
    done
  fi
done

if [ -f "$MODPATH/system/framework/framework.jar" ]; then
  HM_CFG="/data/adb/hybrid-mount/config.toml"
  if [ -f "$HM_CFG" ] && grep -qE '^[[:space:]]*disable_umount[[:space:]]*=[[:space:]]*false' "$HM_CFG" 2>/dev/null; then
    sed -i 's/^[[:space:]]*disable_umount[[:space:]]*=[[:space:]]*false/disable_umount = true/' "$HM_CFG" 2>/dev/null
    ui_print "HybridMount detected: set disable_umount = true (prevents A13 SystemUI/Settings SIGBUS)."
  fi
  for ZN_BIN in /data/adb/modules/zygisksu/bin/zygiskd /data/adb/modules/zygisksu/bin/zygiskd64 /data/adb/modules/zygisksu/bin/zygisk-ctl; do
    if [ -x "$ZN_BIN" ]; then
      "$ZN_BIN" enforce-denylist disabled >/dev/null 2>&1 || true
      ui_print "Zygisk Next detected: disabled enforce-denylist (prevents zygote overlay unmount crash)."
      break
    fi
  done
  if [ -f /data/adb/zygisksu/denylist_enforce ]; then
    printf '0' > /data/adb/zygisksu/denylist_enforce 2>/dev/null || true
  fi
fi

set_perm "$MODPATH/post-fs-data.sh" 0 0 0755
set_perm "$MODPATH/service.sh" 0 0 0755
rm -f "$MODPATH/.boot_in_progress"

if [ -f "$MODPATH/system/framework/framework.jar" ]; then
  ui_print "Clearing stale ART/ODEX caches for new framework.jar..."
  rm -rf /data/dalvik-cache/arm/* /data/dalvik-cache/arm64/* 2>/dev/null
  rm -rf /data/app/*/*/oat /data/app/*/oat 2>/dev/null
  rm -rf /data/user*/0/com.google.android.gms/app_chimera/m/*/oat /data/data/com.google.android.gms/app_chimera/m/*/oat 2>/dev/null
  rm -f /data/system/package-watchdog.xml 2>/dev/null
else
  rm -rf /data/dalvik-cache/*/*framework* /data/dalvik-cache/*/*services* /data/dalvik-cache/*/*miui* /data/dalvik-cache/*/*Settings* 2>/dev/null
fi
rm -rf /data/misc/apexdata/com.android.art/dalvik-cache/*
rm -rf /data/system/package_cache/*
if [ "$P_SUSLABS" = "ON" ]; then
  ui_print "Done! Reboot and open Settings -> Sus Labs."
else
  ui_print "Done! Reboot to apply patches."
fi

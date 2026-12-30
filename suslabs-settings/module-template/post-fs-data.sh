#!/system/bin/sh
# CorePatch Studio — Bootloop Auto-Disable Guard + Auto-Whiteout (post-fs-data)
# Runs BEFORE module files are mounted. Never calls setprop (safe in blocking stage).
MODDIR=${0%/*}
FLAG="$MODDIR/.boot_in_progress"
LOG="$MODDIR/bootloop_guard.log"

if [ -f "$FLAG" ]; then
  touch "$MODDIR/disable"
  rm -f "$FLAG"
  {
    echo "[$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo 'boot')] Previous boot failed to complete. Module auto-disabled."
  } >> "$LOG" 2>/dev/null
  rm -rf /data/dalvik-cache/*/*framework* /data/dalvik-cache/*/*services* /data/dalvik-cache/*/*miui* /data/misc/apexdata/com.android.art/dalvik-cache/* /data/system/package_cache/* 2>/dev/null
  sync
  if [ -f "$MODDIR/disable" ]; then
    /system/bin/reboot 2>/dev/null || reboot 2>/dev/null
  fi
  exit 0
fi

# Self-heal stale prebuilt .odex/.art masks using 0-byte regular files (HybridMount/OverlayFS/MagicMount safe)
if [ -f "$MODDIR/system/framework/framework.jar" ] && [ ! -f "$MODDIR/.oat_masked_v2" ]; then
  find "$MODDIR/system" -type c 2>/dev/null | while IFS= read -r CFILE; do
    rm -f "$CFILE" 2>/dev/null
    : > "$CFILE"
    chmod 0644 "$CFILE" 2>/dev/null
  done
  whiteout_file() {
    SRC="$1"
    [ -e "$SRC" ] || [ -L "$SRC" ] || return 0
    case "$SRC" in
      /system/*) DST="$MODDIR$SRC" ;;
      /system_ext/*|/product/*) DST="$MODDIR/system$SRC" ;;
      *) return 0 ;;
    esac
    APP_DIR=$(dirname "$(dirname "$(dirname "$DST")")")
    [ -f "$APP_DIR/.replace" ] && return 0
    if [ -f "$DST" ] && [ ! -s "$DST" ] && [ ! -c "$DST" ]; then
      return 0
    fi
    mkdir -p "$(dirname "$DST")"
    rm -f "$DST" 2>/dev/null
    : > "$DST"
    chmod 0644 "$DST" 2>/dev/null
  }

  DEV_API=$(getprop ro.build.version.sdk 2>/dev/null)
  [ -z "$DEV_API" ] && DEV_API=33
  if [ "$DEV_API" -ge 33 ]; then
    for F in \
      /system/framework/boot-framework.vdex \
      /system/framework/arm64/boot-framework.vdex \
      /system/framework/arm/boot-framework.vdex \
      /system/framework/arm64/boot-*.art /system/framework/arm64/boot-*.oat \
      /system/framework/arm/boot-*.art /system/framework/arm/boot-*.oat; do
      whiteout_file "$F"
    done
  fi
  # A12_SAFE_ODEX_GATE: keep system app .odex intact on API <= 32
  for F in /system/framework/oat/*/*.odex /system/framework/oat/*/*.art /system_ext/framework/oat/*/*.odex /system_ext/framework/oat/*/*.art; do
    whiteout_file "$F"
  done
  if [ "$DEV_API" -ge 33 ]; then
    for F in \
      /system/priv-app/*/oat/*/*.odex /system/priv-app/*/oat/*/*.art \
      /system/app/*/oat/*/*.odex /system/app/*/oat/*/*.art \
      /system_ext/priv-app/*/oat/*/*.odex /system_ext/priv-app/*/oat/*/*.art \
      /system_ext/app/*/oat/*/*.odex /system_ext/app/*/oat/*/*.art \
      /product/framework/oat/*/*.odex /product/framework/oat/*/*.art \
      /product/priv-app/*/oat/*/*.odex /product/priv-app/*/oat/*/*.art \
      /product/app/*/oat/*/*.odex /product/app/*/oat/*/*.art \
      /system/operator/libs/oat/*/*.odex /system/operator/libs/oat/*/*.art; do
      whiteout_file "$F"
    done
  fi
  touch "$MODDIR/.oat_masked_v2"
fi

# Guard against HybridMount / Zygisk Next unmounting framework overlays out of zygote/apps.
# When framework.jar is patched, zygote compiles a new boot image in RAM; unmounting the module's
# overlays afterward exposes stock .odex files (gson.odex, org.apache.http.legacy.odex, KeyChain.odex)
# and causes instant SIGBUS/SIGSEGV crash loops in SystemUI, Settings, and GApps.
if [ -f "$MODDIR/system/framework/framework.jar" ]; then
  HM_CFG="/data/adb/hybrid-mount/config.toml"
  if [ -f "$HM_CFG" ] && grep -qE '^[[:space:]]*disable_umount[[:space:]]*=[[:space:]]*false' "$HM_CFG" 2>/dev/null; then
    sed -i 's/^[[:space:]]*disable_umount[[:space:]]*=[[:space:]]*false/disable_umount = true/' "$HM_CFG" 2>/dev/null
  fi
  for ZN_BIN in /data/adb/modules/zygisksu/bin/zygiskd /data/adb/modules/zygisksu/bin/zygiskd64 /data/adb/modules/zygisksu/bin/zygisk-ctl; do
    if [ -x "$ZN_BIN" ]; then
      "$ZN_BIN" enforce-denylist disabled >/dev/null 2>&1 || true
      break
    fi
  done
  if [ -f /data/adb/zygisksu/denylist_enforce ]; then
    printf '0' > /data/adb/zygisksu/denylist_enforce 2>/dev/null || true
  fi
fi

for LIBF in "$MODDIR/system/lib64/libnativespoof.so" "$MODDIR/system/lib/libnativespoof.so"; do
  [ -f "$LIBF" ] && chcon u:object_r:system_lib_file:s0 "$LIBF" 2>/dev/null || true
done

touch "$FLAG"
sync

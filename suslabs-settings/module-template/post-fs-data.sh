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

# Self-heal missing OverlayFS c 0 0 whiteouts (prevents SettingsProvider.odex SIGSEGV on odexed ROMs)
if [ -f "$MODDIR/system/framework/framework.jar" ] && [ ! -c "$MODDIR/system/priv-app/SettingsProvider/oat/arm64/SettingsProvider.odex" ]; then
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
    [ -c "$DST" ] && return 0
    mkdir -p "$(dirname "$DST")"
    rm -f "$DST" 2>/dev/null
    mknod "$DST" c 0 0 2>/dev/null || { : > "$DST"; chmod 0644 "$DST" 2>/dev/null; }
  }

  for F in \
    /system/framework/boot-framework.vdex \
    /system/framework/arm64/boot-framework.vdex \
    /system/framework/arm/boot-framework.vdex \
    /system/framework/arm64/boot-*.art /system/framework/arm64/boot-*.oat \
    /system/framework/arm/boot-*.art /system/framework/arm/boot-*.oat \
    /system/framework/oat/*/*.odex /system/framework/oat/*/*.art \
    /system/priv-app/*/oat/*/*.odex /system/priv-app/*/oat/*/*.art \
    /system/app/*/oat/*/*.odex /system/app/*/oat/*/*.art \
    /system_ext/framework/oat/*/*.odex /system_ext/framework/oat/*/*.art \
    /system_ext/priv-app/*/oat/*/*.odex /system_ext/priv-app/*/oat/*/*.art \
    /system_ext/app/*/oat/*/*.odex /system_ext/app/*/oat/*/*.art \
    /product/priv-app/*/oat/*/*.odex /product/priv-app/*/oat/*/*.art \
    /product/app/*/oat/*/*.odex /product/app/*/oat/*/*.art; do
    whiteout_file "$F"
  done
fi

touch "$FLAG"
sync

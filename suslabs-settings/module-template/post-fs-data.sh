#!/system/bin/sh
# Sus Labs Integrated Module — Bootloop Auto-Disable Guard (post-fs-data)
MODDIR=${0%/*}
FLAG="$MODDIR/.boot_in_progress"
LOG="$MODDIR/bootloop_guard.log"

if [ -f "$FLAG" ]; then
  touch "$MODDIR/disable"
  rm -f "$FLAG"
  echo "[$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo 'boot')] Previous boot failed. Module auto-disabled." >> "$LOG" 2>/dev/null
  rm -rf /data/dalvik-cache/*/*framework* /data/dalvik-cache/*/*services* /data/dalvik-cache/*/*miui* /data/dalvik-cache/*/*Settings* /data/misc/apexdata/com.android.art/dalvik-cache/* /data/system/package_cache/* 2>/dev/null
  sync
  if [ -f "$MODDIR/disable" ]; then
    /system/bin/reboot 2>/dev/null || reboot 2>/dev/null
  fi
  exit 0
fi

touch "$FLAG"
sync

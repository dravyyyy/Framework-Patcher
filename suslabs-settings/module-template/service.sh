#!/system/bin/sh
# Sus Labs Integrated Module — Boot Completion Watchdog (service)
MODDIR=${0%/*}
FLAG="$MODDIR/.boot_in_progress"
LOG="$MODDIR/bootloop_guard.log"

(
  ELAPSED=0
  TIMEOUT=240
  LAST_ZYGOTE=""
  ZYGOTE_RESTARTS=0

  get_main_zygote() {
    PIDS=$(pidof zygote64 2>/dev/null)
    [ -z "$PIDS" ] && PIDS=$(pidof zygote 2>/dev/null)
    LOWEST=""
    for P in $PIDS; do
      if [ -r "/proc/$P/status" ]; then
        while IFS= read -r LINE; do
          case "$LINE" in
            PPid:*)
              PPID_VAL=${LINE#PPid:}
              PPID_VAL=$(echo "$PPID_VAL" | tr -d ' \t\r')
              if [ "$PPID_VAL" = "1" ]; then
                echo "$P"
                return 0
              fi
              break
              ;;
          esac
        done < "/proc/$P/status"
      fi
      if [ -z "$LOWEST" ] || [ "$P" -lt "$LOWEST" ] 2>/dev/null; then
        LOWEST="$P"
      fi
    done
    [ -n "$LOWEST" ] && echo "$LOWEST"
  }

  trigger_rescue() {
    REASON="$1"
    touch "$MODDIR/disable"
    rm -f "$FLAG"
    {
      echo "[$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo 'watchdog')] $REASON -> Auto-disabled."
      logcat -d -b crash -b main -b system 2>/dev/null | grep -E "FATAL EXCEPTION|AndroidRuntime|VerifyError|NoSuchMethodError|SystemServer|SusLabs|SIGSEGV" | tail -n 35
    } >> "$LOG" 2>/dev/null
    rm -rf /data/dalvik-cache/*/*framework* /data/dalvik-cache/*/*services* /data/dalvik-cache/*/*miui* /data/dalvik-cache/*/*Settings* /data/misc/apexdata/com.android.art/dalvik-cache/* /data/system/package_cache/* 2>/dev/null
    sync
    if [ -f "$MODDIR/disable" ]; then
      /system/bin/reboot 2>/dev/null || reboot 2>/dev/null
    fi
    exit 0
  }

  while [ "$(getprop sys.boot_completed 2>/dev/null)" != "1" ]; do
    CUR_ZYGOTE=$(get_main_zygote)
    if [ -n "$CUR_ZYGOTE" ]; then
      if [ -n "$LAST_ZYGOTE" ] && [ "$CUR_ZYGOTE" != "$LAST_ZYGOTE" ] && [ ! -d "/proc/$LAST_ZYGOTE" ]; then
        ZYGOTE_RESTARTS=$((ZYGOTE_RESTARTS + 1))
        if [ "$ZYGOTE_RESTARTS" -ge 4 ]; then
          trigger_rescue "Zygote crash-loop ($ZYGOTE_RESTARTS restarts)"
        fi
      fi
      LAST_ZYGOTE="$CUR_ZYGOTE"
    fi
    if [ "$ELAPSED" -ge "$TIMEOUT" ]; then
      trigger_rescue "Boot timed out after ${TIMEOUT}s"
    fi
    sleep 3
    ELAPSED=$((ELAPSED + 3))
  done

  BOOT_ZYGOTE=$(get_main_zygote)
  sleep 20
  if [ -n "$BOOT_ZYGOTE" ] && [ ! -d "/proc/$BOOT_ZYGOTE" ]; then
    sleep 3
    NOW_ZYGOTE=$(get_main_zygote)
    if [ ! -d "/proc/$BOOT_ZYGOTE" ] && [ "$NOW_ZYGOTE" != "$BOOT_ZYGOTE" ]; then
      trigger_rescue "Main Zygote died after boot_completed"
    fi
  fi

  if [ "$(getprop sys.boot_completed 2>/dev/null)" = "1" ]; then
    rm -f "$FLAG"
    sync
  fi
) >/dev/null 2>&1 &

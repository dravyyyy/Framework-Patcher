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
      logcat -d -b crash -b main -b system 2>/dev/null | grep -v "SystemServerTiming" | grep -E "FATAL EXCEPTION|AndroidRuntime|VerifyError|NoSuchMethodError|ExceptionInInitializer|LinkageError|SystemServer|SusLabs|RootHideUtils|SIGSEGV|Abort message" | tail -n 45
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

  # Boot-safe native property spoofing (RootHide + Stale Security Patch guard)
  RP_BIN=""
  for RP_CAND in /data/adb/ksu/bin/resetprop /data/adb/ap/bin/resetprop /data/adb/magisk/resetprop /sbin/resetprop "$(command -v resetprop 2>/dev/null)"; do
    if [ -n "$RP_CAND" ] && [ -x "$RP_CAND" ]; then
      RP_BIN="$RP_CAND"
      break
    fi
  done
  if [ -n "$RP_BIN" ] && [ "$(settings get global suslabs_roothide 2>/dev/null | tr -d '\r\n')" != "0" ]; then
    spoof_if_unsafe() {
      CUR_VAL=$(getprop "$1" 2>/dev/null)
      [ -n "$CUR_VAL" ] && [ "$CUR_VAL" != "$2" ] && "$RP_BIN" -n "$1" "$2" >/dev/null 2>&1
    }
    spoof_if_unsafe ro.boot.verifiedbootstate green
    spoof_if_unsafe ro.boot.vbmeta.device_state locked
    spoof_if_unsafe ro.boot.veritymode enforcing
    spoof_if_unsafe ro.boot.flash.locked 1
    spoof_if_unsafe ro.secureboot.lockstate locked
    spoof_if_unsafe ro.boot.lockstate locked
    spoof_if_unsafe ro.boot.warranty_bit 0
    spoof_if_unsafe ro.vendor.boot.warranty_bit 0
    spoof_if_unsafe ro.warranty_bit 0
    spoof_if_unsafe ro.debuggable 0
    spoof_if_unsafe ro.secure 1
    spoof_if_unsafe ro.adb.secure 1
    spoof_if_unsafe sys.oem_unlock_allowed 0
    spoof_if_unsafe ro.oem_unlock_supported 0
    spoof_if_unsafe ro.boot.oem_unlock_support 0
    spoof_if_unsafe ro.boot.veritymode.managed yes
    spoof_if_unsafe ro.boot.vbmeta.invalidate_on_error yes
    spoof_if_unsafe persist.service.adb.enable 0
    spoof_if_unsafe persist.service.debuggable 0
    for P_DEL in init.svc.magisk_pfs init.svc.magisk_service persist.magisk.hide; do
      [ -n "$(getprop "$P_DEL" 2>/dev/null)" ] && "$RP_BIN" -n --delete "$P_DEL" >/dev/null 2>&1
    done
    for P_TAG in ro.build.tags ro.system.build.tags ro.vendor.build.tags ro.product.build.tags ro.system_ext.build.tags ro.odm.build.tags; do
      CUR_T=$(getprop "$P_TAG" 2>/dev/null)
      case "$CUR_T" in
        *test-keys*|*dev-keys*) "$RP_BIN" -n "$P_TAG" release-keys >/dev/null 2>&1 ;;
      esac
    done
    for P_TYPE in ro.build.type ro.system.build.type ro.vendor.build.type ro.product.build.type ro.system_ext.build.type ro.odm.build.type; do
      CUR_TY=$(getprop "$P_TYPE" 2>/dev/null)
      case "$CUR_TY" in
        userdebug|eng) "$RP_BIN" -n "$P_TYPE" user >/dev/null 2>&1 ;;
      esac
    done
  fi

  # Independent boot-time security_patch sync (syncs any mismatched date, including 2026 ROMs)
  if [ -n "$RP_BIN" ] && [ "$(settings get global suslabs_pif_enabled 2>/dev/null | tr -d '\r\n')" != "0" ]; then
    PIF_SP=$(settings get global suslabs_pif_json 2>/dev/null | tr -d '\r\n' | sed -n 's/.*"SECURITY_PATCH"[ \t]*:[ \t]*"\([^"]*\)".*/\1/p')
    [ -z "$PIF_SP" ] && PIF_SP="2026-11-05"
    for P_SP in ro.build.version.security_patch ro.vendor.build.security_patch; do
      CUR_SP=$(getprop "$P_SP" 2>/dev/null | tr -d '\r\n')
      if [ -n "$CUR_SP" ] && [ "$CUR_SP" != "$PIF_SP" ]; then
        "$RP_BIN" -n "$P_SP" "$PIF_SP" >/dev/null 2>&1
      fi
    done
  fi

  # Automatic CN Notification Keep-Alive (Doze + AppOps + MILLET) when suslabs_cn_notif != 0
  if [ "$(settings get global suslabs_cn_notif 2>/dev/null)" != "0" ]; then
    for G_PKG in com.google.android.gms com.google.android.gsf com.android.vending; do
      dumpsys deviceidle whitelist "+$G_PKG" >/dev/null 2>&1
      cmd appops set "$G_PKG" RUN_IN_BACKGROUND allow >/dev/null 2>&1
      cmd appops set "$G_PKG" RUN_ANY_IN_BACKGROUND allow >/dev/null 2>&1
    done
    CUR_MILLET=$(settings get system MILLET_NO_RESTRICT_APP 2>/dev/null)
    [ "$CUR_MILLET" = "null" ] && CUR_MILLET=""
    NEW_MILLET="$CUR_MILLET"
    for G_PKG in com.google.android.gms com.google.android.gsf com.android.vending; do
      case ",$NEW_MILLET," in
        *",$G_PKG,"*) ;;
        *) NEW_MILLET="${NEW_MILLET:+$NEW_MILLET,}$G_PKG" ;;
      esac
    done
    [ "$NEW_MILLET" != "$CUR_MILLET" ] && settings put system MILLET_NO_RESTRICT_APP "$NEW_MILLET" >/dev/null 2>&1
    am broadcast -a com.google.android.intent.action.GCM_RECONNECT -p com.google.android.gms >/dev/null 2>&1
  fi
) >/dev/null 2>&1 &

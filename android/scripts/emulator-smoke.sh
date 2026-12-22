#!/usr/bin/env bash
set -euo pipefail

adb install -r android/app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n com.daegu.curator/.MainActivity

for attempt in $(seq 1 30); do
  adb shell uiautomator dump /sdcard/window.xml >/dev/null 2>&1 || true
  if adb shell cat /sdcard/window.xml 2>/dev/null | grep -q '글감 추가'; then
    adb shell screencap -p /sdcard/columnist-smoke.png
    adb pull /sdcard/columnist-smoke.png android/emulator-screenshot.png >/dev/null
    echo 'WebView rendered the dynamic add-material action.'
    exit 0
  fi
  sleep 2
done

adb logcat -d -s AndroidRuntime:E chromium:E | tail -100
echo 'App did not render the dynamic add-material action.' >&2
exit 1

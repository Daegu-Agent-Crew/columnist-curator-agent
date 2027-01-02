#!/usr/bin/env bash
set -euo pipefail

adb install -r android/app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n com.daegu.curator/.MainActivity

for attempt in $(seq 1 30); do
  if [ "$attempt" -eq 11 ]; then
    echo 'WebView was blank after cold emulator boot; relaunching activity once.'
    adb shell am force-stop com.daegu.curator
    adb shell am start -n com.daegu.curator/.MainActivity
  fi
  adb shell uiautomator dump /sdcard/window.xml >/dev/null 2>&1 || true
  if adb shell cat /sdcard/window.xml 2>/dev/null | grep -q '글감 추가'; then
    # 접근성 트리에 텍스트가 나타난 직후에는 WebView 합성이 아직 흰 화면일 수 있다.
    sleep 3
    adb shell screencap -p /sdcard/columnist-smoke.png
    adb pull /sdcard/columnist-smoke.png android/emulator-screenshot.png >/dev/null
    echo 'WebView rendered the dynamic add-material action.'
    exit 0
  fi
  sleep 2
done

adb shell screencap -p /sdcard/columnist-smoke.png || true
adb pull /sdcard/columnist-smoke.png android/emulator-screenshot.png >/dev/null || true
adb shell cat /sdcard/window.xml | tail -c 12000 || true
adb shell dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity|com.daegu.curator' | head -20 || true
adb logcat -d -s CCAWebView:I '*:S' | tail -80 || true
adb logcat -d | grep -E 'AndroidRuntime|FATAL EXCEPTION|chromium|cr_.*(ERROR|Error)|com.daegu.curator' | tail -100 || true
echo 'App did not render the dynamic add-material action.' >&2
exit 1

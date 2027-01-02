#!/usr/bin/env bash
# Android SDK 없이 순수 JVM Kotlin 클래스(net/·bridge/·PublishService 등)만 컴파일·단위 테스트한다.
# Robolectric(SqliteStore 등)·APK 빌드는 CI(gradle testDebugUnitTest assembleDebug)가 맡는다.
# 필요: kotlinc, java, 그리고 JARS 디렉터리의 json-20240303.jar · junit-4.13.2.jar · hamcrest-core-1.3.jar
# 선택: JARS/android-all-14.jar(org.robolectric:android-all:14-robolectric-10818077)가 있으면
#       android.* 를 쓰는 파일까지 모든 main 소스를 Android 14 API 로 컴파일 검사만 한다(실행은 하지 않음).
set -euo pipefail
cd "$(dirname "$0")/.."
JARS="${JARS:-$HOME/.cache/cca-jars}"
OUT="${OUT:-${TMPDIR:-/tmp}/cca-jvm-unit}"
CP="$JARS/json-20240303.jar:$JARS/junit-4.13.2.jar:$JARS/hamcrest-core-1.3.jar"
MAIN=app/src/main/java/com/daegu/curator
TEST=app/src/test/java/com/daegu/curator

# android.* 를 import 하지 않는 파일만 고른다.
mapfile -t main_src < <(grep -L "import android" "$MAIN"/*.kt "$MAIN"/*/*.kt)
mapfile -t test_src < <(grep -L "import android\|robolectric" "$TEST"/*.kt "$TEST"/*/*.kt)

rm -rf "$OUT" && mkdir -p "$OUT"
# 컴파일러 종료 코드를 그대로 본다(출력 거르기가 실패를 가리지 않게).
compile() {
  local log rc=0
  log=$(kotlinc -nowarn "$@" 2>&1) || rc=$?
  printf '%s\n' "$log" | grep -v "kotlin-stdlib\|jansi\|UnsatisfiedLinkError\|^java\.lang\.\|^\s*at " | sed '/^$/d' || true
  if [ "$rc" -ne 0 ] || printf '%s' "$log" | grep -q "error:"; then return 1; fi
}
compile -cp "$CP" -d "$OUT" "${main_src[@]}" "${test_src[@]}" || { echo "컴파일 실패"; exit 1; }

if [ -f "$JARS/android-all-14.jar" ]; then
  rm -rf "$OUT-android" && mkdir -p "$OUT-android"
  mapfile -t all_main < <(find app/src/main/java -name '*.kt')
  compile -cp "$JARS/android-all-14.jar" -d "$OUT-android" "${all_main[@]}" || { echo "Android API 컴파일 검사 실패"; exit 1; }
  echo "Android API 컴파일 검사 통과(main 전체)"
fi

classes=$(cd "$OUT" && find . -name '*Test.class' ! -name '*$*' | sed 's|^\./||; s|\.class$||; s|/|.|g' | sort)
KLIB="$(dirname "$(readlink -f "$(command -v kotlinc)")")/../lib"
java -cp "$OUT:$CP:$KLIB/kotlin-stdlib.jar" org.junit.runner.JUnitCore $classes

# 칼럼니스트 데스크 — 안드로이드 단독 앱

Kotlin + WebView + SQLite로 만든 기기 단독 앱입니다. 원본 미니앱의 핵심 흐름을 옮겼지만 완전 동일은 아닙니다. 설계·보안·빌드는 [docs/android.md](../docs/android.md), 항목별 대조와 남은 차이는 [docs/android-parity.md](../docs/android-parity.md)에 있습니다.

```bash
node --test app/src/test/js/*.test.js        # 웹 핵심 규칙·흐름
bash scripts/jvm-unit.sh                       # SDK 없이 순수 JVM Kotlin 테스트 + Android API 컴파일 검사
PW_DIR=<playwright-core> node scripts/web-e2e.mjs <캡처 폴더>   # 실브라우저 흐름(가짜 브리지)
gradle testDebugUnitTest assembleDebug        # Kotlin 테스트 + 디버그 APK
```

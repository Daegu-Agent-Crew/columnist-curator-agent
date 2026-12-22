# 칼럼니스트 데스크 — 안드로이드 단독 앱

Kotlin + WebView + SQLite로 만든 기기 단독 MVP입니다. 설계, 데스크톱과의 기능 차이, 보안, 빌드 방법은 [docs/android.md](../docs/android.md)에 있습니다.

```bash
node --test app/src/test/js/*.test.js        # 웹 핵심 규칙·흐름
gradle testDebugUnitTest assembleDebug        # Kotlin 테스트 + 디버그 APK
```

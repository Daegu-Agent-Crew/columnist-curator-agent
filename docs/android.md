# 안드로이드 단독 앱 (원본 mini_app 근접 이식 진행 중)

휴대폰 한 대만으로 글감 추가 → 코드 게이트 → Gemini 분석 → 방향 채택 → 초안 → 다시 쓰기·복원 → GitHub Pages 발행까지 이어지는 디버그 APK입니다. Termux도, 원격 서버도 쓰지 않습니다. 데스크톱 미니앱(`mini_app/`)과 Deep Agents 파이프라인은 그대로 두고, 기기용으로 다시 구현 중입니다. [원본 근접 이식 지시서](superpowers/plans/2026-12-22-android-miniapp-parity.md)에 수용 기준과 남은 범위를 기록했습니다.

## 설계 결정

- **Chaquopy(Python 내장) 대신 네이티브 Kotlin + WebView.** 현재 Deep Agents 스택은 `pydantic-core`·`ormsgpack` 같은 네이티브 확장에 의존하고, 이 패키지들은 Chaquopy용 안드로이드 휠로 패키징되지 않습니다. 그래서 `docs/superpowers/plans/2026-12-22-android-standalone.md`의 "Chaquopy + Flask" 안을 따르지 않았습니다.
- **화면은 번들 안 HTML/JS(WebView), 저장·네트워크는 Kotlin.** 규칙(게이트·프롬프트·검증·발행 파일)은 `core.js` 하나에 두고 Node 테스트로 검사합니다. 키·PAT·외부 요청은 Kotlin만 다룹니다.
- **런타임 의존성 없음.** 플랫폼 WebView·SQLite·`HttpURLConnection`·`org.json`만 씁니다.

```
android/app/src/main/
├─ assets/web/
│  ├─ core.js       편집 규칙(순수 함수) — 린터·게이트·분석 검증·주장 대조·프롬프트·발행 파일
│  ├─ workflow.js   흐름 순서 — 추가→게이트→분석→결정→초안→다시 쓰기·복원→발행
│  ├─ bridge.js     Kotlin 브리지를 Promise 로 감쌈
│  ├─ app.js        화면(글감·초안·발행·설정)
│  └─ index.html · style.css
└─ java/com/daegu/curator/
   ├─ MainActivity.kt      WebView(번들 화면만, 외부 링크는 브라우저로)
   ├─ AppServices.kt       브리지 메서드 표
   ├─ PublishService.kt    발행 지문 중복 차단·동시 발행 차단·성공 후에만 기록
   ├─ bridge/              BridgeRouter(안전한 오류 봉투) · JsBridge(백그라운드 실행)
   ├─ data/                SqliteStore(글감·초안 버전·발행 원장·설정) · SecretStore(키·PAT)
   └─ net/                 UrlGuard · HtmlText · PageFetcher · GeminiClient · GitHubClient
```

## 데스크톱과의 기능 비교

| 기능 | 안드로이드 | 비고 |
|---|---|---|
| URL·본문으로 글감 추가 | 지원 | 공개 주소만 허용, 리다이렉트마다 재검사, HTML 본문 추출, 최대 120,000자 |
| 코드 하드 게이트 | 일부 | 실증(수치·시기·기관)·클리셰·금지 구문·대비 구문은 `src/gates/linter.py`·`pre_filter.py`와 같은 규칙. 중복은 URL·원문 해시만 봄 |
| 기발행 글과 논점 중복 | 일부 | 문자 n-gram 유사도(`similarity.py`)는 없음. 발행 목록을 분석 프롬프트에 넣어 모델이 `SILENT_DUPLICATE`를 판단 |
| AI 분석 | 일부 | Gemini REST 한 번 호출에 수집한 원문 전체를 넣음. Deep Agents의 구간별 도구 읽기·전체 구간 읽기 검증·실행 기록(trace) 내려받기는 없음 |
| 분석 결과 검증 | 지원 | 판정·요약 필수, 각도 3개 보정, 주장별 근거 구절 원문 대조와 수치 불일치 표시(`check_claim_sources` 이식) |
| 보류·제외·되돌리기 | 지원 | 제외 사유 기록. 같은 각도 반복 거절을 편집 지침으로 승격하는 학습은 없음 |
| 방향 채택·내 방향 쓰기 → 초안 | 지원 | 데스크톱 `DRAFT_RULES`와 같은 규칙. 초안 뒤 금지 구문·과장·대비 구문 검사 메모 |
| 다시 쓰기·버전 복원 | 지원 | 덮어쓰지 않고 새 버전을 덧붙임. 복원도 새 버전 |
| 유머 등 스타일 별도 검토·보완 | 미지원 | |
| 평가 루브릭(가중치·항목 선택) | 미지원 | 프리셋 값(독자층·톤·금지 구문·각도 스타일·실증 요구·지침)만 설정 |
| AI와 자료 보강 대화 | 미지원 | |
| 출처·인용 토글 | 지원 | 원문과 일치하는 짧은 인용만 별도 보관하고, 표시 설정은 초안별로 저장. 화면·복사·발행 및 재발행 지문에 적용 |
| RSS·GitHub 출처 수집, YouTube 자막, GeekNews 원문 따라가기 | 미지원 | 본문 붙여넣기로 대신 |
| GitHub Pages 발행 | 지원 | 사용자가 확인란을 체크하고 누를 때만. PAT로 Contents API에 md·html·index.json·index.html 커밋. 같은 버전 재발행 차단, 바뀌면 "변경 내용 발행" |
| 로컬 git push 발행 | 미지원 | 기기에 git 없음 |
| 발행 기록 검색 | 지원 | 제목 검색 |
| 백업 | 지원 | JSON 내보내기(키·PAT 제외). 가져오기는 없음 |
| 진행 중 작업 취소 | 미지원 | 앱 재시작 시 진행 중 모델 호출은 사라지고 완료된 저장분만 남음 |

## 보안

- Gemini 키는 `x-goog-api-key` 헤더로만 보내고 URL·오류 메시지·SQLite·백업에 넣지 않습니다. 오류는 HTTP 상태와 시도한 모델만 알립니다.
- PAT는 `Authorization` 헤더로만 보냅니다. 발행할 때 입력하며, "기억"을 고르고 발행에 성공한 경우에만 기기에 저장합니다.
- 키·PAT는 앱 전용 SharedPreferences에 두고 JS에는 저장 여부만 알립니다. 백업·기기 이전 대상에서 빼며 저장소 암호화는 하지 않습니다(루팅 기기에서는 읽힐 수 있음).
- WebView는 `file:///android_asset/web/`만 띄웁니다. 다른 주소로 이동하면 외부 브라우저로 넘겨, 원격 페이지가 JS 브리지를 쓰지 못하게 합니다. CSP로 외부 스크립트·연결을 막습니다.
- 글감 URL은 http/https만, 내부·사설·루프백·링크 로컬·CGNAT 주소는 거부합니다. 검사 뒤 연결할 때 DNS를 다시 풀기 때문에 DNS 리바인딩까지 막지는 못합니다(데스크톱과 같은 한계).
- 발행 파일은 `docs/posts/` 아래만 허용하고 경로 이탈(`..`)을 거부합니다.
- 평문 http는 글감 URL 읽기에만 쓰도록 허용했고, `googleapis.com`·`github.com`은 https만 허용합니다.

## 빌드·테스트

```bash
# 웹 핵심 규칙·흐름 (Node 20+)
cd android && node --test app/src/test/js/*.test.js

# Kotlin 단위 테스트와 디버그 APK (JDK 17, Android SDK 34, Gradle 8.9)
cd android && gradle testDebugUnitTest assembleDebug
# 산출물: android/app/build/outputs/apk/debug/app-debug.apk
```

Gradle 래퍼 바이너리는 커밋하지 않았습니다. 로컬에서 필요하면 `gradle wrapper --gradle-version 8.9`로 만듭니다. CI는 `.github/workflows/android.yml`(Node 테스트 → Kotlin 단위 테스트 → `assembleDebug` → APK 아티팩트 업로드)입니다.

| 테스트 | 범위 |
|---|---|
| `app/src/test/js/gate.test.js` | 린터·게이트·해시(Node crypto 대조) |
| `app/src/test/js/analysis.test.js` | 모델 JSON 파싱·분석 검증·주장 근거 대조 |
| `app/src/test/js/prompt.test.js` | 분석·초안·다시 쓰기 프롬프트, 초안 정리·검사 |
| `app/src/test/js/publish.test.js` | slug·마크다운 렌더·발행 파일·목록 병합·발행 지문 |
| `app/src/test/js/workflow.test.js` | 가짜 브리지로 전체 편집 흐름 |
| `UrlGuardTest` · `HtmlTextTest` · `PageFetcherTest` | 내부 주소 차단·본문 추출·리다이렉트 재검사 |
| `GeminiClientTest` · `GitHubClientTest` | 키·PAT 헤더 전송, 모델 폴백, 오류 메시지 누출 방지 |
| `PublishServiceTest` · `BridgeRouterTest` | 중복·동시 발행 차단, 실패 시 미기록, 안전한 오류 봉투 |
| `SqliteStoreTest` (Robolectric) | 글감 저장, 초안 버전 덧붙이기, 발행 원장, 비밀 키 저장 차단, 백업 |

## 검증 상태

- 2026-12-22 원본 화면에 맞춰 데스크 상단 현황, 글감·초안·발행 탭, 설정 별도 화면, 상태 필터, 20개 페이지, 상세 화면을 다시 구현했습니다. 추가로 초안 출처·짧은 인용의 분리 저장과 표시 토글을 구현했습니다.
- 로컬에서 `node --test app/src/test/js/*.test.js` **93건 통과**. Kotlin 단위 테스트·디버그 APK 빌드·에뮬레이터 기동 검사는 CI에서 다시 확인해야 합니다. 기존 [에뮬레이터 캡처](images/android-mvp-smoke.png)는 변경 전 MVP 화면이므로 현재 화면의 증거로 쓰지 않습니다.
- 에뮬레이터 첫 기동이 간헐적으로 흰 화면이 되는 CI 사례가 있어, 스모크 검사에서 한 번 재기동하도록 했습니다. 같은 화면 변경을 검사한 CI 2건이 통과했고 2건이 실패했습니다. 실제 기기에서의 재현 여부는 확인하지 못했습니다.
- 실제 Gemini·GitHub 호출은 테스트하지 않습니다(가짜 전송만 사용).

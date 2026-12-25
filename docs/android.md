# 안드로이드 단독 앱 (원본 mini_app 근접 이식 진행 중)

휴대폰 한 대만으로 글감 추가·출처 수집 → 코드 게이트 → 전체 원문 구간 분석(진행·취소·실행 기록) → 방향 채택 → 초안(평가 기준표·스타일 검토) → 다시 쓰기·복원 → AI와 자료 보강 → GitHub Pages 발행까지 이어지는 디버그 APK입니다. Termux도, 원격 서버도 쓰지 않습니다. 데스크톱 미니앱(`mini_app/`)과 Deep Agents 파이프라인은 그대로 두고, 기기용으로 다시 구현 중입니다. [원본 근접 이식 지시서](superpowers/plans/2026-12-22-android-miniapp-parity.md)에 수용 기준을, [기능 대조표](android-parity.md)에 항목별 원본 위치·Android 위치·검증 근거와 남은 차이를 기록했습니다.

## 설계 결정

- **Chaquopy(Python 내장) 대신 네이티브 Kotlin + WebView.** 현재 Deep Agents 스택은 `pydantic-core`·`ormsgpack` 같은 네이티브 확장에 의존하고, 이 패키지들은 Chaquopy용 안드로이드 휠로 패키징되지 않습니다. 그래서 `docs/superpowers/plans/2026-12-22-android-standalone.md`의 "Chaquopy + Flask" 안을 따르지 않았습니다.
- **화면은 번들 안 HTML/JS(WebView), 저장·네트워크는 Kotlin.** 규칙(게이트·프롬프트·검증·발행 파일)은 `core.js` 하나에 두고 Node 테스트로 검사합니다. 키·PAT·외부 요청은 Kotlin만 다룹니다.
- **런타임 의존성 없음.** 플랫폼 WebView·SQLite·`HttpURLConnection`·`org.json`만 씁니다.

```
android/app/src/main/
├─ assets/web/
│  ├─ core.js       편집 규칙(순수 함수) — 린터·게이트·주장 대조·초안/다시 쓰기 프롬프트·발행 파일
│  ├─ rubric.js     평가 기준표(원본 RUBRIC_JSON)·작성 스타일·스타일 검토 검증·규칙 채점
│  ├─ materials.js  전체 원문 구간 분석·결과 검증·결정 스냅숏·자료 보강·출처 수집 규칙
│  ├─ workflow.js   흐름 순서 — 추가·수집→게이트→분석 작업→결정→초안→다시 쓰기·복원→보강→발행
│  ├─ panels.js     화면 조각 — 분석 진행·분석 결과·보강 대화·초안 평가·평가 기준표·출처
│  ├─ bridge.js     Kotlin 브리지를 Promise 로 감쌈
│  ├─ app.js        화면(글감·초안·발행·설정)
│  └─ index.html · style.css
└─ java/com/daegu/curator/
   ├─ MainActivity.kt      WebView(번들 화면만, 외부 링크는 브라우저로)
   ├─ AppServices.kt       브리지 메서드 표
   ├─ PublishService.kt    발행 지문 중복 차단·동시 발행 차단·성공 후에만 기록
   ├─ bridge/              BridgeRouter(안전한 오류 봉투) · JsBridge(백그라운드 실행)
   ├─ data/                SqliteStore(글감·초안 버전·발행 원장·설정) · SecretStore(키·PAT)
   └─ net/                 UrlGuard · HtmlText · PageFetcher · MediaFetcher(YouTube·GeekNews·Threads) · FeedFetcher(RSS·GitHub) · GeminiClient · GitHubClient
```

## 데스크톱과의 기능 비교

항목별 근거는 [기능 대조표](android-parity.md)에 있습니다. 요약:

| 기능 | 안드로이드 | 비고 |
|---|---|---|
| URL·본문으로 글감 추가 | 지원 | 공개 주소만, 리다이렉트마다 재검사, 로그인 벽·차단은 우회하지 않고 붙여넣기 안내 |
| YouTube 자막·GeekNews 원문 따라가기·Threads | 지원 | 공개 자막 → (키가 있으면) Gemini 영상 입력 1회 → 단계별 진단과 붙여넣기. GeekNews는 제목의 외부 원문 하나만 따라가고 막히면 요약만 표시 |
| RSS·Atom·목록 페이지·GitHub 출처 `지금 가져오기` | 지원 | 수집만 하고 AI 분석은 글감에서 `수집 자료 분석`. 중복 표시·기존 글감 이동. 예약 수집은 없음 |
| 코드 하드 게이트 | 지원 | 실증 요구는 평가 기준표의 선별 트랙에서 결정(원본 selection_config) |
| 기발행 글과 논점 중복 | 일부 | n-gram 유사도(`similarity.py`)는 없음. 최근 발행 20개를 분석 문맥에 넣고 모델의 중복 판정을 원장 id로 검증 |
| 전체 원문 분석 | 지원(대체 엔진) | 6,000자 구간을 빠짐없이 읽고 구간 요약이 모두 모여야 결과 인정. 진행 표시·취소·실행 기록 JSON 내려받기. **Deep Agents 그래프가 아니라 코드가 구간을 순서대로 넘기는 방식** |
| 분석 결과 검증 | 지원 | 인용 원문 위치·수치 불일치·선별 기준 일치·허용 방향·중복 id 검사, 보류 자료도 요약·재료 표시 |
| 보류·제외·되돌리기·반복 거절 학습 | 지원 | 같은 각도 보류 2회·앞으로 빼기 1회면 편집 지침으로 승격하고 허용 방향에서 제외 |
| 방향 채택·내 방향 쓰기 → 초안 | 지원 | 임의 선별(침묵 글감 강제 채택)은 없음 |
| 평가 기준표(장르·선별/작성 용도·항목 프롬프트·전체 지침) | 지원 | 원본 RUBRIC_JSON 그대로(테스트가 대조) |
| 유머 등 스타일 별도 검토·보완 | 지원 | 별도 AI 검토 → 최대 1회 보완, 나아질 때만 채택 |
| AI와 자료 보강 대화 | 지원 | 후보 저장·자료에 추가·반영 해제·삭제·초안에 반영, 상한과 충돌 보호 |
| 다시 쓰기·버전 복원 | 지원 | 새 버전으로 덧붙임, 작성 중 다른 버전이 생기면 거절 |
| 출처·인용 토글 | 지원 | |
| GitHub Pages 발행 | 지원 | 사용자가 확인란을 체크하고 누를 때만 |
| 원문 교체 → 이전 승인 무효화 | 미지원 | `원문 바뀜` 필터만 있음 |
| 로컬 git push 발행 | 미지원 | 기기에 git 없음 |
| 발행 기록 검색 | 일부 | 제목만(원본은 본문 요약 포함) |
| 백업 | 일부 | JSON 내보내기(대화·실행 기록 포함, 키·PAT 제외). 가져오기 없음 |
| 진행 중 작업 복구 | 원본과 같음 | 앱 재시작 시 진행 중 분석은 사라지고 완료된 저장분만 남음 |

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

# Android SDK 없이: 순수 JVM Kotlin 테스트 + main 전체 Android API 컴파일 검사(kotlinc·java·jar 필요)
bash scripts/jvm-unit.sh

# 번들 화면 실브라우저 흐름 검사(CDP 브라우저 필요, 가짜 브리지)
PW_DIR=<playwright-core 폴더> node scripts/web-e2e.mjs <캡처 폴더>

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
| `app/src/test/js/rubric.test.js` | 원본 RUBRIC_JSON·STYLE_WRITING 대조, 가중치·프롬프트·스타일 검토·규칙 채점 |
| `app/src/test/js/materials.test.js` | 구간 나누기·인용 위치·결과 검증·반복 거절 승격·보강 상한·수집 중복 |
| `app/src/test/js/pipeline.test.js` | 분석 작업(전체 구간·취소·충돌·차단), 스타일 보완, 보강 대화·반영, 수집, 붙여넣기 폴백 |
| `app/src/test/js/panels.test.js` · `bridge-contract.test.js` | 화면 조각, 웹이 부르는 브리지 메서드가 `AppServices.kt`에 모두 있는지 |
| `MediaFetcherTest` · `FeedFetcherTest` | YouTube 자막·영상 입력·진단, GeekNews 원문 따라가기, RSS·Atom·GitHub·XXE 거부 |
| `AppServicesTest` (Robolectric) | 실제 브리지 표로 문서 버전 충돌·내부 주소 차단·백업/공유에 비밀 없음 |
| `UrlGuardTest` · `HtmlTextTest` · `PageFetcherTest` | 내부 주소 차단·본문 추출·리다이렉트 재검사 |
| `GeminiClientTest` · `GitHubClientTest` | 키·PAT 헤더 전송, 모델 폴백, 오류 메시지 누출 방지 |
| `PublishServiceTest` · `BridgeRouterTest` | 중복·동시 발행 차단, 실패 시 미기록, 안전한 오류 봉투 |
| `SqliteStoreTest` (Robolectric) | 글감 저장, 초안 버전 덧붙이기, 발행 원장, 비밀 키 저장 차단, 백업 |

## 검증 상태

- 2026-12-22 원본 근접 이식 2차: 전체 원문 구간 분석(진행·취소·실행 기록), 평가 기준표·스타일 검토, 자료 보강 대화, 출처 수집, YouTube·GeekNews·Threads 수집, 반복 거절 학습, 충돌 보호를 추가했습니다.
- 로컬: Node 테스트 **161건 통과**, 순수 JVM Kotlin **60건 통과**, main 전체 Android 14 API 컴파일 검사 통과, 번들 화면 실브라우저 흐름 **29개 검사 통과**(390×844, 밝음·어두움, 가짜 브리지).
- 로컬에서 실행하지 못한 것: Robolectric 테스트(컴파일 검사만), Gradle 빌드·디버그 APK, 에뮬레이터 기동. CI에서 확인해야 합니다. 기존 [에뮬레이터 캡처](images/android-mvp-smoke.png)는 MVP 화면이라 현재 화면의 증거가 아닙니다.
- 에뮬레이터 첫 기동이 간헐적으로 흰 화면이 되는 CI 사례가 있어 스모크 검사에서 한 번 재기동합니다. 실제 기기 재현 여부는 확인하지 못했습니다.
- 실제 Gemini·GitHub·외부 사이트 호출은 테스트하지 않습니다(가짜 전송만 사용).

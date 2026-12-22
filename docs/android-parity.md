# Android ↔ mini_app 기능 대조표

결론: 원본 미니앱의 핵심 흐름(글감 추가·수집 → 전체 원문 구간 분석 → 방향 채택 → 초안·다시 쓰기·복원 → 자료 보강 → 발행)은 Android 단독 앱에서 동작합니다. 다만 **완전 동일은 아닙니다.** Deep Agents 그래프 자체, 예약 수집, 직접 고르기의 AI 보강 등은 아래 「남은 차이」에 적었습니다.

- 기준: `origin/main` @ ef4d416(2026-12-22 확인, 이 브랜치 이후 상류 변경 없음). 원본 경로는 저장소 루트 기준.
- Android 경로 약어: `web/` = `android/app/src/main/assets/web/`, `kt/` = `android/app/src/main/java/com/daegu/curator/`, `js-test/` = `android/app/src/test/js/`, `kt-test/` = `android/app/src/test/java/com/daegu/curator/`.

## 검증 등급

| 표기 | 뜻 |
|---|---|
| **N** | Node 단위·흐름 테스트(`node --test app/src/test/js/*.test.js`, 가짜 브리지) — 로컬 실행 |
| **J** | 순수 JVM Kotlin 테스트(`scripts/jvm-unit.sh`, 가짜 HTTP) — 로컬 실행 |
| **R** | Robolectric 테스트(`SqliteStoreTest`·`AppServicesTest`) — 로컬은 컴파일 검사만, 실행은 CI |
| **G** | 원본 Python 대조(`scripts/similarity-golden.py`가 `mini_app/app.py` 함수를 그대로 실행해 만든 기대값과 JS 결과를 완전 일치로 비교) |
| **L2** | 실브라우저 조작(`scripts/web-e2e.mjs`, 번들 화면 + 가짜 브리지, 390×844, 밝음·어두움) — 로컬 실행 |
| **CI** | GitHub Actions `android.yml`의 Gradle 테스트·APK 빌드·에뮬레이터 기동 — 이 작업에서는 아직 실행 안 함 |

에뮬레이터·실기기에서 사람이 직접 조작한 검증은 이번 작업에 없습니다.

## 화면

| 기능 | 원본 위치 | Android 위치 | 검증 | 상태 |
|---|---|---|---|---|
| 데스크 상단 현황(분석할 글감·발행 대기·발행한 글, 누르면 이동) | `mini_app/index.html` data-stat | `web/desk.js` navigate·`web/app.js` renderSummary | N(desk), L2 | 구현 |
| 글감/초안/발행 탭, 설정 별도 화면, 상세 별도 화면 | `index.html` #view-desk·#view-detail | `web/index.html`·`web/desk.js` | N, L2 | 구현 |
| 상태 필터·20개 페이지·필터 변경 시 1쪽·항목이 있는 쪽 열기 | `index.html` FILTERS·pageItems | `web/desk.js` | N(desk) | 구현 |
| 한국 시간 표기 | `index.html` kst | `web/desk.js` kstStamp | N | 구현 |
| 밝음/어두움 모드·모바일 | `index.html` <style> | `web/style.css`(같은 토큰) | L2(어두움 배경 rgb(20,22,32) 확인·캡처) | 구현 |
| `＋ 글감 추가` 접기·펼치기, 입력 유지 | `index.html` | `web/app.js` quickToggle | L2 | 구현 |
| 한 줄 입력 Enter 실행, 한글 조합 중(isComposing·keyCode 229)·본문 칸 Enter 미실행 | `index.html` keydown | `web/app.js` keydown(글감·검색·다시 쓰기·보강·출처 입력) | L2(조합 중 Enter 미제출 확인) | 구현 |
| 수집 실패 시 본문 붙여넣기 칸 열기 | `index.html` needs_paste | `web/app.js` add → `NeedsPasteError` | N(pipeline), L2(YouTube 무자막) | 구현 |

## 글감·수집

| 기능 | 원본 위치 | Android 위치 | 검증 | 상태 |
|---|---|---|---|---|
| URL·본문으로 추가, 공개 주소만(리다이렉트마다 재검사) | `app.py` validate_public_url·_safe_requests_get | `kt/net/UrlGuard.kt`·`PageFetcher.get` | J(UrlGuard·PageFetcher·MediaFetcher), R(AppServices 내부 주소 차단) | 구현 |
| 로그인 벽·401/403/429/451 → 우회 없이 붙여넣기 안내 | `app.py` _fetch_media LOGIN_MARKERS | `kt/net/MediaFetcher.kt` web | J | 구현 |
| 짧은 본문(JS 렌더링) → 설명 대체 + 안내 | `app.py` _fetch_media | `MediaFetcher.web` | J | 구현 |
| Threads 본문·'더 보기' 잘림 표시 | `app.py` _fetch_threads | `MediaFetcher.threads` | J | 구현 |
| YouTube 공개 자막(ko→en, json3/XML) | `app.py` _fetch_youtube | `MediaFetcher.youtube`·`captionText` | J | 구현 |
| YouTube 자막 없음 → (키 있으면) Gemini 공식 영상 입력 1회 → 단계별 진단 + 붙여넣기 | `app.py` gemini_video_transcript·_yt_diag_note | `MediaFetcher.youtube`·`kt/net/GeminiClient.videoTranscript` | J(키는 헤더만·결과에 키 없음), L2(붙여넣기 칸) | 구현 — `youtube-transcript-api`·yt-dlp 경로는 없음 |
| GeekNews 상세 요약 → 제목의 외부 원문 하나만 따라가기, 막히면 요약 + 한계 표시 | `src/ingest/geeknews.py` | `MediaFetcher.geekNews`·`topicContents` | J(원문 성공·차단), N(토픽 주소 중복 판정), L2(토픽 주소·원문 URL 표시) | 구현 |
| URL·원문 해시 중복 → 기존 글감 열기 | `app.py` phase1_gate | `web/workflow.js` addMaterial·`core.preFilter` | N | 구현 |
| 코드 하드 게이트(실증·클리셰·금지 구문·대비 구문) | `src/gates/linter.py`·`pre_filter.py` | `web/core.js` | N(gate) | 구현 |
| 실증 요구를 평가 기준표 선별 트랙에서 결정 | `app.py` selection_config | `web/materials.js` effectiveSettings | N(workflow) | 구현 |
| RSS/Atom/목록 페이지/GitHub 이슈 출처 `지금 가져오기`(수집만, AI 분석 없음) | `app.py` /api/sources·`src/ingest/sources.py` | `kt/net/FeedFetcher.kt`·`web/workflow.js` collectNow·설정 화면 | J(RSS·Atom·XXE 거부·GitHub·오류), N(신규·중복·요약만·재수집), R(브리지), L2(신규 1건·수집 글감 열기) | 구현 |
| 출처 켜기·끄기, 출처 추가·삭제 | `sources.py` set_enabled | `workflow.js` toggleSource·addSource·removeSource | N | 구현(원본은 켜기·끄기만, yaml 직접 편집) |
| 마지막 수집 결과·중복이 있는 글감으로 이동 | `app.py` sources_view | `web/panels.js` sourcesHtml | N(panels), L2 | 구현 |
| 수집 글감 `수집 자료 분석` 버튼 | `index.html` UNJUDGED | `web/app.js` renderDetail | L2 | 구현 |
| 보류·앞으로 빼기·되돌리기(마지막 결정 취소) | `app.py` api_decide·compute_snapshot | `workflow.js` decide·`materials.js` computeSnapshot·liveDecisions·statusFromDecisions | N | 구현 — 되돌릴 결정이 없으면 거절(원본 nothing_to_undo) |
| 원문 교체 → 이전 채택 무효화: 상세 `원문 바꾸기`에 새 본문 붙여넣기 + 확인란 체크해야 버튼 활성 → 같은 구간 분석을 새 본문으로 실행 → **성공 시에만** 원문·분석·`invalidate` 기록(글자 수 변화·이전 원문 해시·그 시점 초안 목록)을 한 번에 저장, 이전 채택·직접 고르기·고른 방향 해제 → `원문 바뀜 · 다시 확인`(필터 `원문 바뀜`) → 초안 쓰기·보류·직접 고르기로 다시 고르면 해제. 무효화 뒤 되돌리기는 이전 채택을 되살리지 않음 | `material_routes.py` material_start(replace_source)·worker invalidate, `app.py` compute_snapshot INVALIDATED, `index.html` warnHtml | `workflow.js` replaceSource·runAnalysis(replaceFrom), `materials.js` liveDecisions, `desk.js` statusOf, `app.js` replaceSourceHtml·invalidatedHtml | N(확인 없음·같은 본문·120,000자 초과는 모델 호출 없이 거절, 성공, 실패·취소·분석 중 글감 변경 시 이전 원문·채택 그대로), L2(확인 전 비활성·교체·표시·이전 초안 동일·다시 고르면 해제) | 구현 — 원본 화면에는 교체 입력이 없고 API만 있음. 실패·취소·충돌 시 실행 기록만 남음 |
| 원문 교체 전 초안·발행 기록 보존·표시 | 원본은 초안을 건드리지 않음(표시 없음) | 교체 시점 `drafts_before`, `materials.js` draftFromPreviousSource, 글감·발행 목록의 `이전 원문 기준` 표시, 초안 화면 경고. 이전 초안 다시 쓰기는 새 원문과 섞이지 않도록 거절하고 새 초안 작성을 안내 | N(초안 내용 불변·옛 초안 수정 시 모델 호출 없음), L2(글감·초안 경고) | 구현 — 발행 목록 표시는 코드 검토만, 실브라우저 검사는 미실시 |
| 침묵 글감 직접 고르기: `···` 메뉴 `직접 고르기` → 모델 없이 원문 문장으로 각도 3개·기본 질문 3개, 결정 이력에 팩·원래 판정·원문 해시 보존, 원래 분석은 그대로, `직접 고르기 되돌리기`로 취소, 직접 고른 글감은 다시 분석 거절 | `app.py` derive_forced_pack·force_adopt·undo, `index.html` renderDotsMenu | `materials.js` deriveForcedPack·viewMaterial, `workflow.js` forceAdopt, `app.js` dotsMenuHtml | N(원본 `derive_forced_pack`을 한 번 실행해 얻은 값을 테스트에 고정해 대조: 모르는 각도 키·짧은 문장 제외·110자 자르기 · 모델 호출 0·초안에 고른 각도 사용·되돌리기·침묵 아닌 글 거절), L2(방향 3개·질문 3개·모델 호출 없음·되돌리기) | 구현 — 원본의 선택적 Gemini 보강(`enrich`)은 없음(항상 `derived`) |
| 원문이 바뀐 침묵 글감 직접 고르기는 바뀐 원문 확인 필요(화면 확인창, API는 `confirmSourceChange`) | — (원본은 확인 없이 허용) | `workflow.js` forceAdopt | N | 구현 — 기록에 `acknowledged_source_change` |
| 같은 각도 반복 거절(보류 2회·영구 1회) → 편집 지침 승격·허용 방향에서 제외 | `app.py` PROMOTION_THRESHOLD·directive_text | `materials.js` computeSnapshot·directiveText | N(pipeline: 모델 문맥·초안 프롬프트 반영) | 구현 |
| 제외 키워드 → 새 제안 안 만듦 | `app.py` rejected_keywords | 설정 `제외 키워드`·`materials.js` blockedReason | N | 구현 |

## 전체 원문 분석

| 기능 | 원본 위치 | Android 위치 | 검증 | 상태 |
|---|---|---|---|---|
| 6,000자 구간·최대 120,000자, 넘으면 잘라 분석하지 않음 | `src/agent/materials.py` source_chunks | `materials.js` sourceChunks | N | 구현 |
| 모든 구간을 읽어야 결과 인정(구간 요약 누락 시 실패) | `materials.py` analyze_material·validate_brief | `materials.js` planBatches·normalizeReadResult·validateBrief, `workflow.js` runAnalysis | N(50,000자 9구간 전부·누락 시 실패) | 구현 — **Deep Agents 그래프 아님**: 코드가 구간을 4개씩 순서대로 모델에 넘기고 수신 기록을 남김(아래 「남은 차이」) |
| 사용자 편집 기준 읽기(선별 기준·이력·발행 원장·허용 방향) | `material_routes.py` settings | `materials.js` editorialContext | N | 구현 |
| MaterialBrief 검증(인용 원문 위치·수치 불일치·연구 결과 강등·기준 일치·허용 방향·중복 id) | `materials.py` validate_brief | `materials.js` validateBrief | N(materials) | 구현 |
| 진행 상태·취소(진행 중 응답 후 저장 없이 종료)·동시 2개·같은 원문 중복 실행 차단 | `material_routes.py` jobs·cancel | `workflow.js` startAnalysis·cancelAnalysis·jobFor, `panels.js` jobPanelHtml | N, L2(화면에서 취소 → 저장 없음·취소 기록) | 구현 |
| 분석 중 설정·글감이 바뀌면 결과 버림 | `material_routes.py` worker | `workflow.js` runAnalysis + `SqliteStore.saveMaterial(expectUpdatedAt)` | N, R | 구현 |
| 기발행 글과 논점 중복이면 AI 분석 전에 막기: 태그 + 한국어 글자 2·3-gram 코사인·내용어 Jaccard(가중치 0.34/0.30/0.36, 규칙 tags+ngram·ngram·boundary), 같은 제목 대체 경로, 질의 관련 최근 20개 원장, 사유 `기발행 <id> '<제목>'와 논점 중복(태그 … · 문장 유사도 0.57(제목 0.89·주장 0.86))` | `app.py` similarity_match·ledger_similarity·similarity_reason·publication_ledger·phase1_gate 3단계 | `web/similarity.js` publicationGate, `materials.js` blockedReason, 실행 기록 `trace.similarity` | G(정규화·유니코드 공백·그리스 대소문자·반값 반올림·순위·게이트 20건), N(분석 차단·무관 글 통과) | 구현 — 원본 사본(BM25·짧은 문자열 예외 없음)을 옮김. 원본처럼 분석 전에만 적용(초안·발행은 막지 않음). 원장 id는 `POST-해시` 대신 slug |
| 모델을 부르지 않은 이유(중복·보류·제외 키워드·허용 방향 없음) 기록 | `material_routes.py` blocked_reason | `materials.js` blockedReason | N | 구현 |
| 실행 기록 JSON(입력 해시·읽은 구간·도구 수신·결과, 키 없음) 저장·내려받기 | `material_routes.py` material_runs | `workflow.js` saveRun·getRun, `SqliteStore` docs(`run:`), `share.text` | N, R, L2(공유 텍스트에 키 패턴 없음) | 구현 |
| 보류 판정 자료도 요약·재료 표시, 이유 표시 | `material_routes.py` worker | `materials.js` briefToAnalysis·`panels.js` briefHtml | N | 구현 |
| 자동 제목(사용자 제목 유지, 원출처 제목 별도) | `material_routes.py` title_origin | `workflow.js` runAnalysis | N | 구현 |

## 자료 보강

| 기능 | 원본 위치 | Android 위치 | 검증 | 상태 |
|---|---|---|---|---|
| 글감별 AI 대화(검색 없음, 최근 12개 문맥·40개 표시) | `mini_app/enrichment.py` | `workflow.js` sendEnrichment·`materials.js` enrichmentPrompt | N, L2 | 구현 |
| 질문 없이 자료만 → AI 호출 없이 후보 | 같은 곳 | 같은 곳 | N | 구현 |
| URL 보강(가드된 수집), 본문·내 경험 | 같은 곳 | `fetch.media` | N | 구현 |
| 응답 실패해도 가져온 후보 보존 | 같은 곳 | `sendEnrichment` | N | 구현 |
| 자료에 추가·반영 해제·후보 삭제, 12개·120,000자 상한, 40개 후보 상한 | `enrichment.py` apply | `materials.js` applyCandidate | N, L2(추가·해제 후 저장 상태 확인) | 구현 |
| 초안에 반영(관련 자료 포함, 고정 지시) → 새 버전 | `app.py` api_draft_revise enrichment_id | `workflow.js` enrichDraft | N, L2 | 구현 |
| 충돌 보호(대화 중 자료·버전 변경) | `enrichment.py` version | `SqliteStore.putDoc(expectVersion)` | N, R | 구현 |

## 초안

| 기능 | 원본 위치 | Android 위치 | 검증 | 상태 |
|---|---|---|---|---|
| 방향 채택·내 방향 쓰기 → 초안(DRAFT_RULES·재료·반영 자료) | `app.py` build_draft_prompt | `core.buildDraftPrompt` | N | 구현 |
| 평가 기준표: 장르·항목별 선별/작성 용도·가중치 재정규화·항목 프롬프트·전체 지침 | `app.py` RUBRIC_JSON·api_rubric_post·rubric_prompt | `web/rubric.js`(원본 JSON 그대로, 테스트가 대조)·설정 화면 | N(rubric), L2 | 구현 |
| 스타일(유머·펀치라인·사투리·후킹) 작성 지시 → 별도 AI 검토 → 최대 1회 보완(나아질 때만 채택) | `app.py` style_writing_prompt·review_draft_styles·finish_draft_styles | `rubric.js`·`workflow.js` finishStyles | N, L2(검토 호출·표시) | 구현 |
| 규칙 채점(같은 글 같은 점수)·우선 수정점 | `app.py` rubric_evaluate | `rubric.evaluate`·`panels.draftScoreHtml` | N | 구현 |
| 다시 쓰기([코멘트]/[본문], 점수 변화 표기)·빈 요청은 새로 쓰기·덮어쓰지 않고 새 버전 | `app.py` api_draft_revise | `workflow.js` revise | N, L2 | 구현 |
| 버전 복원(새 버전으로), 작성 중 다른 버전 생기면 거절 | `app.py` api_draft_restore·stale_draft | `SqliteStore.addRevision(expectRevisionId)` | N, R | 구현 |
| 출처·짧은 인용 분리 저장·화면/복사/발행 토글 | `app.py` draft_references·api_draft_display | `core.js`·`SqliteStore` | N | 구현(이전 작업) |

## 발행·보안·백업

| 기능 | 원본 위치 | Android 위치 | 검증 | 상태 |
|---|---|---|---|---|
| 사용자가 누른 경우만 GitHub Pages 발행, 중복·동시 발행 차단, 변경 재발행, 실패 시 미기록 | `app.py` api_draft_publish | `kt/PublishService.kt`·`GitHubClient` | J | 구현(이전 작업) |
| 발행 기록 검색(제목·발행 본문 요약, ASCII만 대소문자 무시, 검색어 200자), 카드에 요약 표시 | `app.py` api_publications·index_publication | `kt/data/PublicationSearch.kt`·`SqliteStore.listPublications`, 발행 시 `PublishService.ledgerFields`(요약 400자·태그·원문 주소·버전, 공개 index.json에는 안 넣음), `web/app.js` renderLedger | J, R, N(발행 인자), L2(본문 검색) | 구현 — 이 기능 전에 발행한 기록은 요약이 없어 제목으로만 찾고 유사도 게이트도 제목만 비교 |
| 키·PAT은 JS·백업·오류·기록에 없음 | README 보안 | `SecretStore`·`BridgeRouter`·`GeminiClient` | J, R(백업·상태), L2(실행 기록) | 구현 |
| 원격 페이지가 브리지를 못 씀(번들 화면만, CSP) | — | `MainActivity`·`index.html` CSP | 코드 검토 | 구현(이전 작업) |
| 피드 XML 외부 엔티티 거부 | — | `FeedFetcher.parseFeed` | J | 구현 |
| JSON 백업(대화·실행 기록 포함, 키 제외) | — | `SqliteStore.exportAll` | R | 구현 |
| JSON 백업 가져오기: 형식·필드·크기(1천만 자, 항목 수 상한) 검사, 백업 안 중복 id·없는 글감을 가리키는 초안 거절, 기존 항목과 내용이 다르면 전부 거절, 같으면 건너뜀, 한 트랜잭션, 비밀 같은 설정 키 제외·키/토큰 모양 값이 있으면 거절, 결과 요약 후 화면 새로고침 | — (원본에 없음) | `kt/data/BackupImport.kt`·`SqliteStore.importAll`·브리지 `backup.import`·설정 화면 | J(검사·충돌·크기·비밀), R(왕복·충돌 시 무변경), N(요약 문구), L2(거절 사유·성공 후 데스크 표시) | 구현 — 덧붙이기만(덮어쓰기·삭제 없음) |

## 남은 차이(미구현·대체)

1. **Deep Agents 미사용.** 기기에서 `deepagents`·`pydantic-core` 등을 실행할 수 없어, 모델이 도구를 골라 부르는 그래프 대신 코드가 모든 구간을 순서대로 넘깁니다(구간당 1회 이하 재시도, 종합 1회 재시도). 전체 구간 읽기 검증·수신 기록·취소·결과 검증의 사용자 의미는 유지했지만 같은 엔진은 아닙니다. 실행 기록에 `deep_agents: false`로 표시합니다.
2. 유사도 게이트는 `mini_app/app.py` 사본을 옮겼습니다. `src/agent/similarity.py`에만 있는 BM25 가산·짧은 문자열(6자 미만) 예외·태그 소문자화와 2차 LLM 경계 대조는 원본 미니앱도 쓰지 않아 옮기지 않았습니다. 경계 후보는 계산만 하고 화면에 보이지 않습니다.
3. **예약 수집**(GitHub Actions 07:00) 없음. `지금 가져오기`만 있습니다. 수집 단계의 AI 판정(`--ai`)도 없습니다.
4. **직접 고르기의 AI 보강**(`enrich_forced_pack`) 없음. 각도·질문은 항상 원문 문장으로 만든 기본값입니다.
5. 원문 교체는 붙여넣은 본문만 받습니다(URL 다시 가져오기 없음). 이전 원문 기준 초안은 새 원문과 섞이지 않도록 다시 쓰기를 막고 새 초안을 요구합니다. 교체 분석 중 앱을 재시작하면 교체는 일어나지 않습니다.
6. 프리셋 마법사·자연어 지침 해석(`parse_brief_rules`) 없음. 설정 값을 직접 입력합니다.
7. 로컬 git push 발행 없음. 백업 가져오기는 덧붙이기만 하며 기존 항목을 백업으로 되돌리는 복원(덮어쓰기)은 없습니다.
8. 분석 중 앱을 재시작하면 작업은 사라집니다(원본과 같음). 취소는 진행 중인 모델 응답이 돌아온 뒤 적용됩니다(원본과 같음).
9. 수집 단계에서 120,000자를 넘는 페이지는 앞부분만 저장하고 분석 결과의 한계에 표시합니다(원본은 분석 자체를 거절).
10. YouTube `youtube-transcript-api`·오디오 STT 경로 없음. 최근 YouTube는 자막 요청에 추가 토큰을 요구하는 경우가 있어 실제 기기에서 자막 단계가 실패하고 영상 인식·붙여넣기로 넘어갈 수 있습니다(실네트워크 미검증).

## 이번 작업의 실행 결과(2026-12-22, 로컬 · 원문 교체·직접 고르기 추가 후)

- `node --test app/src/test/js/*.test.js` → 185개 통과(원문 교체·직접 고르기 12개 추가: `source-change.test.js`; 실행 기록 저장 실패 후 원문 교체 성공 보존 포함).
- `bash scripts/jvm-unit.sh` → 순수 JVM 73개 통과(이번 변경은 Kotlin 없음), main 전체 Android 14 API 컴파일 검사 통과.
- Robolectric `SqliteStoreTest`(본문 검색·가져오기 왕복/충돌 추가) → 로컬 jar에 Robolectric 실행기가 없어 임시 스텁으로 타입 검사만 통과, 실행은 CI 필요.
- `scripts/web-e2e.mjs` → 41개 검사 통과(원문 교체 5개·직접 고르기 3개 추가). 교체 실패·취소는 화면이 아니라 Node 흐름 테스트로만 검증했습니다. Termux에서는 playwright-core가 `android` 플랫폼을 거부해 `process.platform`을 `linux`로 보이게 하는 임시 preload(저장소 밖)로 실행했습니다.
- Gradle 빌드·APK·에뮬레이터는 실행하지 못했습니다(로컬 Android SDK 없음). 실제 Gemini·GitHub 호출 없음.

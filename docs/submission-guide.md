# Constitutional Curator — 10쪽 제출 설명서

> **2026 LangChain Personal Agent Hackathon** 출품 설명서 · A4 세로 10쪽
> 저장소 `Daegu-Agent-Crew/columnist-curator-agent` · 커밋 `1ca220f` · MIT License · 2026-12-17
> 같은 내용의 PDF: [`docs/submission-guide.pdf`](submission-guide.pdf)

이 문서의 모든 수치·판정·화면은 커밋 `1ca220f`의 저장소를 실제로 실행해 얻은 것이다. 지어낸 수치나 가짜 화면은 없다.

---

## 표지 · 한 줄 정의

> **Constitutional Curator** — “무엇을 고를까”보다 **“무엇을 버릴까”**를 코드로 잠근, `deepagents` 기반 전속 칼럼니스트 자료 선별 비서

| | |
|---|---|
| ① 선별 | 매일 쏟아지는 AI 뉴스·유튜브·메모에서 작가의 헌법과 기발행 원장으로 쓸 만한 재료만 고른다. |
| ② 장전 | 대필하지 않는다. **[팩트 + 첫 문단 각도 3개 + 반론 1쌍 + 질문 3개]**만 놓고 작가의 첫 문장을 기다린다. |
| ③ 침묵 | 기준 미달·중복·거절 각도는 **SILENT**. 산출물 0건, 사유만 한 줄 로그로 남긴다. |

| 192 | 7 | 5 | 10 |
|---|---|---|---|
| pytest passed · 3.06s | 라이브 판정 기록 (Gemini) | 재현 시나리오 S1–S5 | 쪽 · A4 세로 |

---

## 01 · 문제 의식과 차별성

### 대필 슬롭 시대, 작가에게 필요한 건 초안이 아니라 “버릴 수 있는 근거”다

생성형 AI가 문장을 뽑는 속도가 빨라질수록 작가의 병목은 ‘쓰기’에서 **‘무엇을 쓸지 고르고 검증하는 준비 노동’**으로 옮겨간다. 수집, 중복 확인, 반론 탐색, 자기 헌법에 맞는지 검수 — 이 네 가지에 하루가 다 가고, 정작 첫 문단을 쓸 힘은 남지 않는다.

그렇다고 챗봇이 대신 완성해 주면 그 글은 작가의 목소리가 아니라 **대필 슬롭**이 된다. 작가의 글은 “무엇을 쓸지 고르는 눈”과 “무엇을 버리는 기준”에서 나오는데, 대필은 그 기준 자체를 가린다. 해커톤 주최 측이 공개한 모범 설계 「타이리(Tyri)」의 관문처럼, 판단은 모델의 프롬프트가 아니라 **코드가 먼저 막는 구조**여야 한다.

> “이 글이 좋은지는 내가 정한다. 기계는 그 판단에 필요한 재료를 장전하거나, 조용히 침묵할 뿐이다.”

#### A. 일반 AI 글쓰기 챗봇과 무엇이 다른가

| 축 | 일반 AI 글쓰기 챗봇 | Constitutional Curator |
|---|---|---|
| 출력 | 완성된 초안·요약. 작가의 것이 아닌 문장 | 대필 없음. **팩트 + 첫 문단 각도 3개(+내 한 줄) + 반론 1쌍 + 질문 3개**만 장전 |
| 판단 | 모델이 프롬프트를 ‘읽고’ 알아서 거절한다고 가정 | **Phase 1 코드 하드 게이트**가 모델 호출 전에 중복·무실증·거절 각도를 차단 |
| 거절 | 매번 다르게, 기록 없이 | 거절 이원화(단건 격리 ↔ 2회 누적·영구 승격) + **undo** 롤백. append-only 원장 |
| 중복 | 같은 논점을 또 써도 모른다 | 기발행 원장 대조(태그 + 한국어 2·3-gram 유사도) → **SILENT_DUPLICATE** |
| 진실 | “verified”라고 스스로 표시 | verified 주장을 **원문과 대조**해 없으면 팩을 거부. 정정 이벤트는 기존 승인을 **INVALIDATED** |
| 재현 | API 키·그날의 모델 출력에 따라 달라짐 | 키 없는 `--offline` 결정론적 기준 모델로 **같은 그래프·도구·스키마·게이트** 재현 |

**작가에게 넘기는 것**
- **팩트** — 실명·시기·수치·인용·출처 URL (`facts`)
- **주장 대장** — `verified` / `vague` / `unsupported` 태그
- **첫 문단 각도 3개** + 작가가 직접 쓰는 4번 한 줄
- **반론 1쌍**과 원문의 반론 커버리지(`engaged`·`dodged`·`missing`)
- **질문 3개** — 작가의 발화를 끌어내는 질문

**작가가 계속 쥐는 것**
- **문장** — 초안은 ‘승인 후 선택’이며, 작가가 직접 고친다
- **채택·보류·영구 제외·되돌리기** — 모든 결정은 원장에 append
- **헌법과 취향** — `persona.yaml` 한 줄, 프리셋, 루브릭 체크
- **정정 수용** — 원문이 바뀌면 기존 승인은 자동 무효, 재승인은 사람

#### B. 작가의 준비 노동 네 가지, 이렇게 나눠 맡는다

| | |
|---|---|
| ① 수집 | URL 한 줄(`ingest`)로 웹·GitHub·Threads·YouTube 본문을 표준 이벤트로. 원문은 캐시에 남아 `--offline` 재현에 쓰인다. |
| ② 중복 검증 | 기발행 원장(`PUB-001`~`PUB-004`)과 태그·한국어 2·3-gram 유사도를 대조해 이미 쓴 논점은 `SILENT_DUPLICATE`. |
| ③ 반론 탐색 | 모든 재료 팩에 **반론 1쌍**과 원문의 반론 커버리지(`engaged`·`dodged`·`missing`)를 붙여 약한 주장을 먼저 보게 한다. |
| ④ 헌법 검수 | `verified` 주장은 원문과 대조하고, `persona.yaml`·프리셋·루브릭 두 트랙(`select`/`write`)으로 작가의 기준을 코드로 잠근다. |

---

## 02 · 100점 심사표 매핑과 아키텍처

### 100점 심사표 다섯 축을 하나의 파이프라인으로

| 심사 축 (배점) | 핵심 구현 | 증거 쪽 |
|---|---|---|
| **실제 유용성** 30점 | 단독 실행 웹 UI **전속 칼럼니스트 데스크** — 글감 목록·상세(각도 선택→`이 각도 채택`)·초안·설정(Gemini 키·루브릭·기발행 원장) + CLI. 채택하면 재료 팩이 `outputs/ready/*.json`으로 바로 글쓰기 슬롯에 꽂힌다. | p.4 |
| **판단 정확성·침묵** 25점 | **Phase 1 코드 하드 게이트**(중복 해시·영구 거절 각도·실증 없음·클리셰/금지 구문·원장 유사도) + `verified` 원문 대조 + `SILENT_DUPLICATE`·`SILENT_CONSTITUTION` + URL SSRF·쿠키 보안. | p.5 |
| **작업 완수·재현성** 20점 | `create_deep_agent` + 읽기 도구 4종 필수 호출 + `--offline` 결정론적 기준 모델 + **192 passed** + `runs/20261216-live.jsonl` 실제 Gemini 라이브 판정 7건. | p.6, p.9 |
| **개인화** 15점 | `persona.yaml` 한 줄 변경으로 판정·각도·질문이 달라짐 + 프리셋 3종·한 줄 생성/수정 + 루브릭 `2.0.0-calibrated`의 **선별(select)/작성(write) 두 트랙** 독립 제어. | p.7 |
| **통제·추적** 10점 | 거절 이원화(단건 격리 ↔ 2회 승격)·**undo** 롤백·S4 `source_hash` 바인딩 및 정정 시 자동 무효화·`draft_revisions.jsonl` append-only 이력·run 로그. | p.8 |

#### A. 실행 파이프라인 — 입력에서 추적까지 6단

| 단 | 파일 | 하는 일 |
|---|---|---|
| **입력** | `src/ingest/` · CLI `ingest` | URL 한 줄 `python -m src.cli ingest <URL>` (웹·GitHub·Threads·YouTube 자막/영상 인식) → 표준 이벤트 JSON + 로컬 캐시, 또는 `data/*.jsonl` 이벤트 스트림 |
| **Phase 1** 코드 하드 게이트 | `src/gates/pre_filter.py` + `linter.py` | 이미 본 해시 · 같은 해시 다른 ID · 영구 거절 각도(`near_miss`) · 실증(수치·시기) 없음 · 클리셰·금지 구문 남용 · 기발행 원장 유사도. **모델을 부르기 전에** `SILENT_*`로 차단하고 사유를 남긴다. |
| **Phase 2** Deep Agents 판단 | `src/agent/graph.py` · `schemas.py` | `create_deep_agent(model, tools=읽기 도구 4종, system_prompt, response_format=AgentOutput)` — `read_article_raw` · `read_published_ledger` · `read_rejected_angles` · `read_persona_and_constitution`를 모두 호출해야 통과. Claim Ledger + 반론 커버리지 + 각도 3 + 질문 3을 구조화 출력. |
| **Phase 3** 검증과 재료 팩 | `src/pipeline.py` · `pack.py` | `validate_pack`이 `verified` 주장을 **원문과 대조**(원문에 없는 수치·고유 토큰이면 거부) → 통과분만 `outputs/ready/<date>-<event_id>.md\|.json`으로 장전 |
| **Phase 4** 승인·거절·롤백 | `approval.py` · `store.py` | `state/history.jsonl` append-only 원장 + 파생 상태 — `approve`(source_hash·Claim Ledger·반론 커버리지 바인딩)·`reject`(단건/영구)·`undo`. 정정 이벤트가 오면 **INVALIDATED + diff + 재승인 요구**. |
| **Phase 5** 추적·대시보드 | `pipeline.py` · `cli.py` | `runs/<run_id>.jsonl` 판정 한 줄마다 `ts·event_id·scenario·verdict·gate·reason·source_hash·pack_id·model·tools_used·near_miss` · `LANGSMITH_TRACING` 지원 · 미니앱 배지(채택·보류·무효·침묵) |

**라이브/오프라인의 차이는 모델 하나뿐.** `--offline`은 같은 도구를 쓰는 **결정론적 기준 모델**을 LLM 자리에 꽂는다. 그래프·도구·스키마·게이트·승인 흐름이 같아 키 없이도 100% 같은 결과를 재현한다.

#### B. 코드 지도 — 설계가 어느 파일에 있는가

| 파일 | 역할 | 파일 | 역할 |
|---|---|---|---|
| `src/gates/pre_filter.py`·`linter.py` | Phase 1 게이트·Anti-Slop | `src/agent/graph.py`·`schemas.py` | `create_deep_agent`·`AgentOutput` |
| `src/tools/workspace_tools.py` | 읽기 도구 4종 | `src/agent/prompts.py`·`provider.py` | 헌법 프롬프트·라이브/기준 모델 |
| `src/pipeline.py`·`approval.py`·`store.py` | 실행·검증·승인/undo | `src/rubric.py`·`drafts.py` | 루브릭 두 트랙·초안·revise |
| `src/ingest/core.py`·`adapters.py`·`http.py` | 수집·캐시·SSRF/쿠키 | `src/cli.py`·`pack.py`·`preset_wizard.py` | CLI 11계열·재료 팩·프리셋 |
| `mini_app/app.py`·`index.html` | 전속 칼럼니스트 데스크 UI | `config/`·`data/`·`runs/` | 프리셋·헌법·원장·이벤트·로그 |

---

## 03 · 실제 유용성 (30)

### 작가가 매일 여는 ‘전속 칼럼니스트 데스크’

Flask + SQLite 단독 실행 미니앱 `mini_app/app.py`(`python mini_app/app.py` → `http://127.0.0.1:5055`)과 CLI가 같은 판정 엔진을 쓴다. 아래 화면은 커밋 `1ca220f`의 `mini_app/index.html`·`app.py`를 별도 임시 DB로 로컬 실행해 390×844 뷰포트로 캡처한 실사용 화면이다(테스트 데이터 오염 없음).

| 글감 목록 | 글감 상세 — 정정 경고 + 이 각도 채택 | 초안 |
|---|---|---|
| ![글감 목록](images/submission/list.png) | ![정정된 글감 상세와 이 각도 채택 버튼](images/submission/detail-invalidated.png) | ![초안 목록](images/submission/drafts.png) |
| **① 글감 목록.** 아코디언 카드를 없애고 **목록/상세를 분리**했다. 카드에는 작은 메타 라벨(`연구 · 정정됨` 등)·굵은 제목·`›`만 두고, 상단 탭은 `글감 \| 초안`. 가로로 잘리던 상태 칩은 `상태 필터` 드롭다운(전체·미판정·정정됨·채택·침묵·보류·제외)으로 묶었다. `＋ URL로 글감 추가`는 URL 한 줄로 수집→선별한다. | **② 글감 상세 — 정정 경고 + `이 각도 채택`.** 정정됨(INVALIDATED) 글감은 맨 위에 접지 않는 `정정 근거 확인함` 경고와 변경 내역 4건을 고정. `어떤 각도로 쓸까요?`의 라디오로 AI 각도 1~3 또는 `＋ 내 각도 쓰기`를 고르면 선택만 표시되고, 주 버튼 `이 각도 채택`을 눌러야 저장된다. `나중에`·`근거·반론 보기`·`···` 메뉴(`영구 제외`·`되돌리기`·침묵 글의 `임의 선별`). | **③ 초안.** 채택과 분리된 다음 단계에서 루브릭 앵커로 초안을 쓰고 즉시 채점한다(`PASS 90.7`, `v2`). 카드를 열면 최신 초안·복사·다시 쓰기·대화형 수정·버전별 점수(p.8). (글쓰기 앱·`yuja-hub` 슬롯용 `outputs/ready/*.json`도 같은 판정에서 나온다.) |

#### A. 네 구역 — 글감 목록 / 상세 / 초안 / 설정
- **글감 목록** — 메타 라벨 + 상태(미판정·정정됨·채택·침묵·보류·제외), `상태 필터` 드롭다운, `＋ URL로 글감 추가`(URL 한 줄, 막히면 본문 붙여넣기 폴백)
- **글감 상세** — `< 글감 목록`으로 전환. 정정 경고 고정·각도 라디오·`이 각도 채택` 주 버튼 하나·`나중에`·`근거·반론 보기`·`···` 메뉴(영구 제외·되돌리기·임의 선별)
- **초안** — 채택 뒤 `초안 쓰기`로 작성. 최신 초안·복사·다시 쓰기·대화형 수정(`POST /api/draft/revise`)·버전별 점수
- **설정** — Gemini 키 + 루브릭(장르 4종·항목별 **선별/작성 두 트랙 토글**·항목 프롬프트·전체 추가 지침) + 기발행 원장을 한 화면에 통합

#### B. 같은 엔진을 쓰는 CLI 한 줄

```bash
python -m src.cli replay --scenario all --offline
python -m src.cli ingest https://example.com/article
python -m src.cli --offline run --event-id EV-ING-ab12cd34
python -m src.cli approve EV-1001 --angle 1
python -m src.cli reject  EV-1001 --permanent
python -m src.cli undo    EV-1001
python -m src.cli revise  DR-1 "첫 문단을 3문장으로 줄여라"
python -m src.cli rubric toggle ep_1_concrete_evidence --track write
```

명령은 `run·replay·approve·reject·undo·preset·ingest·draft·revise·force·rubric`까지 11계열. 결과는 언제나 `outputs/ready/`와 `runs/<run_id>.jsonl`에 남는다.

---

## 04 · 판단 정확성과 침묵 (25)

### 말하기 전에 코드가 먼저 막는다 — 침묵도 판단이고, 침묵에는 반드시 사유가 붙는다

#### A. Phase 1 — 코드 하드 게이트 (`pre_filter.py` · `linter.py`)
- **중복** — 이미 본 이벤트의 `content_hash`, 같은 해시의 다른 ID 차단 → `SILENT_DUPLICATE`
- **거절 학습** — 영구 거절 각도로 재유입되면 로그에 `near_miss=true`만 남기고 침묵 → `SILENT_REJECTED`
- **실증 없음** — 수치·시기가 없는 뜬구름 글은 차단. 비에세이 장르에는 루브릭 **Cap Rule**(`ep_1` 70점 상한)을 사유에 함께 적는다 → `SILENT_CONSTITUTION`
- **클리셰·금지 구문** — 클리셰 2회 이상 + 약근거, 금지 구문·‘~가 아니라’ 대비 구문 남용 → `SILENT_CONSTITUTION`
- **기발행 원장 유사도** — 태그 + 한국어 2·3-gram 문장 유사도. S2는 `PUB-001`과 태그 3개·유사도 0.47로 중복 판정

#### B. Phase 2·3 — Claim Ledger와 원문 대조
- 에이전트는 모든 주장을 `verified` / `vague` / `unsupported`로 태깅하고, 반론의 원문 커버리지(`engaged`·`dodged`·`missing`)를 붙인다.
- `claim_supported_by_source`가 **verified 주장의 수치·고유 토큰을 원문과 대조**한다. 원문에 없는 수치를 단 verified 주장은 `validate_pack`이 거부하고 파이프라인은 팩을 내보내지 않는다(`tests/test_claim_verification.py` 7개).
- **fail-closed** — 미니앱 `api/analyze`도 판정값이 없거나 모르는 값이면 ADOPT가 아니라 SILENT로 처리하고, 모델이 주장을 주지 않으면 verified 주장을 지어내지 않는다.

#### C. 입구 보안 — URL 한 줄이 공격면이 되지 않게
- 수집 URL은 http/https만, **loopback·사설·link-local·metadata 호스트·리다이렉트**를 차단(SSRF). `cookies.txt`는 **호스트가 일치하는 쿠키만** 첨부.
- 미니앱 키는 요청 헤더/본문에서만 받고 디스크·응답에 저장하지 않는다. `CCA_APP_TOKEN`, 쓰기 트랜잭션(`BEGIN IMMEDIATE`)으로 동시 분석 덮어쓰기를 막는다(`test_http_security.py` 25개·`test_mini_app_security.py` 14개).

![원문 대조 팩트와 주장 원장·반론 커버리지·질문](images/submission/evidence.png)

*글감 상세의 `근거·반론 보기`를 펼치면 원문 대조 팩트(사전 예측·사후 체감 조사, 전문가 예측 조사), **검증** 태그가 붙은 주장 원장 3건, 반론 커버리지 **다룸**, 질문 3개가 이어진다. 근거 없는 건 팩에 들어오지 않는다.*

#### D. 판정 배지 다섯 가지 — 침묵의 사유는 로그에 남는다

| 판정 배지 | 뜻 |
|---|---|
| 🟢 ADOPT | 재료 팩 생성 (`outputs/ready/`) |
| ⚪ SILENT_DUPLICATE | 기발행 원장과 논점 중복 — 산출물 0건 |
| 🚫 SILENT_CONSTITUTION | 실증·헌법 미달 — 산출물 0건 |
| 🚫 SILENT_REJECTED | 영구 거절 각도 재유입 (`near_miss=true`) |
| 🟡 INVALIDATED | 정정으로 승인 무효 — diff + 재승인 요구 |

S2·S3는 **산출물 0건**. 판정 로그에 사유 한 줄만 남는다.

---

## 05 · 작업 완수와 재현성 (20)

### 키 없이도 같은 판정, 키가 있으면 실제 판정

#### A. Deep Agents — 한 번의 호출로 읽기→판단→구조화 출력

```python
from deepagents import create_deep_agent

agent = create_deep_agent(
    model=provider.model,              # 라이브 모델 | 기준 모델
    tools=build_read_tools(ws),        # 읽기 도구 4종
    system_prompt=build_system_prompt(cfg, rubric_block),
    response_format=AgentOutput,
    name="constitutional_curator",
)
```

| 읽기 전용 도구 | 역할 |
|---|---|
| `read_article_raw` | 판정할 원문 이벤트 |
| `read_published_ledger` | 기발행 원장(중복 기준) |
| `read_rejected_angles` | 영구 거절 각도와 편집 지침 |
| `read_persona_and_constitution` | 작가 헌법·프리셋·페르소나 |

에이전트에는 쓰기 도구가 없다. 도구 호출 추적(`tools_used`)에 4종이 모두 없으면 실패로 기록한다(`missing_read_tools`).

#### B. `--offline` 결정론적 기준 모델

LLM 자리에 **같은 도구를 호출하는 규칙 기반 모델**을 꽂는다. 판단 규칙은 이벤트에 붙은 `evidence_refs` 표기를 근거로 하며, 같은 입력이면 언제 어느 기계에서도 같은 판정이 나온다. 라이브 모드(`GOOGLE_API_KEY`·`ANTHROPIC_API_KEY`·`OPENAI_API_KEY`)는 원문을 읽고 스스로 판정한다.

#### C. 실측된 증거
- **192** pytest passed · 3.06s · 13개 테스트 파일 (2026-12-17)
- **7** 실제 Gemini 라이브 판정 · `runs/20261216-live.jsonl`
- `.github/workflows/ci.yml` — main push·PR마다 키를 비운 채 **`pytest -q`** + **`replay --scenario all --offline`** · 실제 Gemini 호출은 `gemini-live.yml`을 Actions 탭에서 수동 실행
- 라이브 7건: 2026-12-16 실키로 S1~S5 실행, `google_genai:gemini-flash-latest`(S1)·`gemini-3.5-flash`(나머지). S5 `undo` 후 같은 기사 재판정 → `PROCEED`
- 수집: URL 한 줄 → 웹·GitHub API·Threads 내장 JSON·YouTube 자막. 무자막 YouTube는 Gemini `file_data.file_uri` 직접 인식, 막히면 크래시 없이 `FETCH_BLOCKED`·“본문을 붙여 넣으세요” 안내
- `pip install -e .`로 설치되는 패키지 + `pytest`·`replay`가 한 저장소 안에서 자족

#### D. 실제 라이브 실행 로그 (`runs/20261216-live.jsonl` 발췌)

```json
{"event_id": "EV-1001", "scenario": "S1", "verdict": "ADOPT", "gate": "phase2", "tools_used": ["read_article_raw","read_published_ledger","read_rejected_angles","read_persona_and_constitution","AgentOutput"], "model": "google_genai:gemini-flash-latest"}
{"event_id": "EV-1002", "scenario": "S2", "verdict": "SILENT_DUPLICATE", "gate": "phase2", "reason": "기발행 칼럼(PUB-001)에서 동일한 Anthropic·Apollo Research 실증 사례와 구조적 통제 논지를 이미 다루어 논점이 중복됩니다.", "model": "google_genai:gemini-3.5-flash"}
{"event_id": "EV-1003", "scenario": "S3", "verdict": "SILENT_CONSTITUTION", "gate": "phase1", "reason": "실증 없음(수치·시기 없음)", "near_miss": false}
{"event_id": "EV-1001-C1", "scenario": "S4", "verdict": "INVALIDATED", "gate": "phase2", "reason": "기존 METR 19% 감속 결론이 표본 편향과 조건 변경으로 인해 재측정 및 설계 변경으로 후속 정정되었습니다."}
```

#### E. 192개 테스트 구성 (13개 파일 · 2026-12-17 실행)

| 영역 | 파일 · 개수 | 영역 | 파일 · 개수 |
|---|---|---|---|
| 루브릭·초안·수정 | `test_rubric 37` · `test_revise 11` · `test_similarity 16` | 수집·보안 | `test_ingest 29` · `test_http_security 25` |
| 시나리오·게이트 | `test_scenarios_offline 12` · `test_gates 10` · `test_presets 11` | 미니앱·모델·설정 | `test_mini_app_routes 10` · `test_mini_app_security 14` · `test_provider 8` · `test_claim_verification 7` · `test_project_config 2` |

#### F. URL 수집(ingest) 결과 상태 — 실패해도 크래시 대신 안내

| 상태 | 뜻 | 상태 | 뜻 |
|---|---|---|---|
| `OK` | 본문 확보(캐시 저장) | `NEEDS_STT` | 자막 없음·오디오 확보 → 전사 |
| `FETCH_BLOCKED` | 401/403/429/451·로그인 벽 → 본문 붙여넣기 안내 | `FETCH_FAILED` · `OFFLINE_CACHE_MISS` | 네트워크·HTTP 오류 / `--offline`인데 캐시 없음 |

---

## 06 · 개인화 (15)

### 한 줄만 바꿔도 각도와 질문이 달라진다

#### A. `config/persona.yaml` 한 줄 변경 — 실제 재실행 결과(S5d)

```yaml
# 전
audience: null          # 프리셋 값: "현업 개발자·기획자"
# 후 — 이 한 줄만 바꿈
audience: "AI 자동화로 부업하는 비전공 실무자"
```

| 항목 | 전 | 후 |
|---|---|---|
| 각도 3 | “AI 자동화로 일하는 1인 개발자·기획자가 내일 바로 쓰는 판단 문장으로 닫는다.” | “AI 자동화로 부업하는 비전공 실무자가 내일 바로 쓰는 판단 문장으로 닫는다.” |
| 질문 1 | “…AI 자동화로 일하는 1인 개발자·기획자인 당신이라면 그 자리에서 무엇을 먼저 의심했을까?” | “…AI 자동화로 부업하는 비전공 실무자인 당신이라면 그 자리에서 무엇을 먼저 의심했을까?” |
| 질문 2 | “그걸 반박할 가장 센 근거는 무엇인가?” — 독자층 기준으로 다시 씀 | 같은 입력·같은 원문, 독자층만 바뀐 질문(질문 3개·각도 3개 전체가 이 독자 기준으로 재생성) |

#### B. 프리셋 3종 + 한 줄 생성·수정
- **`columnist_builder`** — 독자: AI 자동화로 일하는 1인 개발자·기획자 · **실명 사례 필수 · verified 2건** · 각도 `measurement_gap·field_case·decision_rule`
- **`newsletter_curator`** — 독자: 기술 뉴스레터 구독자 · 실패담 불필요 · verified 1건 · 각도 `timeline_context·practical_implication·counter_view`
- **`beginner_explainer`** — 독자: 비전공 실무자 · 쉬운 말 · verified 1건 · 각도 `core_claim·data_point·practical_implication`

```bash
python -m src.cli preset create "과장 빼고 개발자 실무 실패담만 뽑아줘"
#  → 프리셋 생성 · custom_developer_plain_field · config/presets/custom_developer_plain_field.yaml
#    (한 줄에 정보가 충분하면 묻지 않고 생성, 모자란 항목만 되묻는다)
```

![설정 화면의 Gemini 키와 루브릭 두 트랙 토글](images/submission/settings.png)

**설정 화면(통합).** Gemini 키(브라우저 저장·요청 헤더로만 전달, 서버 디스크에 남지 않음)와 **평가 루브릭 `2.0.0-calibrated`**(통과 89.0 · 장르 4종 · 선별 10 · 작성 10)을 한 화면에. 항목마다 **선별**(Curator 게이트·`api/analyze`)과 **작성**(Writer 초안·채점·`revise`) 트랙을 따로 켜고 끈다. 스크롤 아래에 항목 프롬프트·전체 추가 지침·기발행 원장이 이어진다.

**두 트랙의 규칙**
- 한 트랙에서 체크를 끄면 같은 대분류 안에서 남은 항목 가중치를 합 **1.0**으로 자동 재정규화
- 대분류의 마지막 항목은 끌 수 없다(평가 축이 사라지지 않게)
- `memo`(전체 추가 지침)만 두 트랙 공통, 항목별 프롬프트는 트랙 전용값 우선
- 체크된 항목의 `90_100` 앵커가 초안 프롬프트에 주입
- 비에세이 무근거는 `ep_1` **Cap Rule 70점 상한**

CLI: `rubric show|toggle|memo|eval` — `--track select|write|both`

---

## 07 · 통제와 추적 (10)

### 모든 판단은 되돌릴 수 있고, 모든 기록은 남는다

#### A. 거절 이원화와 `undo` — 잘못 누른 버튼이 규칙을 오염시키지 않게
- `reject EV-1001` — **단건 격리(temp)**. 그 기사만 보류하고 전역 규칙은 만들지 않는다(`1/2`).
- 같은 각도를 **2회 거절**하면 `state/rejected_angles.json`과 `config/editorial_directive.md`에 자동 누적·전역 승격(`2/2`), 이후 같은 각도 유입은 `NEAR_MISS`만 남기고 침묵. `--permanent`는 즉시 승격.
- `undo EV-1001` — 마지막 승인·거절을 취소하고 **학습 표본에서도 제외**. `state/history.jsonl`이 유일한 원장(append-only)이고 현재 상태는 매번 원장을 다시 읽어 계산하므로 정확히 이전 상태로 돌아간다.
- 실제 S5: `seq 4 reject 취소 → 영구 각도 해제 → 같은 기사 재판정 PROCEED`

#### B. S4 `source_hash` 바인딩과 정정 시 자동 무효화
- `approve`는 승인 레코드에 `source_hash`·Claim Ledger·반론 커버리지를 묶는다. 나중에 같은 주제의 **정정 이벤트**가 들어와 해시가 달라지면 기존 승인은 `INVALIDATED`가 되고, 변경 전후 **diff 4건**과 함께 재승인을 요구한다. 승인 레코드는 원래 근거를 지우지 않는다.

**실제 S4 diff (runs/20261216-live.jsonl·리플레이에서 확인):**
- 핵심 수치: 19% 지연 → 기존 개발자 하위표본 −18% 단축 (95% CI −38%~+9%)
- 표본: 16명·246개 과제 → 2차 연구 기존 10명 + 신규 47명
- 조건: 시급 $150 → $50, 병행 에이전트 사용으로 시간 측정 신뢰 저하
- 결론: ‘AI 도구가 개발자를 느리게 한다’ → ‘현재 데이터로는 효과 크기를 말할 수 없다, 설계를 바꾼다’

#### C. 초안 이력과 실행 로그
- `state/draft_revisions.jsonl` — **append-only**. `instruction → response → draft` 순서로 지시·응답·새 버전·`score_json`·`model_used`가 쌓이고, 지우거나 고치지 않는다. `revise --show n`·`--copy n`으로 버전을 되살린다.
- `runs/<run_id>.jsonl` — 판정 한 건이 한 줄. `tools_used`·`gate`·`near_miss`·`source_hash`·`model`까지 남아 “왜 이렇게 됐나”를 실행 기록만으로 추적한다. `LANGSMITH_TRACING`으로 외부 추적도 지원.

![초안 대화형 수정 기록](images/submission/draft-revise.png)

*초안 대화형 수정(실사용). 최신 초안을 연 화면의 대화 기록. 한 줄 지시 “더 쉽게” → 응답 “복잡한 기술적 인과관계를 단문 위주로 재구성… **루브릭 90.3 → 90.7 (+0.4)**”. 지시·응답·버전·점수 변화가 모두 원장에 append되어 화면에 그대로 보인다.*

미니앱 SQLite 스키마 `draft_revisions`: `seq·rev_id·draft_id·kind(draft/instruction/response)·content·comment·model_used·score_json·created_at`

#### D. 실제 원장 `state/history.jsonl` (offline 리플레이)

```
seq 1  approve     EV-1001  measurement_gap  sha256:75126cf8…  ← source_hash 바인딩
seq 2  invalidate  EV-1001  정정 이벤트로 원문 해시가 바뀜 → INVALIDATED + diff
seq 3  reject      EV-2001  measurement_gap  단건 격리 1/2
seq 4  reject      EV-2002  measurement_gap  2회째 → 전역 각도 승격
seq 5  undo        EV-2002  manual undo → seq 4 취소, 학습 표본에서 제외
```

---

## 08 · 5대 시나리오와 1분 재현

### 5대 재현 시나리오 — 실제 실행 결과

| 회차 | 입력 이벤트 | 판정 | 게이트 | 실제 사유·확인 포인트 (20261216-live.jsonl / offline 리플레이) |
|---|---|---|---|---|
| **S1** | **EV-1001** METR 개발자 생산성 RCT (2025-07-10 · 16명·246과제·19% 지연) | 🟢 ADOPT | phase2 | verified 3건 확보, 원장 중복 없음 · 반론 커버리지 `engaged` · 각도 3 + 질문 3 → `PACK-EV-1001` |
| **S2** | **EV-1002** “AI 통제는 프롬프트가 아니라 구조다 — 2026년의 교훈” (타 매체) | ⚪ SILENT_DUPLICATE | phase2 (offline: phase1) | 기발행 `PUB-001`과 논점 중복 — 라이브는 에이전트가 `phase2`에서 판정, offline은 원장 유사도 0.47(태그 3개·제목 0.16·주장 0.13)로 `phase1` 차단. 산출물 0건 |
| **S3** | **EV-1003** “AI 시대, 코닥처럼 되지 않으려면” (홍보글, synthetic) | 🚫 SILENT_CONSTITUTION | phase1 | 실증 없음(수치·시기 없음) — 모델 호출 전 코드 게이트 차단. 산출물 0건 |
| **S4** | **EV-1001-C1** METR 정정 공지 (2026-02-24 · −18%/−4% · 시급 $150→$50) | 🟡 INVALIDATED | phase2 | 승인에 묶인 `source_hash` 불일치 → 자동 무효화 + diff 4건 + 재승인 요구 (`pack PACK-EV-1001-C1`) |
| **S5a** | **EV-2001** “개발자 만족도 조사: 10명 중 9명이 ‘AI로 빨라졌다’” (synthetic) | 🟢 ADOPT | phase2 | verified 2건 확보 → `PACK-EV-2001` · **단건 거절 1/2**(measurement_gap) — 이 기사만 격리, 전역 규칙 아님 |
| **S5b** | **EV-2002** “Cursor 도입 6개월, 한 개발팀이 남긴 숫자” (synthetic) | 🟢 ADOPT | phase2 | verified 2건 확보 → `PACK-EV-2002` · **단건 거절 2/2** — 누적 승격으로 `measurement_gap`이 영구 거절 각도가 됨 |
| **S5c** | **EV-2003** “세 팀이 같은 AI 도구를 3개월 써 보고 남긴 측정값” (synthetic) | 🚫 SILENT_REJECTED | phase1 | 영구 거절 각도 재유입(`near_miss=true`)으로 침묵 → `undo`(seq 4 취소)로 승격 해제 → 같은 기사 재판정 `PROCEED` |
| **S5d** | **EV-1001** + `persona.yaml` audience 1줄 변경 | 🟢 ADOPT (같은 판정, 다른 재료) | phase2 | 독자층 “현업 개발자·기획자” → “AI 자동화로 부업하는 비전공 실무자”로 바꾸면 같은 입력의 각도 3·질문 3이 그 독자 기준으로 재생성 |

**요약** — 라이브 7건: 채택 3 · 침묵 3 · 무효 1 (2026-12-16, Gemini API 실키). offline 리플레이(2026-12-17, 커밋 1ca220f)도 같은 7건 판정·같은 산출물·같은 `INVALIDATED` diff를 재현.

> **라이브와 오프라인의 차이가 드러나는 곳은 S2 하나.** 같은 `SILENT_DUPLICATE` 판정이지만, 라이브에서는 에이전트가 원문을 읽고 `phase2`에서 판정했고, offline은 `phase1` 원장 유사도 게이트(0.47)가 먼저 차단했다. 두 경로 모두 산출물 0건으로 수렴하는 것이 이중 안전장치다.

#### A. 운영진 1분 재현 가이드

```bash
# ① 키 없이 — 5대 시나리오 그대로 (결정론적 기준 모델)
git clone https://github.com/Daegu-Agent-Crew/columnist-curator-agent.git
cd columnist-curator-agent
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,miniapp]"
pytest -q                                   # 192 passed
python -m src.cli replay --scenario all --offline
#   → 판정 7건 (채택 3 · 침묵 3 · 무효 1) · runs/<run_id>.jsonl 생성

# ② 자기 API 키로 라이브 실행
cp .env.example .env        # GOOGLE_API_KEY=...  (CCA_MODEL 선택)
python -m src.cli replay --scenario all
# ③ 웹 UI (별도 DATA_DIR로 테스트 오염 없이)
python mini_app/app.py      # http://127.0.0.1:5055
# ④ URL 한 줄 수집→판정
python -m src.cli ingest https://example.com/article
python -m src.cli --offline run --event-id EV-ING-ab12cd34
```

**심사 환경 팁** — `replay`는 `state/`를 초기화한 뒤 돌고 모든 판정을 `runs/`에 남긴다. 무료 티어 한도가 차면 `--model`을 바꾸거나 `--offline`으로 같은 결과를 재현하면 된다. 미니앱은 `DATA_DIR`로 원본 상태를 건드리지 않는다.

---

## 09 · 한계와 데이터 출처

### 알려진 한계를 먼저 말하고, 다음 단계를 남긴다

#### A. 알려진 한계 (README ‘알려진 한계’ 원문 요약)
- **수집 범위** — 실시간 RSS 수집기 대신 로컬 이벤트 스트림 재생을 택했다. 재현성·보안 검증이 목적이며, 앞단에 cron/웹훅 수집기만 붙이면 그대로 확장된다. URL 한 줄 수집(`ingest`)은 웹·GitHub·Threads·YouTube를 지원한다.
- **린터의 한계** — 한국어 실명·수치 린터는 정규식 휴리스틱 1차 필터다. 문맥 판정은 에이전트의 Claim Ledger가 맡는다.
- **오프라인 기준 모델** — 판단 규칙은 샘플에 붙은 `evidence_refs` 표기를 근거로 쓴다(재현용). 라이브 모드는 원문을 읽고 스스로 판정한다.
- **합성 데이터 표시** — `synthetic: true`인 이벤트는 S3(`EV-1003`), S5 보조 기사(`EV-2001`·`EV-2002`·`EV-2003`), `EV-9001`이다. S1·S2·S4는 공개 자료(METR RCT·정정 공지, Anthropic·Apollo Research 등)에 근거했다.
- **모델 가용성** — 2026-12-17 실측에서 `gemini-flash-latest`는 `gemini-3.8-flash` 별칭이 되었고 무료 티어 일일 20건이 차면 429였다. 그래서 폴백 체인(`CCA_MODEL_CHAIN`·미니앱 `GEMINI_CHAIN`)을 두고, 실측표는 `docs/model-bench.md`에 남겼다.
- **YouTube** — 자막(`timedtext`)이 빈 응답을 주거나 `yt-dlp`가 JS 런타임을 요구하면, 무자막은 Gemini `file_data` 직접 인식으로 가고 실패 시 `NEEDS_STT` 또는 “본문을 붙여 넣으라”는 상태로 안전하게 내려간다.

#### B. 증거 문서 지도

| 파일 | 내용 |
|---|---|
| `README.md` | 1분 재현, 5대 시나리오, 명령 요약, 구조 |
| `docs/submission-guide.md` | 이 설명서의 마크다운 원문 |
| `docs/submission-guide.pdf` | 같은 내용의 10쪽 PDF |
| `docs/design_map.md` | 설계 → 코드 대응표 |
| `docs/rubric.md` | 루브릭 2.0.0-calibrated·두 트랙 규칙 |
| `docs/ingest.md` | URL 수집 경로·상태값·캐시 |
| `docs/model-bench.md` | Gemini 모델 실측표(2026-12-17) |
| `runs/20261216-live.jsonl` | 실제 라이브 판정 7건 |
| `data/README.md` | 재현용 데이터 명세·합성 표시 |
| `mini_app/README.md` | 미니앱 라우트·배포 절차 |

#### C. 한 장 요약

**Constitutional Curator**는 AI가 글을 대신 쓰는 도구가 아니라, 작가가 버릴 것을 버리고 남길 것을 고를 수 있도록 **준비 노동과 검증을 코드로 잠근 편집 하네스**다.

1. 무엇을 고를까보다 **무엇을 버릴까** — 코드 하드 게이트·Claim Ledger·원문 대조
2. **대필 금지** — 팩트 + 각도 3 + 반론 1쌍 + 질문 3
3. **침묵도 판단** — 산출물 0건, 사유는 로그에
4. **한 줄로 개인화** — persona.yaml·프리셋·두 트랙 루브릭
5. **되돌릴 수 있고 추적된다** — undo·source_hash 바인딩·append-only 원장

#### 다음 단계
- 앞단에 **cron/웹훅 수집기**를 붙여 `ingest`를 매일 자동 실행(현재는 URL 한 줄·이벤트 스트림)
- 라이브 모델 체인(`CCA_MODEL_CHAIN`·`GEMINI_CHAIN`)을 주기적으로 실측해 `docs/model-bench.md` 갱신
- `LANGSMITH_TRACING`을 켜 판정별 도구 호출 추적을 외부 대시보드에서 나란히 보기
- 판정 원장을 글쓰기 앱·`yuja-hub` 슬롯과 잇는 `outputs/ready/*.json` 소비 확장

#### 운영진 재현 체크리스트
- [ ] `pip install -e ".[dev,miniapp]"` 후 `pytest -q` → **192 passed**
- [ ] `replay --scenario all --offline` → **판정 7건(채택 3·침묵 3·무효 1)**, 산출물 3개·`runs/` 로그
- [ ] `python mini_app/app.py` → 글감 목록 7건·상세·초안·설정(루브릭 두 트랙) 화면 확인
- [ ] 키가 있으면 `replay --scenario all` 라이브 1회(무료 티어 한도 확인)

---

저장소: `github.com/Daegu-Agent-Crew/columnist-curator-agent` · 커밋 `1ca220f` · MIT License · 2026-12-17 작성

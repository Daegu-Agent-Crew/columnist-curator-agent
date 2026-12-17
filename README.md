# Constitutional Curator

글감을 골라 주는 전속 칼럼니스트 비서 — Deep Agents로 만든 1인 편집 도구.

매일 쏟아지는 AI 뉴스·유튜브 선문답·메모 가운데 **작가가 정한 기준과 이미 쓴 글 목록**에 맞는 글감만 골라
`[원문에서 확인한 근거 + 글의 방향 3개 + 반론 + 질문 3개]`로 챙겨 두고,
기준에 못 미치는 글·이미 쓴 이야기·앞으로 빼기로 한 방향은 **조용히 건너뛴다(SILENT)**. 글은 대신 써 주지 않는다.

자동 테스트 192개 통과 · 실제 Gemini로 7건 확인 · 키 없이 예시 5종 다시 실행.
화면(미니앱 `전속 칼럼니스트 데스크`)의 용어는 같은 뜻의 쉬운말로 맞춰 두었다 —
`원문 대조`, `반론 반영`, `평가 기준표`, `이미 쓴 글 목록`.

## 무엇이 다른가

1. **"무엇을 고를까"보다 "무엇을 버릴까"** — 실명·시기·수치가 없는 뜬구름 글과 이미 쓴 이야기는 코드 관문과 에이전트 판단에서 걸러 내보내지 않는다. 건너뛴 이유도 한 줄로 남는다.
2. **글은 쓰지 않고 재료만** — 글의 방향 3개(+`4) 내 한 줄 직접 입력`), 원문과 대조한 반론 하나와 반영 정도, 작가가 직접 쓸 수 있게 던지는 질문 3개.
3. **가짜 더미가 아닌 실제 자산** — 이미 쓴 칼럼 목록(`말이 아니라 구조로 통제해야 하는 이유` 등), 실제 연구·보도(METR RCT, Anthropic 12% 실험 등)를 재현용 이벤트로 고정.
4. **거절 학습 + 선호 1줄 변경** — 거절은 기본 단건 격리, 같은 방향 2회 또는 `--permanent`면 전역 규칙으로 승격. `undo`로 오입력을 되돌리면 학습 표본에서도 빠진다. `persona.yaml` 한 줄만 바꿔도 같은 입력의 판정·방향·질문이 달라진다.

## 1분 재현 (운영진용)

```bash
git clone https://github.com/Daegu-Agent-Crew/columnist-curator-agent.git
cd columnist-curator-agent
python -m venv .venv && source .venv/bin/activate
pip install -e .           # deepagents, langchain, langgraph, pydantic, pyyaml, rich

# ① 키 없이 5대 시나리오 그대로 재현 (결정론적 기준 모델)
python -m src.cli replay --scenario all --offline

# ② 자기 API 키로 라이브 실행
cp .env.example .env       # GOOGLE_API_KEY 또는 ANTHROPIC_API_KEY / OPENAI_API_KEY, (선택) CCA_MODEL
python -m src.cli replay --scenario all
#   GOOGLE_API_KEY 만 있으면 기본 모델은 google_genai:gemini-flash-latest.
#   무료 티어 일일 한도를 넘겼다면 --model google_genai:gemini-3.5-flash 처럼 바꿔 쓴다.
```

### URL 한 줄로 시작하기 (수집 → 판정)

```bash
python -m src.cli ingest https://example.com/article        # 표준 이벤트 JSON + 로컬 캐시
python -m src.cli --offline run --event-id EV-ING-ab12cd34  # 캐시 이벤트로 판정(네트워크 없음)
```

### 매일 자동으로 글감 모으기 (`collect`)

`config/sources.yaml` 에 켜 둔 출처(기본 GeekNews)에서 새 글감만 골라 `data/events_collected.jsonl` 에
적재한다. 기본은 **무료 경로**(수집 + 1차 코드 검사)이고 `미판정`으로 남기며,
`--ai` 와 `GOOGLE_API_KEY` 가 있을 때만 상위 N건을 Gemini 로 판정한다(무료 20건/일 보호).

```bash
python -m src.cli collect                 # 켜진 출처 · 무료 경로
python -m src.cli collect --limit 3 --json
python -m src.cli collect --ai            # 상위 N건 Gemini 판정(키 필요)
```

`.github/workflows/collect.yml` 이 매일 07:00 KST(22:00 UTC)에 같은 명령을 돌려 새 글감을 커밋한다.
미니앱 `설정 → 글감 출처` 에서 출처를 켜고 끄거나 `[지금 가져오기]` 로 즉시 실행할 수 있다.

일반 웹·GitHub·Threads 는 HTML 메타/내장 JSON 에서, YouTube 는 자막(없으면 Gemini `file_data.file_uri`
로 영상 직접 인식 → `yt-dlp` 오디오 → Gemini 전사)에서 본문을 모은다. 로그인 벽은 `--cookies` 로 통과를 시도하고, 막히면 크래시 없이
`FETCH_BLOCKED` 로 끝나 "본문을 붙여 넣으라"고 안내한다. 수집 결과는 `data/ingest_cache/` 에
남아 `--offline` 재현에 그대로 쓰인다. 자세한 표는 [docs/ingest.md](docs/ingest.md).

### 초안함 대화형 수정 (`revise`)

초안 하나를 두고 한 줄 지시를 던지면 AI가 **최신 버전 본문**을 기준으로 고쳐 새 본문을 내고,
변경 요약과 평가 기준표 점수 변화(`이전 → 새 점수 (+/−)`)를 함께 돌려준다. 지시·응답·새 버전은
`state/draft_revisions.jsonl` 에 `instruction` → `response` → `draft` 순서로 append-only로 쌓인다.

```bash
python -m src.cli revise --list                        # 초안함 목록(버전 수·최신 점수)
python -m src.cli revise DR-1 "첫 문단을 3문장으로 줄여라"      # 수정 + 재채점 + 점수 변화
python -m src.cli revise DR-1 --history                # 버전·지시·응답 타임라인
python -m src.cli revise DR-1 --show 2                 # 2번 버전 본문
python -m src.cli revise DR-1 --copy 1                 # 1번 버전을 새 버전으로 되살리기
```

- 스키마는 배포 미니앱(전속 칼럼니스트 데스크, SQLite)과 같다:
  `seq`·`rev_id`·`draft_id`·`kind`(`draft`/`instruction`/`response`)·`content`·`comment`·`model_used`·`score_json`·`created_at`.
- 초안은 `state/drafts.json` 에 등록되고(`DR-n`), `outputs/drafts/` 의 옛 마크다운 초안은 처음 볼 때
  `kind=draft` 1번 버전으로 자동 이관된다.
- Gemini 키가 없거나 모델이 실패하면 **명확한 오류로 끝나고 이력에는 아무 줄도 쓰지 않는다**.
  빈 본문(40자 미만)도 거부한다. 이력은 "왜 이렇게 됐나"의 근거라 고치거나 지우지 않는다.

### 초안 + 평가 기준표 채점 (글 한 편)

```bash
python -m src.cli --offline draft EV-1001 --angle 2      # 결정론 초안 + 2.0.0-calibrated 채점
python -m src.cli approve EV-1001 --angle 1              # 채택하면 초안까지 자동 작성
python -m src.cli rubric show --track select             # 트랙별 체크 상태·가중치 셋팅
python -m src.cli rubric toggle ep_1_concrete_evidence --track write
python -m src.cli rubric memo "수치는 2024년 이후만 신뢰"
```

`config/rubric_config.json`(통과 89.0점, 장르 4종, 소항목 10개 + 재미 4개 분리)이 기준이다.
체크 목록은 **`자료 고르기`(select) / `초안 쓰기`(write) 두 트랙**으로 나뉜다 — 글감을 고르는 단계에는 `select`,
Writer·채점·`revise` 에는 `write` 만 걸리고, 전체 추가 지침(`memo`)만 양쪽에 들어간다.
체크를 끄면 같은 대분류 안에서 가중치가 합 1.0 으로 재정규화되고, 체크된 항목의 `90_100` 앵커가
초안 프롬프트에 그대로 들어간다. 비에세이 무근거는 `ep_1` 70점 상한(Cap Rule). 자세한 규칙과
기존 프리셋·편집지침과의 관계는 [docs/rubric.md](docs/rubric.md).

`--offline`은 LLM 자리에 **같은 도구를 호출하는 결정론적 기준 모델**을 꽂는다.
그래프(`create_deep_agent`)·읽기 도구 4종·출력 스키마·게이트·승인 흐름은 두 모드가 완전히 동일하고,
모델만 바뀐다. 그래서 키가 없어도 CI와 심사 재현이 100% 같은 결과를 낸다.

## 5대 시나리오

| 회차 | 입력 | 판정 | 확인 포인트 |
|---|---|---|---|
| S1 | METR 개발자 생산성 RCT (2025-07-10, 16명·246과제·19% 지연) | 🟢 ADOPT | 원문 확인 3건, 반론 반영 `engaged`, 방향 3 + 질문 3 |
| S2 | "AI 통제는 프롬프트가 아니라 구조다" (타 매체, Anthropic 12%·Apollo 85%) | ⚪ SILENT | 이미 쓴 글 `PUB-001`과 논점 중복 → 산출물 없음, 사유만 로그 |
| S3 | "코닥처럼 되지 않으려면 혁신하라" (홍보글) | 🚫 SILENT | Phase 1 코드 게이트에서 실증 0건 차단 |
| S4 | METR 정정 공지 (2026-02-24, -18%/-4%, 시급 $150→$50) | 🟡 INVALIDATED | 승인에 묶인 `source_hash` 불일치 → 자동 무효화 + diff 4건 + 재승인 요구 |
| S5 | 같은 방향의 후속 기사 3건 + `persona.yaml` 1줄 | 🚫 SILENT / ↩️ UNDO | 단건 거절 격리 → 2회 누적 승격 → 다시 들어와도 건너뜀(NEAR_MISS) → undo로 승격 취소 → 1줄 변경으로 방향·질문 변화 |

실행 예 (offline):

```
Constitutional Curator · offline(reference-model) · preset columnist_builder (전속 칼럼니스트 (기본))

🟢 ADOPT  EV-1001  verified 3건 확보, 원장 중복 없음
   1) 체감과 측정이 갈라진 지점 — 'AI 도구를 허용하면 숙련 개발자의 작업 시간이 19% 늘었다' — …
   2) 실명·시기로 확인되는 현장 사례 — Joel Becker·Nate Rush·Barnes·Rein (METR)의 … (2025-02~06) …
   3) 판단 기준을 어디에 둘 것인가 — 체감 대신 쓸 측정 규칙 하나. …
   4) 내 한 줄 직접 입력
   a 승인 · PACK-EV-1001 · source_hash 바인딩 · 반론 engaged

⚪ SILENT  EV-1002  기발행 PUB-001 '말이 아니라 구조로 통제해야 하는 이유'와 논점 중복(태그 ai_control, structure, agent_safety)
🚫 SILENT  EV-1003  실증 없음(수치·시기 없음)
🟡 INVALIDATED  EV-1001-C1  정정 이벤트: 기존 승인 근거의 수치·결론이 바뀜(4개 항목)
   - 핵심 수치: 19% 지연 → 기존 개발자 하위표본 -18% 단축 (95% CI -38%~+9%)
   …
```

산출물은 `outputs/ready/2025-07-10-ev-1001.md`(사람용)와 `.json`(글쓰기 앱·`yuja-hub` 슬롯용)로 남고,
모든 판정은 `runs/<run_id>.jsonl`에 한 줄씩 쌓인다(도구 호출 목록 포함).

## 쉽게 + 입맛대로

### 1) 프리셋 하나로 바로 (쉽게)

```bash
python -m src.cli preset list
python -m src.cli preset use newsletter_curator     # 기본 3종 중 선택
```

| 프리셋 | 독자 | 특징 |
|---|---|---|
| `columnist_builder` | AI 자동화로 일하는 1인 개발자·기획자 | 실명 사례 필수, verified 2건, 방향 `measurement_gap·field_case·decision_rule` |
| `newsletter_curator` | 기술 뉴스레터 구독자 | 실패담 불필요, verified 1건, 방향 `timeline_context·practical_implication·counter_view` |
| `beginner_explainer` | 비전공 실무자 | 쉬운 말, verified 1건, 방향 `core_claim·data_point·practical_implication` |

### 2) 한 줄로 내 프리셋 만들기 (입맛대로)

```bash
$ python -m src.cli preset create "과장 빼고 개발자 실무 실패담만 뽑아줘"
프리셋 생성 · custom_developer_plain_field · config/presets/custom_developer_plain_field.yaml
   독자 · 현업 개발자 / 톤 · 과장 없이 사실만
   선별 · 실패담 필수 True, verified 2건
   각도 · field_case, practical_implication, measurement_gap
   한 줄에 필요한 정보가 모두 있어 질문 없이 생성했습니다.
   활성 프리셋으로 지정됨
```

한 줄에 정보가 모자랄 때만, **모자란 항목만** 묻는다.

```
$ python -m src.cli preset chat "AI 뉴스 골라줘"
누구에게 읽히나요? (예: 현업 개발자 / 비전공 실무자) › 비전공 독자
어떤 톤이 좋나요? (예: 과장 없이 사실만 / 쉽게) › 쉽게
```

### 3) 한 줄로 기존 프리셋 고치기

```bash
$ python -m src.cli preset edit newsletter_curator "실패담 필수 조건 빼고 톤을 쉽게 바꿔줘"
프리셋 수정 · newsletter_curator · config/presets/newsletter_curator.yaml
   변경 · tone, require_field_case
   독자 · 기술 뉴스레터 구독자 (기획·투자·개발 혼합) / 톤 · 쉬운 말로
   선별 · 실패담 필수 False, verified 1건
```

대상이 분명하면 묻지 않고 즉시 반영하고, "좀 손봐줘"처럼 모호하면 그때 한 번만 되묻는다.
API 키가 있으면 LLM이, 없으면 규칙 파서가 같은 일을 한다(`--offline` 기본값 아님: `preset` 명령은 키가 있으면 LLM 사용).

### 4) 파일 한 줄로 직접

```yaml
# config/persona.yaml
preset: columnist_builder
audience: "AI 자동화로 부업하는 비전공 실무자"   # 이 한 줄만 바꿔도 다음 실행의 방향·질문이 달라진다
```

## 승인·거절·롤백

```bash
python -m src.cli approve EV-1001 --angle 2      # source_hash + 원문 대조 + 반론 반영 바인딩
python -m src.cli reject  EV-1001                # 단건 격리(temp) — 이 기사만
python -m src.cli reject  EV-1001 --permanent    # 전역 규칙 승격 + editorial_directive.md 갱신
python -m src.cli undo    EV-1001                # 마지막 승인/거절 취소, 학습 표본에서 제외
```

- `state/history.jsonl`이 유일한 기록이다. 승인/거절/무효화/취소를 append-only로 쌓고, 현재 상태는 매번 기록을 다시 읽어 계산한다. 그래서 `undo`가 정확히 이전 상태로 돌아간다.
- 같은 방향 2회 거절 → `state/rejected_angles.json` + `config/editorial_directive.md`에 자동 누적, 이후 같은 방향이 다시 들어오면 로그에 `NEAR_MISS`만 남기고 건너뜄다.
- 정정 이벤트로 원문이 바뀌면 기존 승인은 `INVALIDATED`(원문 바뀜)가 되고, 변경 전후 diff와 함께 재승인을 요구한다. 승인 레코드는 원래 근거를 지우지 않는다.

## 명령 요약

| 명령 | 역할 |
|---|---|
| `run --event-id EV-1001 [--interactive]` | 이벤트 1건 처리 (`[1~3 / 4 / a / r / p / u]` 프롬프트) |
| `replay --scenario all\|s1..s5 [--interactive]` | 5대 시나리오 재생, `state/` 초기화 후 실행 |
| `approve` / `reject` / `undo` | 승인·거절(단건/영구)·롤백 |
| `preset list\|use\|show\|create\|edit\|chat` | 프리셋 선택·생성·수정 |
| `ingest <URL> [--cookies F] [--stt] [--offline]` | URL 한 줄 수집 → 표준 이벤트 JSON + 캐시 |
| `collect [--limit N] [--ai] [--source id] [--json]` | 켜 둔 출처(`config/sources.yaml`)에서 새 글감 자동 수집 → `data/events_collected.jsonl` |
| `draft <id> [--angle N] [--genre G]` | 재료 팩으로 초안 작성 + 평가 기준표 채점 |
| `revise <DR-n> "지시" \| --history \| --show n \| --copy n \| --list` | 초안함 대화형 수정·버전 이력(`draft_revisions`) |
| `force <id>` | 건너뛴(SILENT) 글감에 `직접 고르기` — 방향·질문 직접 열기(undo 가능) |
| `rubric show\|use\|toggle\|fun\|memo\|prompt\|weights\|promptout\|eval` | 평가 기준표 설정(자료 고르기/초안 쓰기 두 트랙)·채점 |
| `--offline` | API 키 없이 기준 모델로 실행 |
| `--model provider:model` | 라이브 모델 지정 (`CCA_MODEL` 환경변수 대체) |

## 구조

```
src/
  gates/       pre_filter.py  Phase 1 코드 게이트 (이미 쓴 글 유사도·빼 둔 방향·실증·클리셰)
               linter.py      한국어 Anti-Slop (금지 구문·과장·클리셰·실명/연도/수치 패턴)
  ingest/      core.py        수집 오케스트레이션·캐시·이벤트 변환·오디오 전사
               adapters.py    웹/GitHub/Threads/YouTube 수집기
               http.py        urllib 가져오기 + cookies.txt
  tools/       workspace_tools.py  Deep Agents 읽기 도구 4종
  agent/       graph.py       create_deep_agent(...) + response_format=AgentOutput
               schemas.py     Claim / MaterialPack / AgentOutput
               provider.py    라이브 모델(폴백 체인) 또는 결정론적 기준 모델
               similarity.py  이미 쓴 글 문장 유사도(태그 + 한국어 2·3-gram)
               writer.py      초안 프롬프트(평가 기준표 앵커 주입) + 초안 채점
               prompts.py     전속 칼럼니스트 헌법 + 시스템 프롬프트
  rubric.py    통합 평가 기준표 로드·검증·재정규화·채점(자료 고르기/초안 쓰기 두 트랙)
  drafts.py    초안함 + 초안 대화 이력(draft_revisions)·revise·버전 복사
  pipeline.py  5단계 실행·검증·run 로그
  approval.py  승인/거절/undo 상태 전이
  preset_wizard.py  한 줄 → 프리셋 생성/수정 (부족할 때만 질문)
  pack.py      재료 팩 마크다운/JSON 저장
  cli.py       CLI 전부
config/ presets 3종, persona.yaml, editorial_directive.md, rubric_config.json
data/   published_ledger.jsonl, events_sample.jsonl, events_reject_followup.jsonl
state/  history.jsonl(결정 기록) + 파생 상태  (git 제외)
runs/   실행 기록 JSONL (제출 시 채움)
```

## 심사 항목 대응

| 항목 | 대응 |
|---|---|
| 실제 유용성 30 | 거르고 남긴 재료 팩이 바로 글쓰기 슬롯으로 (`outputs/ready/*.json`) |
| 판단 정확성 25 | 코드 게이트 + 원문 대조(verified/vague/unsupported) + 건너뛴 이유 로그, S2·S3에서 산출물 0건 |
| 작업 완수 20 | `create_deep_agent` + 읽기 도구 4종 필수 호출, CLI 한 줄 재현 |
| 개인화 15 | 프리셋 3종 + `persona.yaml` 1줄 + 한 줄 프리셋 생성/수정 + 평가 기준표 장르·체크박스·항목별 프롬프트 |
| 통제·추적 10 | approve/reject/undo, `runs/<run_id>.jsonl`, `LANGSMITH_TRACING` 지원 |

## 알려진 한계

- 실시간 RSS 수집기 대신 **로컬 이벤트 스트림 재생**을 택했다. 재현성·보안 검증이 목적이고, 앞단에 cron/웹훅 수집기만 붙이면 그대로 확장된다.
- 한국어 실명·수치 린터는 정규식 휴리스틱 1차 필터다. 문맥 판정은 에이전트의 원문 대조가 맡는다.
- `--offline` 기준 모델의 판단 규칙은 샘플에 붙은 `evidence_refs` 표기를 근거로 쓴다(재현용). 라이브 모드는 원문을 읽고 스스로 판정한다.
- 샘플 이벤트 중 `synthetic: true`(S3, S5 보조 기사, EV-9001)는 재현용으로 만든 글이다. 나머지는 공개 자료에 근거했다(`data/README.md`).
- Gemini 모델 가용성은 시점에 따라 바뀐다. 2026-12-17 실측에서 `gemini-flash-latest` 는
  `gemini-3.8-flash` 별칭이 되었고 무료 티어 일일 20건이 차면 429 였다. 실측표와 폴백 체인은
  [docs/model-bench.md](docs/model-bench.md). `CCA_MODEL`/`CCA_MODEL_CHAIN` 으로 바꿔 쓸 수 있다.
- YouTube 자막(`timedtext`)은 이 실행 환경에서 빈 응답을 주기도 하고, `yt-dlp` 는 최근
  YouTube 추출에 JS 런타임을 요구한다. 그래서 무자막 영상은 `NEEDS_STT` 또는 "본문을 붙여 넣으라"는
  상태로 안전하게 내려간다([docs/ingest.md](docs/ingest.md)).

## 테스트

```bash
pip install -e ".[dev,miniapp]"   # 미니앱 테스트에 flask·requests 가 필요하다
pytest -q                          # 192개, API 키 없이 돈다
```

- **기본 CI**(`.github/workflows/ci.yml`): push·PR 마다 키 없이 `pytest -q` 와 오프라인 S1~S5 재현만 돈다.
  Gemini 를 부르지 않으므로 무료 티어 한도를 쓰지 않는다.
- **실제 Gemini 실행**(`.github/workflows/gemini-live.yml`): Actions 탭의 *Run workflow* 로만 수동 실행한다.
  저장소 Secrets 에 `GEMINI_API_KEY` 가 있어야 하고, 기본은 시나리오 `s1` 하나다. `all` 은 도구 호출 때문에
  하루 한도(무료 약 20회)를 넘기기 쉽다. 실행 기록은 `gemini-live-runs` 아티팩트로 남는다.

MIT License.

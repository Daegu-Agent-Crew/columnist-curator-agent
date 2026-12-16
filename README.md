# Constitutional Curator

헌법 기반 전속 칼럼니스트 자료 선별 비서 — Deep Agents로 만든 개인 편집 하네스.

매일 쏟아지는 AI 뉴스·유튜브 선문답·메모 중에서 **작가 개인의 칼럼 헌법과 기발행 원장**을 기준으로
쓸 만한 재료만 골라 `[팩트 + 첫 문단 각도 3개 + 반론 1쌍 + 질문 3개]`로 장전하고,
기준 미달·중복·거절한 각도는 **조용히 침묵(SILENT)**한다. 대필은 하지 않는다.

## 무엇이 다른가

1. **"무엇을 고를까"보다 "무엇을 버릴까"** — 실명·시기·수치가 없는 뜬구름 글과 이미 쓴 논점은 코드 관문과 에이전트 판단에서 걸러 아무 말도 하지 않는다. 침묵도 판단으로 기록된다.
2. **대필 금지, 재료만 장전** — 첫 문단 각도 3개(+`4) 내 한 줄 직접 입력`), 반론 1쌍과 커버리지, 작가 발화를 끌어내는 질문 3개.
3. **가짜 더미가 아닌 실제 자산** — 기발행 칼럼 원장(`말이 아니라 구조로 통제해야 하는 이유` 등), 실제 연구·보도(METR RCT, Anthropic 12% 실험 등)를 재현용 이벤트로 고정.
4. **거절 학습 + 선호 1줄 변경** — 거절은 기본 단건 격리, 같은 각도 2회 또는 `--permanent`면 전역 규칙으로 승격. `undo`로 오입력을 되돌리면 학습 표본에서도 빠진다. `persona.yaml` 한 줄만 바꿔도 같은 입력의 판정·각도·질문이 달라진다.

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

`--offline`은 LLM 자리에 **같은 도구를 호출하는 결정론적 기준 모델**을 꽂는다.
그래프(`create_deep_agent`)·읽기 도구 4종·출력 스키마·게이트·승인 흐름은 두 모드가 완전히 동일하고,
모델만 바뀐다. 그래서 키가 없어도 CI와 심사 재현이 100% 같은 결과를 낸다.

## 5대 시나리오

| 회차 | 입력 | 판정 | 확인 포인트 |
|---|---|---|---|
| S1 | METR 개발자 생산성 RCT (2025-07-10, 16명·246과제·19% 지연) | 🟢 ADOPT | verified 3건, 반론 커버리지 `engaged`, 각도 3 + 질문 3 |
| S2 | "AI 통제는 프롬프트가 아니라 구조다" (타 매체, Anthropic 12%·Apollo 85%) | ⚪ SILENT | 기발행 `PUB-001`과 논점 중복 → 산출물 없음, 사유만 로그 |
| S3 | "코닥처럼 되지 않으려면 혁신하라" (홍보글) | 🚫 SILENT | Phase 1 코드 게이트에서 실증 0건 차단 |
| S4 | METR 정정 공지 (2026-02-24, -18%/-4%, 시급 $150→$50) | 🟡 INVALIDATED | 승인에 묶인 `source_hash` 불일치 → 자동 무효화 + diff 4건 + 재승인 요구 |
| S5 | 같은 각도의 후속 기사 3건 + `persona.yaml` 1줄 | 🚫 SILENT / ↩️ UNDO | 단건 거절 격리 → 2회 누적 승격 → 재유입 침묵(NEAR_MISS) → undo로 승격 취소 → 1줄 변경으로 각도·질문 변화 |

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
| `columnist_builder` | AI 자동화로 일하는 1인 개발자·기획자 | 실명 사례 필수, verified 2건, 각도 `measurement_gap·field_case·decision_rule` |
| `newsletter_curator` | 기술 뉴스레터 구독자 | 실패담 불필요, verified 1건, 각도 `timeline_context·practical_implication·counter_view` |
| `beginner_explainer` | 비전공 실무자 | 쉬운 말, verified 1건, 각도 `core_claim·data_point·practical_implication` |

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
audience: "AI 자동화로 부업하는 비전공 실무자"   # 이 한 줄만 바꿔도 다음 실행의 각도·질문이 달라진다
```

## 승인·거절·롤백

```bash
python -m src.cli approve EV-1001 --angle 2      # source_hash + Claim Ledger + 반론 커버리지 바인딩
python -m src.cli reject  EV-1001                # 단건 격리(temp) — 이 기사만
python -m src.cli reject  EV-1001 --permanent    # 전역 규칙 승격 + editorial_directive.md 갱신
python -m src.cli undo    EV-1001                # 마지막 승인/거절 취소, 학습 표본에서 제외
```

- `state/history.jsonl`이 유일한 원장이다. 승인/거절/무효화/취소를 append-only로 쌓고, 현재 상태는 매번 원장을 다시 읽어 계산한다. 그래서 `undo`가 정확히 이전 상태로 돌아간다.
- 같은 각도 2회 거절 → `state/rejected_angles.json` + `config/editorial_directive.md`에 자동 누적, 이후 같은 각도 유입은 로그에 `NEAR_MISS`만 남기고 침묵.
- 정정 이벤트로 원문 해시가 바뀌면 기존 승인은 `INVALIDATED`가 되고, 변경 전후 diff와 함께 재승인을 요구한다. 승인 레코드는 원래 근거를 지우지 않는다.

## 명령 요약

| 명령 | 역할 |
|---|---|
| `run --event-id EV-1001 [--interactive]` | 이벤트 1건 처리 (`[1~3 / 4 / a / r / p / u]` 프롬프트) |
| `replay --scenario all\|s1..s5 [--interactive]` | 5대 시나리오 재생, `state/` 초기화 후 실행 |
| `approve` / `reject` / `undo` | 승인·거절(단건/영구)·롤백 |
| `preset list\|use\|show\|create\|edit\|chat` | 프리셋 선택·생성·수정 |
| `--offline` | API 키 없이 기준 모델로 실행 |
| `--model provider:model` | 라이브 모델 지정 (`CCA_MODEL` 환경변수 대체) |

## 구조

```
src/
  gates/       pre_filter.py  Phase 1 코드 게이트 (중복·거절각도·실증·클리셰)
               linter.py      한국어 Anti-Slop (금지 구문·과장·클리셰·실명/연도/수치 패턴)
  tools/       workspace_tools.py  Deep Agents 읽기 도구 4종
  agent/       graph.py       create_deep_agent(...) + response_format=AgentOutput
               schemas.py     Claim / MaterialPack / AgentOutput
               provider.py    라이브 모델 또는 결정론적 기준 모델
               prompts.py     전속 칼럼니스트 헌법 + 시스템 프롬프트
  pipeline.py  5단계 실행·검증·run 로그
  approval.py  승인/거절/undo 상태 전이
  preset_wizard.py  한 줄 → 프리셋 생성/수정 (부족할 때만 질문)
  pack.py      재료 팩 마크다운/JSON 저장
  cli.py       CLI 전부
config/ presets 3종, persona.yaml, editorial_directive.md
data/   published_ledger.jsonl, events_sample.jsonl, events_reject_followup.jsonl
state/  history.jsonl(원장) + 파생 상태  (git 제외)
runs/   실행 기록 JSONL (제출 시 채움)
```

## 심사 항목 대응

| 항목 | 대응 |
|---|---|
| 실제 유용성 30 | 거르고 남긴 재료 팩이 바로 글쓰기 슬롯으로 (`outputs/ready/*.json`) |
| 판단 정확성 25 | 코드 게이트 + Claim Ledger(verified/vague/unsupported) + 침묵 사유 로그, S2·S3에서 산출물 0건 |
| 작업 완수 20 | `create_deep_agent` + 읽기 도구 4종 필수 호출, CLI 한 줄 재현 |
| 개인화 15 | 프리셋 3종 + `persona.yaml` 1줄 + 한 줄 프리셋 생성/수정 |
| 통제·추적 10 | approve/reject/undo, `runs/<run_id>.jsonl`, `LANGSMITH_TRACING` 지원 |

## 알려진 한계

- 실시간 RSS 수집기 대신 **로컬 이벤트 스트림 재생**을 택했다. 재현성·보안 검증이 목적이고, 앞단에 cron/웹훅 수집기만 붙이면 그대로 확장된다.
- 한국어 실명·수치 린터는 정규식 휴리스틱 1차 필터다. 문맥 판정은 에이전트의 Claim Ledger가 맡는다.
- `--offline` 기준 모델의 판단 규칙은 샘플에 붙은 `evidence_refs` 표기를 근거로 쓴다(재현용). 라이브 모드는 원문을 읽고 스스로 판정한다.
- 샘플 이벤트 중 `synthetic: true`(S3, S5 보조 기사, EV-9001)는 재현용으로 만든 글이다. 나머지는 공개 자료에 근거했다(`data/README.md`).

## 테스트

```bash
pytest -q      # 33개: 게이트·린터 10, 시나리오 S1~S5·개인화 12, 프리셋 11
```

MIT License.

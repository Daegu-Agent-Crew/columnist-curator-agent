> **과거 버전 설명서입니다.** 현재 미니앱은 전체 자료를 읽는 Deep Agents 경로로 개편됐습니다.
> 아래 8쪽 문서와 기존 PDF를 최신 제출본으로 사용하지 마세요. 현재 구현과 한계는 [material-workflow.md](material-workflow.md)를 확인하세요.

# Constitutional Curator — 제출 설명서 (8쪽)

> **2026 LangChain Personal Agent Hackathon** 출품 설명서 · A4 8쪽
> 저장소 `Daegu-Agent-Crew/columnist-curator-agent` · 커밋 `1ca220f` · MIT License · 2026-12-17
> 같은 내용의 PDF: [`docs/submission-guide.pdf`](submission-guide.pdf)
>
> 이 문서의 수치·판정·화면은 커밋 `1ca220f`를 실제로 실행해 얻었다. 2026-12-17에 `pytest -o addopts="" -q`로 **192 passed**(13개 파일), `replay --scenario all --offline`으로 **판정 7건**을 다시 확인했다.

---

## 1쪽 · 표지 — 한 줄 정의

# Constitutional Curator

**대필 대신 엄격한 선별·반론·질문 3개만 남기는 전속 칼럼니스트 비서**

| 192 | 7 | 1분 |
|---|---|---|
| pytest passed · 13개 테스트 파일 | 실제 Gemini 라이브 판정 · 채택 3 · 침묵 3 · 무효 1 | 키 없이 5대 시나리오 · `replay --offline` |

**1분 재현 — 그대로 세 줄**

```bash
git clone https://github.com/Daegu-Agent-Crew/columnist-curator-agent && cd columnist-curator-agent
pip install -e ".[dev,miniapp]"
pytest -q && python -m src.cli replay --scenario all --offline
```

같은 명령이 5대 시나리오 7건을 다시 냅니다 — 키도, 네트워크도 없이.
웹 UI는 `python mini_app/app.py` → `http://127.0.0.1:5055`

---

## 2쪽 · 심사 배점 다섯 항목, 한 표로

| 배점 | 무엇을 했나 | 증거 위치 |
|---|---|---|
| **실제 유용성** 30 | 하루 한 화면에서 글감 고르기 → 각도 채택 → 초안. 같은 엔진의 CLI 11계열. | p3 화면 · `mini_app/app.py` |
| **판단 정확성·침묵** 25 | 모델 호출 전 코드 게이트, `verified` 주장 원문 대조, 침묵엔 사유 한 줄. | p4 · `src/gates/pre_filter.py` |
| **작업 완수·재현성** 20 | 키 없이 `--offline` 리플레이로 라이브와 같은 7건 판정. 192 passed. | p6 · `runs/20261216-live.jsonl` |
| **개인화** 15 | `persona.yaml` 한 줄로 각도·질문 재생성. 루브릭 선별/작성 두 트랙. | p5 · `config/persona.yaml` |
| **통제·추적** 10 | 단건↔영구 거절 이원화, `undo`, 정정 시 승인 자동 무효. append-only 원장. | p6 · `state/history.jsonl` |

> “이 글이 좋은지는 내가 정한다.
> 기계는 재료를 장전하거나, 조용히 침묵할 뿐이다.”

표의 증거 위치는 저장소 파일과 이 설명서 쪽수입니다. 모든 수치·화면은 커밋 `1ca220f`를 실제로 실행해 얻었습니다.

---

## 3쪽 · 실제 유용성 30 — 고르고, 각도를 정하고, 문장은 내가 쓴다

| 글감 목록 | 글감 상세 |
|---|---|
| ![글감 목록](images/submission/list.png) | ![정정된 글감 상세와 이 각도 채택](images/submission/detail-invalidated.png) |

- **① 글감 목록** — 상태 필터 하나, `＋ URL로 글감 추가` 한 줄. 카드에는 메타 라벨·제목·`›`만 둔다.
- **② 글감 상세** — 정정 경고는 접지 않고, 라디오로 각도, 주 버튼은 `이 각도 채택` 하나.

Flask 단독 실행, 커밋 `1ca220f`의 화면을 390×844로 캡처. 채택하면 재료 팩이 `outputs/ready/*.json`으로 글쓰기 슬롯에 꽂힙니다 — 대필은 없습니다.

---

## 4쪽 · 판단 정확성과 침묵 25 — 말하기 전에 코드가 먼저 막는다

기준에 못 미치면 팩을 만들지 않습니다. 왜 안 만들었는지는 한 줄로 남깁니다.

**산출물 0건, 사유 한 줄.**

| | |
|---|---|
| **중복** | 기발행 원장과 태그·한국어 2·3-gram 유사도 0.47 → `SILENT_DUPLICATE` |
| **거절 각도** | 영구 거절한 각도가 다시 들어오면 `near_miss`만 남기고 침묵 |
| **실증 없음** | 수치·시기가 없는 글은 모델을 부르기 전에 차단 |
| **진실** | `verified` 주장의 수치가 원문에 없으면 팩 거부 — fail-closed |
| **입구** | URL은 http/https만. 내부망·metadata·리다이렉트 차단, 쿠키는 호스트 일치만 |

**판정은 다섯 가지**

- 🟢 **ADOPT** — 재료 팩 생성
- ⚪ **SILENT_DUPLICATE** — 논점 중복
- 🚫 **SILENT_CONSTITUTION** — 실증·헌법 미달
- 🚫 **SILENT_REJECTED** — 거절 각도 재유입
- 🟡 **INVALIDATED** — 정정으로 승인 무효

산출물 0건이면 사유는 언제나 로그 한 줄.

---

## 5쪽 · 개인화 15 — 한 줄만 바꿔도 각도와 질문이 달라진다

```yaml
# 전 — 프리셋 값
audience: null            # "현업 개발자·기획자"
# 후 — 이 한 줄만 바꿈
audience: "AI 자동화로 부업하는 비전공 실무자"
```

- 전 · 각도 3 — “AI 자동화로 **일하는 1인 개발자·기획자**가 내일 바로 쓰는 판단 문장으로 닫는다.”
- 후 · 각도 3 — “AI 자동화로 **부업하는 비전공 실무자**가 내일 바로 쓰는 판단 문장으로 닫는다.”

| 설정 한 화면 | 초안 수정 |
|---|---|
| ![설정 화면의 Gemini 키와 루브릭 두 트랙](images/submission/settings.png) | ![초안 대화형 수정 기록](images/submission/draft-revise.png) |

- **설정 한 화면** — Gemini 키와 루브릭 `2.0.0-calibrated`(통과 89.0 · 선별 10 · 작성 10). 항목마다 **선별**/​**작성** 두 트랙을 따로 켜고 끈다.
- **초안 수정** — “더 쉽게” 한 줄에 응답과 새 버전(`PASS 90.3 → 90.7`). 지시·버전·점수가 `draft_revisions.jsonl`에 그대로 남는다.

---

## 6쪽 · 5대 재현 시나리오 · 통제와 추적 10 — 키 없이도 같은 판정이 나온다

| 회차 | 입력 | 판정 | 왜 그렇게 됐나 |
|---|---|---|---|
| **S1** | EV-1001 · METR 개발자 RCT | 🟢 ADOPT | verified 3건 · 반론 다룸 · 각도 3+질문 3 → `PACK-EV-1001` |
| **S2** | EV-1002 · 구조 통제 칼럼 | ⚪ SILENT_DUPLICATE | 기발행 `PUB-001`과 유사도 0.47 → 산출물 0건 |
| **S3** | EV-1003 · 코닥 칼럼 | 🚫 SILENT_CONSTITUTION | 실증 없음(수치·시기) → 모델 호출 전 차단 |
| **S4** | EV-1001-C1 · METR 정정 | 🟡 INVALIDATED | `source_hash` 불일치 → diff 4건 + 재승인 |
| **S5** | EV-2001 → 2002 → 2003 | 🚫 SILENT_REJECTED | 단건 1/2 → 2/2 승격 → `undo` 뒤 같은 기사 PROCEED |

**되돌릴 수 있고, 기록은 남는다**

- **거절 이원화** — 한 번은 그 기사만 격리(1/2). 같은 각도 두 번이면 전역 규칙으로 승격(2/2).
- **undo** — 마지막 결정을 취소하면 학습 표본에서도 빠진다. `state/history.jsonl`이 유일한 원장.
- **정정 무효** — 승인에 `source_hash`를 묶어 두어, 원문이 바뀌면 `INVALIDATED`와 diff 4건. 재승인은 사람.

라이브 7건(2026-12-16 Gemini 실키)과 키 없는 리플레이(2026-12-17)가 같은 판정·같은 산출물을 냈습니다.

---

## 7쪽 · 부록 A — 기술 근거: 설계는 어느 파일에 있는가

| 경로 | 역할 |
|---|---|
| `src/gates/` | Phase 1 코드 게이트 — 중복 · 거절 각도 · 실증 없음 · 클리셰 · 원장 유사도 |
| `src/agent/` | `create_deep_agent` · `AgentOutput` · 헌법 프롬프트 · 라이브/기준 모델 |
| `src/tools/` | 읽기 도구 4종 — 원문 · 기발행 원장 · 거절 각도 · 페르소나. 쓰기 도구 없음 |
| `src/pipeline.py` · `pack.py` | 검증(`validate_pack`)과 재료 팩 `outputs/ready/` |
| `src/approval.py` · `store.py` | 승인 · 거절 · `undo`, append-only 원장과 파생 상태 |
| `src/rubric.py` · `drafts.py` | 루브릭 두 트랙, 초안 · 대화형 수정 |
| `src/ingest/` | URL 수집 — 웹 · GitHub · Threads · YouTube, 캐시, SSRF/쿠키 |
| `mini_app/` | 전속 칼럼니스트 데스크 (Flask + SQLite) |
| `config/` · `data/` · `runs/` · `state/` | 헌법 · 프리셋 · 루브릭 / 이벤트 · 기발행 원장 / 판정 로그 / 승인 원장 |

**키 없이 같은 결과 — `replay --offline`**
LLM 자리에 같은 도구를 쓰는 결정론적 기준 모델을 꽂습니다. 그래프 · 도구 · 스키마 · 게이트 · 승인 흐름은 그대로.

```bash
python -m src.cli replay --scenario all --offline
#  → 판정 7건 (채택 3 · 침묵 3 · 무효 1) · runs/<run_id>.jsonl

cp .env.example .env      # GOOGLE_API_KEY=...  → 라이브 판정
python mini_app/app.py    # http://127.0.0.1:5055
```

---

## 8쪽 · 부록 B — 한계와 출처

| | |
|---|---|
| **수집** | 실시간 RSS 대신 로컬 이벤트 스트림 재생. 앞단에 cron·웹훅만 붙이면 확장. |
| **린터** | 한국어 실명·수치 린터는 정규식 1차 필터. 문맥 판정은 Claim Ledger가 맡음. |
| **기준 모델** | 오프라인 판단은 `evidence_refs` 표기 기반(재현용). 라이브는 원문을 읽고 판정. |
| **합성 데이터** | S3·S5 보조 기사는 `synthetic: true`. S1·S2·S4는 공개 자료 근거. |
| **모델** | 무료 티어 일일 20건이 차면 429. 폴백 체인(`CCA_MODEL_CHAIN`)과 실측표를 둠. |

**증거 문서**

| 파일 | 내용 |
|---|---|
| `runs/20261216-live.jsonl` | 실제 Gemini 라이브 판정 7건 (도구 호출 · 게이트 · 사유) |
| `docs/design_map.md` · `rubric.md` | 설계→코드 대응표 · 루브릭 2.0.0-calibrated 두 트랙 |
| `docs/model-bench.md` · `ingest.md` | Gemini 모델 실측표 · URL 수집 경로와 상태값 |
| `data/README.md` · `mini_app/README.md` | 재현용 데이터 명세 · 합성 표시 / 미니앱 라우트 |

**운영진 체크리스트**

- [ ] `pytest -q` → 192 passed
- [ ] `replay --scenario all --offline` → 판정 7건, 산출물 3개
- [ ] `python mini_app/app.py` → 글감 목록·상세·초안·설정

---

`github.com/Daegu-Agent-Crew/columnist-curator-agent` · 커밋 `1ca220f` · MIT License · 2026-12-17

# 통합 글 평가 루브릭 (`2.0.0-calibrated`)

`config/rubric_config.json` 하나가 "무엇이 좋은 글인가"의 단일 진실 원천이다.
`Writing Quality Evaluation Harness 2.0.0-calibrated`(2026-12-17) 정리본을 그대로 옮겼다.

## 구조

| 축 | 소항목 | 비고 |
|---|---|---|
| 1. 전달력과 가독성 | `cr_1_core_message`(0.35) · `cr_2_sentence_rhythm`(0.35) · `cr_3_vocabulary_precision`(0.30) | |
| 2. 논리적 구조와 흐름 | `ls_1_macro_outline`(0.35) · `ls_2_paragraph_cohesion`(0.30) · `ls_3_scannability`(0.35) | 에세이는 `ls_3` 기본 해제 |
| 3. 근거와 설득력 | `ep_1_concrete_evidence`(0.55) · `ep_2_claim_grounding`(0.45) | `ep_1` 에 Cap Rule(70점 상한) |
| 4. 독자 적합성과 간결성 | `ac_1_tone_consistency`(0.45) · `ac_2_density_no_fluff`(0.55) | 보고서 문체 혼용 −15 |

- 장르 프리셋 4종: `report`(10개 체크) · `blog`(9, `cr_3` 제외) · `essay`(8, `ls_3`·`ep_1` 제외) ·
  `marketing_copy`(7).
- 재미 항목 4종(`fun_humor`·`fun_gyeongsang_dialect`·`fun_drip_punchline`·`fun_storytelling_hook`)은
  **표준 점수에 합산하지 않고** `fun_scores` 로 분리한다. `bonus_weight` 를 명시적으로 켰을 때만 섞는다.
  재미 항목은 두 트랙이 함께 쓴다(선별·작성 구분 없음).
- 통과 기준 89.0. 미달이면 `gap_to_pass` 와 가중 감점이 큰 순서의 `priority_fixes`(최대 3개).

## 상태 구조 — 두 트랙(`선별` / `작성`)

`RubricState` 는 체크 목록을 두 벌로 나눠 갖는다. 한 항목이 양쪽에 동시에 켜져 있을 수 있다.

| 필드 | 저장 키 | 뜻 |
|---|---|---|
| `select` | `select_subcriteria` | `선별` 트랙 — Curator 선별 게이트(`run_pre_filter`)와 Phase 2 선별 프롬프트, 미니앱 `api/analyze` |
| `write` | `write_subcriteria` | `작성` 트랙 — Writer 초안 프롬프트(`src/agent/writer.py`), 채점(`score`/`evaluate_text`), `revise` |
| `memo` | `memo` | 항목에 묶이지 않는 전체 추가 지침. **두 트랙 프롬프트에 모두** 들어간다 |
| `prompt_overrides` | `prompt_overrides` | 항목별 프롬프트(공통) — 두 트랙 모두에 들어간다 |
| `track_overrides` | `track_prompt_overrides` | `{"select": {id: 문장}, "write": {id: 문장}}` — 그 트랙에만 들어간다(공통값보다 우선) |
| `checked` | — | 두 트랙 합집합(읽기 호환용). 값을 넣으면 두 트랙이 같은 목록이 된다 |

- 체크 해제는 **트랙 하나 안에서만** 일어나고, 같은 대분류 안에서 남은 항목의 가중치가 합 1.0 이 되도록
  자동 재정규화된다. 대분류의 마지막 항목은 그 트랙에서 끌 수 없다(평가 축이 사라지지 않게).
- `선별` 프롬프트에 `작성` 전용 항목·프롬프트가 섞이지 않고, 그 반대도 마찬가지다. `memo` 만 공통이다.

## 마이그레이션

- 구버전 `state/rubric_state.json`(`checked_subcriteria` 한 목록)은 읽을 때 **`select = write = 기존 목록**
  으로 이관된다. 그 뒤 저장은 두 트랙을 따로 쓰되 `checked_subcriteria` 도 함께 남겨 구버전·미니앱과
  같은 뜻을 유지한다.
- 미니앱(전속 칼럼니스트 데스크)의 SQLite `rubric_state` 도 같은 규칙이다. 한 트랙이 비면 장르 기본값으로
  되돌아가므로, "이전 셋팅이 그대로 동작한다"가 유지된다.

## CLI

```bash
python -m src.cli rubric show --track select      # 트랙별 체크 수·대분류/항목 상태·전체 지침
python -m src.cli rubric use blog                 # 장르 적용(두 트랙 기본값 동시) — 지침·항목 프롬프트는 보존
python -m src.cli rubric toggle ep_1_concrete_evidence --track select|write|both
python -m src.cli rubric memo "수치는 2024년 이후만 신뢰"     # 전체 추가 지침(두 트랙 공통)
python -m src.cli rubric prompt cr_1_core_message --track write "첫 문장에 숫자를 넣어라"
python -m src.cli rubric fun fun_humor            # 재미 항목(별도 트랙, 두 트랙 공통)
python -m src.cli rubric weights --track select   # 유효 가중치·선별 축 비중
python -m src.cli rubric promptout --track write  # 실제로 프롬프트에 들어가는 블록
python -m src.cli rubric eval outputs/drafts/ev-1001-1.md   # 글 한 편 채점(오프라인 결정론, 기본 write)
```

셋팅은 `state/rubric_state.json` 에 저장되고(git 제외), 없으면 프리셋에 맞는 기본 장르를 쓴다.

## 기존 설정과의 관계

| 기존 | 지금 | 관계 |
|---|---|---|
| `config/presets/*.yaml` 3종 | 장르 프로파일 + 체크 목록 | 프리셋은 그대로 동작한다. 장르 기본값만 매핑한다: `columnist_builder`→`essay`, `newsletter_curator`→`blog`, `beginner_explainer`→`blog` |
| `preset edit`(한 줄 수정) | 그대로 | 독자·톤·선별 기준을 한 줄로 고치는 경로는 유지 |
| `config/editorial_directive.md`(거절 학습) | 그대로 | 거절 학습은 별도 축. 루브릭과 겹치지 않는다 |
| `checked_subcriteria`(단일) | `select` / `write` 두 목록 | 읽을 때 자동 이관(위 절) |

## 어디에 걸리나

1. **Curator 선별(`select`)** — `run_pre_filter(..., rubric=(cfg, state))` 가 `select` 트랙의 유효 가중치와
   선별 축 비중(`cr_1`·`ep_1`·`ep_2` 의 실제 비중)을 게이트 결과(`details["rubric"]`)에 남기고,
   비에세이 무근거 차단 사유에 Cap Rule 을 함께 적는다. Phase 2 시스템 프롬프트에도
   `active_criteria_prompt(..., track="select")` 블록이 들어간다.
2. **Writer 초안·채점(`write`)** — `src/agent/writer.py` 가 `write` 트랙의 항목 `90_100` 앵커·트랙 전용
   프롬프트·전체 지침을 초안 프롬프트에 주입하고, 초안 직후 같은 트랙으로 채점해 `priority_fixes` 를 남긴다.
   `revise`(초안함 대화형 수정)도 같은 `write` 트랙으로 프롬프트를 만들고 재채점한다.

```bash
python -m src.cli --offline draft EV-1001 --angle 2        # 결정론 초안 + 채점
python -m src.cli approve EV-1001 --angle 1                # 채택하면 초안까지 자동 작성
python -m src.cli --offline approve EV-1001 --no-draft     # 초안 생략
```

오프라인 채점(`src/rubric.py:evaluate_text`)은 문장 길이·수치·연도·연결어·완충어·문체 혼용 같은
측정 가능한 신호만 쓴다. 같은 글이면 언제나 같은 점수·같은 `priority_fixes` 가 나온다.

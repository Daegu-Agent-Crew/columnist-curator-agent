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
- 통과 기준 89.0. 미달이면 `gap_to_pass` 와 가중 감점이 큰 순서의 `priority_fixes`(최대 3개).

## 체크 해제 = 프롬프트 단위

- 소항목을 끄면 같은 대분류 안에서 남은 항목의 가중치가 합 1.0 이 되도록 자동 재정규화된다.
- 대분류의 마지막 항목은 끌 수 없다(평가 축이 사라지지 않게).
- 체크된 항목의 `description`·`90_100` 앵커·`cap_rule` 이 그대로 평가/생성 프롬프트에 들어간다.
  항목별로 직접 쓴 프롬프트(`prompt_overrides`)가 있으면 그것이 우선한다.

## CLI

```bash
python -m src.cli rubric show                     # 장르 4종·현재 셋팅·체크 상태
python -m src.cli rubric use blog                 # 장르 프로파일 적용(가중치·기본 체크 자동)
python -m src.cli rubric toggle ep_1_concrete_evidence   # 소항목 토글 + 재정규화 결과 출력
python -m src.cli rubric fun fun_humor            # 재미 항목(별도 트랙)
python -m src.cli rubric prompt cr_1_core_message "첫 문장에 숫자를 넣어라"
python -m src.cli rubric weights                  # 유효 가중치·선별 축 비중
python -m src.cli rubric promptout                # 실제로 프롬프트에 들어가는 블록
python -m src.cli rubric eval outputs/drafts/ev-1001-1.md   # 글 한 편 채점(오프라인 결정론)
```

셋팅은 `state/rubric_state.json` 에 저장되고(git 제외), 없으면 프리셋에 맞는 기본 장르를 쓴다.

## 기존 설정과의 관계(마이그레이션)

| 기존 | 지금 | 관계 |
|---|---|---|
| `config/presets/*.yaml` 3종 | 장르 프로파일 + 체크박스 | 프리셋은 그대로 동작한다. 장르 기본값만 매핑한다: `columnist_builder`→`essay`, `newsletter_curator`→`blog`, `beginner_explainer`→`blog` |
| `preset edit`(한 줄 수정) | 그대로 | 독자·톤·선별 기준을 한 줄로 고치는 경로는 유지. 루브릭은 별도 셋팅 |
| `config/editorial_directive.md`(거절 학습) | 그대로 | 거절 학습은 별도 축. 루브릭과 겹치지 않는다 |
| (없음) | `config/rubric_config.json` | 새 단일 원천. `src/rubric.py` 가 검증·재정규화·채점 |

## 어디에 걸리나

1. **Curator 선별** — `run_pre_filter(..., rubric=(cfg, state))` 가 장르·선별 축 비중
   (`cr_1`·`ep_1`·`ep_2` 의 실제 비중)을 게이트 결과에 남기고, 비에세이 무근거 차단 사유에
   Cap Rule 을 함께 적는다. Phase 2 시스템 프롬프트에도 같은 블록이 들어간다.
2. **Writer 초안** — `src/agent/writer.py` 가 체크된 항목의 `90_100` 앵커와 금지 규칙을
   초안 프롬프트에 주입하고, 초안 직후 같은 루브릭으로 채점해 `priority_fixes` 를 남긴다.

```bash
python -m src.cli --offline draft EV-1001 --angle 2        # 결정론 초안 + 채점
python -m src.cli approve EV-1001 --angle 1                # 채택하면 초안까지 자동 작성
python -m src.cli --offline approve EV-1001 --no-draft     # 초안 생략
```

오프라인 채점(`src/rubric.py:evaluate_text`)은 문장 길이·수치·연도·연결어·완충어·문체 혼용 같은
측정 가능한 신호만 쓴다. 같은 글이면 언제나 같은 점수·같은 `priority_fixes` 가 나온다.

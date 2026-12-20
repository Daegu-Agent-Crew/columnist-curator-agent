# 칼럼니스트 데스크 — 제출 설명서 (8쪽)

> **2026 LangChain Personal Agent Hackathon** 제출작 · **팀명** Daegu-Agent-Crew · A4 8쪽
> 저장소 `Daegu-Agent-Crew/columnist-curator-agent` · 제출 고정 태그 `submission-2026-12-20` · 커밋 `9008a4d` · MIT License · 2026-12-20
> 같은 내용의 PDF: [`docs/submission-guide.pdf`](submission-guide.pdf)
>
> 이 문서의 수치·판정·화면은 2026-12-20 `main`에서 실제로 실행해 얻었다. `pytest -q`로 **333 passed**(테스트 파일 27개), `python -m src.materials_replay --output runs/materials-demo`로 **전체 자료 시나리오 7개**, `python -m src.cli replay --scenario all --offline`으로 **판정 7건**을 다시 확인했다. 새 미니앱 경로 라이브 3건은 실제 Gemini `gemini-3.1-flash-lite`로 실행해 `runs/materials-live/materials-live-20261220.json`에 남겼다. 화면은 시연용 시드와 합성 인터뷰, 결정론 대체 모델로 캡처했다 — 라이브 AI 판단 품질의 증거가 아니다.

---

## 1쪽 · 표지 — 한 줄 정의

# 칼럼니스트 데스크

**Constitutional Curator** — 긴 자료를 끝까지 읽고, 내 기준으로 고르게 하고, 문장은 내가 쓴다

| | |
|---|---|
| **대상 사용자** | **긴 글을 쓰는 1인 작가·칼럼니스트** — 기사·영상·보고서를 끝까지 확인해 인용하며 주 1~2회 글을 쓰는 사람 |
| **해결 문제** | 쓰기 전 준비 노동 — 긴 자료를 다 읽고, 이미 쓴 글과 논점이 겹치지 않는지 확인하고, 원문에서 인용할 문장을 다시 찾는 일 |
| **사용 전** | 링크를 훑어 앞부분만 읽고 요약에 의존해 인용한다. 이미 쓴 논점과 겹쳐도 쓰기 시작한 뒤에 안다. 반론·수치 확인에 쓰기 전 수 시간이 든다. |
| **사용 후** | 수집한 원문 전체를 6,000자 구간으로 끝까지 읽고, 원문 구절에 연결된 재료와 내 독자층·기준에 맞는 글쓰기 제안을 받는다. 채택 → 초안 → 다시 쓰기 → 발행이 한 화면. |

| 333 | 7 + 3 | 1분 |
|---|---|---|
| pytest passed · 테스트 파일 27개 · 2026-12-20 | 오프라인 시나리오 7개 + 실제 Gemini 라이브 3건 | 클론 → 설치 → pytest · `materials_replay` |

**1분 재현 — 그대로 네 줄**

```bash
git clone https://github.com/Daegu-Agent-Crew/columnist-curator-agent && cd columnist-curator-agent
pip install -e ".[dev,miniapp]"
pytest -q && python -m src.materials_replay --output runs/materials-demo
python mini_app/app.py        # http://127.0.0.1:5055/  (설정에서 Gemini 키 저장)
```

같은 명령이 333개 테스트와 오프라인 시나리오 7개를 다시 냅니다 — API 키도, 네트워크도 없이. 라이브 기록 `runs/materials-live/materials-live-20261220.json`

`github.com/Daegu-Agent-Crew/columnist-curator-agent` · 팀 Daegu-Agent-Crew · `submission-2026-12-20` · MIT License · 2026-12-20

---

## 2쪽 · 심사 배점 다섯 항목, 한 표로

| 배점 | 무엇을 했나 | 증거 위치 |
|---|---|---|
| **실제 유용성** 30 | 긴 글을 구간별로 끝까지 읽어 **자료 요약·원문 재료·글쓰기 제안**을 만들고, 방향 채택 → 초안 → 다시 쓰기 → 발행까지 한 화면에서 이어진다. 대상은 **긴 글을 쓰는 1인 작가·칼럼니스트**. | p3–4 · `mini_app/index.html` · `src/agent/materials.py` |
| **판단 정확성** 25 | 인용 위치와 수치를 원문과 코드로 대조하고, **AI 제안을 원문·사실과 분리**한다. 같은 원문 재입력은 모델 호출 0회, 사용자 보류·제외는 유지한다. 실제 Gemini 라이브 3건. | p4 · `runs/materials-live/` · `tests/test_material_reader.py` |
| **작업 완수·재현성** 20 | Deep Agents가 **구간별 원문과 사용자 기준을 실제 도구로 읽고** 완독 여부를 검사한다. 키 없이 오프라인 재현 7+7개, 333 passed, 라이브 3건. | p6 · p7 · `runs/materials-demo/replay.json` |
| **개인화** 15 | 독자층·톤·**평가 기준표 고르기/쓰기 두 트랙**·유머·펀치라인·추가 지침이 읽기 도구와 초안에 들어간다. 독자 한 줄·편집 메모 한 줄을 바꾸면 제안이 달라진다. | p5 · `mini_app/README.md` · `runs/materials-live/` 2번 |
| **통제·추적** 10 | 승인·보류·되돌리기·앞으로 빼기, **원문 정정 시 승인 무효**, 분석 중 상태 변경 보호, 실행 기록 JSON 내려받기. 분석 그래프 권한은 읽기 도구 2개뿐. | p6 · `mini_app/material_routes.py` · `docs/material-workflow.md` |

> “읽고 제안하는 건 기계가, **고르고 발행하는 건 사람이 한다.**”

팀 **Daegu-Agent-Crew** · 저장소 `Daegu-Agent-Crew/columnist-curator-agent` · 제출 고정 태그 `submission-2026-12-20` · 커밋 `9008a4d`. 수치와 화면은 2026-12-20 `main`에서 실제로 실행해 얻었습니다. 라이브 3건은 `runs/materials-live/materials-live-20261220.json`(실제 Gemini `gemini-3.1-flash-lite`), 화면은 시연용 시드와 합성 인터뷰, 결정론 대체 모델로 캡처했습니다. 모든 쪽의 증거 위치는 저장소 파일과 이 설명서 쪽수입니다.

---

## 3쪽 · 실제 유용성 30 — 첫 화면에서 긴 자료 읽기까지

**현황 → 글감 → 자료 요약 → 제안 → 채택**

![첫 화면](images/submission/desk.png)

**① 첫 화면** — 현황 3장(분석할 글감·발행 대기·발행한 글), 탭(글감·초안·발행), `＋ 글감 추가`를 펼치면 URL 한 줄과 한 줄 요청. ‘분석 대기’는 GeekNews 자동 수집(매일 07:00 KST)으로 들어온 글감입니다.

![글감 상세](images/submission/detail-material.png)

**② 글감 상세** — 자료 요약(수집 원문 6,152자), 원문에서 추출한 재료 5개(첫 항목을 펼치면 원문 인용과 인용 위치 확인), AI의 글쓰기 제안 3개, 주 버튼은 `이 방향 채택` 하나.

- **한 흐름으로 이어진다** — 채택한 방향으로 `초안 쓰기` → 초안에서 수정 요청 한 줄로 `다시 쓰기` → `GitHub Pages에 발행`. 발행한 글은 발행 탭에서 검색하고 원래 초안을 연다.
- **수집의 두 문** — URL·본문 직접 추가, 또는 설정의 글감 출처에서 GeekNews를 켜 두면 새 자료가 `분석 대기`로 목록에 붙는다. `수집 자료 분석` 한 번이면 같은 흐름에 들어온다.
- **사용 전후** — 쓰기 전에는 링크를 훑어 앞부분만 읽고 요약으로 인용했지만, 이제는 수집한 원문 전체를 6,000자 구간으로 끝까지 읽은 뒤 원문 구절에 연결된 재료와 제안을 받는다.

---

## 4쪽 · 판단 정확성 25 — 실제 Gemini 라이브 3건과 방어 근거

**새 미니앱 경로 라이브** — 2026-12-20 · `gemini-3.1-flash-lite` · `runs/materials-live/materials-live-20261220.json`

| # | 입력 | 도구 호출 | 판단 | 사유 | 소요 |
|---|---|---|---|---|---|
| 1 | 합성 인터뷰 6,152자. 요청 “모르는 이름을 AI에게 묻는 방법 중심으로” | `read_editorial_context` → `read_source_chunks` (2/2구간) | **ADOPT** · 제안 2 | 제작자의 경험을 통해 AI 활용의 실질적인 방법론을 제시하고 있어 독자에게 유익함 | 모델 4.9초 (완료 7.1초) |
| 2 | 합성 에세이 1,003자. 편집 메모 “구체적 수치와 실명 사례가 없으면 보류” | `read_editorial_context` → `read_source_chunks` (1/1구간) | **SILENT_CONSTITUTION** (hold) | 편집 메모에 명시된 ‘구체적 수치와 실명 사례’가 부족하여 보류 | 모델 3.92초 (완료 4.02초) |
| 3 | 1과 같은 원문 재입력 | 없음 · 모델 호출 0 | **SILENT_DUPLICATE** · EV-3001 | 이미 수집한 같은 원문입니다. 기존 자료를 열었습니다. | 0.04초 |

1번은 각도 1을 채택(`approve`)해 이력까지 남겼습니다. 1·2번 모두 인용/수치 확인이 필요한 재료가 1건씩 있었고(`source_review_count: 1`), 나머지 재료는 `quote_found`입니다.

**정확성·방어 근거 — 테스트 333개와 코드**

| 항목 | 어떻게 막나 | 근거 |
|---|---|---|
| **전 구간 미읽음 거부** | `read_ids`가 전체 구간과 다르거나 `read_editorial_context`가 없으면 `MaterialAnalysisError`. 구간 요약이 빠져도 거부. | `test_missing_last_part_is_not_complete` · `test_cannot_claim_analysis_without_tool_reads` |
| **비활성 기준 차단** | 결과의 평가 항목 집합이 활성 `selection_criteria_ids`와 다르면 저장하지 않음. | `test_disabled_criterion_cannot_reappear` |
| **인용·수치 확인 필요** | 원문 전체에서 인용 위치를 찾고(공백·리터럴 이스케이프 정규화) 내용의 수치가 인용 구절에 없으면 `needs_review`로 표시. | `test_material_numeric_claim_is_not_verified_by_unrelated_quote` · `test_quote_is_located_even_if_model_misnumbers_chunk` |
| **중복 호출 0** | 같은 원문이면 `blocked_reason` → `SILENT_DUPLICATE`, `gemini_called: false`. 사용자 보류·제외 키워드·빼 둔 방향도 모델 호출 전에 차단. | `test_duplicate_is_silent_without_model_call` · `test_rejected_item_not_reanalyzed` · 라이브 3번 0.04초 |
| **정정 무효화** | `replace_source: true`로 원문이 바뀌면 이전 승인을 `invalidate`하고 다시 승인받게 함. 승인에 원문 해시를 묶음. | `test_changed_source_invalidates_old_approval` · 오프라인 07 |
| **동시성·보안** | 분석 중 설정·자료가 바뀌면 덮어쓰지 않음. 취소 시 미커밋. `BEGIN IMMEDIATE` 트랜잭션. URL·리다이렉트 사설 IP 차단, 도메인 일치 쿠키만. 키·PAT는 SQLite에 저장하지 않음. | `test_state_change_during_analysis_preserves_previous_item` · `test_cancel_never_commits_generated_item` · `test_concurrent_analyze_gets_unique_event_ids_without_overwrite` · `tests/test_http_security.py` · `tests/test_mini_app_security.py` |
| **읽기 전용 미들웨어** | `wrap_model_call`이 모델에 `READ_TOOLS` 두 개만 전달하고 `wrap_tool_call`이 그 외 도구 실행을 차단. 파일·쉘·서브에이전트·쓰기 도구 없음. | `src/agent/materials.py` · `read_only_model` · `read_only_execution` |
| **크기 제한** | 한 자료 120,000자 초과는 자르지 않고 오류. 문장 유사도 오탐·이스케이프 매칭 회귀 테스트 포함. | `test_size_limit_never_silently_truncates` · `test_quote_with_literal_escape_sequence_matches_source` |

---

## 5쪽 · 개인화 15 — 기준표 두 트랙과 스타일 검토

**한 줄만 바꿔도 제안과 문장이 달라진다**

| 독자층 — 전 | 독자층 — 이 한 줄만 바꿈 |
|---|---|
| “AI 자동화로 일하는 **1인 개발자·기획자**”<br>제안 1 · “…1인 개발자·기획자의 실제 작업 경험을 글로 제안한다.” | “AI 자동화로 부업하는 **비전공 실무자**”<br>제안 1 · “…비전공 실무자의 실제 작업 경험을 글로 제안한다.” |

라이브 2번에서는 편집 메모 한 줄(“구체적 수치와 실명 사례가 없으면 보류”)을 추가하자 같은 분석 흐름이 `SILENT_CONSTITUTION`(보류)으로 바뀌었습니다 — `runs/materials-live/`.

![스타일 검토와 출처·짧은 인용](images/submission/draft-style-review.png)

**⑤ 스타일 검토와 출처·짧은 인용** — 쓰기 트랙에서 켠 유머·펀치라인을 별도 AI 검토가 본문 문장으로 대조하고, 부족하면 한 번 보완한다. 출처·짧은 인용 토글은 AI 호출 없이 화면·복사·발행에만 붙는다.

![평가 기준표](images/submission/settings-rubric.png)

**⑥ 평가 기준표** — 항목마다 `고르기`/`쓰기` 두 트랙을 따로 켜고 끈다. 끄면 같은 대분류 안에서 비중이 다시 나뉘고, 유머·펀치라인은 점수와 분리된 별도 스타일 항목이다. 설정의 글감 출처와 GitHub 발행도 같은 화면에서 관리한다.

---

## 6쪽 · 작업 완수·재현성 20 · 통제·추적 10 — 키 없이 같은 흐름이 돈다

**Deep Agents 수행 단계 순서** — 읽기 전용 그래프 `src/agent/materials.py`

1. **입력 검사** — `/api/materials/analyze`가 같은 원문·사용자 보류·제외 키워드·허용 방향을 코드로 먼저 확인. 걸리면 모델 호출 0으로 기존 자료를 엶.
2. **기준 읽기** — Deep Agents가 `read_editorial_context` 호출: 독자층·톤·요청 한 줄·켜진 선별 기준과 정의·추가 지침·기발행 원장·거절 방향 스냅샷.
3. **전 구간 완독** — `read_source_chunks`로 6,000자 구간 전부를 읽음. 구간별 요약과 전체 summary·원문 재료·글쓰기 제안을 구조화 출력(`MaterialBrief` · `ToolStrategy`)으로 반환.
4. **서버 검증** — `validate_brief`: 모든 구간 요약 존재, 활성 기준 ID와 결과 일치, 근거 재료 번호 유효, 허용 방향, 인용 위치·수치 대조. 위반은 `MaterialAnalysisError`.
5. **예외 흐름** — 읽지 않은 구간·기준 조회 누락, 모델 오류, 240초 초과, 취소, 분석 중 설정·자료 변경이면 결과를 저장하지 않고 기존 자료를 보존. 원문 정정이면 이전 승인 무효.
6. **양쪽 차단 미들웨어** — `wrap_model_call`이 모델에 `READ_TOOLS` 2개만 전달하고 `wrap_tool_call`이 그 외 도구 실행을 차단. 저장은 `material_runs`에 입력·도구 호출·판단·소요 시간을 남기고 JSON으로 내려받음.

| # | 입력 | 도구 호출 | 판단 | 사유 |
|---|---|---|---|---|
| 01 | 합성 인터뷰 5,185자 | `read_editorial_context` → `read_source_chunks` (1구간) | **ADOPT** | 독자의 작업에 적용할 경험담 — 전체 자료 분석과 제안 생성 |
| 02 | 같은 자료 재입력 | 없음 · 모델 호출 0 | **SILENT_DUPLICATE** | 이미 수집한 같은 원문입니다. 기존 자료를 열었습니다. |
| 03 | 독자층 한 줄 변경 후 재분석 | 두 도구 | **ADOPT** | 제안 문구가 바뀜 (개인화) |
| 04 | 합성 자료 5,202자 + 메모 “구체적 수치 필수” | 두 도구 | **SILENT_CONSTITUTION** (hold) | 사용자 메모에 필요한 수치가 없어 보류 — 요약·재료는 보존 |
| 05 | 사용자 보류 후 재분석 | 없음 · 모델 호출 0 | **SILENT_REJECTED** (blocked) | 사용자가 보류한 자료입니다. 보류를 먼저 되돌려 주세요. |
| 06 | 보류 되돌린 뒤 재분석 | 두 도구 | **ADOPT** | 다시 제안 |
| 07 | 원문 정정 `replace_source` (5,185자 → 5,224자) | 두 도구 | **INVALIDATED** | 이전 승인 무효 — 재승인 필요 |

오프라인 7개는 합성 자료와 결정론 대체 모델로 실행합니다(`runs/materials-demo/replay.json`). 라이브 판단 품질의 증거가 아닙니다.

![평가와 분석 기록](images/submission/detail-record.png)

**⑦ 분석 기록** — 읽은 범위, 도구 `read_editorial_context` · `read_source_chunks`, 실행 기록 JSON 내려받기.

| | |
|---|---|
| **취소·충돌** | 분석 취소는 결과를 저장하지 않고, 분석 중 설정·자료가 바뀌면 덮어쓰지 않고 알린다. |
| **정정 무효** | 원문 해시를 승인에 묶어, 원문이 바뀌면 `INVALIDATED`와 바뀐 내용을 보여 준다. 재승인은 사람. |
| **되돌리기** | 보류·앞으로 빼기를 `undo`로 되돌리면 학습 표본에서도 빠진다. 기존 CLI 판정 7건(채택 3 · 침묵 3 · 무효 1). |

---

## 7쪽 · 부록 A — 기존 자산과 새 구현 범위, 파일 대응표

| 구분 | 내용 |
|---|---|
| **기존 자산** (대회 전 · 사용자 제공) | 사용자 제공 작성 품질 평가 기준표 `Writing Quality Evaluation Harness 2.0.0-calibrated`(89점 통과 · 장르 4종 · 대분류 4축 · 소항목 10 · 재미 4종) · 수집기(웹·GitHub·Threads·YouTube·GeekNews) · SQLite 상태 · 승인/거절/undo · CLI 초안 작성·수정 · Flask 미니앱 초기 뼈대 · `persona.yaml`·프리셋 3종 |
| **대회 기간 신규 구현** (2026-12-16 ~ 20) | `src/agent/materials.py` Deep Agents 전체 자료 분석(구간 완독 검증 · 인용 위치 · 수치 대조 · 활성 기준 대조 · 읽기 전용 미들웨어) · 비동기 작업·취소·충돌 보호 · 자료/AI 제안 분리 · 분석 기록·JSON 내보내기 · 자료 보강 대화 · 스타일 검토·보완 · 출처·짧은 인용 토글 · 발행 상태·발행 탭 검색 · 인라인 입력·GeekNews 자동 수집·GitHub Pages 발행 · 평가 기준표 고르기/쓰기 두 트랙 · `src/materials_replay.py` · 테스트 333개 · 라이브 기록 3건 · 설명서·영상 |

| 경로 | 역할 |
|---|---|
| `src/agent/materials.py` | 실제 `create_deep_agent` 그래프 — 읽기 도구 2개(원문 구간 · 편집 기준), 구간 완독 검사, 인용 위치·수치 대조, 읽기 전용 미들웨어 |
| `src/agent/material_reference.py` | 오프라인 재현용 결정론 모델(라이브 아님)과 합성 시나리오 |
| `src/materials_replay.py` | 새 미니앱 경로 시나리오 7개를 격리한 SQLite에서 실행 |
| `mini_app/app.py` · `material_routes.py` · `enrichment.py` | Flask + SQLite — 비동기 분석·취소·실행 기록, 자료 보강 대화, 초안 버전, 발행 상태 |
| `mini_app/index.html` | PC·모바일·다크 모드 화면 — 현황·탭·목록 20개 페이지, 채택·다시 쓰기·스타일 검토 |
| `src/ingest/` | URL 수집 — 웹 · GitHub · Threads · YouTube · GeekNews |
| `src/gates/` · `src/pipeline.py` | 기존 CLI 경로의 코드 게이트와 재료 팩(새 브라우저 경로와 별개) |
| `config/` · `data/` · `runs/` · `submission.json` | 기준표·출처 / 예시 데이터 / 실행 기록 / 제출 매니페스트 |

```bash
pip install -e ".[dev,miniapp]"
pytest -q                                                    # 333 passed
python -m src.materials_replay --output runs/materials-demo  # 시나리오 7개
python -m src.cli replay --scenario all --offline            # 판정 7건 (기존 CLI)
python mini_app/app.py                                       # http://127.0.0.1:5055/
```

오프라인 재현은 같은 도구·스키마·저장·통제 경로를 그대로 실행하되, LLM 자리에 결정론 기준 모델을 꽂습니다. 그래서 키 없이 같은 판정이 나오지만, 라이브 AI의 판단 품질을 입증하는 기록으로 쓰지 않습니다. 라이브 실행 기록은 상세 화면의 **분석 기록 → 실행 기록 JSON 내려받기** 또는 `runs/materials-live/materials-live-20261220.json`으로 확인합니다.

---

## 8쪽 · 부록 B — 한계와 출처 · 운영진 체크리스트

| | |
|---|---|
| **범위** | “전체”는 **수집된 텍스트 전체**(한 자료 120,000자까지). 원본 페이지·영상의 모든 내용을 보장하지 않는다. |
| **시각** | 자막 발화 시각은 보존하지 않아 타임스탬프 이동을 제공하지 않는다. 추정 시각을 만들지 않는다. |
| **검증** | 인용 위치·숫자 일치 확인은 외부 사실 검증이 아니다. 스타일 검토는 AI의 정성적 판단이다. |
| **보강** | 보강 대화에는 자율 웹 검색이 없다. AI 제안은 자동으로 사실·출처가 되지 않는다. |
| **라이브 3건** | 합성 인터뷰·합성 에세이로 실행한 기록이며 실제 기사에 대한 정확도 측정이 아니다. 오프라인 7개 시나리오는 결정론 대체 모델로 돌린 재현이다. |
| **중단·발행** | 실행 중 작업은 서버 재시작 후 이어받지 못한다(완료 결과·기록은 SQLite에 남음). 발행 성공은 GitHub 쓰기·git push 기준이며 Pages 배포 완료 시점은 별도다. GeekNews가 403을 반환하면 요약만 유지하고 한계를 표시한다. |

**증거 문서**

| 파일 | 내용 |
|---|---|
| `runs/materials-live/materials-live-20261220.json` | 새 미니앱 경로 라이브 3건 — 실제 Gemini · 입력·도구 호출·판단·이력·소요 시간 (키 없음) |
| `runs/materials-demo/replay.json` | 전체 자료 시나리오 7개 — 합성 자료·결정론 모델 (오프라인) |
| `runs/20261216-live.jsonl` | 실제 Gemini 라이브 판정 7건 — 기존 CLI 경로(호환용) |
| `submission.json` | 제출 요건 체크·심사 배점 근거·알려진 한계 |
| `docs/material-workflow.md` | 분석 구조 · 자료 보강 · 초안 이력 · 검증 범위 |
| `mini_app/README.md` | 실행 · 화면별 기능 · 환경변수 · 한계 |

**운영진 체크리스트**

- [ ] `pytest -q` → 333 passed
- [ ] `python -m src.materials_replay --output runs/materials-demo` → 시나리오 7개
- [ ] `python -m src.cli replay --scenario all --offline` → 판정 7건 (기존 CLI)
- [ ] `python mini_app/app.py` → http://127.0.0.1:5055/ 현황·글감·초안·발행·설정
- [ ] 고정 태그 `submission-2026-12-20` (커밋 `9008a4d`) · `submission.json`의 제출 요건·심사 근거 확인

---

`github.com/Daegu-Agent-Crew/columnist-curator-agent` · 팀 Daegu-Agent-Crew · `submission-2026-12-20` · 커밋 `9008a4d` · MIT License · 2026-12-20 · 화면: 시연용 시드 + 합성 인터뷰 + 결정론 대체 모델로 캡처

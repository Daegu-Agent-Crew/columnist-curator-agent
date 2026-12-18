# 칼럼니스트 데스크 — 제출 설명서 (8쪽)

> **2026 LangChain Personal Agent Hackathon** 출품 설명서 · A4 8쪽
> 저장소 `Daegu-Agent-Crew/columnist-curator-agent` · `main` @ `58082a9` · MIT License · 2026-12-19
> 같은 내용의 PDF: [`docs/submission-guide.pdf`](submission-guide.pdf)
>
> 이 문서의 수치·판정·화면은 2026-12-19 `main` 커밋 `58082a9`에서 실제로 실행해 얻었다. `pytest -q`로 **333 passed**(테스트 파일 27개), `python -m src.materials_replay --output runs/materials-demo`로 **전체 자료 시나리오 7개**, `python -m src.cli replay --scenario all --offline`으로 **판정 7건**을 다시 확인했다. 화면은 시연용 시드와 합성 인터뷰, 결정론 대체 모델로 캡처했다 — 라이브 AI 판단 품질의 증거가 아니다.

---

## 1쪽 · 표지 — 한 줄 정의

# 칼럼니스트 데스크

**Constitutional Curator** — 긴 자료를 끝까지 읽고, 내 기준으로 고르게 하고, 문장은 내가 쓴다

| 333 | 7 + 7 | 1분 |
|---|---|---|
| pytest passed · 테스트 파일 27개 | 키 없이 오프라인 재현 · CLI 판정 7건 · 전체 자료 시나리오 7개 | 클론 → 설치 → pytest · `materials_replay` |

**1분 재현 — 그대로 네 줄**

```bash
git clone https://github.com/Daegu-Agent-Crew/columnist-curator-agent && cd columnist-curator-agent
pip install -e ".[dev,miniapp]"
pytest -q && python -m src.materials_replay --output runs/materials-demo
python mini_app/app.py        # http://127.0.0.1:5055/  (설정에서 Gemini 키 저장)
```

같은 명령이 333개 테스트와 전체 자료 시나리오 7개를 다시 냅니다 — API 키도, 네트워크도 없이.

---

## 2쪽 · 심사 배점 다섯 항목, 한 표로

| 배점 | 무엇을 했나 | 증거 위치 |
|---|---|---|
| **실제 유용성** 30 | 긴 글을 구간별로 끝까지 읽어 **자료 요약 · 원문 재료 · 글쓰기 제안**을 만들고, 방향 채택 → 초안 → 다시 쓰기 → 발행까지 한 화면에서 이어진다. | p3–4 · `mini_app/index.html` · `src/agent/materials.py` |
| **판단 정확성** 25 | 인용 위치와 수치를 원문과 코드로 대조하고, **AI 제안을 원문·사실과 분리**한다. 같은 원문 재입력은 모델 호출 0회, 사용자 보류·제외는 유지한다. | p4 · `src/agent/materials.py` · `tests/test_material_reader.py` |
| **작업 완수·재현성** 20 | Deep Agents가 **구간별 원문과 사용자 기준을 실제 도구로 읽고** 완독 여부를 검사한다. 키 없이 오프라인 재현 7+7개, 333 passed. | p6 · p7 · `runs/materials-demo/replay.json` |
| **개인화** 15 | 독자층·톤·**평가 기준표 고르기/쓰기 두 트랙**·유머·펀치라인·추가 지침이 읽기 도구와 초안에 들어간다. 독자 한 줄을 바꾸면 제안이 달라진다. | p5 · `mini_app/README.md` · `runs/materials-demo/replay.json` |
| **통제·추적** 10 | 승인·보류·되돌리기·앞으로 빼기, **원문 정정 시 승인 무효**, 분석 중 상태 변경 보호, 실행 기록 JSON 내려받기. | p6 · `mini_app/material_routes.py` · `docs/material-workflow.md` |

> “읽고 제안하는 건 기계가, **고르고 발행하는 건 사람이 한다.**”

모든 쪽의 증거 위치는 저장소 파일과 이 설명서 쪽수입니다.

---

## 3쪽 · 실제 유용성 30 — 첫 화면에서 긴 자료 읽기까지

**현황 → 글감 → 자료 요약 → 제안 → 채택**

![첫 화면](images/submission/desk.png)

**① 첫 화면** — 현황 3장(분석할 글감·발행 대기·발행한 글), 탭(글감·초안·발행), `＋ 글감 추가`를 펼치면 URL 한 줄과 한 줄 요청. ‘분석 대기’는 GeekNews 자동 수집(매일 07:00 KST)으로 들어온 글감입니다.

![글감 상세](images/submission/detail-material.png)

**② 글감 상세** — 자료 요약(수집 원문 6,152자), 원문에서 추출한 재료 5개(첫 항목을 펼치면 원문 인용과 인용 위치 확인), AI의 글쓰기 제안 3개, 주 버튼은 `이 방향 채택` 하나.

- **한 흐름으로 이어진다** — 채택한 방향으로 `초안 쓰기` → 초안에서 수정 요청 한 줄로 `다시 쓰기` → `GitHub Pages에 발행`. 발행한 글은 발행 탭에서 검색하고 원래 초안을 연다(p6).
- **수집의 두 문** — URL·본문 직접 추가, 또는 설정의 글감 출처에서 GeekNews를 켜 두면 새 자료가 `분석 대기`로 목록에 붙는다. `수집 자료 분석` 한 번이면 같은 흐름에 들어온다.

---

## 4쪽 · 판단 정확성 25 — 원문과 AI 제안을 섞지 않는다

**근거는 코드가 대조하고, 제안은 따로 둔다**

![AI의 글쓰기 제안](images/submission/detail-suggestions.png)

**③ AI의 글쓰기 제안** — 제안마다 연결된 재료 번호와 ‘더할 것’을 함께 보여 주고, 채택 전에는 초안을 쓰지 않는다. 아래로 **수집한 본문 전체 보기 · AI와 자료 보강 · 내 기준에 따른 평가 · 분석 기록**이 접혀 있다.

| | |
|---|---|
| **원문 대조** | 인용 위치를 수집한 원문 전체에서 찾고(공백·줄바꿈 정규화), 내용의 수치가 인용 구절에 없으면 `확인 필요`로 표시한다. |
| **재입력·보류** | 같은 원문을 다시 넣으면 모델 호출 없이 기존 결과를 돌려주고(시나리오 02), 사용자가 보류한 자료·제외 키워드·뺀 방향은 새 제안을 만들지 않는다(05). |
| **제안 분리** | AI 답변은 ‘AI 제안’으로만 보관하고 출처·인용·사실로 등록하지 않는다. `자료에 추가`를 눌러야 다음 초안에 들어간다. |

![AI와 자료 보강](images/submission/enrichment.png)

**④ AI와 자료 보강** — 현재 원문과 선택한 방향으로 대화한다. 인터넷 검색은 하지 않고, 추가한 본문·경험은 원문과 분리해 후보로 보관한 뒤 `자료에 추가`(초안이 있으면 `초안에 반영`)를 고른다.

---

## 5쪽 · 개인화 15 — 기준표 두 트랙과 스타일 검토

**한 줄만 바꿔도 제안과 문장이 달라진다**

| 독자층 — 전 | 독자층 — 이 한 줄만 바꿈 |
|---|---|
| “AI 자동화로 일하는 **1인 개발자·기획자**”<br>제안 1 · “…1인 개발자·기획자의 실제 작업 경험을 글로 제안한다.” | “AI 자동화로 부업하는 **비전공 실무자**”<br>제안 1 · “…비전공 실무자의 실제 작업 경험을 글로 제안한다.” |

![스타일 검토와 출처·짧은 인용](images/submission/draft-style-review.png)

**⑤ 스타일 검토와 출처·짧은 인용** — 쓰기 트랙에서 켠 유머·펀치라인을 별도 AI 검토가 본문 문장으로 대조하고, 부족하면 한 번 보완한다. 출처·짧은 인용 토글은 AI 호출 없이 화면·복사·발행에만 붙는다.

![평가 기준표](images/submission/settings-rubric.png)

**⑥ 평가 기준표** — 항목마다 `고르기`/`쓰기` 두 트랙을 따로 켜고 끈다. 끄면 같은 대분류 안에서 비중이 다시 나뉘고, 유머·펀치라인은 점수와 분리된 별도 스타일 항목이다. 설정의 글감 출처와 GitHub 발행도 같은 화면에서 관리한다.

---

## 6쪽 · 작업 완수·재현성 20 · 통제·추적 10 — 키 없이 같은 흐름이 돈다

**구간별 완독을 검사하고, 정정과 되돌리기를 기록한다**

![평가와 분석 기록](images/submission/detail-record.png)

**⑦ 평가 · 분석 기록** — 읽은 범위 6,152자, Deep Agents **2/2구간**, 사용한 도구 `read_editorial_context` · `read_source_chunks`, 실행 기록 JSON 내려받기.

| # | 오프라인 시나리오 7개 | 결과 — `runs/materials-demo/replay.json` |
|---|---|---|
| 01 | 전체 자료 분석과 제안 | 도구 2회(`read_editorial_context` · `read_source_chunks`) → 제안 |
| 02 | 같은 자료 재입력 | 모델 호출 없음 · 기존 자료를 엶 |
| 03 | 독자층 변경 후 개인화 | 제안 문구가 바뀜 |
| 04 | 기준 미충족 | 보류 — 요약·재료는 보존 |
| 05 | 사용자 보류 | 새 제안 없음 |
| 06 | 보류 되돌리기 | 다시 제안 |
| 07 | 원문 정정 | 이전 승인 무효(5,185자 → 5,224자) |

![발행 탭](images/submission/publications.png)

**⑧ 발행 탭** — 실제 발행 기록을 제목·본문으로 검색하고 원래 초안을 연다. 같은 버전은 `발행 완료`로 잠긴다.

| | |
|---|---|
| **취소·충돌** | 분석 취소는 결과를 저장하지 않고, 분석 중 설정·자료가 바뀌면 덮어쓰지 않고 알린다. |
| **정정 무효** | 원문 해시를 승인에 묶어, 원문이 바뀌면 `INVALIDATED`와 바뀐 항목을 함께 보여 준다. 재승인은 사람. |
| **되돌리기** | 보류·앞으로 빼기를 `undo`로 되돌리면 학습 표본에서도 빠진다. 기존 CLI는 `replay --scenario all --offline`으로 판정 7건(채택 3 · 침묵 3 · 무효 1). |

---

## 7쪽 · 부록 A — 기술 근거: 파일 대응표와 실행 명령

실제 실행 경로 — `/api/materials/analyze` → Deep Agents가 `read_editorial_context` · `read_source_chunks`로 기준과 전 구간을 읽기 → 인용 위치·수치·활성 기준 대조 → SQLite 저장 → 사용자가 채택·초안·발행.

| 경로 | 역할 |
|---|---|
| `src/agent/materials.py` | 실제 `create_deep_agent` 그래프 — 읽기 도구 2개(원문 구간 · 편집 기준), 구간 완독 검사, 인용 위치 확인 |
| `src/agent/material_reference.py` | 오프라인 재현용 결정론 모델(라이브 아님)과 합성 시나리오 |
| `src/materials_replay.py` | 전체 자료 시나리오 7개를 격리한 SQLite에서 실행 |
| `mini_app/app.py` · `material_routes.py` · `enrichment.py` | Flask + SQLite — 비동기 분석·취소·실행 기록, 자료 보강 대화, 초안 버전, 발행 상태 |
| `mini_app/index.html` | PC·모바일·다크 모드 화면 — 현황·탭·목록 20개 페이지, 채택·다시 쓰기·스타일 검토 |
| `src/ingest/` | URL 수집 — 웹 · GitHub · Threads · YouTube · GeekNews |
| `src/gates/` · `src/pipeline.py` | 기존 CLI 경로의 코드 게이트와 재료 팩(새 브라우저 경로와 별개) |
| `config/` · `data/` · `runs/` | 기준표·출처 / 예시 이벤트 / 실행 기록 |

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,miniapp]"
pytest -q                                                    # 333 passed
python -m src.materials_replay --output runs/materials-demo  # 시나리오 7개
python -m src.cli replay --scenario all --offline            # 판정 7건
python mini_app/app.py                                       # http://127.0.0.1:5055/
```

오프라인 재현은 같은 도구·스키마·저장·통제 경로를 그대로 실행하되, LLM 자리에 결정론 기준 모델을 꽂습니다. 그래서 키 없이 같은 판정이 나오지만, 라이브 AI의 판단 품질을 입증하는 기록으로 쓰지 않습니다. 라이브 실행 기록은 상세 화면의 **분석 기록 → 실행 기록 JSON 내려받기**로 내보냅니다.

---

## 8쪽 · 부록 B — 한계와 출처 · 운영진 체크리스트

| | |
|---|---|
| **범위** | “전체”는 **수집된 텍스트 전체**(한 자료 120,000자까지). 원본 페이지·영상의 모든 내용을 보장하지 않는다. |
| **시각** | 자막 발화 시각은 보존하지 않아 타임스탬프 이동을 제공하지 않는다. 추정 시각을 만들지 않는다. |
| **검증** | 인용 위치·숫자 일치 확인은 외부 사실 검증이 아니다. 스타일 검토는 AI의 정성적 판단이다. |
| **보강** | 보강 대화에는 자율 웹 검색이 없다. AI 제안은 자동으로 사실·출처가 되지 않는다. |
| **중단·발행** | 실행 중 작업은 서버 재시작 후 이어받지 못한다(완료 결과·기록은 SQLite에 남음). 발행 성공은 GitHub 쓰기·git push 기준이며 Pages 배포 완료 시점은 별도다. GeekNews가 403을 반환하면 요약만 유지하고 한계를 표시한다. |

**증거 문서**

| 파일 | 내용 |
|---|---|
| `runs/materials-demo/replay.json` | 전체 자료 시나리오 7개 — 합성 자료·결정론 모델 |
| `runs/20261216-live.jsonl` | 실제 Gemini 라이브 판정 7건(기존 CLI 경로) |
| `docs/material-workflow.md` | 분석 구조 · 자료 보강 · 초안 이력 · 검증 범위 |
| `docs/miniapp-release-2026-12-19.md` | 이번 업데이트 변경 목록 |
| `mini_app/README.md` | 실행 · 화면별 기능 · 환경변수 · 한계 |

**운영진 체크리스트**

- [ ] `pytest -q` → 333 passed
- [ ] `python -m src.materials_replay --output runs/materials-demo` → 시나리오 7개
- [ ] `python -m src.cli replay --scenario all --offline` → 판정 7건
- [ ] `python mini_app/app.py` → http://127.0.0.1:5055/ 현황 · 글감 · 초안 · 발행 · 설정

---

`github.com/Daegu-Agent-Crew/columnist-curator-agent` · `main` @ `58082a9` · MIT License · 2026-12-19 · 화면: 시연용 시드 + 합성 인터뷰 + 결정론 대체 모델로 캡처

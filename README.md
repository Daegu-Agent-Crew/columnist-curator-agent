# 칼럼니스트 데스크 · Constitutional Curator

**2026 LangChain Personal Agent Hackathon** 제출작 · **팀명** Daegu-Agent-Crew · **저장소** `Daegu-Agent-Crew/columnist-curator-agent`
제출 고정 태그 `submission-2026-12-20` · 커밋 `9008a4d` · MIT License · 2026-12-20

> 긴 자료를 끝까지 읽고, 내 기준으로 고르게 하고, 문장은 내가 쓴다.

## 대상 사용자와 해결 문제

| 항목 | 내용 |
|---|---|
| 대상 사용자 | **긴 글을 쓰는 1인 작가·칼럼니스트** — AI·기술 관련 글을 주 1~2회 혼자 쓰고, 기사·영상·보고서를 끝까지 확인해 인용하는 사람 |
| 해결 문제 | 쓰기 전 준비 노동. 긴 기사·영상·메모를 다 읽고, 이미 쓴 글과 논점이 겹치지 않는지 확인하고, 원문에서 인용할 문장을 다시 찾는 일이 본문 쓰는 시간보다 길어진다 |
| 사용 전 | 링크를 훑어 앞부분만 읽고 요약에 의존해 인용한다. 이미 쓴 논점과 겹쳐도 쓰기 시작한 뒤에 안다. 반론과 수치를 확인하느라 쓰기 전에 수 시간이 든다 |
| 사용 후 | 수집한 원문 전체를 6,000자 구간으로 끝까지 읽고, 원문 구절에 연결된 재료와 내 독자층·평가 기준에 맞는 글쓰기 제안을 받는다. 방향을 채택하면 초안 쓰기·다시 쓰기·GitHub Pages 발행까지 한 화면에서 이어진다 |
| 사람이 정하는 것 | 방향 채택, 보류·거절·되돌리기, 다시 쓰기, 발행. 에이전트는 읽고 제안만 하며 게시·발송·파일 수정을 스스로 하지 않는다 |

## 제출 자료

| 자료 | 위치 |
|---|---|
| 제출 설명서 (A4 8쪽) | [`docs/submission-guide.pdf`](docs/submission-guide.pdf) · [`docs/submission-guide.md`](docs/submission-guide.md) · 8쪽 미리보기 `downloads/columnist-curator-submission-guide-8p-preview.png` |
| 데모 영상 (2분 41초)과 자막 | `downloads/columnist-curator-demo.mp4` · `downloads/columnist-curator-demo.srt` |
| 제출 패키지 (ZIP) | `downloads/columnist-curator-agent-submission-20261220.zip` |
| 제출 매니페스트 | [`submission.json`](submission.json) |
| 라이브 실행 기록 — 새 미니앱 경로, 실제 Gemini 3건 | [`runs/materials-live/materials-live-20261220.json`](runs/materials-live/materials-live-20261220.json) |
| 오프라인 재현 기록 — 새 미니앱 경로 7개 시나리오 | [`runs/materials-demo/replay.json`](runs/materials-demo/replay.json) |
| 기존 CLI 라이브 판정 기록 — 호환용 7건 | [`runs/20261216-live.jsonl`](runs/20261216-live.jsonl) |
| 예제 데이터 | `src/materials_replay.py` · `mini_app/seed_demo.json` · `data/` |
| 구조·한계 문서 | [`docs/material-workflow.md`](docs/material-workflow.md) · [`mini_app/README.md`](mini_app/README.md) |

## 1분 재현

```bash
git clone https://github.com/Daegu-Agent-Crew/columnist-curator-agent.git
cd columnist-curator-agent
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,miniapp]"
pytest -q                                                    # 333 passed
python -m src.materials_replay --output runs/materials-demo  # 새 미니앱 경로 시나리오 7개 (키 없이)
python -m src.cli replay --scenario all --offline            # 기존 CLI 판정 7건 (호환용, 키 없이)
python mini_app/app.py                                       # http://127.0.0.1:5055/ → 설정에서 Gemini 키 저장
```

`pytest`와 `materials_replay`는 API 키도 네트워크도 없이 같은 흐름을 재현합니다. 실제 Gemini로 새 미니앱 경로를 실행한 기록은 `runs/materials-live/materials-live-20261220.json`에 있습니다.

## 예제 데이터 목록

| 예제 데이터 | 내용 |
|---|---|
| `src/materials_replay.py` | 새 미니앱 경로 7개 시나리오를 격리한 SQLite에서 실행 — 전체 읽기/추천 · 같은 자료 재입력(모델 호출 0) · 독자층 변경 · 기준 미충족 보류 · 사용자 보류 · 보류 되돌리기 · 원문 정정→승인 무효. 합성 인터뷰 원문과 결정론 대체 모델 |
| `mini_app/seed_demo.json` | 새 클론의 첫 화면이 비지 않도록 넣는 시드 — 채택 2 · 초안 2 · 원문 바뀜(무효) 1 · 미판정 1 · 건너뜀 2 |
| `data/events_sample.jsonl` · `data/events_reject_followup.jsonl` · `data/published_ledger.jsonl` | 기존 CLI 5대 시나리오 입력과 기발행 원장 |
| `data/events_collected.jsonl` | 설정한 출처(GeekNews)에서 매일 07:00 KST에 수집된 글감 |
| `runs/materials-demo/replay.json` | 7개 시나리오 실행 기록(오프라인·결정론 모델). 라이브 AI 판단 품질의 증거로 쓰지 않음 |
| `runs/materials-live/materials-live-20261220.json` | 실제 Gemini `gemini-3.1-flash-lite`로 새 미니앱 경로를 실행한 3건 — 입력·도구 호출·판단·이력·소요 시간 포함, 키 없음 |
| `runs/20261216-live.jsonl` | 실제 Gemini로 기존 CLI 경로를 실행한 판정 7건(호환용) |

## 핵심 실행 기록 요약

### 새 미니앱 경로 라이브 — 2026-12-20, 실제 Gemini `gemini-3.1-flash-lite`

| # | 입력 | 도구 호출 | 판단 | 사유 | 소요 |
|---|---|---|---|---|---|
| 1 | 합성 인터뷰 6,152자. 요청 “모르는 이름을 AI에게 묻는 방법 중심으로” | `read_editorial_context` → `read_source_chunks` (2/2구간) | `ADOPT` · 제안 2 | 제작자의 경험을 통해 AI 활용의 실질적인 방법론을 제시하고 있어 독자에게 유익함 | 모델 4.9초 (요청→완료 7.1초) |
| 2 | 합성 에세이 1,003자. 편집 메모 “구체적 수치와 실명 사례가 없으면 보류” | `read_editorial_context` → `read_source_chunks` (1/1구간) | `SILENT_CONSTITUTION` (hold) | 편집 메모에 명시된 ‘구체적 수치와 실명 사례’가 부족하여 보류 | 모델 3.92초 (요청→완료 4.02초) |
| 3 | 1과 같은 원문 재입력 | 없음 · 모델 호출 0 | `SILENT_DUPLICATE` · 기존 `EV-3001`을 엶 | 이미 수집한 같은 원문입니다. 기존 자료를 열었습니다. | 0.04초 |

1번은 각도 1을 채택(`approve`)해 이력(`history`)까지 남겼습니다. 1·2번은 인용/수치 확인이 필요한 재료가 1건씩 있었고(`source_review_count: 1`), 인용 위치와 수치가 확인된 재료는 `quote_found`로 남았습니다.

### 오프라인 재현 — 키 없이, 결정론 대체 모델

| 실행 | 결과 | 기록 |
|---|---|---|
| `pytest -q` | **333 passed** (테스트 파일 27개) | — |
| `python -m src.materials_replay --output runs/materials-demo` | 시나리오 7개 — 전체 읽기/추천, 같은 자료 재입력(모델 호출 0), 독자층 변경, 기준 미충족 보류, 사용자 보류, 보류 되돌리기, 원문 정정→승인 무효 | `runs/materials-demo/replay.json` |
| `python -m src.cli replay --scenario all --offline` | 판정 7건 — 채택 3 · 침묵 3 · 무효 1 (기존 CLI 호환용) | `runs/*-replay.jsonl` |

## 심사 기준 5항목 대응표

| 배점 | 구현 | 증거 |
|---|---|---|
| **실제 유용성** 30 | 긴 자료를 구간별로 끝까지 읽어 자료 요약·원문 재료·글쓰기 제안을 만들고, 채택 → 초안 → 다시 쓰기 → 발행까지 한 화면에서 이어진다 | `mini_app/index.html` · `src/agent/materials.py` · 설명서 p3–4 |
| **판단 정확성** 25 | 인용 위치·수치를 원문과 코드로 대조하고, AI 제안을 원문·사실과 분리한다. 같은 원문 재입력은 모델 호출 0, 사용자 보류·제외는 유지한다 | `src/agent/materials.py` · `tests/test_material_reader.py` · 설명서 p4 |
| **작업 완수·재현성** 20 | Deep Agents가 `read_editorial_context` → `read_source_chunks`로 기준과 전 구간을 읽고 완독 여부를 검사한다. 키 없이 오프라인 7+7개, 333 passed, 라이브 3건 | `runs/materials-live/` · `runs/materials-demo/replay.json` · 설명서 p6–7 |
| **개인화** 15 | 독자층·톤·평가 기준표 고르기/쓰기 두 트랙·유머·펀치라인·추가 지침이 읽기 도구와 초안에 들어간다. 독자 한 줄·편집 메모 한 줄을 바꾸면 제안이 달라진다 | `mini_app/README.md` · `runs/materials-live/` 2번 · 설명서 p5 |
| **통제·추적** 10 | 승인·보류·되돌리기·앞으로 빼기, 원문 정정 시 승인 무효, 분석 중 상태 변경 보호·취소, 실행 기록 JSON 내려받기. 분석 그래프의 권한은 읽기 도구 2개뿐 | `mini_app/material_routes.py` · `docs/material-workflow.md` · 설명서 p6 |

## 기존 자산 vs 대회 기간 신규 구현 범위

| 구분 | 내용 |
|---|---|
| 기존 자산 (대회 기간 이전·사용자 제공) | 사용자 제공 작성 품질 평가 기준표 `Writing Quality Evaluation Harness 2.0.0-calibrated`(89점 통과·장르 4종·대분류 4축·소항목 10·재미 4종) · 수집기(웹·GitHub·Threads·YouTube·GeekNews) · SQLite 상태 · 승인/거절/undo · CLI 초안 작성·수정(`revise`) · Flask 미니앱 초기 뼈대 · `persona.yaml`과 프리셋 3종 |
| 대회 기간(2026-12-16 ~ 20) 신규 구현 | `src/agent/materials.py`의 Deep Agents 전체 자료 분석(6,000자 구간 완독 검증, 인용 위치·수치 대조, 활성 기준 대조, 읽기 전용 미들웨어) · 비동기 작업·취소·충돌 보호 · 자료/AI 제안 분리 · 분석 기록·JSON 내보내기 · 자료 보강 대화 · 스타일 검토와 보완 · 출처·짧은 인용 토글 · 발행 상태와 발행 탭 검색 · 인라인 입력·자동 수집(GeekNews)·GitHub Pages 발행 · 평가 기준표 고르기/쓰기 두 트랙 · `src/materials_replay.py` · 테스트 333개 · 라이브 실행 기록 3건 · 제출 설명서 8쪽·데모 영상·`submission.json` |

## 알려진 한계

- “전체”는 **수집된 텍스트 전체**(한 자료 120,000자까지)를 뜻한다. 원본 페이지·영상의 모든 내용을 수집한다고 보장하지 않는다.
- 원문 인용 위치와 숫자 일치 대조는 **외부 사실 검증이 아니다**. 스타일 검토는 AI의 정성적 판단이다.
- 자료 보강 대화에는 자율 웹 검색이 없다. AI 제안은 자동으로 사실·출처가 되지 않는다.
- 실행 중 작업은 서버 재시작 후 이어받지 못한다(완료 결과·기록은 SQLite에 남음).
- 발행 성공은 GitHub 쓰기·git push 기준이며 Pages 배포 완료 시점은 별도다.
- 라이브 분석 3건은 합성 인터뷰·합성 에세이로 실행한 기록이며 실제 기사에 대한 정확도 측정이 아니다. `materials_replay`의 7개 시나리오는 결정론 대체 모델로 돌린 오프라인 재현이다.
- 기존 CLI(`src.cli`)와 이전 `/api/analyze`는 호환성을 위해 남아 있다. 앞 3,500자 선별과 고정 칼럼 규칙을 쓰는 **이전 경로**이며 새 브라우저 분석 경로와 결과가 다르다.

## 주요 기능

| 기능 | 할 수 있는 일 |
|---|---|
| 글감 수집 | URL 또는 본문으로 자료 추가. 설정에 등록된 RSS·GitHub 출처에서 새 자료 수집 |
| 전체 자료 분석 | Deep Agents가 수집된 원문 전체를 구간별로 읽고, 요약·원문 기반 재료·글쓰기 제안 제공 |
| 원문 확인 | 수집한 본문과 인용 위치, 자료 수집의 한계, 적용 기준과 분석 기록 확인 |
| 자료 보강 대화 | 해당 글감에 관해 AI와 대화하고 URL·본문·경험을 추가. 필요한 후보만 명시적으로 자료나 초안에 반영 |
| 개인화 | 자료 고르기와 초안 쓰기의 평가 기준을 각각 선택. 독자·어조·추가 지침·유머·펀치라인 등 적용 |
| 초안과 다시 쓰기 | 방향 선택 후 작성. 수정 요청을 적거나 비워서 다시 쓰기. 원문 전체와 저장된 최신 설정을 사용하고 버전 이력 보관 |
| 출처·짧은 인용 | 본문과 별도로 저장한 출처·짧은 인용을 토글로 화면·복사·발행 결과에 포함하거나 제외 |
| GitHub Pages 발행 | 사용자가 버튼을 눌러 발행. 현재 버전이 이미 발행됐으면 버튼 비활성화. 변경된 버전만 다시 발행 가능 |
| 목록과 현황 | 글감·초안·발행 탭, 작업 현황 바로가기, 20개씩 페이지 이동, 상태 필터와 발행 글 검색 |

화면은 밝은 회색 배경·흰 카드·보라색 강조와 상태 배지를 사용하며 모바일·다크 모드를 지원합니다. 자료 상세와 초안은 각각의 화면에서 사용합니다. 글감 일시는 제목 윗줄 오른쪽에 한국 시간으로 표시합니다.

## 로컬에서 실행

Python 3.11 이상이 필요합니다. 저장소 전체를 내려받아 실행하세요.

```bash
git clone https://github.com/Daegu-Agent-Crew/columnist-curator-agent.git
cd columnist-curator-agent
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e '.[dev,miniapp]'
python mini_app/app.py
```

브라우저에서 [http://127.0.0.1:5055/](http://127.0.0.1:5055/)를 열고 **설정 → Gemini 키**에 본인 키를 저장합니다. 첫 실행에는 시연용 자료가 일부 포함될 수 있습니다. 분석·초안 작성·대화에는 모델 API 비용이 발생할 수 있습니다.

### 처음 사용하는 순서

1. **＋ 글감 추가**를 누르고 URL을 넣습니다. 자동 수집이 막히면 안내에 따라 본문을 붙여 넣습니다.
2. 자료의 요약과 원문 기반 재료를 확인합니다. RSS 등으로 수집만 된 항목은 **수집 자료 분석**을 눌러 분석합니다.
3. 글쓰기 제안을 고르거나 **내 방향 쓰기**에 원하는 관점을 입력하고 채택한 뒤 초안을 작성합니다.
4. 필요하면 **AI와 자료 보강**에서 대화하거나 추가 자료를 넣습니다. 후보를 검토한 뒤 **자료에 추가** 또는 **초안에 반영**을 선택합니다.
5. 초안에서 수정 요청을 입력하고 **다시 쓰기**를 누릅니다. 요청을 비우면 현재 설정으로 새 버전을 작성합니다.
6. 출처·짧은 인용 포함 여부를 고르고 복사하거나 **GitHub Pages에 발행**합니다. 발행한 글은 **발행** 탭에서 검색하고 다시 열 수 있습니다.

### 목록 사용법

- **분석할 글감 / 발행 대기 / 발행한 글** 숫자를 누르면 해당 목록으로 이동합니다. 발행 대기에는 발행 후 수정한 초안도 포함됩니다.
- 글감은 앱에 추가한 순서, 초안은 생성 순서의 역순입니다. 원문 발행일 기준 정렬은 아닙니다.
- 글감·초안은 한 페이지에 20개씩 표시하고 각각의 페이지 위치를 유지합니다. 필터를 바꾸면 첫 페이지로 돌아갑니다.
- 발행 목록은 서버에서 20개씩 검색·조회합니다. 글감·초안은 현재 전체 데이터를 불러온 뒤 화면에서 페이지를 나눕니다.
- 글감 추가 입력 영역을 접어도 입력 중인 내용은 유지됩니다.

## GitHub Pages에 글 발행

미니앱의 발행 기본 대상은 이 저장소의 `main` 브랜치 `docs/posts/`입니다. 다른 저장소를 쓸 때의 환경변수는 [미니앱 실행·설정 가이드](mini_app/README.md)를 참고하세요.

**설정 → GitHub 발행**에서 대상 저장소에 쓰기 권한이 있는 PAT를 저장하거나, 서버의 `GITHUB_PAT` 또는 로컬 git 인증을 준비합니다. Pages의 게시 소스도 대상 저장소에서 별도로 설정해야 합니다(이 저장소는 `main`의 `/docs`).

발행 성공은 GitHub에 파일을 쓴 시점이며 Pages 배포 완료까지 시간이 걸릴 수 있습니다. **GitHub Pages에는 발행된 글이 올라갑니다. Flask와 AI API를 사용하는 미니앱 자체는 별도의 실행 환경이 필요합니다.**

## 데이터와 알려진 한계

- 자료·초안·대화·버전·발행 기록은 기본적으로 `mini_app/data/state.db`에 저장하며 Git에서 제외합니다. 백업할 때는 이 데이터베이스도 보관하세요.
- 브라우저에 저장한 Gemini 키·PAT는 해당 브라우저의 로컬 저장소에 남습니다. 저장된 키를 입력란에 다시 채우지 않으며 서버 SQLite·분석 기록에는 저장하지 않습니다.
- 분석의 “전체”는 **수집된 텍스트 전체**를 뜻합니다. RSS 소개문, 자동 자막, 영상 인식 결과가 원본의 모든 내용을 포함한다고 보장하지 않습니다.
- GeekNews 상세 페이지와 연결 원문에 접근할 수 있으면 추가 수집합니다. 차단된 경우 제한된 요약이라는 사실을 표시하고 원문 URL·본문 직접 제공을 지원합니다.
- 자료 보강 대화는 현재 자료와 제공한 URL·본문을 참고하며, 스스로 인터넷을 검색하지 않습니다. AI 제안은 사실이나 출처로 자동 승격하지 않습니다.
- 원문 인용 위치와 숫자 대조는 외부 사실 검증이 아닙니다. 스타일 검토도 AI의 정성적 판단입니다.
- 한 자료는 최대 120,000자입니다. 실행 중 작업은 서버 재시작 후 이어받지 못하지만 저장된 자료·버전·대화는 남습니다.

## 검증과 상세 문서

```bash
pytest
python -m src.materials_replay --output runs/materials-demo
```

테스트는 격리된 데이터베이스와 대체 모델·네트워크 응답을 사용합니다. `materials_replay`는 합성 자료로 7개 시나리오를 재현하며, 실제 LLM의 판단 품질을 입증하는 기록은 아닙니다.

- [라이브 실행 기록 — 새 미니앱 경로, 실제 Gemini 3건](runs/materials-live/materials-live-20261220.json)
- [미니앱 실행·설정·화면 사용법](mini_app/README.md)
- [분석 구조·자료 보강·초안 이력·검증 범위](docs/material-workflow.md)
- [이번 업데이트의 변경 사항](docs/miniapp-release-2026-12-19.md)
- [수집기 안내](docs/ingest.md)
- [평가 기준표](docs/rubric.md)

기존 CLI와 브라우저의 새 분석 경로는 다릅니다. 아래 기록과 이전 제출 PDF의 고정 방향·사전 차단 규칙을 현재 미니앱의 동작으로 해석하지 마세요.

<details>
<summary>호환용 기존 CLI와 이전 구현 기록 펼치기</summary>

## 호환용 기존 CLI와 이전 구현 기록

> 아래는 호환용으로 남긴 **기존 CLI 경로(`python -m src.cli ...`)의 기록**입니다. 현재 미니앱의 새 분석 경로(`/api/materials/analyze`)는 원문 전체를 구간별로 읽고, 초안 쓰기·다시 쓰기·GitHub Pages 발행까지 수행합니다. 두 경로의 결과를 섞어 해석하지 마세요.

글감을 골라 주는 전속 칼럼니스트 비서 — Deep Agents로 만든 1인 편집 도구.

매일 쏟아지는 AI 뉴스·유튜브 선문답·메모 가운데 **작가가 정한 기준과 이미 쓴 글 목록**에 맞는 글감만 골라
`[원문에서 확인한 근거 + 글의 방향 3개 + 반론 + 질문 3개]`로 챙겨 두고,
기준에 못 미치는 글·이미 쓴 이야기·앞으로 빼기로 한 방향은 **조용히 건너뛴다(SILENT)**.

자동 테스트 **333개 통과**(2026-12-20, 테스트 파일 27개) · 실제 Gemini 라이브 판정 7건(2026-12-16, 기존 CLI 경로) · 키 없이 예시 5종 다시 실행.
미니앱 `전속 칼럼니스트 데스크`의 용어는 같은 뜻의 쉬운말로 맞춰 두었다 —
`원문 대조`, `반론 반영`, `평가 기준표`, `이미 쓴 글 목록`.

## 무엇이 다른가

1. **"무엇을 고를까"보다 "무엇을 버릴까"** — 실명·시기·수치가 없는 뜬구름 글과 이미 쓴 이야기는 코드 관문과 에이전트 판단에서 걸러 내보내지 않는다. 건너뛴 이유도 한 줄로 남는다.
2. **기존 CLI는 재료만, 초안은 미니앱에서** — 기존 CLI는 글의 방향 3개(+`4) 내 한 줄 직접 입력`), 원문과 대조한 반론 하나와 반영 정도, 질문 3개를 재료 팩으로 남긴다. 새 미니앱 경로는 방향을 채택하면 **초안 쓰기 → 다시 쓰기 → 발행**까지 이어진다.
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

## 심사 항목 대응 (기존 CLI 경로 기준)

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
pytest -q                          # 333개, API 키 없이 돈다
```

- **기본 CI**(`.github/workflows/ci.yml`): push·PR 마다 키 없이 `pytest -q` 와 오프라인 S1~S5 재현만 돈다.
  Gemini 를 부르지 않으므로 무료 티어 한도를 쓰지 않는다.
- **실제 Gemini 실행**(`.github/workflows/gemini-live.yml`): Actions 탭의 *Run workflow* 로만 수동 실행한다.
  저장소 Secrets 에 `GEMINI_API_KEY` 가 있어야 하고, 기본은 시나리오 `s1` 하나다. `all` 은 도구 호출 때문에
  하루 한도(무료 약 20회)를 넘기기 쉽다. 실행 기록은 `gemini-live-runs` 아티팩트로 남는다.

MIT License.

</details>

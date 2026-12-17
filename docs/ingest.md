# URL 한 줄 수집 (`ingest`)

URL 하나를 넘기면 미디어별 수집기를 거쳐 `data/README.md` 의 표준 이벤트 JSON 이 된다.
수집과 판정을 분리해, 한 번 모아 둔 이벤트로는 네트워크 없이 몇 번이든 같은 결과를 재현한다.

```bash
python -m src.cli ingest https://example.com/article --out events_ingested.jsonl
#   OK · web · html_meta · cache
#   이벤트 · EV-ING-ab12cd34 · data/events_ingested.jsonl
python -m src.cli --offline run --event-id EV-ING-ab12cd34        # 캐시 이벤트로 판정
```

## 미디어별 경로

| 미디어 | 방식 | 실패 시 |
|---|---|---|
| 일반 웹·블로그 | `og:title`·`og:description`·`article:published_time`·canonical + `<article>`/`<main>` 본문 정제 | 본문이 200자 미만이면 `complete:false` + og:description 보강 |
| GitHub 저장소·이슈·PR | 공개 API(`api.github.com`) → README/본문. API 한도·차단이면 HTML 폴백 | `FETCH_BLOCKED` 또는 `github_html_fallback` |
| Threads / SNS | HTML 내장 JSON(`"text":"…"`)·og 메타 파싱 | "더 보기" 감지 시 `complete:false` |
| YouTube | 자막 우선(한국어 → 영어, 수동 → 자동) `timedtext` 파싱 | 무자막 → **Gemini `file_data.file_uri` 직접 인식** → `yt-dlp` 오디오 → Gemini 전사(`--stt`) |
| 로그인 벽/차단 | `--cookies <cookies.txt>` 로 쿠키 첨부 | `FETCH_BLOCKED` — 크래시 없이 안내만 |

## 무자막 YouTube — Gemini `file_data` 직접 인식

자막이 없으면 `yt-dlp` 를 부르기 **전에** 영상 URL 자체를 Gemini 에 넘긴다.
`generateContent` 의 `file_data: {"mime_type": "video/*", "file_uri": <youtube url>}` 경로라
`yt-dlp`·`deno` 가 없는 환경에서도 동작한다(실측: 2026-12-17, `gemini-3.1-flash-lite` 우선 체인).

- 모델 체인: `gemini-3.1-flash-lite` → `gemini-flash-lite-latest` → `gemini-3-flash-preview`
  (`labels`: 429·5xx 는 다음 모델, 그 밖의 4xx(비공개·연령 제한·길이 제한)는 즉시 포기)
- 프롬프트: 한국어 전사문(문단) + `핵심 요약`(`- ` 목록 3~5줄) + 필요한 화면 글자 `[화면]`
- 결과는 `fetch_method = youtube_file_data(<모델>)`, `meta.file_data_model` 로 남고,
  `OK` 이므로 `data/ingest_cache/` 에 저장된다 → `--offline` 재현이 그대로 된다.
- 키는 `GOOGLE_API_KEY`(또는 `ingest_url(..., api_key=...)`). 키가 없거나 실패하면 기존처럼
  오디오 전사(`--stt`) 또는 "본문을 붙여 넣으세요" 안내로 내려간다.

```python
from src.ingest import adapters
endpoint, body = adapters.build_file_data_request(url, "gemini-3.1-flash-lite")
text, model = adapters.gemini_file_data(url, api_key)
```

## YouTube 실패 진단 — 단계별로 어디서 막혔는지 남긴다

무자막·차단은 원인이 여러 가지라, `extract_youtube` 가 시도한 단계를 `meta.diagnostics` 에 남기고
`reason` 한 줄에도 단계별로 적는다(이벤트에는 `fetch_diagnostics` 로 들어간다).

| 단계(`step`) | 언제 | 실패 표시 예 |
|---|---|---|
| `youtube_transcript_api` | `youtube-transcript-api` 가 설치돼 있으면 **가장 먼저** | `youtube-transcript-api 미설치` |
| `youtube_web_page` | 페이지 `captionTracks` 파싱(제목·발행일도 여기) | `자막 트랙 0개`, `페이지를 읽지 못했습니다` |
| `gemini_file_data` | 무자막일 때 영상 직접 인식 | `GOOGLE_API_KEY 없음`, `직접 인식도 실패(시간 초과 120초·비공개·연령 제한·길이 제한 중 하나)` |
| `ytdlp` | 오디오 추출(→ `--stt`) | `yt-dlp 미설치`, `yt-dlp 실행 실패: …` |

순서는 `youtube-transcript-api`(설치 시) → HTML 자막 파싱 → Gemini `file_data` → `yt-dlp` 다.
패키지는 선택 의존성이라 없으면 그 단계만 건너뛰고 다음 단계로 이어진다.

## 글감 자동 수집 (`collect`)

`config/sources.yaml` 에 켜 둔 출처에서 새 항목만 골라 `data/events_collected.jsonl` 에 적재한다.

```bash
python -m src.cli collect --limit 5 --json     # 기본: 수집 + 1차 코드 검사(무료)
python -m src.cli collect --ai                 # 상위 N건 Gemini 판정(키 필요, 1회 상한 10건)
python -m src.cli collect --source geeknews    # 특정 출처만
```

- 지원 형식: `rss` · `atom` · `web`(목록 페이지의 링크 제목) · `github`(저장소 이슈·PR)
- 중복 제거: `data/*.jsonl` 의 `source_url`·제목·`source_hash` + `state/collect_seen.json`
- 본문 수집이 막히면 글감을 버리지 않고 피드 요약으로 적재한다(`collect.summary_only = true`)
- 적재 이벤트에는 `collect`(출처·수집 시각), `gate`(1차 검사 요약), `verdict`(`UNJUDGED`/`ADOPT`/`SILENT`) 가 붙는다
- `.github/workflows/collect.yml` 이 매일 07:00 KST 에 돌고, 새 글이 있으면 `data/events_collected.jsonl` 을 커밋한다

## 상태값

| 상태 | 뜻 |
|---|---|
| `OK` | 본문 확보 |
| `FETCH_BLOCKED` | 401/403/429/451 또는 로그인 안내 문구 — 본문 붙여넣기·쿠키 필요 |
| `FETCH_FAILED` | 네트워크 오류·HTTP 4xx/5xx·본문 없음 |
| `NEEDS_STT` | 자막은 없고 오디오는 확보 — `--stt` 로 Gemini 전사 |
| `OFFLINE_CACHE_MISS` | `--offline` 인데 캐시가 없음 |

수집 결과는 이벤트에 `fetch_status`·`fetch_method`·`complete`·`fetched_at`·`fetch_from_cache`·
`fetch_media`·`fetch_note` 로 함께 남는다. 판정 로그만 봐도 "어떻게 가져온 글인지"가 남는다.

## 캐시와 재현성

- 캐시 위치: `data/ingest_cache/<sha1(url)[:16]>.json` (git 제외)
- 같은 URL 은 캐시를 먼저 쓴다. `--refetch` 로 무시하고 다시 받는다.
- `--offline` 은 **네트워크를 전혀 쓰지 않는다.** 캐시가 없으면 `OFFLINE_CACHE_MISS` 로 끝난다.
  그래서 심사위원이 네트워크·로그인 벽 없이 `replay --scenario all --offline` 을 돌려도 같다.

## 옵션

```bash
--cookies PATH     # Netscape cookies.txt (브라우저 확장에서 내려받은 그대로)
--no-audio         # YouTube 무자막일 때 오디오 추출 생략
--stt              # 무자막 오디오를 Gemini 멀티모달로 전사(GOOGLE_API_KEY 필요)
--refetch          # 캐시 무시
--out FILE         # 기본 events_ingested.jsonl (data/ 아래)
--event-id ID      # 이벤트 id 고정
--tags a,b         # 태그 직접 지정(기본: 본문 키워드 추정)
--json             # 이벤트 JSON 출력
```

## 이 실행 환경에서 확인된 제약

- **YouTube `timedtext` 가 빈 응답**을 주는 경우가 있다(플랫폼 측 서명·세션 요구).
  이때 수집기는 자막 없음으로 판단하고 `file_data` 직접 인식으로 넘어간다.
- `file_data` 직접 인식은 영상 길이의 영향을 받는다. 짧은 영상(20초 안팎)은 10초 안팎에 끝나지만
  긴 영상은 더 걸리고, 그때는 타임아웃으로 "본문을 붙여 넣으라" 안내로 내려간다.
- `yt-dlp` 는 최근 YouTube 추출에 **JS 런타임(deno 등)** 을 요구한다. 없으면
  `yt-dlp 실패: No supported JavaScript runtime` 으로 끝나고 `NEEDS_STT`/안내 상태가 된다.
  크래시하지 않고 "본문을 붙여 넣으라"는 상태로 내려가는 것이 이 계층의 계약이다.
- 위 두 경우를 포함한 모든 경로는 `tests/test_ingest.py` 에서 네트워크 목으로 검증한다
  (자막 파싱 XML/JSON, 잘림 감지, 쿠키, 403, 캐시·오프라인 재현).

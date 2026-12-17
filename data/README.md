# 재현용 데이터 명세

이 폴더의 세 파일이 5대 시나리오의 입력입니다. 모두 로컬 JSONL이라 네트워크 없이 재현됩니다.

## 파일

| 파일 | 쓰임 |
|---|---|
| `published_ledger.jsonl` | 기발행 칼럼·선문답 원장. 중복 판정의 기준 |
| `events_sample.jsonl` | S1~S4 입력 이벤트 |
| `events_reject_followup.jsonl` | S5 거절 후 재유입 검증 입력 |
| `events_ingested.jsonl` | `ingest` 로 URL 에서 수집한 이벤트(없으면 무시, git 제외) |
| `events_collected.jsonl` | `collect` 가 출처(RSS·GitHub)에서 모은 글감 — 커밋해 실행 사이 중복 제거에 쓴다 |
| `ingest_cache/<key>.json` | 수집 원본 캐시 — `--offline` 재현의 근거(git 제외) |

## 이벤트 필드

```json
{
  "event_id": "EV-1001",
  "scenario": "S1",
  "type": "article | correction",
  "title": "...",
  "source": "METR",
  "source_url": "https://...",
  "published_at": "2025-07-10",
  "body": "원문 요약 본문",
  "tags": ["agent_productivity", "developer_tools"],
  "claims": [{"text": "주장", "evidence_refs": [0]}],
  "facts": [{"person": "", "event_name": "", "period": "", "figure": "", "quote": "", "source_url": ""}],
  "counterargument": {"text": "", "coverage": "engaged | dodged | missing"},
  "corrects": "EV-1001",
  "changes": ["변경 전 → 변경 후"],
  "synthetic": false
}
```

`evidence_refs`는 주장이 기대는 팩트 인덱스입니다. 라이브 LLM은 원문을 읽고 스스로 판정하지만,
오프라인 기준 모델(rule-based reference model)은 같은 판단을 결정론적으로 재현하기 위해 이 표기를 사용합니다.

`synthetic: true`는 실제 사건이 아니라 재현용으로 만든 예시입니다(현재 S3, EV-9001).

## 수집(ingest) 이벤트의 추가 필드

URL 로 수집한 이벤트에는 아래 메타가 함께 붙습니다. 판정 로그만 봐도 "어떻게 가져온 글인지"가 남습니다.

| 필드 | 값 |
|---|---|
| `fetch_status` | `OK` · `FETCH_BLOCKED` · `FETCH_FAILED` · `NEEDS_STT` · `OFFLINE_CACHE_MISS` |
| `fetch_method` | `html_meta` · `github_api_repo` · `github_api_issue` · `embedded_json` · `youtube_manual_captions` · `youtube_auto_captions` · `youtube_audio_stt(...)` · `cache` 등 |
| `complete` | 본문이 잘리지 않았는가(Threads "더 보기", 짧은 본문 등은 `false`) |
| `fetched_at` | 수집 시각(ISO) |
| `fetch_from_cache` | 캐시에서 읽었는가 |
| `fetch_media` | `web` · `github` · `threads` · `youtube` |
| `fetch_note` | 실패·잘림 사유(사람이 읽는 한 줄) |
| `fetch_diagnostics` | YouTube 단계별 진단 — `[{step, ok, detail}]` (`youtube_transcript_api`·`youtube_web_page`·`gemini_file_data`·`ytdlp`) |

## `collect` 이벤트의 추가 필드

자동 수집(`curator collect`)이 적재한 글감에는 아래가 더 붙는다.

| 필드 | 값 |
|---|---|
| `collect` | `{source_id, source_name, source_type, schedule, item_id, collected_at, offline, summary_only}` |
| `gate` | 1차 코드 검사 요약(`has_evidence`·`figures`·`years`·`cliche_hits`·`hype_hits`·`contrast_count`) |
| `verdict` | `UNJUDGED`(기본·무료 경로) · `ADOPT` · `SILENT` — `--ai` 일 때만 판정 |
| `ai_judged` / `model_used` | AI 판정을 거쳤는지, 어느 모델이 답했는지 |

캐시 파일(`ingest_cache/<sha1(url)[:16]>.json`)에는 같은 내용 + `cached_at` 이 들어 있습니다.
한 번 수집한 URL 은 `--offline` 에서 네트워크를 쓰지 않고 이 파일만 읽습니다.

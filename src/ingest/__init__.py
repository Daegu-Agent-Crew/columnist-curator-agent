"""URL 한 줄 수집(ingest) 계층.

URL 하나를 넘기면 미디어별 수집기를 거쳐 `data/README.md` 의 표준 이벤트 JSON 으로 바꾼다.

- 일반 웹/블로그: HTML 메타(og:title·og:description·article:published_time·canonical)와 본문 텍스트
- GitHub 저장소/이슈/PR: 공개 API(JSON) → README/본문
- Threads/SNS: HTML 에 내장된 JSON·메타 파싱, 잘림("더 보기") 감지 → `complete: false`
- YouTube: 자막(수동 → 자동) 우선, 자막이 없으면 `yt-dlp` 오디오 + Gemini 멀티모달 전사(STT) 폴백
- 로그인 벽/차단: `--cookies` 로 쿠키를 붙일 수 있고, 막히면 크래시 없이 `FETCH_BLOCKED`

수집 결과는 `data/ingest_cache/<key>.json` 에 그대로 남긴다. 이후 `--offline` 실행은
네트워크를 쓰지 않고 캐시만 읽으므로, 해커톤 심사·재현 환경(네트워크 차단·로그인 벽)에서도
같은 이벤트로 같은 판정을 낼 수 있다.
"""

from __future__ import annotations

from .core import (  # noqa: F401
    FETCH_BLOCKED,
    FETCH_FAILED,
    NEEDS_STT,
    OFFLINE_CACHE_MISS,
    OK,
    IngestError,
    IngestResult,
    ingest_url,
    to_event,
)

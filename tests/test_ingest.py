"""이슈 #2 — URL 한 줄 수집 어댑터(ingest) 테스트.

네트워크는 쓰지 않는다. `src.ingest.adapters.fetch` / `src.ingest.core.fetch` 를 바꿔 끼워
미디어별 경로(웹·GitHub·Threads·YouTube 자막·무자막·로그인 벽)를 그대로 검증한다.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.ingest import adapters, core
from src.ingest.adapters import (
    MEDIA_GITHUB,
    MEDIA_THREADS,
    MEDIA_WEB,
    MEDIA_YOUTUBE,
    build_file_data_request,
    detect_media,
    extract_threads,
    extract_web,
    youtube_transcript,
)
from src.ingest.core import (
    FETCH_BLOCKED,
    FETCH_FAILED,
    NEEDS_STT,
    OFFLINE_CACHE_MISS,
    OK,
    IngestError,
    ingest_url,
    to_event,
)
from src.ingest.http import FetchResponse, parse_cookie_file


# --------------------------------------------------------------- 픽스처
WEB_HTML = """<html><head>
<title>AI 코딩 도구 도입 3개월, 처리 시간 30% 줄었다</title>
<meta property="og:title" content="AI 코딩 도구 도입 3개월, 처리 시간 30% 줄었다">
<meta property="og:description" content="국내 중견 제조사가 생산기술팀에 AI 에이전트를 붙였다.">
<meta property="article:published_time" content="2026-11-30T09:00:00+09:00">
<link rel="canonical" href="https://news.example.com/ai-agent-30">
</head><body>
<nav>메뉴 메뉴 메뉴</nav>
<article>
<p>국내 중견 제조사가 2026년 9월부터 11월까지 생산기술팀에 AI 에이전트를 붙여 시범 운영했다.</p>
<p>사측은 표준 작업 처리 시간이 30% 줄었다고 밝혔다. 다만 사명은 공개하지 않았고, 어떤 작업을 대상으로 했는지도 밝히지 않았다.</p>
<p>담당자는 "자동화 범위를 넓히면 검수 비용이 다시 늘어난다"고 말했다.</p>
</article>
<footer>회사 소개</footer>
</body></html>"""

THREADS_HTML = """<html><head>
<meta property="og:title" content="스레드: AI 자동화 부업 후기">
<meta property="og:description" content="3개월 돌려 본 자동화 파이프라인 정리">
</head><body>
<script type="application/json">{"require":[["ScheduledServerJS","handle",null,[{"post":{"text":"3개월 동안 자동화 파이프라인을 돌려 봤다. 처음에는 하루 2시간을 아꼈지만, 3주째부터 예외 처리가 늘어 오히려 40분이 더 걸렸다. 도구를 바꾼 게 아니라 실패 지점을 측정하지 않은 게 문제였다."}}]]]}</script>
</body></html>"""

THREADS_TRUNCATED = """<html><head><meta property="og:description" content="아주 긴 글의 앞부분만 보입니다 …더 보기"></head>
<body><script type="application/json">{"post":{"text":"아주 긴 글의 앞부분만 보입니다 …더 보기"}}</script></body></html>"""

LOGIN_HTML = """<html><head><title>로그인</title></head><body><p>계속하려면 로그인이 필요합니다.</p></body></html>"""

YT_CAPTION_PAGE = """<html><script>
var ytInitialPlayerResponse = {"playabilityStatus":{"status":"OK"},
 "videoDetails":{"title":"AI 자동화 부업 3개월 후기","author":"테크채널","lengthSeconds":"612"},
 "microformat":{"playerMicroformatRenderer":{"publishDate":"2026-11-02"}},
 "captions":{"playerCaptionsTracklistRenderer":{"captionTracks":[
   {"languageCode":"en","kind":"asr","baseUrl":"https://www.youtube.com/api/timedtext?v=abc&lang=en"},
   {"languageCode":"ko","baseUrl":"https://www.youtube.com/api/timedtext?v=abc&lang=ko"}]}}};
</script></html>"""

YT_CAPTION_XML = """<?xml version="1.0" encoding="utf-8"?><transcript>
<text start="0" dur="2">3개월 동안 자동화를 돌려 봤습니다.</text>
<text start="2" dur="3">처음엔 하루 두 시간을 아꼈지만 3주째부터 예외 처리가 늘었습니다.</text>
</transcript>"""


def _resp(url: str, text: str, status: int = 200) -> FetchResponse:
    return FetchResponse(url=url, status=status, text=text, final_url=url)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "data").mkdir(parents=True)
    return root


# --------------------------------------------------------------- 감지·유틸
@pytest.mark.parametrize("url,media", [
    ("https://example.com/post", MEDIA_WEB),
    ("https://github.com/owner/repo/issues/3", MEDIA_GITHUB),
    ("https://www.threads.net/@user/post/xyz", MEDIA_THREADS),
    ("https://youtu.be/dQw4w9WgXcQ", MEDIA_YOUTUBE),
    ("https://www.youtube.com/watch?v=abc123", MEDIA_YOUTUBE),
])
def test_detect_media(url, media):
    assert detect_media(url) == media


def test_meta_and_body_extraction():
    extracted = extract_web("https://news.example.com/ai-agent-30", _resp("u", WEB_HTML))
    assert extracted.status == OK
    assert "30% 줄었다" in extracted.title
    assert "2026-11-30" == extracted.published_at
    assert "생산기술팀" in extracted.body
    assert "메뉴" not in extracted.body  # nav 는 걷어 낸다
    assert extracted.complete is True
    assert extracted.method == "html_meta"


def test_short_body_is_marked_incomplete():
    html = "<html><head><meta property='og:description' content='" + ("설명 " * 80) + "'></head><body><p>짧음</p></body></html>"
    extracted = extract_web("https://x.example.com/a", _resp("u", html))
    assert extracted.complete is False
    assert "짧습니다" in extracted.reason


# --------------------------------------------------------------- 웹
def test_ingest_web_writes_cache_and_event(project, monkeypatch):
    monkeypatch.setattr(core, "fetch", lambda url, **kw: _resp(url, WEB_HTML))
    result = ingest_url(project, "https://news.example.com/ai-agent-30")
    assert result.status == OK and result.complete
    assert result.cache_path and Path(result.cache_path).exists()

    event = to_event(result)
    assert event["event_id"].startswith("EV-ING-")
    assert event["source_url"] == "https://news.example.com/ai-agent-30"
    assert event["fetch_status"] == OK
    assert event["fetch_method"] == "html_meta"
    assert event["complete"] is True
    assert event["fetched_at"]
    assert event["tags"]
    assert event["source_hash"].startswith("sha256:")


def test_github_repo_and_issue(project, monkeypatch):
    def fake_fetch(url, **kw):
        if "/issues/3" in url:
            return _resp(url, json.dumps({
                "title": "중복 판정에 문장 유사도 적용", "body": "태그만으로는 미탐이 생긴다.",
                "html_url": "https://github.com/owner/repo/issues/3",
                "created_at": "2026-12-16T00:00:00Z", "state": "open",
                "labels": [{"name": "enhancement"}],
            }))
        if url.endswith("/readme"):
            return _resp(url, "# 제목\n\nREADME 본문입니다. " * 20)
        if "/repos/owner/repo" in url:
            return _resp(url, json.dumps({
                "description": "헌법 기반 칼럼 선별", "language": "Python",
                "stargazers_count": 4, "open_issues_count": 2,
                "html_url": "https://github.com/owner/repo", "created_at": "2026-12-01T00:00:00Z",
            }))
        if "/issues/3" in url:
            return _resp(url, json.dumps({
                "title": "중복 판정에 문장 유사도 적용", "body": "태그만으로는 미탐이 생긴다.",
                "html_url": "https://github.com/owner/repo/issues/3",
                "created_at": "2026-12-16T00:00:00Z", "state": "open",
                "labels": [{"name": "enhancement"}],
            }))
        if url.endswith("/readme"):
            return _resp(url, "# 제목\n\nREADME 본문입니다. " * 20)
        return _resp(url, "{}")

    monkeypatch.setattr(adapters, "fetch", fake_fetch)
    monkeypatch.setattr(core, "fetch", fake_fetch)
    repo = ingest_url(project, "https://github.com/owner/repo", use_cache=False)
    assert repo.status == OK and repo.media == MEDIA_GITHUB
    assert "README" in repo.body and repo.method == "github_api_repo"

    issue = ingest_url(project, "https://github.com/owner/repo/issues/3", use_cache=False)
    assert issue.title == "중복 판정에 문장 유사도 적용"
    assert "미탐" in issue.body and issue.method == "github_api_issue"


# --------------------------------------------------------------- Threads
def test_threads_embedded_json():
    extracted = extract_threads("https://www.threads.net/@a/post/1", _resp("u", THREADS_HTML))
    assert "자동화 파이프라인" in extracted.body
    assert extracted.complete is True
    assert extracted.method == "embedded_json"


def test_threads_truncation_detected():
    extracted = extract_threads("https://www.threads.net/@a/post/2", _resp("u", THREADS_TRUNCATED))
    assert extracted.complete is False
    assert "잘렸" in extracted.reason


# --------------------------------------------------------------- YouTube
def test_youtube_captions_are_preferred(monkeypatch):
    def fake_fetch(url, **kw):
        if "watch?v=abc" in url:
            return _resp(url, YT_CAPTION_PAGE)
        if "timedtext" in url:
            assert "lang=ko" in url  # 한국어 자막을 먼저 고른다
            return _resp(url, YT_CAPTION_XML)
        return _resp(url, "")

    monkeypatch.setattr(adapters, "fetch", fake_fetch)
    text, method, meta = youtube_transcript("abc")
    assert "자동화를 돌려" in text
    assert method == "youtube_manual_captions"
    assert meta["title"] == "AI 자동화 부업 3개월 후기"
    assert meta["published_at"] == "2026-11-02"


def test_youtube_no_captions_and_no_ytdlp_is_graceful(project, monkeypatch):
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, "<html></html>"))
    monkeypatch.setattr(adapters, "find_ytdlp", lambda: None)
    result = ingest_url(project, "https://www.youtube.com/watch?v=abc", with_audio=True)
    assert result.status in (FETCH_FAILED, NEEDS_STT)
    assert result.complete is False
    assert "yt-dlp" in result.reason or "자막" in result.reason


def test_youtube_audio_path_marked_needs_stt(project, monkeypatch):
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, "<html></html>"))
    monkeypatch.setattr(adapters, "download_audio", lambda url, **kw: ("/tmp/audio.mp3", ""))
    result = ingest_url(project, "https://www.youtube.com/watch?v=abc", with_audio=True, stt=False)
    assert result.status == NEEDS_STT
    assert "--stt" in result.reason


def test_youtube_stt_fills_body_when_key_present(project, monkeypatch):
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, "<html></html>"))
    monkeypatch.setattr(adapters, "download_audio", lambda url, **kw: ("/tmp/audio.mp3", ""))
    monkeypatch.setattr(core, "transcribe_audio", lambda path, key=None, timeout=60.0: ("전사된 자막 본문입니다.", "gemini-flash-lite-latest"))
    monkeypatch.setattr(adapters, "gemini_file_data", lambda url, key=None, timeout=120.0: ("", ""))
    result = ingest_url(project, "https://www.youtube.com/watch?v=abc", with_audio=True, stt=True)
    assert result.status == OK
    assert "전사된 자막" in result.body
    assert result.method.startswith("youtube_audio_stt")


# --------------------------------------------------------------- 이슈 #5 — file_data 직접 인식
def test_file_data_request_payload_points_at_youtube_uri():
    url = "https://www.youtube.com/watch?v=abc123"
    endpoint, body = build_file_data_request(url, "gemini-3.1-flash-lite")
    assert endpoint.endswith("/models/gemini-3.1-flash-lite:generateContent")
    parts = body["contents"][0]["parts"]
    assert parts[0]["text"].startswith("이 유튜브 영상의 말")
    assert parts[1]["file_data"] == {"mime_type": "video/*", "file_uri": url}
    assert body["generationConfig"]["maxOutputTokens"] >= 4096
    assert "inline_data" not in json.dumps(body)


def test_youtube_file_data_runs_before_ytdlp_and_caches(project, monkeypatch):
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, "<html></html>"))

    def no_download(url, **kw):
        raise AssertionError("file_data 가 되면 yt-dlp 오디오 추출을 쓰면 안 된다")

    monkeypatch.setattr(adapters, "download_audio", no_download)
    seen = {}

    def fake_file_data(url, api_key=None, timeout=120.0):
        seen["url"], seen["key"], seen["timeout"] = url, api_key, timeout
        return "영상에서 직접 받아쓴 본문입니다.\n\n핵심 요약\n- 수치 하나", "gemini-3.1-flash-lite"

    monkeypatch.setattr(adapters, "gemini_file_data", fake_file_data)
    url = "https://www.youtube.com/watch?v=noCap123"
    result = ingest_url(project, url, api_key="test-key")

    assert seen == {"url": url, "key": "test-key", "timeout": 120.0}
    assert result.status == OK and result.complete
    assert result.method == "youtube_file_data(gemini-3.1-flash-lite)"
    assert result.meta["file_data_model"] == "gemini-3.1-flash-lite"
    assert result.cache_path and Path(result.cache_path).exists()

    def exploding_fetch(url, **kw):
        raise AssertionError("오프라인 모드에서는 네트워크를 쓰면 안 된다")

    monkeypatch.setattr(core, "fetch", exploding_fetch)
    monkeypatch.setattr(adapters, "fetch", exploding_fetch)
    monkeypatch.setattr(adapters, "gemini_file_data", exploding_fetch)
    replayed = ingest_url(project, url, offline=True)
    assert replayed.status == OK
    assert replayed.from_cache is True
    assert replayed.body == result.body
    assert replayed.method == result.method


def test_youtube_file_data_failure_falls_back_to_paste(project, monkeypatch):
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, "<html></html>"))
    monkeypatch.setattr(adapters, "find_ytdlp", lambda: None)
    monkeypatch.setattr(adapters, "gemini_file_data", lambda url, key=None, timeout=120.0: ("", ""))
    result = ingest_url(project, "https://www.youtube.com/watch?v=priv123", api_key="test-key")
    assert result.status == FETCH_FAILED
    assert result.complete is False
    assert "직접 인식도 실패" in result.reason
    assert "붙여 넣" in result.reason
    assert result.cache_path == ""


# --------------------------------------------------------------- 로그인 벽·차단
def test_login_wall_returns_fetch_blocked_without_crash(project, monkeypatch):
    monkeypatch.setattr(core, "fetch", lambda url, **kw: _resp(url, LOGIN_HTML))
    result = ingest_url(project, "https://private.example.com/post")
    assert result.status == FETCH_BLOCKED
    assert result.complete is False
    assert "--cookies" in result.reason


def test_http_403_is_blocked(project, monkeypatch):
    monkeypatch.setattr(core, "fetch", lambda url, **kw: _resp(url, "forbidden", status=403))
    result = ingest_url(project, "https://private.example.com/post")
    assert result.status == FETCH_BLOCKED


def test_network_error_is_failed(project, monkeypatch):
    monkeypatch.setattr(core, "fetch", lambda url, **kw: FetchResponse(url=url, status=0, text="", error="TimeoutError"))
    result = ingest_url(project, "https://down.example.com/post")
    assert result.status == FETCH_FAILED
    assert "TimeoutError" in result.reason


def test_cookie_file_is_parsed_and_attached(tmp_path, project, monkeypatch):
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text(
        "# Netscape HTTP Cookie File\n"
        ".example.com\tTRUE\t/\tFALSE\t0\tsession\tSECRET123\n",
        encoding="utf-8",
    )
    assert parse_cookie_file(cookie_file) == {"session": "SECRET123"}
    seen = {}

    def fake_fetch(url, **kw):
        seen.update(kw)
        return _resp(url, WEB_HTML)

    monkeypatch.setattr(core, "fetch", fake_fetch)
    result = ingest_url(project, "https://news.example.com/ai-agent-30", cookies_path=str(cookie_file))
    assert result.status == OK
    assert seen["cookies"] == {"session": "SECRET123"}


def test_missing_cookie_file_is_reported(project):
    result = ingest_url(project, "https://news.example.com/x", cookies_path="/nope/cookies.txt")
    assert result.status == FETCH_BLOCKED
    assert "쿠키 파일" in result.reason


# --------------------------------------------------------------- 캐시·오프라인 재현
def test_offline_replay_uses_cache_without_network(project, monkeypatch):
    monkeypatch.setattr(core, "fetch", lambda url, **kw: _resp(url, WEB_HTML))
    first = ingest_url(project, "https://news.example.com/ai-agent-30")
    assert first.status == OK

    def exploding_fetch(url, **kw):
        raise AssertionError("오프라인 모드에서는 네트워크를 쓰면 안 된다")

    monkeypatch.setattr(core, "fetch", exploding_fetch)
    monkeypatch.setattr(adapters, "fetch", exploding_fetch)
    second = ingest_url(project, "https://news.example.com/ai-agent-30", offline=True)
    assert second.status == OK
    assert second.from_cache is True
    assert second.body == first.body
    assert to_event(second)["fetch_from_cache"] is True


def test_offline_without_cache_is_explicit(project):
    result = ingest_url(project, "https://never.example.com/x", offline=True)
    assert result.status == OFFLINE_CACHE_MISS
    assert "캐시가 없습니다" in result.reason


def test_cached_result_is_reused_online(project, monkeypatch):
    calls = {"n": 0}

    def fake_fetch(url, **kw):
        calls["n"] += 1
        return _resp(url, WEB_HTML)

    monkeypatch.setattr(core, "fetch", fake_fetch)
    ingest_url(project, "https://news.example.com/ai-agent-30")
    ingest_url(project, "https://news.example.com/ai-agent-30")
    assert calls["n"] == 1  # 두 번째는 캐시


def test_refetch_bypasses_cache(project, monkeypatch):
    calls = {"n": 0}

    def fake_fetch(url, **kw):
        calls["n"] += 1
        return _resp(url, WEB_HTML)

    monkeypatch.setattr(core, "fetch", fake_fetch)
    ingest_url(project, "https://news.example.com/ai-agent-30")
    ingest_url(project, "https://news.example.com/ai-agent-30", use_cache=False)
    assert calls["n"] == 2


def test_bad_url_raises():
    with pytest.raises(IngestError):
        ingest_url(".", "not-a-url")


def test_event_schema_matches_data_readme(project, monkeypatch):
    monkeypatch.setattr(core, "fetch", lambda url, **kw: _resp(url, WEB_HTML))
    event = to_event(ingest_url(project, "https://news.example.com/ai-agent-30"))
    for key in ("event_id", "type", "title", "source", "source_url", "published_at",
                "body", "tags", "claims", "facts", "counterargument", "synthetic"):
        assert key in event
    for key in ("fetch_status", "fetch_method", "complete", "fetched_at"):
        assert key in event
    assert event["counterargument"]["coverage"] in ("engaged", "dodged", "missing")

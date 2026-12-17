"""YouTube 수집 오류 진단 테스트 — 어느 단계에서 막혔는지 사유가 남는지 본다.

네트워크는 쓰지 않는다. `adapters.fetch`·`download_audio`·`gemini_file_data` 를 바꿔 끼우고,
`youtube-transcript-api` 는 가짜 모듈을 sys.modules 에 넣어 설치된 상황을 흉내 낸다.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from src.ingest import adapters, core
from src.ingest.adapters import extract_youtube
from src.ingest.core import ingest_url, to_event
from src.ingest.http import FetchResponse

WATCH = "https://www.youtube.com/watch?v=abc123def45"
EMPTY_PAGE = "<html><head><title>YouTube</title></head><body></body></html>"


def _resp(url: str, text: str, status: int = 200) -> FetchResponse:
    return FetchResponse(url=url, status=status, text=text)


def _steps(result) -> dict[str, dict]:
    return {s["step"]: s for s in result.meta.get("diagnostics", [])}


# --------------------------------------------------------------------------- 패키지 경로
def test_transcript_api_is_used_first_when_installed(monkeypatch):
    calls: list[str] = []

    class FakeApi:
        def fetch(self, video_id, languages=None):
            calls.append(video_id)
            return [types.SimpleNamespace(text="자막 첫 문장"), types.SimpleNamespace(text="자막 둘째 문장")]

    monkeypatch.setitem(sys.modules, "youtube_transcript_api", types.SimpleNamespace(YouTubeTranscriptApi=FakeApi))
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, EMPTY_PAGE))

    result = extract_youtube(WATCH, with_audio=False)
    assert result.status == "OK"
    assert result.method == "youtube_transcript_api"
    assert result.body == "자막 첫 문장 자막 둘째 문장"
    assert calls == ["abc123def45"]
    steps = _steps(result)
    assert steps["youtube_transcript_api"]["ok"] is True


def test_transcript_api_missing_is_reported_as_a_step(monkeypatch):
    monkeypatch.delitem(sys.modules, "youtube_transcript_api", raising=False)
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, EMPTY_PAGE))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    result = extract_youtube(WATCH, with_audio=False)
    steps = _steps(result)
    assert steps["youtube_transcript_api"]["ok"] is False
    assert "미설치" in steps["youtube_transcript_api"]["detail"]
    assert result.status == "OK" or result.body == ""


def test_failure_reason_lists_every_step(monkeypatch):
    monkeypatch.delitem(sys.modules, "youtube_transcript_api", raising=False)
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, EMPTY_PAGE))
    monkeypatch.setattr(adapters, "download_audio", lambda url, **kw: ("", "yt-dlp 실행 실패: 차단"))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    result = extract_youtube(WATCH, with_audio=True)
    steps = _steps(result)
    assert steps["youtube_web_page"]["ok"] is False
    assert "자막 트랙 0개" in steps["youtube_web_page"]["detail"]
    assert "GOOGLE_API_KEY 없음" in steps["gemini_file_data"]["detail"]
    assert steps["ytdlp"]["ok"] is False
    for name in ("youtube-transcript-api", "유튜브 페이지 자막", "Gemini 영상 직접 인식", "yt-dlp 오디오"):
        assert name in result.reason
    assert "본문을 붙여 넣거나" in result.reason


def test_page_fetch_error_is_specific(monkeypatch):
    monkeypatch.delitem(sys.modules, "youtube_transcript_api", raising=False)
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, "", status=0))
    result = extract_youtube(WATCH, with_audio=False)
    steps = _steps(result)
    assert steps["youtube_web_page"]["ok"] is False
    assert "페이지를 읽지 못했습니다" in steps["youtube_web_page"]["detail"]


def test_file_data_timeout_detail_mentions_timeout(monkeypatch):
    monkeypatch.delitem(sys.modules, "youtube_transcript_api", raising=False)
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, EMPTY_PAGE))
    monkeypatch.setattr(adapters, "gemini_file_data", lambda url, key=None, timeout=120.0: ("", ""))
    monkeypatch.setattr(adapters, "download_audio", lambda url, **kw: ("", "yt-dlp 미설치"))
    result = extract_youtube(WATCH, with_audio=True, file_data_key="test-key", file_data_timeout=5.0)
    steps = _steps(result)
    assert steps["gemini_file_data"]["ok"] is False
    assert "시간 초과 5초" in steps["gemini_file_data"]["detail"]


def test_audio_path_reports_needs_stt_and_keeps_diagnostics(project: Path, monkeypatch):
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, EMPTY_PAGE))
    monkeypatch.setattr(adapters, "download_audio", lambda url, **kw: ("/tmp/audio.mp3", ""))
    result = ingest_url(project, WATCH, with_audio=True, stt=False)
    assert result.status == core.NEEDS_STT
    assert result.meta.get("diagnostics")
    assert "--stt" in result.reason


def test_stt_success_fills_body(project: Path, monkeypatch):
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, EMPTY_PAGE))
    monkeypatch.setattr(adapters, "download_audio", lambda url, **kw: ("/tmp/audio.mp3", ""))
    monkeypatch.setattr(core, "transcribe_audio", lambda path, key=None, timeout=60.0: ("전사된 본문입니다.", "gemini-flash-lite-latest"))
    result = ingest_url(project, WATCH, with_audio=True, stt=True)
    assert result.status == core.OK
    assert result.body == "전사된 본문입니다."
    assert result.method.startswith("youtube_audio_stt")


def test_event_carries_fetch_diagnostics(project: Path, monkeypatch):
    monkeypatch.setattr(adapters, "fetch", lambda url, **kw: _resp(url, EMPTY_PAGE))
    monkeypatch.setattr(adapters, "download_audio", lambda url, **kw: ("", "yt-dlp 미설치"))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    result = ingest_url(project, WATCH, with_audio=True, stt=False)
    event = to_event(result)
    assert event["fetch_media"] == "youtube"
    assert event["fetch_diagnostics"], "단계별 진단이 이벤트에 남아야 한다"
    assert {d["step"] for d in event["fetch_diagnostics"]} >= {"youtube_web_page", "gemini_file_data", "ytdlp"}

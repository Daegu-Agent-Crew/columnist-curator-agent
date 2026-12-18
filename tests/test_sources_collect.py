"""`config/sources.yaml` + `curator collect` (글감 자동 수집) 테스트.

네트워크는 쓰지 않는다. 피드는 문자열로, 기사 본문은 `fetch_items` 대체로 넣는다.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.ingest import sources as S

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>GeekNews</title>
  <item><title>AI 코딩 도구 도입 3개월, 처리 시간 30% 줄었다</title>
    <link>https://news.hada.io/topic?id=1</link>
    <description>&lt;p&gt;2025년 3월, 한 팀이 측정했다.&lt;/p&gt;</description>
    <pubDate>Tue, 16 Dec 2025 22:00:00 +0900</pubDate><guid>1</guid></item>
  <item><title>두 번째 글</title><link>https://news.hada.io/topic?id=2</link>
    <description>짧은 요약</description></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>GeekNews</title>
  <entry><title>Atom 형식 글감 제목</title>
    <link rel="alternate" href="https://news.hada.io/topic?id=7"/>
    <updated>2025-12-15T09:00:00Z</updated><summary>요약 텍스트</summary><id>tag:7</id></entry>
</feed>"""

HTML_LIST = (
    '<html><body>'
    '<a href="/p/1">아주 긴 제목의 기사 링크 하나입니다</a>'
    '<a href="/p/2">짧음</a>'
    '<a href="https://other.example.com/x">다른 호스트 기사 제목 링크</a>'
    '</body></html>'
)


def _write_sources(root: Path, text: str) -> Path:
    path = root / "config" / "sources.yaml"
    path.write_text(text, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- 피드 파싱
def test_parse_feed_rss_and_atom():
    rss = S.parse_feed(RSS, base_url="https://news.hada.io/rss/news")
    assert [i["title"] for i in rss] == ["AI 코딩 도구 도입 3개월, 처리 시간 30% 줄었다", "두 번째 글"]
    assert rss[0]["url"] == "https://news.hada.io/topic?id=1"
    assert rss[0]["published_at"] == "2025-12-16"
    assert "2025년 3월" in rss[0]["summary"]

    atom = S.parse_feed(ATOM, base_url="https://news.hada.io/rss/news")
    assert atom[0]["url"] == "https://news.hada.io/topic?id=7"
    assert atom[0]["published_at"] == "2025-12-15"


def test_parse_feed_rejects_garbage_and_respects_limit():
    assert S.parse_feed("not xml") == []
    assert S.parse_feed("") == []
    assert len(S.parse_feed(RSS, limit=1)) == 1


def test_parse_html_list_keeps_titles_and_same_host_only():
    items = S.parse_html_list(HTML_LIST, base_url="https://example.com/list")
    assert [i["url"] for i in items] == ["https://example.com/p/1"]


# --------------------------------------------------------------------------- 설정
def test_default_config_has_geeknews_enabled(project: Path):
    cfg = S.load_config(project)
    ids = {s["id"]: s for s in cfg["sources"]}
    assert ids["geeknews"]["enabled"] is True
    assert ids["geeknews"]["type"] == "rss"
    assert ids["geeknews"]["limit"] == 5
    assert ids["geeknews"]["schedule"] == "0 7 * * *"
    assert ids["aitimes"]["enabled"] is False
    assert ids["ai-agent-news"]["enabled"] is False
    assert [s["id"] for s in S.enabled_sources(project)] == ["geeknews"]


def test_set_enabled_flips_only_that_source_and_keeps_comments(project: Path):
    before = (project / "config" / "sources.yaml").read_text(encoding="utf-8")
    assert "# 비활성 예시" in before
    updated = S.set_enabled(project, "aitimes", True)
    after = (project / "config" / "sources.yaml").read_text(encoding="utf-8")
    assert updated["enabled"] is True
    assert "# 비활성 예시" in after  # 주석 보존
    import re

    flags = re.findall(r"(?m)^\s+enabled:\s*(true|false)\s*$", after)
    assert flags.count("true") == 2  # geeknews + aitimes (주석 속 문구는 세지 않는다)
    assert flags.count("false") == 1
    ids = {s["id"]: s for s in S.load_config(project)["sources"]}
    assert ids["geeknews"]["enabled"] is True and ids["aitimes"]["enabled"] is True
    assert ids["ai-agent-news"]["enabled"] is False


def test_set_enabled_unknown_id_raises(project: Path):
    with pytest.raises(S.SourcesError):
        S.set_enabled(project, "nope", True)


def test_schedule_is_displayed_as_kst():
    assert S.format_schedule_kst("0 7 * * *") == "매일 07:00 KST"
    assert S.format_schedule_kst("30 21 * * *") == "매일 21:30 KST"
    assert S.format_schedule_kst("주간") == "주간"


# --------------------------------------------------------------------------- 중복
def test_normalize_url_drops_tracking_and_tail_slash():
    assert S.normalize_url("https://News.Hada.io/topic?id=1&utm_source=x") == "https://news.hada.io/topic?id=1"
    assert S.normalize_url("https://example.com/a/") == "https://example.com/a"


def test_existing_material_is_recognized_as_duplicate(project: Path):
    index = S.known_index(project)
    item = {"title": "METR: 숙련 오픈소스 개발자에게 AI 도구를 허용하자 작업 시간이 19% 늘었다",
            "url": "https://arxiv.org/abs/2507.09089"}
    assert S.duplicate_of(item, index) == "events_sample.jsonl"
    # 제목만 같아도 걸러진다
    assert S.duplicate_of({"title": item["title"], "url": "https://example.com/other"}, index)
    assert S.duplicate_of({"title": "처음 보는 제목", "url": "https://example.com/new"}, index) == ""


# --------------------------------------------------------------------------- 수집
def _collected(project: Path) -> list[dict]:
    path = project / "data" / "events_collected.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _feed_fetcher(text: str):
    def _fetch(source, *, offline=False, root=None, timeout=None):
        return S.parse_feed(text, base_url=source["url"]), ""
    return _fetch


def test_collect_writes_unjudged_events_and_dedupes(project: Path):
    before = len(_collected(project))
    report = S.collect(project, offline=True, fetch_items=_feed_fetcher(RSS))
    assert report["ok"] is True
    assert report["summary"]["fetched"] == 2
    assert report["summary"]["new"] == 2
    assert report["summary"]["duplicates"] == 0

    rows = _collected(project)[before:]
    assert len(rows) == 2
    first = rows[0]
    assert first["event_id"].startswith("EV-COL-")
    assert first["verdict"] == "UNJUDGED"
    assert first["verdict_detail"] == "UNJUDGED"
    assert first["collect"]["source_id"] == "geeknews"
    assert first["collect"]["offline"] is True
    assert first["gate"]["phase"] == "phase1"
    assert first["fetch_diagnostics"] == []
    # 본문은 피드 요약으로 대체(오프라인 캐시 없음) — 버리지 않는다
    assert "2025년 3월" in first["body"]
    assert first["fetch_status"] in {"OFFLINE_CACHE_MISS", "FETCH_FAILED"}

    # 두 번째 실행: 같은 피드는 전부 중복
    again = S.collect(project, offline=True, fetch_items=_feed_fetcher(RSS))
    assert again["summary"]["new"] == 0
    assert again["summary"]["duplicates"] == 2
    assert len(_collected(project)) == before + 2


def test_collect_limit_and_source_filter(project: Path):
    report = S.collect(project, offline=True, limit=1, fetch_items=_feed_fetcher(RSS))
    assert report["summary"]["new"] == 1
    assert report["summary"]["fetched"] == 2
    skipped = S.collect(project, offline=True, only=["aitimes"], fetch_items=_feed_fetcher(RSS))
    assert skipped["ok"] is False and "켜진 출처가 없습니다" in skipped["message"]


def test_collect_records_feed_error(project: Path):
    def failing(source, *, offline=False, root=None, timeout=None):
        return [], "피드를 가져오지 못했습니다(HTTP 503)."

    report = S.collect(project, offline=True, fetch_items=failing)
    assert report["summary"]["errors"] == 1
    assert report["errors"][0]["source"] == "geeknews"
    assert report["sources"][0]["skipped"].startswith("피드를 가져오지 못했습니다")


def test_collect_marks_ai_verdict_only_with_judge(project: Path):
    def judge(event, api_key=None):
        return "ADOPT", "실명·수치가 있어 칼럼 재료로 쓸 만합니다", "gemini-flash-lite-latest"

    before = len(_collected(project))
    report = S.collect(project, offline=True, ai=True, api_key="test-key",
                       fetch_items=_feed_fetcher(RSS), judge=judge)
    assert report["ai_judged"] == 2
    rows = _collected(project)[before:]
    assert rows[0]["verdict"] == "ADOPT"
    assert rows[0]["model_used"] == "gemini-flash-lite-latest"
    assert rows[0]["ai_judged"] is True


def test_collect_without_key_skips_ai_and_stays_free(project: Path, monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    before = len(_collected(project))
    report = S.collect(project, offline=True, ai=True, fetch_items=_feed_fetcher(RSS))
    assert report["ai_judged"] == 0
    assert "GOOGLE_API_KEY" in report["sources"][0]["skipped"]
    assert _collected(project)[before]["verdict"] == "UNJUDGED"


def test_collect_offline_without_cache_reports_reason(project: Path, tmp_path, monkeypatch):
    # Local user collection may have populated the repository cache copied by project.
    monkeypatch.setattr(S, "feed_cache_path", lambda *_args: tmp_path / "missing-feed.xml")
    report = S.collect(project, offline=True)  # 실제 fetch_feed — 저장된 피드가 없다
    assert report["summary"]["errors"] == 1
    assert "오프라인" in report["errors"][0]["error"]


def test_collect_strips_tracking_params_from_source_url(project: Path):
    feed = RSS.replace("https://news.hada.io/topic?id=1", "https://news.hada.io/topic?id=1&amp;utm_source=geeknews&amp;utm_medium=rss")
    before = len(_collected(project))
    S.collect(project, offline=True, fetch_items=_feed_fetcher(feed))
    rows = _collected(project)[before:]
    assert "utm_source" not in rows[0]["source_url"]
    assert rows[0]["source_url"] == "https://news.hada.io/topic?id=1"


def test_collect_saves_last_run_and_seen(project: Path):
    S.collect(project, offline=True, fetch_items=_feed_fetcher(RSS))
    last = S.last_run(project)
    assert last["summary"]["new"] == 2
    seen = json.loads((project / "state" / "collect_seen.json").read_text(encoding="utf-8"))
    assert "url:https://news.hada.io/topic?id=1" in seen


def test_collect_summary_counts_summary_only_items(project: Path):
    report = S.collect(project, offline=True, fetch_items=_feed_fetcher(RSS))
    assert report["summary"]["new"] == 2
    assert report["summary"]["summary_only"] == 2
    assert all(n["summary_only"] is True for n in report["new"])
    assert report["sources"][0]["summary_only"] == 2


# --------------------------------------------------------------------------- CLI
def test_cli_collect_json_returns_report(project: Path, capsys, monkeypatch):
    from src import cli

    monkeypatch.setattr(S, "fetch_feed", _feed_fetcher(RSS))
    code = cli.main(["--root", str(project), "collect", "--offline", "--json"])
    out = capsys.readouterr().out
    assert code == 0
    payload = json.loads(out[out.index("{"):])
    assert payload["summary"]["new"] == 2

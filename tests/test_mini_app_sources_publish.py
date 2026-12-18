"""미니앱의 글감 출처 설정·GitHub Pages 발행 라우트 테스트.

네트워크는 쓰지 않는다 — GitHub API·git push 함수는 바꿔 끼운다(PAT 값도 응답에 새지 않는지 본다).
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
APP_PATH = REPO / "mini_app" / "app.py"


@pytest.fixture
def mini(project, monkeypatch):
    data_dir = project / "mini_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("COLUMNIST_AGENT_ROOT", str(project))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GITHUB_PAT", raising=False)
    spec = importlib.util.spec_from_file_location("cca_mini_sources_test", APP_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["cca_mini_sources_test"] = module
    spec.loader.exec_module(module)
    module.app.config.update(TESTING=True)
    return module


@pytest.fixture
def client(mini):
    return mini.app.test_client()


# --------------------------------------------------------------------------- 글감 출처
def test_sources_lists_config(client):
    body = client.get("/api/sources").get_json()
    assert body["ok"] is True and body["available"] is True
    ids = {s["id"]: s for s in body["sources"]}
    assert ids["geeknews"]["enabled"] is True
    assert ids["geeknews"]["schedule_kst"] == "매일 07:00 KST"
    assert ids["aitimes"]["enabled"] is False


def test_sources_toggle_writes_yaml(client, project):
    body = client.post("/api/sources", json={"action": "toggle", "id": "aitimes", "enabled": True}).get_json()
    assert body["ok"] is True
    assert body["source"] == {"id": "aitimes", "enabled": True}
    text = (project / "config" / "sources.yaml").read_text(encoding="utf-8")
    assert "AI타임스" in text
    ids = {s["id"]: s["enabled"] for s in body["sources"]}
    assert ids["aitimes"] is True and ids["ai-agent-news"] is False


def test_sources_toggle_unknown_returns_400(client):
    res = client.post("/api/sources", json={"action": "toggle", "id": "없는출처", "enabled": True})
    assert res.status_code == 400
    assert res.get_json()["code"] == "source_toggle_failed"


def test_sources_unavailable_when_repo_src_missing(client, mini, monkeypatch):
    monkeypatch.setattr(mini, "_sources_module", lambda: None)
    res = client.get("/api/sources")
    body = res.get_json()
    assert body["available"] is False
    assert client.post("/api/sources", json={"action": "collect"}).status_code == 503


def test_sources_collect_returns_report(client, mini, monkeypatch):
    class FakeSources:
        @staticmethod
        def collect(root, **kwargs):
            return {"ok": True, "summary": {"new": 2, "duplicates": 1, "errors": 0},
                    "new": [{"event_id": "EV-COL-1", "title": "새 글감"}],
                    "sources": [], "errors": []}

    monkeypatch.setattr(mini, "_sources_module", lambda: FakeSources)
    body = client.post("/api/sources", json={"action": "collect", "limit": 3}).get_json()
    assert body["ok"] is True
    assert body["message"] == "신규 2건 · 중복 1건 · 오류 0건"
    assert body["summary_only"] == 0
    assert body["new"][0]["event_id"] == "EV-COL-1"


def test_sources_collect_message_mentions_summary_only(client, mini, monkeypatch):
    class FakeSources:
        @staticmethod
        def collect(root, **kwargs):
            return {"ok": True, "summary": {"new": 5, "duplicates": 0, "errors": 0, "summary_only": 5},
                    "new": [{"event_id": f"EV-COL-{i}", "title": "요약 글감", "summary_only": True}
                            for i in range(5)],
                    "sources": [], "errors": []}

    monkeypatch.setattr(mini, "_sources_module", lambda: FakeSources)
    body = client.post("/api/sources", json={"action": "collect"}).get_json()
    assert body["ok"] is True
    assert body["summary_only"] == 5
    assert body["message"] == "신규 5건 (요약만 5건) · 중복 0건 · 오류 0건"


# --------------------------------------------------------------------------- 발행 파일 만들기
def test_build_publish_payload(client, mini):
    draft = {"draft_id": "DR-7", "title": "Cursor 6개월, 구현 시간은 8% 늘었다", "angle_label": "체감과 측정이 갈라진 지점"}
    payload = mini.build_publish_payload(draft, "첫 문단입니다.\n\n둘째 문단입니다.")
    assert payload["path_md"].startswith("docs/posts/")
    assert payload["path_md"].endswith(".md") and payload["path_html"].endswith(".html")
    assert payload["path_md"].split("/")[2].startswith("2026-")
    assert "cursor-6" in payload["path_md"]
    assert "# Cursor 6개월" in payload["md"]
    assert "첫 문단입니다." in payload["html"] and "<p>" in payload["html"]
    assert payload["entry"]["url"].endswith(payload["path_html"].split("docs/posts/")[1])
    assert "https://daegu-agent-crew.github.io/columnist-curator-agent/posts/" in payload["entry"]["url"]


def test_korean_only_title_gets_stable_slug(client, mini):
    payload = mini.build_publish_payload({"draft_id": "DR-3", "title": "한글만 있는 제목"}, "본문")
    again = mini.build_publish_payload({"draft_id": "DR-3", "title": "한글만 있는 제목"}, "본문")
    assert payload["path_md"] == again["path_md"]
    assert "dr-3" in payload["path_md"]


def test_render_markdown_and_index(client, mini):
    html = mini.render_markdown("# 소제목\n\n본문 **강조** 문장\n\n- 항목 하나\n- 항목 둘")
    assert "<h2>소제목</h2>" in html
    assert "<strong>강조</strong>" in html
    assert "<li>항목 하나</li>" in html
    index = mini.render_index_html([
        {"title": "첫 글", "slug": "2026-01-01-first", "date": "2026-01-01"},
        {"title": "둘째 글", "slug": "2026-02-01-second", "date": "2026-02-01"},
    ])
    assert index.index("둘째 글") < index.index("첫 글")  # 최신 먼저
    assert 'href="./2026-02-01-second.html"' in index


# --------------------------------------------------------------------------- 발행 라우트
@pytest.fixture
def draft(mini):
    conn = mini.get_db()
    try:
        return mini.save_draft(conn, "EV-1001", "발행할 초안 제목", "핵심 주장", "본문 첫 문단입니다.\n\n본문 둘째 문단입니다.", "test-model")
    finally:
        conn.close()


def test_publish_uses_github_pat_from_header(client, mini, draft, monkeypatch):
    captured = {}

    def fake_github(payload, pat, **kwargs):
        captured["pat"] = pat
        return {"ok": True, "method": "github_api", "commit": "abc1234", "files": [payload["path_md"]]}

    monkeypatch.setattr(mini, "publish_to_github", fake_github)
    res = client.post("/api/draft/publish", json={"draft_id": draft["draft_id"]},
                      headers={"X-GitHub-Pat": "ghp_test_token_value"})
    body = res.get_json()
    assert res.status_code == 200 and body["ok"] is True
    assert captured["pat"] == "ghp_test_token_value"
    assert body["method"] == "github_api"
    assert body["url"].startswith("https://daegu-agent-crew.github.io/columnist-curator-agent/posts/")
    assert "ghp_test_token_value" not in json.dumps(body, ensure_ascii=False)


def test_publish_uses_env_pat_when_no_header(client, mini, draft, monkeypatch):
    monkeypatch.setenv("GITHUB_PAT", "ghp_env_token")
    seen = {}
    monkeypatch.setattr(mini, "publish_to_github", lambda payload, pat, **kw: seen.update(pat=pat) or
                        {"ok": True, "method": "github_api", "commit": "c", "files": []})
    res = client.post("/api/draft/publish", json={"draft_id": draft["draft_id"]})
    assert res.status_code == 200
    assert seen["pat"] == "ghp_env_token"


def test_publish_falls_back_to_local_git(client, mini, draft, monkeypatch):
    monkeypatch.delenv("GITHUB_PAT", raising=False)
    monkeypatch.setattr(mini, "publish_to_local_git",
                        lambda payload, **kw: {"ok": True, "method": "local_git", "commit": "deadbee", "files": []})
    res = client.post("/api/draft/publish", json={"draft_id": draft["draft_id"]})
    body = res.get_json()
    assert res.status_code == 200 and body["method"] == "local_git"


def test_publish_without_pat_or_git_explains_how(client, mini, draft, monkeypatch):
    monkeypatch.delenv("GITHUB_PAT", raising=False)

    def boom(payload, **kwargs):
        raise RuntimeError("로컬 저장소(.git)가 없습니다")

    monkeypatch.setattr(mini, "publish_to_local_git", boom)
    res = client.post("/api/draft/publish", json={"draft_id": draft["draft_id"]})
    body = res.get_json()
    assert res.status_code == 400
    assert body["code"] == "publish_unavailable"
    assert "PAT" in body["error"] and "push" in body["error"]


def test_publish_rejects_unknown_draft(client, mini):
    res = client.post("/api/draft/publish", json={"draft_id": "DR-404"})
    assert res.status_code == 404
    assert res.get_json()["code"] == "no_draft"


def test_publish_rejects_empty_draft(client, mini):
    conn = mini.get_db()
    try:
        empty = mini.save_draft(conn, "EV-1002", "빈 초안", "각도", "", "test-model")
    finally:
        conn.close()
    res = client.post("/api/draft/publish", json={"draft_id": empty["draft_id"]})
    assert res.status_code == 400
    assert res.get_json()["code"] == "empty_draft"


def test_publish_github_failure_returns_reason(client, mini, draft, monkeypatch):
    monkeypatch.setattr(mini, "publish_to_github", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("HTTP 401")))
    res = client.post("/api/draft/publish", json={"draft_id": draft["draft_id"]},
                      headers={"X-GitHub-Pat": "ghp_x"})
    assert res.status_code == 502
    assert "HTTP 401" in res.get_json()["error"]


def test_local_git_publish_writes_files_and_calls_git(mini, monkeypatch, tmp_path):
    payload = mini.build_publish_payload({"draft_id": "DR-9", "title": "Git 테스트 글", "angle_label": "각도"}, "본문 문단")
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    calls = []

    class Proc:
        def __init__(self, rc=0, out="", err=""):
            self.returncode, self.stdout, self.stderr = rc, out, err

    def fake_run(args, cwd=None, capture_output=True, text=True, timeout=None):
        calls.append(list(args))
        return Proc(0, "[main abc1234] publish", "")

    monkeypatch.setattr(mini.subprocess, "run", fake_run)
    result = mini.publish_to_local_git(payload, root=str(root))
    files = {p.name for p in (root / "docs" / "posts").glob("*")}
    assert {"index.html", "index.json"} <= files
    assert any(name.endswith(".md") for name in files) and any(name.endswith(".html") for name in files)
    assert result["method"] == "local_git"
    assert calls[0][:2] == ["git", "add"]
    assert calls[-1][:3] == ["git", "push", "origin"]


def test_publish_status_reports_mode(client, mini):
    body = client.get("/api/load").get_json()
    pub = body["publish"]
    assert pub["repo"] == "Daegu-Agent-Crew/columnist-curator-agent"
    assert pub["pages_base"].endswith("/columnist-curator-agent/")
    assert pub["env_pat"] is False  # 테스트에서는 GITHUB_PAT 를 비운다
    assert body["sources"]["available"] is True

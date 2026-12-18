"""이슈 #6 — 미니앱(전속 칼럼니스트 데스크) 라우트 테스트.

저장소 사본 `mini_app/app.py` 를 임시 데이터 디렉터리로 띄워 Flask 테스트 클라이언트로 부른다.
- `POST /api/rubric`: `toggle_use`(선별/작성 독립 토글) · `memo` · `override` · 마지막 항목 보호
- `POST /api/draft/revise`: 성공 3줄(지시·응답·버전) / 키 없음·빈 본문·없는 초안 실패 응답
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
    """저장소 사본 app.py 를 격리된 DATA_DIR 로 불러온 모듈."""
    data_dir = project / "mini_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("COLUMNIST_AGENT_ROOT", str(project))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    spec = importlib.util.spec_from_file_location("cca_mini_app_test", APP_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["cca_mini_app_test"] = module
    spec.loader.exec_module(module)
    module.app.config.update(TESTING=True)
    return module


@pytest.fixture
def client(mini):
    return mini.app.test_client()


def _rubric_state(mini) -> dict:
    conn = mini.get_db()
    try:
        return mini.rubric_state(conn, mini._kv_get(conn, "persona", {}) or {})
    finally:
        conn.close()


# --------------------------------------------------------------- /api/load
def test_load_returns_view(client):
    res = client.get("/api/load")
    assert res.status_code == 200
    body = res.get_json()
    assert body["rubric"]["state"]["genre"]
    assert "select" in body["rubric"]["state"]
    assert "items" in body and "drafts" in body


# --------------------------------------------------------------- /api/rubric
def test_toggle_use_is_independent_per_track(client, mini):
    res = client.post("/api/rubric", json={"action": "toggle_use", "id": "cr_3_vocabulary_precision", "track": "write"})
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is True and body["action"] == "toggle_use"
    assert "선별" in body["message"] or "작성" in body["message"]
    state = _rubric_state(mini)
    assert "cr_3_vocabulary_precision" not in state["write"]
    assert "cr_3_vocabulary_precision" in state["select"]

    res = client.post("/api/rubric", json={"action": "toggle_use", "id": "cr_3_vocabulary_precision", "track": "select"})
    assert res.status_code == 200
    state = _rubric_state(mini)
    assert "cr_3_vocabulary_precision" not in state["select"]
    assert body["rubric"]["categories"]


def test_memo_and_override_are_saved(client, mini):
    res = client.post("/api/rubric", json={"action": "memo", "memo": "수치는 2024년 이후만 신뢰"})
    assert res.status_code == 200
    assert "전체 추가 지침" in res.get_json()["message"]

    res = client.post("/api/rubric", json={"action": "override", "id": "cr_1_core_message", "prompt": "첫 문장에 숫자를 넣어라"})
    assert res.status_code == 200
    state = _rubric_state(mini)
    assert state["memo"] == "수치는 2024년 이후만 신뢰"
    assert state["overrides"]["cr_1_core_message"] == "첫 문장에 숫자를 넣어라"

    prompt_write = mini.rubric_prompt(state, compact=True, track="write")
    prompt_select = mini.rubric_prompt(state, compact=True, track="select")
    assert "첫 문장에 숫자를 넣어라" in prompt_write and "첫 문장에 숫자를 넣어라" in prompt_select
    assert "수치는 2024년 이후만 신뢰" in prompt_write and "수치는 2024년 이후만 신뢰" in prompt_select

    # 이슈 문구의 note/prompt 별칭도 같은 자리에 저장된다
    assert client.post("/api/rubric", json={"action": "note", "note": "짧게 써라"}).status_code == 200
    assert client.post("/api/rubric", json={"action": "prompt", "id": "ac_1_tone_consistency", "prompt": "존댓말로"}).status_code == 200
    state = _rubric_state(mini)
    assert state["memo"] == "짧게 써라"
    assert state["overrides"]["ac_1_tone_consistency"] == "존댓말로"


def test_last_item_in_track_is_protected(client):
    # 한 트랙의 항목을 모두 끄면 평가 축이 사라지므로 마지막 하나는 막힌다
    view = client.get("/api/rubric").get_json()["rubric"]
    write_ids = [s["id"] for cat in view["categories"] for s in cat["subcriteria"] if s["write"]]
    assert len(write_ids) >= 2
    for item_id in write_ids[:-1]:
        res = client.post("/api/rubric", json={"action": "toggle_use", "id": item_id, "track": "write"})
        assert res.status_code == 200, item_id
    res = client.post("/api/rubric", json={"action": "toggle_use", "id": write_ids[-1], "track": "write"})
    assert res.status_code == 400
    body = res.get_json()
    assert body["ok"] is False and body["code"] == "last_in_track"
    assert "작성" in body["error"]


def test_bad_track_and_genre_are_rejected(client):
    assert client.post("/api/rubric", json={"action": "toggle_use", "id": "cr_1_core_message", "track": "x"}).status_code == 400
    assert client.post("/api/rubric", json={"action": "use_genre", "genre": "nope"}).status_code == 400
    assert client.post("/api/rubric", json={"action": "nope"}).status_code == 400


# --------------------------------------------------------------- /api/draft/revise
def _seed_draft(mini) -> str:
    conn = mini.get_db()
    try:
        draft = mini.save_draft(
            conn, "EV-1001", "METR 실험", "1 · measurement_gap",
            "AI 도구를 허용한 개발자의 작업 시간은 19% 늘었다.\n\nMETR 실험은 2025년 2월부터 6월까지 16명에게 246개 과제를 줬다.\n\n반면 표본이 작다는 반론이 있다.\n\n따라서 측정값을 본다.",
            "offline:draft-template",
        )
        with mini._tx(conn):
            items = mini._kv_get(conn, "items", {})
            item = items.setdefault("EV-1001", {})
            item.update(title="METR 실험", body=draft["content"], source_body=draft["content"])
            mini._kv_set(conn, "items", items)
    finally:
        conn.close()
    return draft["draft_id"]


def test_revise_success_appends_three_revisions(client, mini, monkeypatch):
    draft_id = _seed_draft(mini)
    new_body = ("AI 도구를 허용한 숙련 개발자의 작업 시간은 오히려 19% 늘었다.\n\n"
                "METR 연구진이 2025년 2월부터 6월까지 16명의 개발자에게 246개 과제를 배정한 실험에서 완료 시간이 19% 늘었다.\n\n"
                "반면 표본이 16명뿐이라는 반론은 타당하다.\n\n따라서 체감 대신 측정값을 본다.")

    def fake_generate(_key, _prompt, **_kw):
        return "[코멘트] 첫 문단을 줄였습니다.\n[본문]\n" + new_body, "fake:model"

    monkeypatch.setattr(mini, "gemini_generate", fake_generate)
    res = client.post("/api/draft/revise", json={"draft_id": draft_id, "instruction": "첫 문단을 줄여라", "gemini_key": "k"})
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is True
    assert body["version"] == 2
    assert "루브릭" in body["response_comment"]
    kinds = [r["kind"] for r in body["revisions"]]
    assert kinds == ["draft", "instruction", "response", "draft"]
    assert body["revisions"][1]["content"] == "첫 문단을 줄여라"
    assert body["draft"]["content"].startswith("AI 도구를 허용한 숙련")


def test_revise_without_key_is_rejected_without_writing(client, mini):
    draft_id = _seed_draft(mini)
    res = client.post("/api/draft/revise", json={"draft_id": draft_id, "instruction": "고쳐라"})
    assert res.status_code == 400
    assert res.get_json()["code"] == "no_key"
    conn = mini.get_db()
    try:
        assert [r["kind"] for r in mini.list_revisions(conn, draft_id)] == ["draft"]
    finally:
        conn.close()


def test_revise_empty_result_and_unknown_draft(client, mini, monkeypatch):
    draft_id = _seed_draft(mini)
    monkeypatch.setattr(mini, "gemini_generate", lambda _k, _p, **_kw: ("[본문]\n짧음", "fake:model"))
    res = client.post("/api/draft/revise", json={"draft_id": draft_id, "instruction": "고쳐라", "gemini_key": "k"})
    assert res.status_code == 502
    assert res.get_json()["code"] == "empty_draft"
    conn = mini.get_db()
    try:
        assert [r["kind"] for r in mini.list_revisions(conn, draft_id)] == ["draft"]
    finally:
        conn.close()

    res = client.post("/api/draft/revise", json={"draft_id": "DR-999", "instruction": "고쳐라", "gemini_key": "k"})
    assert res.status_code == 404
    assert res.get_json()["code"] == "not_found"

    res = client.post("/api/draft/revise", json={"draft_id": draft_id, "instruction": "  ", "gemini_key": "k"})
    assert res.status_code == 502  # Empty instruction now regenerates; this fake still returns an empty result.


# --------------------------------------------------------------- 이슈 #5 — file_data 폴백
def test_fetch_youtube_uses_file_data_when_captions_missing(client, mini, monkeypatch):
    """자막이 없으면 Gemini 키가 있을 때 file_data.file_uri 로 8.5초 안에 1회 시도한다."""

    class FakeResp:
        status_code = 200
        text = "<html></html>"

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "영상에서 직접 받아쓴 본문"}]}}]}

    seen = {}

    def fake_get(url, **kw):
        return FakeResp()

    def fake_post(url, **kw):
        seen["url"] = url
        seen["body"] = kw.get("json")
        seen["timeout"] = kw.get("timeout")
        return FakeResp()

    monkeypatch.setattr(mini.requests, "get", fake_get)
    monkeypatch.setattr(mini.requests, "post", fake_post)
    with mini.app.test_request_context("/api/analyze", headers={"X-Gemini-Key": "k"}):
        info = mini._fetch_youtube("https://www.youtube.com/watch?v=nocap1", mini.time.time(), 7.5)
    assert info["status"] == "ok"
    assert info["method"].startswith("youtube_file_data(")
    assert info["body"] == "영상에서 직접 받아쓴 본문"
    file_part = [p for p in seen["body"]["contents"][0]["parts"] if "file_data" in p][0]
    assert file_part["file_data"] == {"mime_type": "video/*", "file_uri": "https://www.youtube.com/watch?v=nocap1"}
    assert 0.8 <= float(seen["timeout"]) <= mini.FILE_DATA_TIMEOUT


def test_fetch_youtube_falls_back_to_paste_when_file_data_fails(client, mini, monkeypatch):
    class HtmlResp:
        status_code = 200
        text = "<html></html>"

        def json(self):
            return {}

    class FailResp:
        status_code = 400
        text = "bad request"

        def json(self):
            return {}

    monkeypatch.setattr(mini.requests, "get", lambda url, **kw: HtmlResp())
    monkeypatch.setattr(mini.requests, "post", lambda url, **kw: FailResp())
    with mini.app.test_request_context("/api/analyze", headers={"X-Gemini-Key": "k"}):
        info = mini._fetch_youtube("https://www.youtube.com/watch?v=nocap2", mini.time.time(), 7.5)
    assert info["status"] == "no_captions"
    assert "붙여 넣" in info["note"]

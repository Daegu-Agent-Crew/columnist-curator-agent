"""Submission workflow regression tests. Each analysis uses the real Deep Agents graph with a test model."""
import json
import time
from threading import Event

from test_mini_app_routes import client, mini  # noqa: F401
from test_material_reader import ReaderModel, brief
from src.agent.materials import analyze_material

ARTICLE = {"title": "용어를 모르는 제작자의 작업 경험", "body": "제작자는 그림 기법의 이름을 몰라 도구에 용어를 설명해 달라고 물었다. 결과를 직접 보고 원하는 스타일을 골랐다고 설명했다."}


def install_reader(mini, monkeypatch, *, hold=False, captured=None):
    def run(source, context, key, **kwargs):
        if captured is not None:
            captured.append(context)
        result = brief(source, context)
        if hold:
            result.update(recommendation="hold", reason="사용자 기준에 필요한 추가 사례가 없습니다.", suggestions=[])
            for row in result["criteria"]:
                row.update(result="needs_work", reason="사례 보완 필요")
        return analyze_material(source, context, model=ReaderModel(output=result), **kwargs)
    monkeypatch.setattr(mini, "analyze_material_bundle", run)


def start(client, payload):
    return client.post('/api/materials/analyze', json=payload, headers={"X-Gemini-Key": "test-only-key"})


def finish(client, response):
    assert response.status_code == 202, response.get_json()
    jid = response.get_json()["job_id"]
    for _ in range(600):
        result = client.get('/api/materials/jobs/' + jid).get_json()
        if result["status"] != "running":
            return result
        time.sleep(.01)
    raise AssertionError("test job did not complete")


def test_new_route_saves_complete_analysis_and_safe_trace(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    result = finish(client, start(client, ARTICLE))
    assert result["status"] == "completed", result
    item = result["result"]["item"]
    assert item["material_brief"]["summary"]
    assert item["analysis_trace"]["read_chars"] == len(ARTICLE["body"])
    assert item["published_at"] == ""  # Collection date is not an event/publication date.
    run = client.get('/api/materials/runs/' + item["analysis_run_id"]).get_json()
    assert run["trace"]["tool_calls"]
    assert "test-only-key" not in json.dumps(run)


def test_hold_keeps_summary_and_materials(client, mini, monkeypatch):
    install_reader(mini, monkeypatch, hold=True)
    item = finish(client, start(client, ARTICLE))["result"]["item"]
    assert item["verdict"] == "SILENT"
    assert item["material_brief"]["materials"]
    assert item["material_brief"]["summary"]
    assert item["angles"] == []


def test_missing_video_title_is_generated_from_analysis(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    body = "안녕하세요. 반갑습니다. " + ARTICLE["body"]
    monkeypatch.setattr(mini, "_fetch_media", lambda *a, **k: {"body": body, "media": "youtube", "method": "youtube_transcript_api"})
    item = finish(client, start(client, {"url": "https://youtu.be/abc123def45"}))["result"]["item"]
    assert item["title"] == item["material_brief"]["title"]
    assert not item["title"].startswith("안녕하세요")
    assert item["title_origin"] == "generated"
    assert item["source_body"] == body
    assert item["source_title"] == ""


def test_source_title_preserved_separately_from_generated_title(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    monkeypatch.setattr(mini, "_fetch_media", lambda *a, **k: {"body": ARTICLE["body"], "title": "Original video title", "media": "youtube"})
    item = finish(client, start(client, {"url": "https://youtu.be/abc123def45"}))["result"]["item"]
    assert item["title"] == item["material_brief"]["title"]
    assert item["source_title"] == "Original video title"
    assert mini.draft_references(item)["title"] == "Original video title"
    assert item["analysis_trace"]["context"]["source_title"] == "Original video title"


def test_user_title_survives_analysis_and_reanalysis(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    item = finish(client, start(client, ARTICLE))["result"]["item"]
    assert item["title"] == ARTICLE["title"]
    assert item["title_origin"] == "user"
    updated = finish(client, start(client, {"event_id": item["event_id"]}))["result"]["item"]
    assert updated["title"] == ARTICLE["title"]


def test_pasted_body_without_title_gets_topic_title(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    item = finish(client, start(client, {"body": ARTICLE["body"]}))["result"]["item"]
    assert item["title"] == item["material_brief"]["title"]
    assert item["title_origin"] == "generated"


def test_old_excerpt_title_is_replaced_on_reanalysis(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    original = finish(client, start(client, ARTICLE))["result"]["item"]
    conn = mini.get_db()
    with conn:
        items = mini._kv_get(conn, "items")
        items[original["event_id"]].pop("title_origin")
        items[original["event_id"]]["title"] = ARTICLE["body"][:60]
        mini._kv_set(conn, "items", items)
    conn.close()
    item = finish(client, start(client, {"event_id": original["event_id"]}))["result"]["item"]
    assert item["title"] == item["material_brief"]["title"]
    assert item["title_origin"] == "generated"


def test_duplicate_is_silent_without_model_call(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    original = finish(client, start(client, ARTICLE))["result"]["item"]
    monkeypatch.setattr(mini, "analyze_material_bundle", lambda *a, **k: (_ for _ in ()).throw(AssertionError("duplicate model call")))
    result = start(client, ARTICLE).get_json()
    assert result["blocked"] is True
    assert result["gemini_called"] is False
    assert result["event_id"] == original["event_id"]


def test_rejected_item_not_reanalyzed(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    item = finish(client, start(client, ARTICLE))["result"]["item"]
    assert client.post('/api/decide', json={"event_id": item["event_id"], "action": "reject_temp"}).status_code == 200
    result = start(client, {"event_id": item["event_id"]}).get_json()
    assert result["blocked"] is True
    assert result["gemini_called"] is False
    assert "보류" in result["message"]


def test_personalization_reaches_actual_context_tool(client, mini, monkeypatch):
    seen = []
    install_reader(mini, monkeypatch, captured=seen)
    first = finish(client, start(client, ARTICLE))["result"]["item"]
    conn = mini.get_db()
    with conn:
        persona = mini._kv_get(conn, "persona", {})
        persona.setdefault("overrides", {})["audience"] = "처음 글을 쓰는 비전공 실무자"
        mini._kv_set(conn, "persona", persona)
    conn.close()
    second = finish(client, start(client, {"event_id": first["event_id"]}))["result"]["item"]
    assert first["angles"][0]["gist"] != second["angles"][0]["gist"]
    assert "비전공" in second["analysis_trace"]["context"]["audience"]


def test_changed_source_invalidates_old_approval(client, mini, monkeypatch):
    install_reader(mini, monkeypatch)
    first = finish(client, start(client, ARTICLE))["result"]["item"]
    eid = first["event_id"]
    client.post('/api/decide', json={"event_id": eid, "action": "approve", "angle_id": 1})
    assert start(client, {"event_id": eid}).status_code == 409
    corrected = ARTICLE["body"] + " 정정: 제작자는 원하는 스타일을 아직 고르지 못했다고 밝혔다."
    result = finish(client, start(client, {"event_id": eid, "replace_source": True, "body": corrected}))
    assert result["status"] == "completed", result
    assert result["result"]["item"]["decision"] == "INVALIDATED"
    assert result["result"]["item"]["source_body"] == corrected


def test_cancel_never_commits_generated_item(client, mini, monkeypatch):
    entered, release = Event(), Event()
    def slow(source, context, key, **kwargs):
        entered.set()
        release.wait(5)
        return analyze_material(source, context, model=ReaderModel(output=brief(source, context)), **kwargs)
    monkeypatch.setattr(mini, "analyze_material_bundle", slow)
    before = client.get('/api/load').get_json()["items"]
    response = start(client, ARTICLE)
    assert entered.wait(3)
    jid = response.get_json()["job_id"]
    assert client.post('/api/materials/jobs/'+jid+'/cancel').status_code == 200
    release.set()
    result = finish(client, response)
    assert result["status"] == "cancelled"
    assert client.get('/api/load').get_json()["items"] == before


def test_state_change_during_analysis_preserves_previous_item(client, mini, monkeypatch):
    entered, release = Event(), Event()
    install_reader(mini, monkeypatch)
    first = finish(client, start(client, ARTICLE))["result"]["item"]
    base = mini.analyze_material_bundle
    def slow(*args, **kwargs):
        entered.set(); release.wait(5)
        return base(*args, **kwargs)
    monkeypatch.setattr(mini, "analyze_material_bundle", slow)
    response = start(client, {"event_id": first["event_id"]})
    assert entered.wait(3)
    client.post('/api/decide', json={"event_id": first["event_id"], "action": "reject_temp"})
    release.set()
    result = finish(client, response)
    assert result["status"] == "failed"
    item = next(i for i in client.get('/api/load').get_json()["items"] if i["event_id"] == first["event_id"])
    assert item["analysis_run_id"] == first["analysis_run_id"]
    assert item["decision"] == "REJECTED_TEMP"

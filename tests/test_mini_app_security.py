"""이슈 #7 ④ — 미니앱 env 키 보호 · X-App-Token · SSRF 차단 · 동시성/원문 대조 테스트."""

from __future__ import annotations

import importlib.util
import json
import socket
import sys
import threading
import time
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
    monkeypatch.delenv("CCA_ALLOW_ENV_KEY", raising=False)
    monkeypatch.delenv("CCA_APP_TOKEN", raising=False)
    spec = importlib.util.spec_from_file_location("cca_mini_app_security_test", APP_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["cca_mini_app_security_test"] = module
    spec.loader.exec_module(module)
    module.app.config.update(TESTING=True)
    return module


@pytest.fixture
def client(mini):
    return mini.app.test_client()


# --------------------------------------------------------------- ④ env 키 보호
def test_env_key_fallback_default_and_disabled(mini, client, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "env-secret")
    with mini.app.test_request_context("/api/analyze"):
        assert mini._resolve_key({}) == ("env-secret", "env")
        assert mini._resolve_key({"gemini_key": "req-key"}) == ("req-key", "request")
    assert client.get("/api/load").get_json()["server_key_available"] is True

    monkeypatch.setenv("CCA_ALLOW_ENV_KEY", "0")
    with mini.app.test_request_context("/api/analyze"):
        assert mini._resolve_key({}) == (None, None)
        assert mini._resolve_key({"gemini_key": "req-key"}) == ("req-key", "request")
    assert client.get("/api/load").get_json()["server_key_available"] is False


def test_env_key_fallback_disabled_for_youtube_without_request_context(mini, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "env-secret")
    monkeypatch.setenv("CCA_ALLOW_ENV_KEY", "0")
    seen = {}

    class Resp:
        status_code = 200
        text = "<html></html>"

        def json(self):
            return {}

    monkeypatch.setattr(mini.requests, "get", lambda url, **kw: Resp())
    monkeypatch.setattr(mini, "gemini_video_transcript", lambda key, url, timeout=0: (seen.setdefault("called_with", key) or "", ""))
    info = mini._fetch_youtube("https://www.youtube.com/watch?v=abc123", mini.time.time(), 7.5)
    assert info["status"] == "no_captions"
    assert seen.get("called_with") is None  # env 키로 file_data 를 부르지 않는다


# --------------------------------------------------------------- ④ X-App-Token
def test_app_token_requires_matching_header(mini, client, monkeypatch):
    assert client.get("/api/load").status_code == 200

    monkeypatch.setenv("CCA_APP_TOKEN", "s3cret-token")
    assert client.get("/api/load").status_code == 401
    assert client.get("/api/load", headers={"X-App-Token": "wrong"}).status_code == 401
    ok = client.get("/api/load", headers={"X-App-Token": "s3cret-token"})
    assert ok.status_code == 200 and ok.get_json()["rubric"]

    assert client.post("/api/rubric", json={"action": "memo", "memo": "x"}).status_code == 401
    ok_post = client.post("/api/rubric", json={"action": "memo", "memo": "x"},
                          headers={"X-App-Token": "s3cret-token"})
    assert ok_post.status_code == 200 and ok_post.get_json()["ok"] is True


# --------------------------------------------------------------- ④ 동시성(트랜잭션)
def test_write_transaction_prevents_lost_updates(mini):
    conn = mini.get_db()
    with mini._tx(conn):
        mini._kv_set(conn, "test_counter", 0)
    conn.close()

    def bump():
        c = mini.get_db()
        try:
            with mini._tx(c):
                value = int(mini._kv_get(c, "test_counter", 0) or 0)
                time.sleep(0.02)
                mini._kv_set(c, "test_counter", value + 1)
        finally:
            c.close()

    threads = [threading.Thread(target=bump) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    check = mini.get_db()
    try:
        assert int(mini._kv_get(check, "test_counter", 0)) == 8
    finally:
        check.close()


def test_concurrent_analyze_gets_unique_event_ids_without_overwrite(mini):
    """겹친 분석 요청이 같은 EV 번호를 쓰거나 서로의 items 기록을 덮어쓰지 않는다."""
    # Exercise the blocked path explicitly; essay defaults do not require figures.
    client = mini.app.test_client()
    state = client.get("/api/rubric").get_json()["rubric"]["state"]
    if "ep_1_concrete_evidence" not in state["select"]:
        assert client.post("/api/rubric", json={"action": "toggle_use", "id": "ep_1_concrete_evidence",
                                               "track": "select"}).status_code == 200
    results: list[dict] = []
    lock = threading.Lock()

    def call(i: int):
        c = mini.app.test_client()
        res = c.post("/api/analyze", json={
            "title": f"동시 분석 테스트 {i}",
            "body": "뜬구름 논리만 반복하는 홍보 글입니다. 근거 수치도 연도도 기관 실명도 없습니다.",
        })
        with lock:
            results.append({"status": res.status_code, "body": res.get_json()})

    threads = [threading.Thread(target=call, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(results) == 4
    assert all(r["status"] == 200 and r["body"]["ok"] is True for r in results), results
    assert all(r["body"]["blocked"] is True for r in results), results
    event_ids = [r["body"]["event_id"] for r in results]
    assert len(set(event_ids)) == 4, event_ids
    seqs = [r["body"]["item"]["seq"] for r in results]
    assert len(set(seqs)) == 4, seqs

    conn = mini.get_db()
    try:
        items = mini._kv_get(conn, "items", {})
        for eid in event_ids:
            assert eid in items
    finally:
        conn.close()


# --------------------------------------------------------------- ③ 미니앱 SSRF 차단
def test_mini_validate_public_url_blocks_unsafe(mini, monkeypatch):
    for url in (
        "file:///etc/passwd",
        "ftp://example.com/x",
        "javascript:alert(1)",
        "http://localhost:5055/api/load",
        "http://localhost.:5055/",
        "http://127.0.0.1:5055/api/load",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/",
        "http://172.16.0.1/",
        "http://192.168.0.10/",
    ):
        ok, _why = mini.validate_public_url(url)
        assert ok is False, url

    def fake_getaddrinfo(host, port, *args, **kwargs):
        ip = "127.0.0.1" if host.startswith("internal.") else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    monkeypatch.setattr(mini.socket, "getaddrinfo", fake_getaddrinfo)
    assert mini.validate_public_url("http://internal.example/x")[0] is False
    assert mini.validate_public_url("https://news.example.com/post")[0] is True


def test_mini_fetch_media_blocks_file_and_private_redirect(mini, monkeypatch):
    called = {"n": 0}

    def should_not_fetch(*_a, **_kw):
        called["n"] += 1
        raise AssertionError("차단된 URL 은 requests.get 으로 나가면 안 된다")

    monkeypatch.setattr(mini.requests, "get", should_not_fetch)
    info = mini._fetch_media("file:///etc/passwd")
    assert info["status"] == "fetch_blocked"
    assert called["n"] == 0

    # 공인 호스트로 시작했지만 사설 IP 로 리다이렉트되면 차단한다
    monkeypatch.setattr(mini.socket, "getaddrinfo", lambda host, port, *a, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
    ])

    class RedirectResp:
        status_code = 302
        headers = {"Location": "http://127.0.0.1:5055/api/load"}
        text = ""

    monkeypatch.setattr(mini.requests, "get", lambda url, **kw: RedirectResp())
    info2 = mini._fetch_media("https://news.example.com/start")
    assert info2["status"] == "fetch_blocked"
    assert "127.0.0.1" in info2["note"] or "내부" in info2["note"]


# --------------------------------------------------------------- ② 미니앱 verified 원문 대조
def test_mini_claim_supported_by_source(mini):
    source = "테스트 기관이 2026년 1월부터 3월까지 로봇 12대를 투입해 처리 시간이 30% 줄었다고 밝혔다."
    ok, _why = mini.claim_supported_by_source("로봇 12대를 투입한 뒤 처리 시간이 30% 줄었다", source)
    assert ok is True
    bad, why = mini.claim_supported_by_source("처리 시간이 99% 줄었다", source)
    assert bad is False and "99%" in why


def test_mini_analyze_flags_fake_number_without_rejecting_item(client, mini, monkeypatch):
    fake_out = {
        "decision": "ADOPT",
        "reason": "근거 확인됨",
        "facts": [
            {"person": "테스트 연구소", "event_name": "로봇 12대 공장 투입", "period": "2026-01~03",
             "figure": "처리 시간 30% 단축", "quote": "로봇 12대를 투입해 처리 시간이 30% 줄었다고 밝혔다."},
            {"person": "테스트 연구소", "event_name": "공장 라인 시범 운영", "period": "2026-01~03",
             "figure": "로봇 12대 투입", "quote": "로봇 12대를 투입해 처리 시간이 30% 줄었다고 밝혔다."},
        ],
        "claims": [
            {"text": "로봇 12대를 투입한 뒤 처리 시간이 30% 줄었다", "status": "verified", "evidence": [0]},
            {"text": "처리 시간이 99% 줄었다고 확인됐다", "status": "verified", "evidence": [1]},
        ],
        "angles": [
            {"id": 1, "key": "measurement_gap", "title": "측정", "gist": "30% 수치로 연다"},
            {"id": 2, "key": "field_case", "title": "현장", "gist": "테스트 연구소 사례"},
            {"id": 3, "key": "decision_rule", "title": "기준", "gist": "판단 기준"},
        ],
        "counterargument": {"text": "표본이 작다는 반론이 있다", "coverage": "missing"},
        "questions": ["질문 1", "질문 2", "질문 3"],
        "ledger_refs": [],
    }
    monkeypatch.setattr(
        mini, "gemini_generate",
        lambda _key, _prompt, **_kw: (json.dumps(fake_out, ensure_ascii=False), "fake:model"),
    )
    res = client.post(
        "/api/analyze",
        json={
            "title": "테스트 연구소, 로봇 투입 후 처리 시간 30% 줄여",
            "body": "테스트 연구소가 2026년 1월부터 3월까지 공장 라인에 로봇 12대를 투입해 처리 시간이 30% 줄었다고 밝혔다.",
        },
        headers={"X-Gemini-Key": "k"},
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["verdict"] == "ADOPT"
    assert body["item"]["source_review_count"] == 1
    checks = [c["source_check"] for c in body["item"]["claims"]]
    assert checks[0]["status"] == "quote_found"
    assert checks[1]["status"] == "needs_review"
    assert "99%" in checks[1]["unmatched_numbers"]


# --------------------------------------------------------------- fail-closed 판정 · 진단 라우트
_GOOD_BODY = {
    "title": "테스트 연구소, 로봇 투입 후 처리 시간 30% 줄여",
    "body": "테스트 연구소가 2026년 1월부터 3월까지 공장 라인에 로봇 12대를 투입해 처리 시간이 30% 줄었다고 밝혔다.",
}
_GOOD_PACK = {
    "reason": "근거 확인됨",
    "facts": [
        {"person": "테스트 연구소", "event_name": "로봇 12대 공장 투입", "period": "2026-01~03",
         "figure": "처리 시간 30% 단축"},
    ],
    "angles": [
        {"id": 1, "key": "measurement_gap", "title": "측정", "gist": "30% 수치로 연다"},
        {"id": 2, "key": "field_case", "title": "현장", "gist": "테스트 연구소 사례"},
        {"id": 3, "key": "decision_rule", "title": "기준", "gist": "판단 기준"},
    ],
    "counterargument": {"text": "표본이 작다는 반론이 있다", "coverage": "missing"},
    "questions": ["질문 1", "질문 2", "질문 3"],
    "ledger_refs": [],
}


def _analyze_with(client, mini, monkeypatch, fake_out):
    monkeypatch.setattr(
        mini, "gemini_generate",
        lambda _key, _prompt, **_kw: (json.dumps(fake_out, ensure_ascii=False), "fake:model"),
    )
    res = client.post("/api/analyze", json=_GOOD_BODY, headers={"X-Gemini-Key": "k"})
    assert res.status_code == 200
    return res.get_json()


@pytest.mark.parametrize("decision", [None, "", "MAYBE"])
def test_analyze_missing_or_unknown_decision_is_silent(client, mini, monkeypatch, decision):
    fake_out = dict(_GOOD_PACK, claims=[
        {"text": "로봇 12대를 투입한 뒤 처리 시간이 30% 줄었다", "status": "verified", "evidence": [0]},
    ])
    if decision is not None:
        fake_out["decision"] = decision
    body = _analyze_with(client, mini, monkeypatch, fake_out)
    assert body["verdict"] == "SILENT"
    assert "판정값" in body["message"]


def test_analyze_does_not_invent_verified_claim(client, mini, monkeypatch):
    body = _analyze_with(client, mini, monkeypatch, dict(_GOOD_PACK, decision="ADOPT", claims=[]))
    assert body["verdict"] == "SILENT"
    assert not any(c.get("status") == "verified" for c in body["item"].get("claims") or [])


def test_keycheck_runs_no_external_commands(client, mini, monkeypatch):
    import subprocess

    def _boom(*_a, **_kw):
        raise AssertionError("keycheck must not run external commands")

    monkeypatch.setattr(subprocess, "run", _boom)
    monkeypatch.setenv("GOOGLE_API_KEY", "env-secret")
    res = client.get("/api/keycheck")
    assert res.status_code == 200
    data = res.get_json()
    assert data["env_present"] is True
    assert "env-secret" not in json.dumps(data)
    assert not any(k.startswith("vault") for k in data)


def test_keycheck_verify_without_key_does_not_call_network(client, mini, monkeypatch):
    def _boom(*_a, **_kw):
        raise AssertionError("empty keycheck must not call network")

    monkeypatch.setattr(mini.requests, "get", _boom)
    res = client.post("/api/keycheck")
    data = res.get_json()
    assert res.status_code == 200 and data["ok"] is True
    assert data["valid"] is None and data["status"] == "missing"


def test_keycheck_verify_rejects_short_key_without_network(client, mini, monkeypatch):
    def _boom(*_a, **_kw):
        raise AssertionError("malformed key must not call network")

    monkeypatch.setattr(mini.requests, "get", _boom)
    res = client.post("/api/keycheck", headers={"X-Gemini-Key": "abc"})
    data = res.get_json()
    assert res.status_code == 200 and data["valid"] is False and data["status"] == "invalid"
    assert "abc" not in json.dumps(data)


def test_keycheck_verify_uses_models_endpoint_and_never_returns_key(client, mini, monkeypatch):
    seen = {}

    class Resp:
        status_code = 200

    def fake_get(url, **kwargs):
        seen["url"] = url
        seen["kwargs"] = kwargs
        return Resp()

    monkeypatch.setattr(mini.requests, "get", fake_get)
    secret = "AIza-very-secret-key-1234567890"
    res = client.post("/api/keycheck", headers={"X-Gemini-Key": secret})
    data = res.get_json()
    assert res.status_code == 200 and data["ok"] is True
    assert data["valid"] is True and data["status"] == "valid"
    assert secret not in json.dumps(data)
    assert secret not in seen["url"]
    assert seen["url"].endswith("/v1beta/models")
    assert seen["kwargs"]["headers"]["x-goog-api-key"] == secret


def test_keycheck_verify_reports_invalid_and_unknown(client, mini, monkeypatch):
    class Resp:
        def __init__(self, code):
            self.status_code = code

    monkeypatch.setattr(mini.requests, "get", lambda url, **kw: Resp(400))
    data = client.post("/api/keycheck", headers={"X-Gemini-Key": "AIza-bad-key-1234567890"}).get_json()
    assert data["valid"] is False and data["status"] == "invalid"

    def _timeout(*a, **k):
        raise mini.requests.Timeout()

    monkeypatch.setattr(mini.requests, "get", _timeout)
    data = client.post("/api/keycheck", headers={"X-Gemini-Key": "AIza-good-key-1234567890"}).get_json()
    assert data["valid"] is None and data["status"] == "unknown"

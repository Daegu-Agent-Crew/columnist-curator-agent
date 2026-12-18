"""Collection visibility and selection-track regressions; no live API calls."""
import json

from test_mini_app_routes import client, mini  # noqa: F401


EVIDENCE = "ep_1_concrete_evidence"
ARTICLE = {
    "title": "게임 제작자가 모르는 용어를 에이전트에게 물어본 사례",
    "body": ("게임 제작자는 원하는 화면의 이름을 몰라 에이전트에게 그림 기법을 설명해 달라고 요청했다. "
             "개발자는 참고 이미지를 함께 주고 게임 안에서 값을 바꿀 수 있는 메뉴를 만들라고 조언했다. "
             "제작자는 실행해 보고 느낀 점을 다시 전달하면서 작업을 이어 갔다."),
    "url": "https://www.youtube.com/watch?v=X7fSaiqFmyM",
}


def set_evidence(client, *, select=False, write=False):
    state = client.get("/api/rubric").get_json()["rubric"]["state"]
    for track, enabled in (("select", select), ("write", write)):
        if (EVIDENCE in state[track]) != enabled:
            response = client.post("/api/rubric", json={"action": "toggle_use", "id": EVIDENCE, "track": track})
            assert response.status_code == 200


def fake_analysis(mini, monkeypatch, captures):
    def generate(_key, prompt, **_kwargs):
        captures.append(prompt)
        return json.dumps({
            "decision": "ADOPT", "reason": "원문에서 구체적인 작업 방법을 확인했다",
            "facts": [{"person": "게임 제작자", "event_name": "모르는 그림 기법을 에이전트에게 질문",
                       "period": "", "figure": "", "quote": ARTICLE["body"][:45]}],
            "claims": [{"text": "게임 제작자는 에이전트에게 그림 기법을 설명해 달라고 요청했다",
                        "status": "verified", "evidence": [0]},
                       {"text": "개발자는 참고 이미지를 함께 주고 게임 안에서 값을 바꿀 수 있는 메뉴를 만들라고 조언했다",
                        "status": "verified", "evidence": [0]}],
            "angles": [], "questions": [], "counterargument": {},
        }, ensure_ascii=False), "test:model"
    monkeypatch.setattr(mini, "gemini_generate", generate)


def test_default_essay_does_not_require_quantitative_evidence(client):
    state = client.get("/api/rubric").get_json()["rubric"]["state"]
    assert EVIDENCE not in state["select"]
    response = client.post("/api/analyze", json=ARTICLE)
    assert response.status_code == 400
    assert response.get_json()["code"] == "no_key"  # passed Phase 1
    assert response.get_json()["collected"]["source_body"] == ARTICLE["body"]


def test_write_track_does_not_block_selection(client):
    set_evidence(client, write=True)
    response = client.post("/api/analyze", json=ARTICLE)
    assert response.status_code == 400
    assert response.get_json()["code"] == "no_key"


def test_select_track_still_blocks_missing_evidence(client):
    set_evidence(client, select=True)
    response = client.post("/api/analyze", json=ARTICLE).get_json()
    assert response["blocked"] is True
    assert response["item"]["gate"] == "phase1"
    assert response["item"]["source_body"] == ARTICLE["body"]


def test_qualitative_pack_passes_without_forcing_dates_or_numbers(client, mini, monkeypatch):
    set_evidence(client, write=True)
    prompts = []
    fake_analysis(mini, monkeypatch, prompts)
    result = client.post("/api/analyze", json=ARTICLE, headers={"X-Gemini-Key": "test"}).get_json()
    assert result["verdict"] == "ADOPT", result
    assert result["gemini_called"] is True
    assert "실명·시기 사례 필수: False" in prompts[0]
    assert "수치·시기가 없다는 이유만으로 제외하지 않는다" in prompts[0]
    assert "실명·시기·수치가 원문에 실제로 있는 주장은 verified" not in prompts[0]


def test_rejected_collection_keeps_full_source(client, mini, monkeypatch):
    set_evidence(client, select=True)
    full = ARTICLE["body"] * 100 + " 마지막 자막입니다."
    monkeypatch.setattr(mini, "_fetch_media", lambda *_a, **_k: {
        "status": "ok", "media": "youtube", "title": ARTICLE["title"],
        "body": full, "method": "youtube_transcript_api",
    })
    result = client.post("/api/analyze", json={"url": ARTICLE["url"]}).get_json()
    assert result["blocked"] is True
    assert result["item"]["source_body"] == full
    saved = next(it for it in client.get("/api/load").get_json()["items"] if it["event_id"] == result["event_id"])
    assert saved["source_body"].endswith("마지막 자막입니다.")


def test_reanalyze_reuses_id_and_excludes_only_itself(client, mini, monkeypatch):
    set_evidence(client, select=True)
    original = client.post("/api/analyze", json=ARTICLE).get_json()["item"]
    before = len(client.get("/api/load").get_json()["items"])
    set_evidence(client, select=False)
    prompts = []
    fake_analysis(mini, monkeypatch, prompts)
    monkeypatch.setattr(mini, "_fetch_media", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("must reuse source")))
    result = client.post("/api/analyze", json={"event_id": original["event_id"]},
                         headers={"X-Gemini-Key": "test"}).get_json()
    assert result["verdict"] == "ADOPT", result
    assert result["event_id"] == original["event_id"]
    assert result["item"]["seq"] == original["seq"]
    assert len(client.get("/api/load").get_json()["items"]) == before
    # A genuinely new duplicate must still be excluded.
    duplicate = client.post("/api/analyze", json=ARTICLE).get_json()
    assert duplicate["item"]["verdict_detail"] == "SILENT_DUPLICATE"


def test_reanalyze_failure_preserves_original(client):
    set_evidence(client, select=True)
    original = client.post("/api/analyze", json=ARTICLE).get_json()["item"]
    set_evidence(client, select=False)
    response = client.post("/api/analyze", json={"event_id": original["event_id"]})
    assert response.status_code == 400
    assert response.get_json()["code"] == "no_key"
    saved = next(it for it in client.get("/api/load").get_json()["items"] if it["event_id"] == original["event_id"])
    assert saved["verdict"] == original["verdict"]
    assert saved["reason"] == original["reason"]
    assert saved["source_body"] == original["source_body"]
    assert saved["created_at"] == original["created_at"]


def test_rubric_cap_is_absent_when_evidence_is_not_selected(client, mini):
    client.post("/api/rubric", json={"action": "use_genre", "genre": "blog"})
    set_evidence(client, select=False, write=True)
    state = client.get("/api/rubric").get_json()["rubric"]["state"]
    assert EVIDENCE not in mini.rubric_prompt(state, track="select")
    assert EVIDENCE in mini.rubric_prompt(state, track="write")


def test_paraphrase_is_not_rejected_by_word_overlap(client, mini, monkeypatch):
    quote = 'Tell me the words I need to use.'
    output = {
        "decision": "ADOPT", "reason": "독자가 적용할 만한 경험담",
        "claims": [{"text": "낯선 분야의 표현을 도구에 질문하며 배울 수 있다.",
                    "status": "vague", "source_quote": quote, "evidence": []}],
        "facts": [], "angles": [], "questions": [], "counterargument": {},
    }
    prompts = []
    def generate(_key, prompt, **_kw):
        prompts.append(prompt)
        return json.dumps(output), "test:model"
    monkeypatch.setattr(mini, "gemini_generate", generate)
    monkeypatch.setattr(mini, "claim_supported_by_source", lambda *_a: (_ for _ in ()).throw(
        AssertionError("word-overlap gate must not run")))
    result = client.post("/api/analyze", json={"title": "용어를 배우는 대화", "body": quote},
                         headers={"X-Gemini-Key": "test"}).get_json()
    assert result["verdict"] == "ADOPT", result
    claim = result["item"]["claims"][0]
    assert claim["source_check"]["status"] == "quote_found"
    assert claim["source_check"]["quotes"][0] == {"text": quote, "found": True}
    assert "source_quote" in prompts[0]


def test_unlocated_quote_is_claim_warning_not_item_rejection(client, mini, monkeypatch):
    output = {"decision": "ADOPT", "reason": "경험담", "facts": [], "angles": [],
              "claims": [{"text": "게임 제작자가 용어를 물었다", "status": "verified",
                          "source_quote": "원문에는 없는 인용문입니다."}]}
    monkeypatch.setattr(mini, "gemini_generate", lambda *_a, **_k: (json.dumps(output), "test:model"))
    result = client.post("/api/analyze", json=ARTICLE, headers={"X-Gemini-Key": "test"}).get_json()
    assert result["verdict"] == "ADOPT", result
    claim = result["item"]["claims"][0]
    assert claim["source_check"]["status"] == "needs_review"
    assert claim["source_check"]["quotes"][0]["found"] is False
    assert result["item"]["source_review_count"] == 1


def test_source_check_locates_quote_beyond_analysis_excerpt(mini):
    source = "앞부분 " * 2500 + "실행해 보고 피드백을 전달했다."
    claims = mini.normalize_claims([{"text": "경험을 바탕으로 개선했다", "source_quote": "실행해 보고\n피드백을 전달했다."}], [])
    checked = mini.check_claim_sources(claims, [], source)
    assert checked[0]["source_check"]["status"] == "quote_found"


def test_literal_newline_escape_in_quote_is_found(mini):
    source = "첫째 줄입니다.\n둘째 줄에 피드백을 전달했다."
    claims = mini.normalize_claims([{"text": "경험을 바탕으로 개선했다",
                                      "source_quote": "첫째 줄입니다.\\n둘째 줄에 피드백을 전달했다."}], [])
    checked = mini.check_claim_sources(claims, [], source)
    assert checked[0]["source_check"]["status"] == "quote_found"
    assert checked[0]["source_check"]["quotes"][0]["found"] is True


def test_missing_quotes_and_invalid_references_need_review(mini):
    claims = mini.normalize_claims([
        {"text": "경험담", "status": "verified", "evidence": [-1, 99, 0.5, True]},
    ], [{"quote": "원문에서 온 경험담"}])
    checked = mini.check_claim_sources(claims, [{"quote": "원문에서 온 경험담"}], "원문에서 온 경험담")
    assert checked[0]["source_check"]["status"] == "needs_review"
    assert checked[0]["source_check"]["quotes"] == []


def test_numbers_missing_from_quote_need_review(mini):
    source = "연구소가 2026년 로봇 12대를 투입해 시간이 30% 줄었다."
    claims = mini.normalize_claims([{"text": "로봇 12대를 투입해 시간이 99% 줄었다", "source_quote": source}], [])
    check = mini.check_claim_sources(claims, [], source)[0]["source_check"]
    assert check["status"] == "needs_review"
    assert "99%" in check["unmatched_numbers"]
    assert check["quotes"][0]["found"] is True


def test_legacy_claims_do_not_display_verified_without_source_check(client, mini):
    set_evidence(client, select=True)
    client.post("/api/analyze", json=ARTICLE)
    conn = mini.get_db()
    try:
        items = mini._kv_get(conn, "items", {})
        key = next(iter(items))
        items[key]["claims"] = [{"text": "원문이 확인되지 않은 문장", "status": "verified", "evidence": []}]
        with conn:
            mini._kv_set(conn, "items", items)
    finally:
        conn.close()
    item = next(it for it in client.get("/api/load").get_json()["items"] if it["event_id"] == key)
    assert item["claims"][0]["source_check"]["status"] == "needs_review"


def test_draft_prompt_does_not_promote_unchecked_claims(client, mini):
    client.get("/api/load")
    conn = mini.get_db()
    try:
        presets = mini._kv_get(conn, "presets", {})
        persona = mini._kv_get(conn, "persona", {})
        eff = mini.effective_config(presets, persona, persona.get("preset"))
    finally:
        conn.close()
    prompt = mini.build_draft_prompt({"body": "실제 원문입니다.", "claims": [
        {"text": "99% 줄었다", "status": "verified", "source_quote": "없는 인용입니다."}]},
        eff, None, "", "", [])
    assert "[원문 확인 필요] 99% 줄었다" in prompt
    assert "[verified]" not in prompt
    assert "확정된 사실로 쓰지 않는다" in prompt

"""Unified rewrite preserves sources, current settings, versions and separate attachments."""
import pytest
from test_mini_app_routes import mini, client, _seed_draft  # noqa: F401

BODY = "수정된 초안은 사용자의 요청을 반영하되 원문의 사실을 존중한다. 원문에 없는 내용을 덧붙이지 않고 자료를 읽고 이해한 내용을 차분히 설명한다."
QUOTE = "이것은 원문에서 찾은 매우 짧은 인용이다."
SOURCE = "앞부분. " + "원문을 끝까지 읽는다. " * 750 + QUOTE + " 마지막에만 있는 사례."


def setup(mini):
    draft_id = _seed_draft(mini)
    conn = mini.get_db()
    with mini._tx(conn):
        items = mini._kv_get(conn, "items", {})
        items["EV-1001"].update(source_body=SOURCE, body="요약만", source_url="https://example.com/article",
                                facts=[{"quote": QUOTE}, {"quote": "원문에 없는 가짜 인용"}],
                                verdict="ADOPT", angles=[{"id": 1, "key": "core_claim", "title": "자료 읽기"}])
        mini._kv_set(conn, "items", items)
        persona = mini._kv_get(conn, "persona", {})
        persona.setdefault("overrides", {}).update(audience="독자층변경테스트", tone="말투변경테스트")
        mini._kv_set(conn, "persona", persona)
    conn.close()
    return draft_id


def draft(client, draft_id):
    return next(d for d in client.get('/api/load').get_json()['drafts'] if d['draft_id'] == draft_id)


@pytest.mark.parametrize('instruction', ['', '도입을 짧게'])
def test_rewrite_uses_entire_legacy_source_and_current_settings(client, mini, monkeypatch, instruction):
    draft_id = setup(mini)
    prompts = []
    monkeypatch.setattr(mini, 'gemini_generate', lambda k, p, **kw: (prompts.append(p) or BODY, 'test:model'))
    result = client.post('/api/draft/revise', json={'draft_id': draft_id, 'instruction': instruction, 'gemini_key': 'test'})
    assert result.status_code == 200, result.json
    assert SOURCE in prompts[0]
    assert '독자층변경테스트' in prompts[0] and '말투변경테스트' in prompts[0]
    assert ('[현재 초안' in prompts[0]) == bool(instruction)
    after = draft(client, draft_id)
    assert after['version'] == 2 and after['content'] == BODY
    assert len(client.get('/api/load').json['drafts']) == 1
    assert after['context']['source_chars'] == len(SOURCE)
    assert after['context']['rubric']['write']
    assert after['references']['quotes'] == [QUOTE]
    assert 'test' not in str(after['context']['settings']).lower()


def test_toggle_roundtrip_copy_publish_and_restore(client, mini, monkeypatch):
    draft_id = setup(mini)
    monkeypatch.setattr(mini, 'gemini_generate', lambda *a, **kw: (BODY, 'test:model'))
    before = draft(client, draft_id)
    assert client.post('/api/draft/revise', json={'draft_id': draft_id, 'gemini_key': 'test'}).status_code == 200
    after = draft(client, draft_id)
    for source, quotes in [(True, False), (False, True), (True, True), (False, False)]:
        res = client.post('/api/draft/display', json={'draft_id': draft_id, 'source': source, 'quotes': quotes})
        assert res.status_code == 200
        d = res.json['draft']
        assert d['content'] == BODY and d['version'] == 2
        assert ('https://example.com/article' in d['composed_content']) == source
        assert (QUOTE in d['composed_content']) == quotes
        assert draft(client, draft_id)['composed_content'] == d['composed_content']
    client.post('/api/draft/display', json={'draft_id': draft_id, 'source': True, 'quotes': True})
    captured = []
    original = mini.build_publish_payload
    def payload(d, text):
        captured.append(text)
        return original(d, text)
    monkeypatch.setattr(mini, 'build_publish_payload', payload)
    monkeypatch.setattr(mini, 'resolve_pat', lambda data: 'mock-token')
    monkeypatch.setattr(mini, 'publish_to_github', lambda *a: {'method': 'mock'})
    res = client.post('/api/draft/publish', json={'draft_id': draft_id})
    assert res.status_code == 200, res.json
    assert captured == [draft(client, draft_id)['composed_content']]
    old_rev = before['revisions'][0]['rev_id']
    assert client.post('/api/draft/restore', json={'draft_id': draft_id, 'rev_id': old_rev}).status_code == 200
    restored = draft(client, draft_id)
    assert restored['version'] == 3 and restored['content'] == before['content']
    assert restored['references'] == after['references']


def test_reference_snapshot_survives_source_change(client, mini, monkeypatch):
    draft_id = setup(mini)
    monkeypatch.setattr(mini, 'gemini_generate', lambda *a, **kw: (BODY, 'test:model'))
    client.post('/api/draft/revise', json={'draft_id': draft_id, 'gemini_key': 'test'})
    conn = mini.get_db()
    with mini._tx(conn):
        items = mini._kv_get(conn, 'items', {})
        items['EV-1001'].update(source_body='완전히 다른 원문', source_url='https://example.com/changed')
        mini._kv_set(conn, 'items', items)
    conn.close()
    refs = draft(client, draft_id)['references']
    assert refs['url'] == 'https://example.com/article' and refs['quotes'] == [QUOTE]


def test_changed_settings_during_rewrite_keeps_previous_version(client, mini, monkeypatch):
    draft_id = setup(mini)
    def change(*a, **kw):
        conn = mini.get_db()
        with mini._tx(conn):
            persona = mini._kv_get(conn, 'persona', {})
            persona['overrides']['tone'] = '다시 변경'
            mini._kv_set(conn, 'persona', persona)
        conn.close()
        return BODY, 'test:model'
    monkeypatch.setattr(mini, 'gemini_generate', change)
    res = client.post('/api/draft/revise', json={'draft_id': draft_id, 'gemini_key': 'test'})
    assert res.status_code == 409 and res.json['code'] == 'stale_settings'
    assert draft(client, draft_id)['version'] == 1


def test_invalid_references_and_display_input(mini, client):
    draft_id = setup(mini)
    assert mini.draft_references({'body': '사실', 'source_url': 'javascript:alert(1)', 'facts': [{'quote': '가짜'}]}) == {'title': '원자료', 'url': '', 'quotes': []}
    assert client.post('/api/draft/display', json={'draft_id': draft_id, 'source': 'false', 'quotes': False}).status_code == 400
    assert client.post('/api/draft/restore', json={'draft_id': 'DR-unknown', 'rev_id': 'RV-1'}).status_code == 404


def test_initial_draft_also_keeps_full_source_and_reference_snapshot(client, mini, monkeypatch):
    setup(mini)
    prompts = []
    monkeypatch.setattr(mini, 'gemini_generate', lambda k, p, **kw: (prompts.append(p) or BODY, 'test:model'))
    res = client.post('/api/draft', json={'event_id': 'EV-1001', 'gemini_key': 'test'})
    assert res.status_code == 200, res.json
    assert SOURCE in prompts[0]
    d = draft(client, res.json['draft']['draft_id'])
    assert d['references']['quotes'] == [QUOTE]
    assert d['context']['source_chars'] == len(SOURCE)

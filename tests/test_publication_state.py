"""Publication receipts persist; duplicates and concurrent writes never republish."""
from test_mini_app_sources_publish import mini, client, draft  # noqa: F401


def load(client, did):
    return next(d for d in client.get('/api/load').json['drafts'] if d['draft_id'] == did)


def install(mini, monkeypatch):
    calls = []
    monkeypatch.setattr(mini, 'resolve_pat', lambda data: 'mock-token')
    def publish(payload, pat):
        calls.append(payload)
        return {'method': 'github_api', 'commit': 'verified-commit', 'files': [payload['path_md']]}
    monkeypatch.setattr(mini, 'publish_to_github', publish)
    return calls


def test_success_persists_and_duplicate_is_noop(client, mini, draft, monkeypatch):
    calls = install(mini, monkeypatch)
    did = draft['draft_id']
    result = client.post('/api/draft/publish', json={'draft_id': did})
    assert result.status_code == 200
    saved = load(client, did)
    assert saved['published'] and not saved['publishing']
    assert saved['publication']['commit'] == 'verified-commit'
    assert saved['publication']['url'] == result.json['url']
    again = client.post('/api/draft/publish', json={'draft_id': did})
    assert again.json['already_published'] and len(calls) == 1


def test_new_version_and_attachment_change_enable_publish(client, mini, draft, monkeypatch):
    calls = install(mini, monkeypatch)
    did = draft['draft_id']
    c = mini.get_db()
    with mini._tx(c):
        items = mini._kv_get(c, 'items', {})
        items.setdefault(draft['event_id'], {}).update(source_url='https://example.com/article', verdict='ADOPT')
        mini._kv_set(c, 'items', items)
    c.close()
    client.post('/api/draft/publish', json={'draft_id': did})
    enabled = client.post('/api/draft/display', json={'draft_id': did, 'source': True, 'quotes': False}).json['draft']
    assert not enabled['published']
    reverted = client.post('/api/draft/display', json={'draft_id': did, 'source': False, 'quotes': False}).json['draft']
    assert reverted['published']
    c = mini.get_db()
    with mini._tx(c):
        mini._insert_revision(c, did, 'draft', content=draft['content'] + ' 새로운 버전입니다.')
    c.close()
    assert not load(client, did)['published']
    assert client.post('/api/draft/publish', json={'draft_id': did}).json['draft']['published']
    assert len(calls) == 2


def test_failure_releases_reservation_and_allows_retry(client, mini, draft, monkeypatch):
    def fail(*a):
        raise RuntimeError('remote write failed')
    monkeypatch.setattr(mini, 'resolve_pat', lambda data: 'mock-token')
    monkeypatch.setattr(mini, 'publish_to_github', fail)
    did = draft['draft_id']
    assert client.post('/api/draft/publish', json={'draft_id': did}).status_code == 502
    d = load(client, did)
    assert not d['published'] and not d['publishing'] and not d['publication']
    calls = install(mini, monkeypatch)
    assert client.post('/api/draft/publish', json={'draft_id': did}).status_code == 200
    assert len(calls) == 1


def test_duplicate_inflight_request_is_blocked(client, mini, draft, monkeypatch):
    did = draft['draft_id']
    monkeypatch.setattr(mini, 'resolve_pat', lambda data: 'mock-token')
    def publish(*a):
        other = mini.app.test_client()
        assert load(other, did)['publishing']
        second = other.post('/api/draft/publish', json={'draft_id': did})
        assert second.status_code == 409 and second.json['code'] == 'publishing'
        return {'method': 'mock', 'commit': 'ok'}
    monkeypatch.setattr(mini, 'publish_to_github', publish)
    assert client.post('/api/draft/publish', json={'draft_id': did}).json['draft']['published']


def test_edit_during_publish_does_not_mark_new_version_published(client, mini, draft, monkeypatch):
    did = draft['draft_id']
    monkeypatch.setattr(mini, 'resolve_pat', lambda data: 'mock-token')
    def publish(*a):
        c = mini.get_db()
        with mini._tx(c):
            mini._insert_revision(c, did, 'draft', content=draft['content'] + ' 작성 중 변경')
        c.close()
        return {'method': 'mock'}
    monkeypatch.setattr(mini, 'publish_to_github', publish)
    result = client.post('/api/draft/publish', json={'draft_id': did})
    assert result.status_code == 200 and not result.json['draft']['published']
    assert result.json['draft']['publication']


def test_same_target_overwrite_invalidates_older_receipt(client, mini, draft, monkeypatch):
    monkeypatch.setattr(mini, 'slugify_title', lambda *a: 'shared-title')
    install(mini, monkeypatch)
    first_id = draft['draft_id']
    client.post('/api/draft/publish', json={'draft_id': first_id})
    c = mini.get_db()
    second = mini.save_draft(c, draft['event_id'], draft['title'], draft['angle_label'], '다른 초안의 본문', 'mock')
    c.close()
    client.post('/api/draft/publish', json={'draft_id': second['draft_id']})
    assert not load(client, first_id)['published']
    assert load(client, second['draft_id'])['published']

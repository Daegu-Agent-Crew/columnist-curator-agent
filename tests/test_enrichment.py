import json
from threading import Event, Thread
import pytest
from test_mini_app_routes import mini, client  # noqa: F401
from test_draft_rewrite import setup as setup_base, draft, BODY, SOURCE

def setup(mini):
    did = setup_base(mini)
    conn = mini.get_db()
    with mini._tx(conn):
        items = mini._kv_get(conn, "items", {})
        items["EV-1001"]["event_id"] = "EV-1001"
        items["EV-1002"] = dict(items["EV-1001"], event_id="EV-1002", seq=9999)
        mini._kv_set(conn, "items", items)
    conn.close()
    return did


BASE = '/api/materials/EV-1001/enrichment'


def state(client): return client.get(BASE).json


def post(client, **data):
    return client.post(BASE, json=data, headers={'X-Gemini-Key': 'test-only-secret'})


def apply(client, cid, action='add'):
    return client.post(BASE+'/apply', json={'candidate_id':cid,'action':action})


def item(client): return next(i for i in client.get('/api/load').json['items'] if i['event_id']=='EV-1001')


def test_source_staging_application_and_undo_preserve_original(client, mini, monkeypatch):
    setup(mini)
    before = item(client)
    response = post(client, body='내 작업에서는 검수 시간이 오히려 늘었다.', kind='experience')
    assert response.status_code == 200
    row=response.json['candidates'][0]
    assert row['kind']=='experience' and not row['accepted']
    assert item(client) == before
    assert apply(client,row['id']).status_code == 200
    after=item(client)
    assert after['source_body']==SOURCE and len(after['supplements'])==1
    assert after.get('decision')==before.get('decision')
    apply(client,row['id']); assert len(item(client)['supplements'])==1
    apply(client,row['id'],'remove'); assert item(client)['supplements']==[]
    assert len(state(client)['candidates'])==1
    apply(client,row['id'],'delete'); assert state(client)['candidates']==[]


def test_chat_includes_full_source_pending_attachment_and_selected_direction(client, mini, monkeypatch):
    setup(mini)
    post(client,body='마지막까지 참조해야 하는 내 경험 메모',kind='experience')
    seen=[]
    monkeypatch.setattr(mini,'gemini_generate',lambda key,prompt,**kw:(seen.append(prompt) or '검수 비용 사례를 비교해 보세요.','test-model'))
    result=post(client,message='부족한 근거가 뭐야?',direction='실패한 경험 위주로')
    assert result.status_code==200, result.json
    assert SOURCE in seen[0] and '내 경험 메모' in seen[0] and '실패한 경험 위주로' in seen[0]
    assert result.json['messages'][-1]['role']=='assistant'
    proposal=result.json['candidates'][-1]
    assert proposal['kind']=='ai_note' and not proposal['accepted']
    assert not item(client).get('supplements')
    assert 'test-only-secret' not in json.dumps(state(client))


def test_url_collection_no_ai_when_question_empty_and_failure_keeps_sources(client, mini, monkeypatch):
    setup(mini)
    monkeypatch.setattr(mini,'validate_public_url',lambda url:(True,''))
    monkeypatch.setattr(mini,'_fetch_media',lambda *a,**k:{'status':'ok','title':'추가 원문','body':'추가 원문의 마지막까지 읽습니다. '*30,'source_url':'https://example.com/original','note':'수집됨'})
    monkeypatch.setattr(mini,'gemini_generate',lambda *a,**k:(_ for _ in ()).throw(RuntimeError('provider unavailable')))
    response=post(client,url='https://example.com/topic')
    assert response.status_code==200 and response.json['candidates'][0]['kind']=='source'
    assert response.json['candidates'][0]['url']=='https://example.com/original'
    result=post(client,message='비교해줘',body='새로 보탠 사례입니다.')
    assert result.status_code==502 and len(state(client)['candidates'])==2


def test_blocked_url_is_actionable_and_private_url_never_fetched(client, mini, monkeypatch):
    setup(mini)
    called=[]
    monkeypatch.setattr(mini,'_fetch_media',lambda *a,**kw:called.append(a) or {'status':'fetch_blocked','note':'HTTP 403','body':''})
    assert post(client,url='http://127.0.0.1/private').status_code==400
    assert called==[]
    monkeypatch.setattr(mini,'validate_public_url',lambda url:(True,''))
    result=post(client,url='https://news.hada.io/topic?id=39157')
    assert result.status_code==422 and '직접 붙여' in result.json['error']
    assert state(client)['candidates']==[]


def test_explicit_draft_application_snapshots_sources_and_preserves_material(client, mini, monkeypatch):
    did=setup(mini)
    monkeypatch.setattr(mini,'validate_public_url',lambda url:(True,''))
    row=post(client,body='추가 출처에 실린 구체적인 사례입니다.',url='https://example.com/additional').json['candidates'][0]
    seen=[]
    monkeypatch.setattr(mini,'gemini_generate',lambda k,p,**kw:(seen.append(p) or BODY,'test:model'))
    result=client.post('/api/draft/revise',json={'draft_id':did,'enrichment_id':row['id'],'gemini_key':'test'})
    assert result.status_code==200, result.json
    assert SOURCE in seen[0] and row['body'] in seen[0]
    updated=draft(client,did)
    assert updated['version']==2 and updated['context']['supplements'][0]['id']==row['id']
    assert updated['references']['sources'][0]['url']==row['url']
    assert not item(client).get('supplements')
    shown=client.post('/api/draft/display',json={'draft_id':did,'source':True,'quotes':False}).json['draft']
    assert row['url'] in shown['composed_content']
    apply(client,row['id'],'delete')
    assert draft(client,did)['references']['sources'][0]['url']==row['url']
    rewritten=client.post('/api/draft/revise',json={'draft_id':did,'instruction':'도입을 짧게','gemini_key':'test'})
    assert rewritten.status_code==200
    assert row['body'] in seen[-1]
    assert draft(client,did)['references']['sources'][0]['url']==row['url']


def test_ai_proposal_is_not_a_citation_and_related_attachment_reaches_draft(client, mini, monkeypatch):
    did=setup(mini)
    monkeypatch.setattr(mini,'gemini_generate',lambda *a,**k:('이 경험을 과도하게 일반화하지 말고 사례로 소개하세요.','test:model'))
    result=post(client,body='내 실제 경험 원문입니다.',kind='experience',message='어떻게 쓸까?')
    cid=result.json['candidates'][-1]['id']
    seen=[]
    monkeypatch.setattr(mini,'gemini_generate',lambda k,p,**kw:(seen.append(p) or BODY,'test:model'))
    revised=client.post('/api/draft/revise',json={'draft_id':did,'enrichment_id':cid,'gemini_key':'test'})
    assert revised.status_code==200
    assert '내 실제 경험 원문입니다.' in seen[0]
    assert 'AI 제안 · 사실 검증 전' in seen[0]
    assert draft(client,did)['references'].get('sources',[])==[]


def test_other_item_candidate_cannot_be_applied_to_draft(client, mini, monkeypatch):
    did=setup(mini)
    other=client.post('/api/materials/EV-1002/enrichment',json={'body':'다른 글감의 자료'}).json['candidates'][0]
    result=client.post('/api/draft/revise',json={'draft_id':did,'enrichment_id':other['id'],'gemini_key':'test'})
    assert result.status_code==404 and draft(client,did)['version']==1


def test_draft_changes_during_reflection_do_not_overwrite(client, mini, monkeypatch):
    did=setup(mini)
    row=post(client,body='초안 반영을 위한 추가 자료').json['candidates'][0]
    def generate(*a,**kw):
        apply(client,row['id'],'delete')
        return BODY,'test:model'
    monkeypatch.setattr(mini,'gemini_generate',generate)
    result=client.post('/api/draft/revise',json={'draft_id':did,'enrichment_id':row['id'],'gemini_key':'test'})
    assert result.status_code==409 and draft(client,did)['version']==1


def test_limits_do_not_silently_truncate(client, mini):
    setup(mini)
    assert post(client,message='x'*3001).status_code==400
    assert post(client,body='x'*60001).status_code==400
    assert post(client,body='   ').status_code==400
    assert state(client)['candidates']==[]

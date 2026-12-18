"""Actual publication list pagination and durable collector-to-inbox synchronization."""
import json
from pathlib import Path
from test_mini_app_sources_publish import mini, client, draft  # noqa: F401


def write_events(mini, rows):
    p=Path(mini.AGENT_ROOT)/'data/events_collected.jsonl'
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))


def event(i, **kw):
    return dict({'event_id':f'EV-COL-test-{i}', 'title':f'수집 글 {i}', 'source_url':f'https://example.com/news?id={i}',
                 'body':'실제로 수집한 짧은 요약입니다.', 'collect':{'summary_only':True}}, **kw)


def test_collected_events_appear_once_and_preserve_analysis(client, mini):
    rows=[event(i) for i in range(5)]
    write_events(mini, rows)
    current=client.get('/api/load').json['items']
    imported=[i for i in current if i['event_id'].startswith('EV-COL-test-')]
    assert len(imported)==5
    assert all(i['verdict']=='UNJUDGED' and i['source_body']==rows[0]['body'] and i['source_note'] for i in imported)
    c=mini.get_db()
    with mini._tx(c):
        items=mini._kv_get(c,'items',{})
        items[rows[0]['event_id']]['verdict']='ADOPT'
        items[rows[0]['event_id']]['material_brief']={'summary':'사용자가 분석한 결과'}
        mini._kv_set(c,'items',items)
    c.close()
    rows.append(event(99,source_url='https://example.com/news?id=0&utm_source=rss'))
    write_events(mini,rows)
    loaded=client.get('/api/load').json['items']
    assert len([i for i in loaded if i['event_id'].startswith('EV-COL-test-')])==5
    first=next(i for i in loaded if i['event_id']==rows[0]['event_id'])
    assert first['verdict']=='ADOPT' and first['material_brief']['summary']=='사용자가 분석한 결과'


def test_duplicate_report_links_to_real_inbox_item(client, mini):
    write_events(mini,[event(1)])
    p=Path(mini.AGENT_ROOT)/'state/collect_last.json';p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps({'summary':{'duplicates':1},'duplicates':[{'title':'수집 글 1','url':'https://example.com/news?id=1&utm_source=feed','seen_in':'events_collected.jsonl'}]}))
    info=client.get('/api/sources').json['last_run']['duplicates'][0]
    assert info['event_id']=='EV-COL-test-1' and info['location']=='글감 목록에 있음'


def test_collect_endpoint_imports_new_file_before_return(client, mini, monkeypatch):
    real=mini._sources_module()
    def collect(*a, **kw):
        write_events(mini,[event(2)])
        return {'ok':True,'summary':{'new':1,'duplicates':0,'errors':0},'new':[{'event_id':'EV-COL-test-2'}]}
    monkeypatch.setattr(real,'collect',collect)
    monkeypatch.setattr(mini,'_sources_module',lambda:real)
    res=client.post('/api/sources',json={'action':'collect'})
    assert res.status_code==200
    assert any(i['event_id']=='EV-COL-test-2' for i in client.get('/api/load').json['items'])


def test_publications_exclude_demo_records(client):
    result=client.get('/api/publications').json
    assert result['total']==0 and result['entries']==[]
    assert client.get('/api/load').json['ledger']==[]


def test_150_posts_paginate_search_and_bound_model_context(client, mini, draft):
    c=mini.get_db()
    with mini._tx(c):
        for n in range(150):
            record={'target':f'repo:main:docs/posts/{n}.md','draft_id':draft['draft_id'],
                    'title':f'검색테스트-{n:03d}', 'published_at':f'2026-12-17T12:{n//60:02d}:{n%60:02d}+09:00',
                    'url':f'https://example.com/posts/{n}.html'}
            mini.index_publication(c,record)
    assert len(mini.publication_ledger(c))==20
    ranked=mini.publication_ledger(c,'검색테스트-001')
    assert ranked[0]['title']=='검색테스트-001'
    c.close()
    first=client.get('/api/publications').json
    assert first['total']==150 and first['pages']==8 and len(first['entries'])==20
    assert first['entries'][0]['title']=='검색테스트-149'
    last=client.get('/api/publications?page=8').json
    assert len(last['entries'])==10 and last['entries'][-1]['title']=='검색테스트-000'
    assert client.get('/api/publications?q=검색테스트-001').json['total']==1
    assert client.get('/api/publications?page_size=10000').json['page_size']==50
    assert client.get('/api/publications?page=no').status_code==400


def test_successful_publication_updates_actual_ledger(client,mini,draft,monkeypatch):
    monkeypatch.setattr(mini,'resolve_pat',lambda data:'test')
    monkeypatch.setattr(mini,'publish_to_github',lambda *a:{'method':'mock'})
    assert client.post('/api/draft/publish',json={'draft_id':draft['draft_id']}).status_code==200
    result=client.get('/api/publications').json
    assert result['total']==1 and result['entries'][0]['title']==draft['title']
    actual=client.get('/api/load').json['ledger']
    assert len(actual)==1 and actual[0]['title']==draft['title']

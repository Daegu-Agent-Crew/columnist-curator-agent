"""Selected styles are written explicitly and reviewed with evidence from the final draft."""
import json
import pytest
from test_mini_app_routes import mini, client  # noqa: F401
from test_draft_rewrite import setup, draft, BODY

HUMOR = 'fun_humor'
PUNCH = 'fun_drip_punchline'
WIT = 'AI에게 매번 처음부터 설명하면 비서는 생겼는데 오리엔테이션만 무한 반복이다.'
FINISH = '자동화할 일은 늘었는데, 내 직함만 신입 교육 담당으로 바뀌었다.'
REPAIRED = BODY + '\n\n' + WIT + '\n\n' + FINISH


def state(mini):
    s = mini.rubric_default_state()
    s['write'] = ['ac_1_tone_consistency', HUMOR, PUNCH]
    s['select'] += ['fun_gyeongsang_dialect']
    return s


def review(status='applied', evidence=None):
    return json.dumps({'items': {
        HUMOR: {'status': status, 'evidence': [WIT] if evidence is None else evidence, 'reason': '업무의 역설을 비유로 표현했다.'},
        PUNCH: {'status': status, 'evidence': [FINISH] if evidence is None else evidence, 'reason': '자동화 기대를 교육 담당이라는 반전으로 회수했다.'},
    }}, ensure_ascii=False)


def enable(mini):
    d = setup(mini)
    conn = mini.get_db()
    with mini._tx(conn):
        mini._kv_set(conn, 'rubric_state', state(mini))
    conn.close()
    return d


def test_style_instructions_use_write_selection_and_user_override(mini):
    s = state(mini)
    s['overrides'][HUMOR] = '실무자의 자조적인 유머를 짧게 한 번만 쓴다.'
    p = mini.style_writing_prompt(s)
    assert s['overrides'][HUMOR] in p and '최소 1개' in p
    assert '경상도' not in p
    assert '최신 사용자 수정 요청을 우선' in p
    s['write'] = ['ac_1_tone_consistency']
    assert mini.style_writing_prompt(s) == ''


def test_fabricated_evidence_cannot_pass(mini, monkeypatch):
    monkeypatch.setattr(mini, 'gemini_generate', lambda *a, **kw: (review(), 'mock-review'))
    result = mini.review_draft_styles('test', state(mini), BODY)
    assert all(r['status'] == 'needs_work' and not r['evidence'] for r in result.values())


@pytest.mark.parametrize('response', ['not json', '{"items":{}}', '{"items":[]}'])
def test_missing_review_is_not_reported_as_success(mini, monkeypatch, response):
    monkeypatch.setattr(mini, 'gemini_generate', lambda *a, **kw: (response, 'mock-review'))
    result = mini.review_draft_styles('test', state(mini), REPAIRED)
    assert all(r['status'] == 'unchecked' for r in result.values())


def test_selected_style_cannot_be_skipped_without_user_instruction(mini, monkeypatch):
    monkeypatch.setattr(mini, 'gemini_generate', lambda *a, **kw: (review('not_applicable', []), 'mock-review'))
    result = mini.review_draft_styles('test', state(mini), BODY)
    assert all(r['status'] == 'needs_work' for r in result.values())


@pytest.mark.parametrize('mode', ['initial', 'rewrite', 'instruction'])
def test_routes_review_repair_once_and_save_evidence(client, mini, monkeypatch, mode):
    draft_id = enable(mini)
    calls = []
    responses = [(BODY, 'writer'), (review('needs_work', []), 'reviewer'),
                 (REPAIRED, 'repair-writer'), (review(), 'reviewer')]
    def generate(key, prompt, **kwargs):
        calls.append(prompt)
        return responses.pop(0)
    monkeypatch.setattr(mini, 'gemini_generate', generate)
    if mode == 'initial':
        res = client.post('/api/draft', json={'event_id': 'EV-1001', 'gemini_key': 'test'})
        draft_id = res.json['draft']['draft_id']
    else:
        res = client.post('/api/draft/revise', json={'draft_id': draft_id, 'gemini_key': 'test',
                                                   'instruction': '도입을 짧게' if mode == 'instruction' else ''})
    assert res.status_code == 200, res.json
    assert len(calls) == 4 and not responses
    assert '이번 글에 구현할 스타일' in calls[0] and '최소 1개' in calls[0]
    assert '[독립 스타일 검토]' in calls[1]
    saved = draft(client, draft_id)
    assert saved['content'] == REPAIRED
    assert saved['score']['style_review'] == {'repair_attempted': True, 'repair_used': True}
    assert saved['score']['fun_scores'][HUMOR]['evidence'] == [WIT]
    assert saved['score']['fun_scores'][PUNCH]['evidence'] == [FINISH]
    assert saved['model_used'] == saved['revisions'][-1]['model_used'] == 'repair-writer'
    # Style review is separate: do not add fabricated numeric style scores to the standard score.
    expected = mini.rubric_evaluate(state(mini), REPAIRED)['standard_total_score']
    assert saved['score']['total'] == expected
    assert 'score' not in saved['score']['fun_scores'][HUMOR]


def test_failed_repair_keeps_original_and_original_evidence(mini, monkeypatch):
    responses = [(review('needs_work', []), 'reviewer'), (REPAIRED, 'writer'), ('broken review', 'reviewer')]
    monkeypatch.setattr(mini, 'gemini_generate', lambda *a, **kw: responses.pop(0))
    text, model, result, meta = mini.finish_draft_styles('test', state(mini), BODY, 'prompt', 'original')
    assert text == BODY and model == 'original'
    assert meta == {'repair_attempted': True, 'repair_used': False}
    assert all(r['status'] == 'needs_work' and not r['evidence'] for r in result.values())
    assert not responses


def test_no_selected_styles_means_no_extra_calls(mini, monkeypatch):
    def fail(*a, **kw):
        raise AssertionError('unexpected model call')
    monkeypatch.setattr(mini, 'gemini_generate', fail)
    s = state(mini)
    s['write'] = ['ac_1_tone_consistency']
    assert mini.finish_draft_styles('test', s, BODY, 'prompt', 'writer')[2] == {}

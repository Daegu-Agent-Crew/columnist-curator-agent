from src.ingest.geeknews import extract_topic
from src.ingest.http import FetchResponse

URL='https://news.hada.io/topic?id=123'
ORIGIN='https://example.com/original'
SUMMARY='상세한 GeekNews 요약 문단입니다. '*25
BODY='외부 원문의 자세한 설명과 실제 사례입니다. '*50
HTML=f'<html><title>자료 | GeekNews</title><h1><a href="{ORIGIN}">자료</a></h1><div class="topic_contents"><p>{SUMMARY}</p></div><div>댓글을 본문에 넣지 마세요.</div></html>'


def test_topic_reads_one_explicit_original_and_keeps_attribution():
    calls=[]
    def fetch(url,**kw):
        calls.append(url)
        return FetchResponse(url,200,f'<title>원문 제목</title><article>{BODY}</article>')
    result=extract_topic(URL,FetchResponse(URL,200,HTML),fetcher=fetch)
    assert calls==[ORIGIN] and result.body==BODY.strip()
    assert result.method=='geeknews_original' and result.meta['topic_body']==SUMMARY.strip()
    assert result.meta['original_url']==ORIGIN and result.canonical==ORIGIN


def test_blocked_original_retains_topic_summary_without_comments():
    result=extract_topic(URL,FetchResponse(URL,200,HTML),fetcher=lambda url,**kw:FetchResponse(url,403,'blocked'))
    assert result.body==SUMMARY.strip() and not result.complete
    assert '댓글' not in result.body and result.meta['original_url']==ORIGIN


def test_blocked_topic_is_not_bypassed_or_claimed_complete():
    def fail(*a,**kw): raise AssertionError('must not fetch arbitrary fallback')
    result=extract_topic(URL,FetchResponse(URL,403,'blocked'),fetcher=fail)
    assert result.status=='FETCH_BLOCKED' and not result.body and not result.complete


def test_topic_without_external_heading_link_does_not_fetch_comments():
    html=HTML.replace(ORIGIN,URL)+'<a href="https://example.com/comment">댓글 링크</a>'
    def fail(*a,**kw): raise AssertionError('comment must not become original')
    result=extract_topic(URL,FetchResponse(URL,200,html),fetcher=fail)
    assert not result.meta['original_url'] and result.body==SUMMARY.strip()

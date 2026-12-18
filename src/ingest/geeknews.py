"""Read a public GeekNews topic and its explicitly linked original article."""
from html.parser import HTMLParser
from urllib.parse import urlparse, urljoin


def is_topic(url):
    p = urlparse(url)
    return p.hostname == 'news.hada.io' and p.path == '/topic'


class TopicParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.content_depth = None
        self.heading = False
        self.body = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag not in ('br', 'img', 'meta', 'link', 'input', 'hr', 'source', 'wbr'):
            self.depth += 1
        if tag in ('h1', 'h2'):
            self.heading = True
        if 'topic_contents' in (attrs.get('class', '') + ' ' + attrs.get('id', '')).split():
            self.content_depth = self.depth
        if self.heading and tag == 'a' and attrs.get('href'):
            self.links.append(attrs['href'])
        if self.content_depth is not None and tag in ('p', 'li', 'br'):
            self.body.append('\n')

    def handle_endtag(self, tag):
        if tag in ('h1', 'h2'):
            self.heading = False
        if tag in ('br', 'img', 'meta', 'link', 'input', 'hr', 'source', 'wbr'):
            return
        if self.content_depth == self.depth:
            self.content_depth = None
        self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self.content_depth is not None:
            self.body.append(data)


def extract_topic(url, response, *, fetcher=None):
    from .adapters import extract_web, looks_blocked
    from .http import fetch
    result = extract_web(url, response)
    if not response.ok or looks_blocked(response):
        return result
    parser = TopicParser()
    parser.feed(response.text)
    body = '\n'.join(line.strip() for line in ''.join(parser.body).splitlines() if line.strip())
    result.body = body  # Never fall back to a page-wide scrape containing comments.
    result.complete = False  # GeekNews is a secondary summary, not the original article.
    result.status = 'OK' if body else 'FETCH_FAILED'
    result.reason = ('GeekNews 상세 요약입니다. 원문 확보 여부는 별도로 표시합니다.' if body
                     else 'GeekNews 상세 본문을 식별하지 못했습니다. 원문 주소나 본문을 직접 추가해 주세요.')
    result.method = 'geeknews_summary'
    origin = next((urljoin(url, link) for link in parser.links
                   if urlparse(urljoin(url, link)).scheme in ('http', 'https')
                   and urlparse(urljoin(url, link)).hostname != 'news.hada.io'), '')
    result.meta.update(topic_url=url, original_url=origin, topic_body=body)
    if not origin:
        return result
    # One declared original link only. The HTTP client checks DNS and every redirect.
    try:
        remote = (fetcher or fetch)(origin, timeout=10)
        original = extract_web(origin, remote)
    except Exception:
        result.reason = 'GeekNews 요약만 확보했습니다. 연결된 원문은 가져오지 못했습니다.'
        return result
    if remote.ok and original.status == 'OK' and len(original.body.strip()) >= 200:
        original.meta.update(topic_url=url, original_url=origin, topic_body=body, topic_title=result.title)
        original.canonical = origin
        original.method = 'geeknews_original'
        return original
    result.reason = 'GeekNews 요약만 확보했습니다. 연결된 원문은 접근이 제한되었거나 본문이 부족합니다.'
    return result

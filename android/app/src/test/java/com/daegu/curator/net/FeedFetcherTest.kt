package com.daegu.curator.net

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FeedFetcherTest {
    private val rss = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>t</title>
<item><title>첫 글</title><link>https://a.example/1</link><guid>g1</guid><description>&lt;p&gt;요약 &lt;b&gt;하나&lt;/b&gt;&lt;/p&gt;</description><pubDate>Mon, 21 Dec 2026 07:00:00 +0900</pubDate></item>
<item><title>둘째 글</title><link>/2</link></item>
<item><title>첫 글 중복</title><link>https://a.example/1</link></item>
</channel></rss>"""

    private val atom = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>GeekNews</title>
<entry><title>Atom 글</title><link rel="alternate" href="https://news.hada.io/topic?id=1"/><id>tag:1</id><updated>2026-12-22T01:02:03+09:00</updated><content type="html">본문 요약</content></entry>
</feed>"""

    private fun source(type: String, url: String, limit: Int = 5) = JSONObject().put("id", "s").put("type", type).put("url", url).put("limit", limit)

    @Test
    fun rssItemsAreParsedWithResolvedLinksDatesAndPlainSummaries() {
        val items = FeedFetcher.parseFeed(rss, "https://a.example/feed", 10)
        assertEquals(2, items.length())
        val first = items.getJSONObject(0)
        assertEquals("g1", first.getString("id"))
        assertEquals("요약 하나", first.getString("summary"))
        assertEquals("2026-12-21", first.getString("published_at"))
        assertEquals("https://a.example/2", items.getJSONObject(1).getString("url"))
    }

    @Test
    fun atomEntriesUseAlternateLinks() {
        val items = FeedFetcher.parseFeed(atom, "https://news.hada.io/rss/news", 5)
        assertEquals("https://news.hada.io/topic?id=1", items.getJSONObject(0).getString("url"))
        assertEquals("2026-12-22", items.getJSONObject(0).getString("published_at"))
        assertEquals("본문 요약", items.getJSONObject(0).getString("summary"))
    }

    @Test
    fun entityDeclarationsAreRefusedInsteadOfExpanded() {
        val xxe = """<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss><channel><item><title>&x;</title><link>https://a/</link></item></channel></rss>"""
        assertEquals(0, FeedFetcher.parseFeed(xxe, "https://a.example/", 5).length())
    }

    @Test
    fun limitIsRespectedAndHtmlListIsTheFallback() {
        val transport = FakeTransport(response(200, rss, mapOf("content-type" to "application/rss+xml")))
        val out = FeedFetcher(PageFetcher(transport, publicGuard)).fetch(source("rss", "https://a.example/feed", limit = 1))
        assertEquals("", out.getString("error"))
        assertEquals(1, out.getJSONArray("items").length())
        val list = "<a href=\"/news/1\">충분히 긴 기사 제목입니다 하나</a><a href=\"/x\">짧음</a><a href=\"https://other.example/a\">다른 사이트의 아주 긴 제목입니다</a>"
        val page = FeedFetcher(PageFetcher(FakeTransport(response(200, list, mapOf("content-type" to "text/html"))), publicGuard)).fetch(source("web", "https://site.example/list"))
        val items = page.getJSONArray("items")
        assertEquals(1, items.length())
        assertEquals("https://site.example/news/1", items.getJSONObject(0).getString("url"))
    }

    @Test
    fun githubSourceReadsIssuesFromThePublicApi() {
        val body = """[{"id":11,"title":"이슈 제목","html_url":"https://github.com/o/r/issues/1","body":"본문","created_at":"2026-12-20T00:00:00Z"}]"""
        val transport = FakeTransport(response(200, body, mapOf("content-type" to "application/json")))
        val out = FeedFetcher(PageFetcher(transport, publicGuard)).fetch(source("github", "https://github.com/o/r"))
        val item = out.getJSONArray("items").getJSONObject(0)
        assertEquals("11", item.getString("id"))
        assertEquals("2026-12-20", item.getString("published_at"))
        assertEquals("https://api.github.com/repos/o/r/issues?state=all&per_page=20", transport.requests.single().url)
        assertFalse(transport.requests.single().headers.containsKey("Authorization"))
    }

    @Test
    fun failuresBecomeErrorTextNotExceptions() {
        val http = FeedFetcher(PageFetcher(FakeTransport(response(500, "x")), publicGuard)).fetch(source("rss", "https://a.example/feed"))
        assertTrue(http.getString("error").contains("HTTP 500"))
        val net = FeedFetcher(PageFetcher(FakeTransport(java.net.UnknownHostException("x")), publicGuard)).fetch(source("rss", "https://a.example/feed"))
        assertTrue(net.getString("error").contains("피드를 가져오지 못했습니다"))
        val empty = FeedFetcher(PageFetcher(FakeTransport(response(200, "<html></html>", mapOf("content-type" to "text/html"))), publicGuard)).fetch(source("rss", "https://a.example/feed"))
        assertTrue(empty.getString("error").contains("항목을 찾지 못했습니다"))
        assertTrue(FeedFetcher(PageFetcher(FakeTransport(), publicGuard)).fetch(source("github", "https://gitlab.com/x")).getString("error").contains("owner/repo"))
    }
}

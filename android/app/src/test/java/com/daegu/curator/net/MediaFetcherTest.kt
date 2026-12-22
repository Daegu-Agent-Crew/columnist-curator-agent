package com.daegu.curator.net

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress

class MediaFetcherTest {
    private val html = mapOf("content-type" to "text/html; charset=utf-8")
    private val key = "AIzaTEST-SECRET-KEY"
    private val longBody = "물류센터 37곳 중 12곳이 야간 분류를 자동화했다. ".repeat(12)

    private fun fetcher(transport: HttpTransport, gemini: GeminiClient? = null, guard: UrlGuard = publicGuard) =
        MediaFetcher(PageFetcher(transport, guard), gemini)

    private fun geminiOk(text: String) = response(
        200,
        JSONObject().put("candidates", JSONArray().put(JSONObject().put("content", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", text)))))).toString(),
    )

    @Test
    fun webPageReturnsTitleBodyAndPublishedDate() {
        val page = "<html><head><meta property=\"og:title\" content=\"기사 제목\"><meta property=\"article:published_time\" content=\"2026-12-01T09:00:00Z\"></head><body><article><p>$longBody</p></article></body></html>"
        val out = fetcher(FakeTransport(response(200, page, html))).fetch("https://news.example/a")
        assertEquals("ok", out.getString("status"))
        assertEquals("기사 제목", out.getString("title"))
        assertEquals("2026-12-01", out.getString("published_at"))
        assertTrue(out.getString("body").startsWith("물류센터 37곳"))
        assertEquals("web_html", out.getString("method"))
    }

    @Test
    fun loginWallAndForbiddenAreReportedAsBlockedWithoutRetry() {
        val transport = FakeTransport(response(200, "<p>계속하려면 로그인 해 주세요</p>", html))
        val out = fetcher(transport).fetch("https://paywall.example/a")
        assertEquals("fetch_blocked", out.getString("status"))
        assertTrue(out.getString("note").contains("붙여 넣으면"))
        assertEquals(1, transport.requests.size)
        assertEquals("fetch_blocked", fetcher(FakeTransport(response(403, "no", html))).fetch("https://x.example/").getString("status"))
    }

    @Test
    fun shortPageFallsBackToDescriptionWithNote() {
        val page = "<meta name=\"description\" content=\"설명이 본문보다 깁니다. 설명이 본문보다 깁니다.\"><p>짧음</p>"
        val out = fetcher(FakeTransport(response(200, page, html))).fetch("https://spa.example/")
        assertEquals("설명이 본문보다 깁니다. 설명이 본문보다 깁니다.", out.getString("body"))
        assertTrue(out.getString("note").contains("JS 렌더링"))
    }

    @Test
    fun internalAddressIsBlockedBeforeAnyRequest() {
        val guard = UrlGuard { host -> listOf(InetAddress.getByAddress(host, byteArrayOf(192.toByte(), 168.toByte(), 0, 1))) }
        val transport = FakeTransport()
        val out = fetcher(transport, guard = guard).fetch("http://router.example/admin")
        assertEquals("fetch_blocked", out.getString("status"))
        assertTrue(out.getString("note").contains("내부·사설 주소"))
        assertEquals(0, transport.requests.size)
    }

    @Test
    fun geekNewsTopicFollowsTheDeclaredOriginalLink() {
        val topic = "<html><head><meta property=\"og:title\" content=\"GN 제목\"></head><body>" +
            "<div class=\"topictitle\"><h1><a href=\"https://orig.example/post\">원문 제목</a></h1></div>" +
            "<div id=\"topic_contents\"><ul><li>요약 하나</li><li>요약 둘<div>안쪽</div></li></ul></div>" +
            "<div class=\"comment\">댓글은 읽지 않는다</div></body></html>"
        val original = "<title>Original</title><article><p>$longBody</p></article>"
        val transport = FakeTransport(response(200, topic, html), response(200, original, html))
        val out = fetcher(transport).fetch("https://news.hada.io/topic?id=123")
        assertEquals("ok", out.getString("status"))
        assertEquals("geeknews_original", out.getString("method"))
        assertEquals("https://orig.example/post", out.getString("source_url"))
        assertEquals("https://news.hada.io/topic?id=123", out.getString("topic_url"))
        assertTrue(out.getString("topic_summary").contains("요약 하나"))
        assertFalse(out.getString("topic_summary").contains("댓글"))
        assertEquals(listOf("https://news.hada.io/topic?id=123", "https://orig.example/post"), transport.requests.map { it.url })
    }

    @Test
    fun geekNewsKeepsTheSummaryWhenTheOriginalIsBlocked() {
        val topic = "<h1><a href=\"https://orig.example/post\">원문</a></h1><div class=\"topic_contents\"><p>GeekNews 요약 본문</p></div>"
        val transport = FakeTransport(response(200, topic, html), response(403, "denied", html))
        val out = fetcher(transport).fetch("https://news.hada.io/topic?id=9")
        assertEquals("ok", out.getString("status"))
        assertEquals("geeknews_summary", out.getString("method"))
        assertEquals("GeekNews 요약 본문", out.getString("body"))
        assertTrue(out.getString("note").contains("요약만 확보"))
        assertEquals("https://orig.example/post", out.getString("original_url"))
    }

    @Test
    fun youtubeCaptionsArePreferredInKoreanThenEnglish() {
        val player = JSONObject()
            .put("videoDetails", JSONObject().put("title", "영상 {제목}"))
            .put("captions", JSONObject().put("playerCaptionsTracklistRenderer", JSONObject().put("captionTracks", JSONArray()
                .put(JSONObject().put("languageCode", "en").put("baseUrl", "https://www.youtube.com/api/timedtext?v=abcdefghijk&lang=en"))
                .put(JSONObject().put("languageCode", "ko").put("baseUrl", "https://www.youtube.com/api/timedtext?v=abcdefghijk&lang=ko")))))
        val page = "<script>var ytInitialPlayerResponse = $player;var other = {};</script>"
        val json3 = JSONObject().put("events", JSONArray().put(JSONObject().put("segs", JSONArray().put(JSONObject().put("utf8", "안녕하세요 ")).put(JSONObject().put("utf8", "여러분"))))).toString()
        val transport = FakeTransport(response(200, page, html), response(200, json3, mapOf("content-type" to "application/json")))
        val out = fetcher(transport).fetch("https://youtu.be/abcdefghijk")
        assertEquals("ok", out.getString("status"))
        assertEquals("안녕하세요 여러분", out.getString("body"))
        assertEquals("youtube_captions:ko", out.getString("method"))
        assertEquals("영상 {제목}", out.getString("title"))
        assertTrue(transport.requests[1].url.contains("lang=ko&fmt=json3"))
    }

    @Test
    fun youtubeWithoutCaptionsUsesGeminiVideoInputOnceWithKeyInHeaderOnly() {
        val page = "<meta property=\"og:title\" content=\"자막 없는 영상\"><script>ytInitialPlayerResponse = {\"videoDetails\":{}};</script>"
        val web = FakeTransport(response(200, page, html))
        val gTransport = FakeTransport(geminiOk("전사문입니다"))
        val out = fetcher(web, GeminiClient(gTransport)).fetch("https://www.youtube.com/watch?v=abcdefghijk", key)
        assertEquals("ok", out.getString("status"))
        assertEquals("전사문입니다", out.getString("body"))
        assertTrue(out.getString("method").startsWith("youtube_file_data("))
        val req = gTransport.requests.single()
        assertEquals(key, req.headers["x-goog-api-key"])
        assertFalse(req.url.contains(key))
        assertFalse(out.toString().contains(key))
        val part = JSONObject(req.body!!).getJSONArray("contents").getJSONObject(0).getJSONArray("parts").getJSONObject(1)
        assertEquals("https://www.youtube.com/watch?v=abcdefghijk", part.getJSONObject("file_data").getString("file_uri"))
    }

    @Test
    fun youtubeWithoutCaptionsOrKeyExplainsEachStepAndAsksForPaste() {
        val page = "<script>ytInitialPlayerResponse = {\"videoDetails\":{\"title\":\"t\"}};</script>"
        val out = fetcher(FakeTransport(response(200, page, html))).fetch("https://www.youtube.com/shorts/abcdefghijk")
        assertEquals("no_captions", out.getString("status"))
        assertEquals("자막을 받지 못했습니다 — 유튜브 페이지 O · 자막 트랙 X(자막 트랙 0개) · Gemini 영상 인식 X(Gemini 키 없음). 본문을 붙여 넣어 주세요.", out.getString("note"))
        assertEquals(3, out.getJSONArray("diagnostics").length())
    }

    @Test
    fun captionTrackOnAnotherHostIsIgnored() {
        val player = "{\"captions\":{\"playerCaptionsTracklistRenderer\":{\"captionTracks\":[{\"languageCode\":\"ko\",\"baseUrl\":\"https://evil.example/cap\"}]}}}"
        val transport = FakeTransport(response(200, "<script>ytInitialPlayerResponse = $player;</script>", html))
        val out = fetcher(transport).fetch("https://youtu.be/abcdefghijk")
        assertEquals("no_captions", out.getString("status"))
        assertEquals(1, transport.requests.size)
    }

    @Test
    fun threadsTextIsCollectedAndTruncationFlagged() {
        val page = "<meta property=\"og:description\" content=\"스레드 첫 글입니다 스레드 첫 글입니다\"><script>{\"text\":\"두 번째 문단이 여기 있습니다… 더 보기\"}</script>"
        val out = fetcher(FakeTransport(response(200, page, html))).fetch("https://www.threads.net/@a/post/1")
        assertEquals("threads", out.getString("media"))
        assertTrue(out.getString("body").contains("두 번째 문단"))
        assertFalse(out.getBoolean("complete"))
    }

    @Test
    fun helpersParseIdsAndCaptionFormats() {
        assertEquals("abcdefghijk", MediaFetcher.videoId("https://www.youtube.com/watch?v=abcdefghijk&t=3"))
        assertEquals("abcdefghijk", MediaFetcher.videoId("https://www.youtube.com/live/abcdefghijk"))
        assertEquals("", MediaFetcher.videoId("https://www.youtube.com/"))
        assertTrue(MediaFetcher.isGeekNewsTopic("https://news.hada.io/topic?id=1"))
        assertFalse(MediaFetcher.isGeekNewsTopic("https://news.hada.io/new"))
        assertEquals("하나 & 둘", MediaFetcher.captionText("<transcript><text start=\"0\">하나 &amp;amp;</text><text>둘</text></transcript>"))
    }
}

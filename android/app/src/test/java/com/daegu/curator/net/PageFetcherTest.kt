package com.daegu.curator.net

import com.daegu.curator.UserFacingException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress

class PageFetcherTest {
    private val html = mapOf("content-type" to "text/html; charset=utf-8")

    @Test
    fun fetchesHtmlAndExtractsTitleAndText() {
        val transport = FakeTransport(response(200, "<title>기사</title><p>본문 37곳</p>", html))
        val page = PageFetcher(transport, publicGuard).fetch("https://news.example/a")
        assertEquals("기사", page.title)
        assertEquals("본문 37곳", page.text)
        assertEquals("https://news.example/a", page.finalUrl)
        assertEquals("GET", transport.requests.single().method)
    }

    @Test
    fun followsRedirectsAndChecksEveryHop() {
        val resolved = mutableListOf<String>()
        val guard = UrlGuard { host ->
            resolved += host
            listOf(InetAddress.getByAddress(host, byteArrayOf(93, 184.toByte(), 216.toByte(), 34)))
        }
        val transport = FakeTransport(
            response(301, headers = mapOf("Location" to "/moved")),
            response(302, headers = mapOf("Location" to "https://cdn.example/final")),
            response(200, "본문", mapOf("content-type" to "text/plain")),
        )
        val page = PageFetcher(transport, guard).fetch("https://news.example/a")
        assertEquals("https://cdn.example/final", page.finalUrl)
        assertEquals(listOf("https://news.example/a", "https://news.example/moved", "https://cdn.example/final"), transport.requests.map { it.url })
        assertEquals(listOf("news.example", "news.example", "cdn.example"), resolved)
    }

    @Test
    fun redirectToInternalAddressIsBlockedBeforeRequest() {
        val guard = UrlGuard { host ->
            val ip = if (host == "internal.example") byteArrayOf(10, 0, 0, 1) else byteArrayOf(93, 184.toByte(), 216.toByte(), 34)
            listOf(InetAddress.getByAddress(host, ip))
        }
        val transport = FakeTransport(response(302, headers = mapOf("Location" to "http://internal.example/admin")))
        assertThrows(UserFacingException::class.java) { PageFetcher(transport, guard).fetch("https://news.example/a") }
        assertEquals(1, transport.requests.size)
    }

    @Test
    fun tooManyRedirectsIsAnError() {
        val hops = Array<Any>(5) { response(302, headers = mapOf("Location" to "/r$it")) }
        val err = assertThrows(UserFacingException::class.java) { PageFetcher(FakeTransport(*hops), publicGuard).fetch("https://a.example/") }
        assertTrue(err.message!!.contains("리다이렉트"))
    }

    @Test
    fun httpErrorAsksUserToPasteBody() {
        val err = assertThrows(UserFacingException::class.java) {
            PageFetcher(FakeTransport(response(403, "denied", html)), publicGuard).fetch("https://a.example/")
        }
        assertTrue(err.message!!.contains("HTTP 403"))
        assertTrue(err.message!!.contains("붙여"))
    }

    @Test
    fun unsupportedContentTypeIsRejected() {
        val err = assertThrows(UserFacingException::class.java) {
            PageFetcher(FakeTransport(response(200, "%PDF", mapOf("content-type" to "application/pdf"))), publicGuard).fetch("https://a.example/x.pdf")
        }
        assertTrue(err.message!!.contains("application/pdf"))
    }

    @Test
    fun pageWithoutReadableTextIsRejected() {
        assertThrows(UserFacingException::class.java) {
            PageFetcher(FakeTransport(response(200, "<script>app()</script>", html)), publicGuard).fetch("https://spa.example/")
        }
    }

    @Test
    fun networkFailureBecomesUserFacingError() {
        val err = assertThrows(UserFacingException::class.java) {
            PageFetcher(FakeTransport(java.net.SocketTimeoutException("timeout")), publicGuard).fetch("https://slow.example/")
        }
        assertTrue(err.message!!.contains("SocketTimeoutException"))
    }
}

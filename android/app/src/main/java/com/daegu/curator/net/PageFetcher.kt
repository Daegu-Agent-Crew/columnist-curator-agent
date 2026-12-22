package com.daegu.curator.net

import com.daegu.curator.UserFacingException
import java.net.URL

data class FetchedPage(val finalUrl: String, val title: String, val text: String, val truncated: Boolean)

data class RawPage(val finalUrl: String, val response: HttpResponse)

/** 공개 URL 의 본문을 가져온다. 리다이렉트마다 [UrlGuard] 로 다시 검사한다. 접근 제한은 우회하지 않는다. */
class PageFetcher(
    private val transport: HttpTransport,
    private val guard: UrlGuard = UrlGuard(),
    private val maxHops: Int = 4,
) {
    fun fetch(url: String): FetchedPage {
        val raw = get(url)
        if (raw.response.status >= 400) {
            throw UserFacingException("페이지를 가져오지 못했습니다(HTTP ${raw.response.status}). 본문을 직접 붙여 넣어 주세요.")
        }
        return toPage(raw.finalUrl, raw.response)
    }

    /**
     * 리다이렉트마다 [UrlGuard] 로 다시 검사하며 GET 한다. 4xx·5xx 도 그대로 돌려준다(상태 판단은 호출부).
     * 내부 주소·연결 실패는 [UserFacingException].
     */
    fun get(url: String, headers: Map<String, String> = HEADERS, timeoutMs: Int = 15_000): RawPage {
        var current = url.trim()
        repeat(maxHops) {
            guard.check(current)
            val res = try {
                transport.execute(HttpRequest("GET", current, headers, timeoutMs = timeoutMs))
            } catch (e: Exception) {
                throw UserFacingException("페이지에 연결하지 못했습니다(${e.javaClass.simpleName}). 본문을 직접 붙여 넣어 주세요.")
            }
            val location = res.headers["location"]
            if (res.status in REDIRECTS && !location.isNullOrBlank()) {
                current = URL(URL(current), location).toString()
                return@repeat
            }
            return RawPage(current, res)
        }
        throw UserFacingException("리다이렉트가 너무 많습니다")
    }

    private fun toPage(finalUrl: String, res: HttpResponse): FetchedPage {
        val type = res.headers["content-type"].orEmpty().substringBefore(';').trim().lowercase()
        val page = when {
            type.isEmpty() || type == "text/html" || type == "application/xhtml+xml" -> HtmlText.extract(res.body)
            type.startsWith("text/") -> {
                val text = res.body.trim()
                HtmlText.Extracted("", text.take(HtmlText.MAX_CHARS), text.length > HtmlText.MAX_CHARS)
            }
            else -> throw UserFacingException("지원하지 않는 형식입니다($type). 본문을 직접 붙여 넣어 주세요.")
        }
        if (page.text.isBlank()) {
            throw UserFacingException("읽을 수 있는 본문이 없습니다(스크립트로 그리는 페이지일 수 있음). 본문을 직접 붙여 넣어 주세요.")
        }
        return FetchedPage(finalUrl, page.title, page.text, page.truncated)
    }

    companion object {
        private val REDIRECTS = setOf(301, 302, 303, 307, 308)
        val HEADERS = mapOf(
            "User-Agent" to "Mozilla/5.0 (Android) ColumnistDesk/0.1",
            "Accept" to "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
        )
    }
}

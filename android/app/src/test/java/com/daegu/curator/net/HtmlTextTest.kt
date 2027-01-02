package com.daegu.curator.net

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HtmlTextTest {
    @Test
    fun prefersOpenGraphTitleAndDecodesEntities() {
        val page = HtmlText.extract(
            """<html><head><title>사이트 | 기사</title><meta property="og:title" content="물류 &amp; 자동화"></head><body><p>본문</p></body></html>""",
        )
        assertEquals("물류 & 자동화", page.title)
    }

    @Test
    fun fallsBackToTitleTag() {
        assertEquals("기사 제목", HtmlText.extract("<title> 기사 제목 </title><p>x</p>").title)
    }

    @Test
    fun dropsScriptsStylesAndCommentsAndKeepsParagraphBreaks() {
        val page = HtmlText.extract(
            "<body><script>var k='secret'</script><style>p{}</style><!-- 메모 --><p>첫 문단 &lt;b&gt;</p><p>둘째&nbsp;문단 &#8220;인용&#x201D;</p></body>",
        )
        assertEquals("첫 문단 <b>\n둘째 문단 “인용”", page.text)
        assertFalse(page.text.contains("secret"))
    }

    @Test
    fun usesArticleBodyWhenPresent() {
        val page = HtmlText.extract("<nav>메뉴 홈 로그인</nav><article><h1>제목</h1><p>기사 본문</p></article><footer>저작권</footer>")
        assertEquals("제목\n기사 본문", page.text)
    }

    @Test
    fun capsTextAt120000CharactersAndFlagsTruncation() {
        val page = HtmlText.extract("<p>" + "가".repeat(130_000) + "</p>")
        assertEquals(HtmlText.MAX_CHARS, page.text.length)
        assertTrue(page.truncated)
    }
}

package com.daegu.curator.net

/** HTML 에서 제목과 읽을 수 있는 본문만 뽑는다(외부 라이브러리 없음). */
object HtmlText {
    const val MAX_CHARS = 120_000

    data class Extracted(val title: String, val text: String, val truncated: Boolean)

    private val OPTS = setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)
    private val META_RE = Regex("<meta\\s+[^>]*>", OPTS)
    private val TITLE_RE = Regex("<title[^>]*>(.*?)</title>", OPTS)
    private val DROP_RE = Regex("<(script|style|noscript|svg|template|head|title)\\b[^>]*>.*?</\\1\\s*>", OPTS)
    private val COMMENT_RE = Regex("<!--.*?-->", OPTS)
    private val ARTICLE_RE = Regex("<article\\b[^>]*>(.*?)</article\\s*>", OPTS)
    private val BREAK_RE = Regex("<br\\s*/?>|</(p|div|li|h[1-6]|tr|section|article|blockquote|pre|header|footer|ul|ol|table)\\s*>|<(p|div|li|h[1-6]|tr|blockquote|pre)\\b[^>]*>", OPTS)
    private val TAG_RE = Regex("<[^>]+>")
    private val ENTITY_RE = Regex("&(#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z]+);")
    private val NAMED = mapOf(
        "amp" to "&", "lt" to "<", "gt" to ">", "quot" to "\"", "apos" to "'", "nbsp" to " ",
        "middot" to "·", "hellip" to "…", "mdash" to "—", "ndash" to "–",
        "lsquo" to "‘", "rsquo" to "’", "ldquo" to "“", "rdquo" to "”",
    )

    fun extract(html: String): Extracted {
        val title = ogTitle(html) ?: TITLE_RE.find(html)?.groupValues?.get(1)?.let { clean(it) }.orEmpty()
        var body = COMMENT_RE.replace(html, " ")
        body = DROP_RE.replace(body, " ")
        ARTICLE_RE.findAll(body).map { it.groupValues[1] }.toList().takeIf { it.isNotEmpty() }?.let {
            body = it.joinToString("\n")
        }
        body = BREAK_RE.replace(body, "\n")
        body = decode(TAG_RE.replace(body, " "))
        val text = body.lines()
            .map { it.replace(Regex("[\\s\\u00a0]+"), " ").trim() }
            .filter { it.isNotEmpty() }
            .joinToString("\n")
        return if (text.length > MAX_CHARS) Extracted(title, text.substring(0, MAX_CHARS), true) else Extracted(title, text, false)
    }

    private fun ogTitle(html: String): String? = meta(html, "og:title").ifEmpty { null }

    /** `<meta property|name="key" content="…">` 의 값. 처음 찾은 키를 쓴다(원본 _html_meta). */
    fun meta(html: String, vararg keys: String): String {
        val tags = META_RE.findAll(html).map { it.value }.toList()
        for (key in keys) {
            val nameRe = Regex("(property|name|itemprop)\\s*=\\s*[\"']" + Regex.escape(key) + "[\"']", RegexOption.IGNORE_CASE)
            val tag = tags.firstOrNull { nameRe.containsMatchIn(it) } ?: continue
            val m = Regex("content\\s*=\\s*\"([^\"]*)\"|content\\s*=\\s*'([^']*)'", RegexOption.IGNORE_CASE).find(tag) ?: continue
            val value = clean(m.groupValues[1].ifEmpty { m.groupValues[2] })
            if (value.isNotEmpty()) return value
        }
        return ""
    }

    /** 태그를 지운 짧은 문자열(제목·요약용). */
    fun inline(text: String): String = clean(text)

    internal fun clean(text: String) = decode(TAG_RE.replace(text, " ")).replace(Regex("\\s+"), " ").trim()

    private fun decode(text: String): String = ENTITY_RE.replace(text) { m ->
        val name = m.groupValues[1]
        when {
            name.startsWith("#x") || name.startsWith("#X") -> name.substring(2).toIntOrNull(16)?.let { codePoint(it) }
            name.startsWith("#") -> name.substring(1).toIntOrNull()?.let { codePoint(it) }
            else -> NAMED[name]
        } ?: m.value
    }

    private fun codePoint(cp: Int): String? =
        if (Character.isValidCodePoint(cp) && cp != 0) String(Character.toChars(cp)) else null
}

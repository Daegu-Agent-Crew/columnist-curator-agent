package com.daegu.curator.net

import com.daegu.curator.BlockedUrlException
import com.daegu.curator.UserFacingException
import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.net.URL

/**
 * URL 한 줄 → `{status, media, title, body, method, note, source_url, topic_url, original_url, published_at, diagnostics}`.
 * 원본 mini_app/app.py `_fetch_media` · `_fetch_youtube` · `_fetch_threads` 와 src/ingest/geeknews.py `extract_topic` 이식.
 *
 * - 접근 제한(로그인 벽·403·429·451)은 우회하지 않고 `fetch_blocked` + 붙여넣기 안내로 돌려준다.
 * - YouTube 는 공개 자막 트랙 → (키가 있으면) Gemini 영상 인식 1회 → 붙여넣기 안내 순서. 단계별 성패를 diagnostics 에 남긴다.
 * - GeekNews 토픽은 상세 요약을 읽고, 제목에 걸린 외부 원문 링크 하나만 따라간다(댓글 전체를 긁지 않음).
 * - 모든 요청은 [PageFetcher.get] 을 거쳐 리다이렉트마다 내부 주소를 다시 막는다. 키는 결과에 넣지 않는다.
 */
class MediaFetcher(
    private val pages: PageFetcher,
    private val gemini: GeminiClient? = null,
) {
    fun fetch(url: String, geminiKey: String = ""): JSONObject {
        val target = url.trim()
        val host = runCatching { URI(target).host?.lowercase().orEmpty() }.getOrDefault("")
        return try {
            when {
                isGeekNewsTopic(target) -> geekNews(target)
                host.endsWith("youtu.be") || host.contains("youtube.com") -> youtube(target, geminiKey)
                else -> web(target, mediaOf(host))
            }
        } catch (e: BlockedUrlException) {
            result("fetch_blocked", mediaOf(host)).put("note", "이 주소는 가져올 수 없습니다(${e.message}). 본문을 붙여 넣으면 그대로 분석합니다.")
        } catch (e: UserFacingException) {
            result("fetch_failed", mediaOf(host)).put("note", e.message)
        }
    }

    // ---------------------------------------------------------------- 일반 웹(·GitHub·Threads)
    private fun web(url: String, media: String): JSONObject {
        val raw = pages.get(url, WEB_HEADERS, timeoutMs = 12_000)
        val res = raw.response
        val lowered = res.body.take(20_000).lowercase()
        if (res.status in setOf(401, 403, 429, 451) || LOGIN_MARKERS.any { lowered.contains(it) }) {
            return result("fetch_blocked", media).put("note", "로그인 벽 또는 차단입니다. 본문을 붙여 넣으면 그대로 분석합니다.")
        }
        if (res.status >= 400) return result("fetch_failed", media).put("note", "HTTP ${res.status} — 본문을 붙여 넣어 주세요.")
        val type = res.headers["content-type"].orEmpty().substringBefore(';').trim().lowercase()
        if (type.isNotEmpty() && !type.startsWith("text/") && type != "application/xhtml+xml") {
            return result("fetch_failed", media).put("note", "지원하지 않는 형식입니다($type). 본문을 직접 붙여 넣어 주세요.")
        }
        val html = res.body
        val extracted = if (type.isEmpty() || type.contains("html")) HtmlText.extract(html) else HtmlText.Extracted("", html.trim().take(HtmlText.MAX_CHARS), html.length > HtmlText.MAX_CHARS)
        val title = HtmlText.meta(html, "og:title", "twitter:title").ifEmpty { extracted.title }
        val published = Regex("(\\d{4})-(\\d{2})-(\\d{2})").find(HtmlText.meta(html, "article:published_time", "published_time", "datePublished"))?.value.orEmpty()
        val out = result("ok", media).put("title", title).put("published_at", published).put("source_url", raw.finalUrl)
            .put("method", "${media}_html").put("truncated", extracted.truncated)
        if (media == "threads") {
            val t = threads(html)
            return out.put("body", t.first).put("complete", t.second).put("note", if (t.second) "" else "본문이 '더 보기'로 잘렸습니다. 전체 글은 본문을 붙여 넣어 주세요.")
        }
        var body = extracted.text
        val desc = HtmlText.meta(html, "og:description", "description")
        if (body.length < 200) {
            out.put("note", "본문이 짧습니다(JS 렌더링 가능). 본문을 붙여 넣으면 더 정확합니다.")
            if (desc.length > body.length) body = desc
        }
        if (body.isBlank()) return out.put("status", "fetch_failed").put("note", "읽을 수 있는 본문이 없습니다(스크립트로 그리는 페이지일 수 있음). 본문을 직접 붙여 넣어 주세요.")
        return out.put("body", body)
    }

    private fun threads(html: String): Pair<String, Boolean> {
        val texts = mutableListOf<String>()
        Regex("\"text\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.){20,4000})\"").findAll(html).forEach { m ->
            val value = runCatching { JSONArray("[\"${m.groupValues[1]}\"]").getString(0) }.getOrDefault(m.groupValues[1]).trim()
            if (value.length >= 20 && value !in texts) texts += value
        }
        val desc = HtmlText.meta(html, "og:description", "description")
        if (desc.isNotEmpty() && desc !in texts) texts.add(0, desc)
        val body = texts.joinToString("\n\n")
        val complete = listOf("더 보기", "see more", "…더").none { body.lowercase().contains(it) }
        return body to complete
    }

    // ---------------------------------------------------------------- GeekNews
    private fun geekNews(url: String): JSONObject {
        val raw = pages.get(url, WEB_HEADERS, timeoutMs = 10_000)
        val res = raw.response
        val lowered = res.body.take(20_000).lowercase()
        if (res.status >= 400 || LOGIN_MARKERS.any { lowered.contains(it) }) {
            return result(if (res.status in setOf(401, 403, 429, 451)) "fetch_blocked" else "fetch_failed", "web")
                .put("note", "GeekNews 상세 페이지를 읽지 못했습니다(HTTP ${res.status}). 원문 주소나 본문을 직접 추가해 주세요.")
        }
        val html = res.body
        val title = HtmlText.meta(html, "og:title").ifEmpty { HtmlText.extract(html).title }
        val summary = topicContents(html)
        val out = result(if (summary.isNotEmpty()) "ok" else "fetch_failed", "web").put("title", title).put("body", summary)
            .put("method", "geeknews_summary").put("complete", false).put("topic_url", url).put("source_url", url)
            .put("note", if (summary.isNotEmpty()) "GeekNews 상세 요약입니다. 원문 확보 여부는 별도로 표시합니다." else "GeekNews 상세 본문을 식별하지 못했습니다. 원문 주소나 본문을 직접 추가해 주세요.")
        val origin = headingLinks(html).map { runCatching { URL(URL(url), it).toString() }.getOrDefault("") }
            .firstOrNull { link ->
                val u = runCatching { URI(link) }.getOrNull()
                u != null && (u.scheme == "http" || u.scheme == "https") && u.host != null && u.host.lowercase() != "news.hada.io"
            }.orEmpty()
        out.put("original_url", origin)
        if (origin.isEmpty()) return out
        // 선언된 원문 링크 하나만. 리다이렉트·내부 주소는 PageFetcher 가 매번 검사한다.
        val original = try {
            web(origin, mediaOf(URI(origin).host.lowercase()))
        } catch (e: UserFacingException) {
            return out.put("note", "GeekNews 요약만 확보했습니다. 연결된 원문은 가져오지 못했습니다.")
        }
        if (original.optString("status") == "ok" && original.optString("body").trim().length >= 200) {
            return original.put("method", "geeknews_original").put("topic_url", url).put("original_url", origin)
                .put("source_url", origin).put("topic_title", title).put("topic_summary", summary).put("complete", true)
        }
        return out.put("note", "GeekNews 요약만 확보했습니다. 연결된 원문은 접근이 제한되었거나 본문이 부족합니다.")
    }

    /** class/id 에 topic_contents 가 든 요소의 안쪽 텍스트(같은 태그 중첩을 세어 닫는 위치를 찾는다). */
    private fun topicContents(html: String): String {
        val open = Regex("<([a-zA-Z0-9]+)\\b[^>]*\\b(?:class|id)\\s*=\\s*[\"'][^\"']*\\btopic_contents\\b[^\"']*[\"'][^>]*>", RegexOption.IGNORE_CASE).find(html) ?: return ""
        val tag = open.groupValues[1].lowercase()
        val tagRe = Regex("<(/?)$tag\\b[^>]*>", RegexOption.IGNORE_CASE)
        var depth = 1
        var end = html.length
        for (m in tagRe.findAll(html, open.range.last + 1)) {
            depth += if (m.groupValues[1] == "/") -1 else 1
            if (depth == 0) {
                end = m.range.first
                break
            }
        }
        return HtmlText.extract(html.substring(open.range.last + 1, end)).text
    }

    private fun headingLinks(html: String): List<String> =
        Regex("<h([12])\\b[^>]*>(.*?)</h\\1\\s*>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).findAll(html).flatMap { h ->
            Regex("<a\\b[^>]*href\\s*=\\s*[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE).findAll(h.groupValues[2]).map { it.groupValues[1] }
        }.toList()

    // ---------------------------------------------------------------- YouTube
    private fun youtube(url: String, geminiKey: String): JSONObject {
        val vid = videoId(url)
        val steps = JSONArray()
        if (vid.isEmpty()) {
            return result("fetch_failed", "youtube").put("note", "YouTube 영상 id 를 찾지 못했습니다.")
                .put("diagnostics", steps.put(step("page", false, "영상 id 없음")))
        }
        val watch = "https://www.youtube.com/watch?v=$vid&hl=ko"
        val page = try {
            pages.get(watch, WEB_HEADERS, timeoutMs = 8_000)
        } catch (e: UserFacingException) {
            steps.put(step("page", false, e.message.orEmpty().take(80)))
            return result("fetch_failed", "youtube").put("diagnostics", steps)
                .put("note", "유튜브 페이지를 읽지 못했습니다. 본문을 붙여 넣어 주세요.")
        }
        val html = page.response.body
        val player = playerResponse(html)
        val title = player?.optJSONObject("videoDetails")?.optString("title").orEmpty().ifEmpty { HtmlText.meta(html, "og:title") }
        val tracks = player?.optJSONObject("captions")?.optJSONObject("playerCaptionsTracklistRenderer")?.optJSONArray("captionTracks") ?: JSONArray()
        steps.put(step("page", page.response.status < 400, "HTTP ${page.response.status}"))
        steps.put(step("captions", tracks.length() > 0, "자막 트랙 ${tracks.length()}개"))
        val ordered = (0 until tracks.length()).mapNotNull { tracks.optJSONObject(it) }
            .sortedBy { LANG_ORDER[it.optString("languageCode")] ?: 9 }
        var captionError = ""
        for (track in ordered) {
            val base = track.optString("baseUrl")
            val parsed = runCatching { URI(base) }.getOrNull() ?: continue
            if (parsed.scheme != "https" || parsed.host?.lowercase()?.endsWith("youtube.com") != true) continue
            val cap = try {
                pages.get("$base&fmt=json3", WEB_HEADERS, timeoutMs = 6_000).response
            } catch (e: UserFacingException) {
                captionError = "자막 응답 실패"
                continue
            }
            val text = captionText(cap.body)
            if (text.isNotEmpty()) {
                val lang = track.optString("languageCode")
                steps.put(step("captions", true, "$lang 자막 O"))
                return result("ok", "youtube").put("title", title).put("body", text.take(HtmlText.MAX_CHARS))
                    .put("method", "youtube_captions:$lang").put("source_url", "https://www.youtube.com/watch?v=$vid").put("diagnostics", steps)
            }
            captionError = "자막이 비어 있음"
        }
        if (captionError.isNotEmpty()) steps.put(step("captions", false, captionError))
        // 자막이 없을 때 — 저장된 키가 있으면 Gemini 공식 영상 입력(file_data)으로 1회 인식한다.
        val client = gemini
        if (geminiKey.isNotBlank() && client != null) {
            val got = runCatching { client.videoTranscript(geminiKey, "https://www.youtube.com/watch?v=$vid") }.getOrNull()
            if (got != null && got.text.isNotBlank()) {
                steps.put(step("file_data", true, "모델 ${got.model}"))
                return result("ok", "youtube").put("title", title).put("body", got.text.take(8000))
                    .put("method", "youtube_file_data(${got.model})").put("source_url", "https://www.youtube.com/watch?v=$vid").put("diagnostics", steps)
                    .put("note", "영상 인식으로 생성된 텍스트입니다. 영상 전체를 정확히 전사했는지 확인되지 않았습니다.")
            }
            steps.put(step("file_data", false, "응답 없음(시간 초과·비공개·연령 제한·길이 제한 중 하나)"))
        } else {
            steps.put(step("file_data", false, "Gemini 키 없음"))
        }
        return result("no_captions", "youtube").put("title", title).put("diagnostics", steps)
            .put("note", "자막을 받지 못했습니다 — " + diagNote(steps) + ". 본문을 붙여 넣어 주세요.")
    }

    private fun step(name: String, ok: Boolean, detail: String) = JSONObject().put("step", name).put("ok", ok).put("detail", detail)

    private fun diagNote(steps: JSONArray): String = (0 until steps.length()).map { steps.getJSONObject(it) }.joinToString(" · ") {
        val label = DIAG_LABELS[it.optString("step")] ?: it.optString("step")
        if (it.optBoolean("ok")) "$label O" else "$label X(${it.optString("detail").ifEmpty { "실패" }})"
    }

    private fun result(status: String, media: String) = JSONObject().put("status", status).put("media", media)
        .put("title", "").put("body", "").put("method", "").put("note", "").put("source_url", "")
        .put("topic_url", "").put("original_url", "").put("published_at", "").put("diagnostics", JSONArray())

    companion object {
        private val LOGIN_MARKERS = listOf(
            "로그인이 필요", "로그인 후 이용", "sign in to continue", "log in to continue",
            "login required", "you must be logged in", "please log in", "계속하려면 로그인",
        )
        private val LANG_ORDER = mapOf("ko" to 0, "ko-KR" to 0, "en" to 1, "en-US" to 1)
        private val DIAG_LABELS = mapOf("page" to "유튜브 페이지", "captions" to "자막 트랙", "file_data" to "Gemini 영상 인식")
        private val WEB_HEADERS = mapOf(
            "User-Agent" to "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36 ColumnistDesk/0.2",
            "Accept-Language" to "ko-KR,ko;q=0.9,en;q=0.8",
            "Accept" to "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
        )

        fun mediaOf(host: String): String = when {
            host.endsWith("youtu.be") || host.contains("youtube.com") -> "youtube"
            host.contains("threads.net") || host.contains("threads.com") -> "threads"
            host.contains("github.com") -> "github"
            else -> "web"
        }

        fun isGeekNewsTopic(url: String): Boolean = runCatching { URI(url) }.getOrNull()?.let { it.host == "news.hada.io" && it.path == "/topic" } ?: false

        fun videoId(url: String): String {
            val uri = runCatching { URI(url) }.getOrNull() ?: return ""
            val host = uri.host?.lowercase().orEmpty()
            if (host.endsWith("youtu.be")) return uri.path.orEmpty().trim('/').substringBefore('/').takeIf { Regex("[\\w-]{6,}").matches(it) }.orEmpty()
            Regex("[?&]v=([\\w-]{6,})").find(url)?.let { return it.groupValues[1] }
            return Regex("/(?:embed|shorts|live)/([\\w-]{6,})").find(uri.path.orEmpty())?.groupValues?.get(1).orEmpty()
        }

        /** `ytInitialPlayerResponse = {...}` 의 JSON 을 문자열 안 괄호까지 고려해 잘라 읽는다. */
        fun playerResponse(html: String): JSONObject? {
            for (marker in listOf("ytInitialPlayerResponse = ", "window[\"ytInitialPlayerResponse\"] = ")) {
                val idx = html.indexOf(marker)
                if (idx < 0) continue
                val start = html.indexOf('{', idx)
                if (start < 0) continue
                var depth = 0
                var inString = false
                var escaped = false
                for (i in start until html.length) {
                    val ch = html[i]
                    if (inString) {
                        when {
                            escaped -> escaped = false
                            ch == '\\' -> escaped = true
                            ch == '"' -> inString = false
                        }
                        continue
                    }
                    when (ch) {
                        '"' -> inString = true
                        '{' -> depth++
                        '}' -> {
                            depth--
                            if (depth == 0) return runCatching { JSONObject(html.substring(start, i + 1)) }.getOrNull()
                        }
                    }
                }
            }
            return null
        }

        /** json3(events[].segs[].utf8) 또는 XML(<text>) 자막 → 한 덩어리 텍스트. */
        fun captionText(payload: String): String {
            val body = payload.trim()
            if (body.startsWith("{")) {
                val events = runCatching { JSONObject(body).optJSONArray("events") }.getOrNull()
                if (events != null) {
                    val text = (0 until events.length()).joinToString(" ") { i ->
                        val segs = events.optJSONObject(i)?.optJSONArray("segs") ?: return@joinToString ""
                        (0 until segs.length()).joinToString("") { segs.optJSONObject(it)?.optString("utf8").orEmpty() }
                    }.replace(Regex("\\s+"), " ").trim()
                    if (text.isNotEmpty()) return text
                }
            }
            return Regex("<text[^>]*>(.*?)</text>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).findAll(body)
                .joinToString(" ") { HtmlText.inline(HtmlText.inline(it.groupValues[1])) }.replace(Regex("\\s+"), " ").trim()
        }
    }
}

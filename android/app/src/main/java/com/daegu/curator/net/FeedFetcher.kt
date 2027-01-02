package com.daegu.curator.net

import com.daegu.curator.UserFacingException
import org.json.JSONArray
import org.json.JSONObject
import org.w3c.dom.Element
import org.w3c.dom.Node
import java.io.StringReader
import java.net.URL
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import javax.xml.parsers.DocumentBuilderFactory
import org.xml.sax.InputSource

/**
 * 글감 출처 하나 → `{items:[{id,title,url,summary,published_at}], error}`. 실패해도 예외 대신 error 문구를 돌려준다.
 * 원본 src/ingest/sources.py `fetch_feed` · `parse_feed` · `parse_html_list` · `_github_feed` 이식.
 * type: rss | atom (피드) · web (목록 페이지의 링크 제목) · github (저장소 이슈·PR, 공개 API·인증 없음).
 */
class FeedFetcher(private val pages: PageFetcher) {
    fun fetch(source: JSONObject): JSONObject {
        val limit = source.optInt("limit", 5).coerceIn(1, 20)
        val url = source.optString("url")
        val type = source.optString("type", "rss").lowercase()
        return try {
            if (type == "github") return github(url)
            val raw = pages.get(url, FEED_HEADERS, timeoutMs = 12_000)
            if (raw.response.status >= 400) return error("피드를 가져오지 못했습니다(HTTP ${raw.response.status}).")
            val text = raw.response.body
            var items = parseFeed(text, raw.finalUrl, limit)
            if (items.length() == 0) items = parseHtmlList(text, raw.finalUrl, limit)
            if (items.length() == 0) error("피드에서 항목을 찾지 못했습니다(형식 확인 필요).") else JSONObject().put("items", items).put("error", "")
        } catch (e: UserFacingException) {
            error("피드를 가져오지 못했습니다(${e.message}).")
        }
    }

    private fun github(url: String): JSONObject {
        val m = Regex("github\\.com/([\\w.-]+)/([\\w.-]+)").find(url) ?: return error("GitHub 출처 주소에서 owner/repo 를 찾지 못했습니다.")
        val api = "https://api.github.com/repos/${m.groupValues[1]}/${m.groupValues[2].removeSuffix(".git")}/issues?state=all&per_page=20"
        val res = pages.get(api, mapOf("Accept" to "application/vnd.github+json", "User-Agent" to "ColumnistDesk"), timeoutMs = 12_000).response
        if (res.status >= 400) return error("GitHub API 실패(HTTP ${res.status}). 잠시 뒤 다시 시도하세요.")
        val rows = runCatching { JSONArray(res.body) }.getOrNull() ?: return error("GitHub 응답을 해석하지 못했습니다.")
        val items = JSONArray()
        for (i in 0 until rows.length()) {
            val row = rows.optJSONObject(i) ?: continue
            items.put(item(row.opt("id")?.toString().orEmpty().ifEmpty { row.optString("html_url") }, row.optString("title"), row.optString("html_url"), row.optString("body").take(2000), row.optString("created_at").take(10)))
        }
        return JSONObject().put("items", items).put("error", "")
    }

    private fun error(message: String) = JSONObject().put("items", JSONArray()).put("error", message)

    companion object {
        private val FEED_HEADERS = mapOf(
            "User-Agent" to "Mozilla/5.0 (Android) ColumnistDesk/0.2",
            "Accept" to "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/html;q=0.8",
        )

        private fun item(id: String, title: String, url: String, summary: String, published: String) =
            JSONObject().put("id", id).put("title", title).put("url", url).put("summary", summary).put("published_at", published)

        /** RSS 2.0 / Atom → 항목 목록. 형식이 아니면 빈 목록. 외부 엔티티·DTD 는 읽지 않는다. */
        fun parseFeed(xml: String, baseUrl: String, limit: Int): JSONArray {
            val out = JSONArray()
            var text = xml.trim().removePrefix("﻿")
            if (text.isEmpty() || text.contains("<!ENTITY", ignoreCase = true)) return out
            text = text.replace(Regex("<!DOCTYPE[^>\\[]*>", RegexOption.IGNORE_CASE), "")
            if (text.contains("<!DOCTYPE", ignoreCase = true)) return out
            val doc = try {
                val factory = DocumentBuilderFactory.newInstance()
                factory.isNamespaceAware = true
                for (feature in listOf("http://apache.org/xml/features/disallow-doctype-decl", "http://xml.org/sax/features/external-general-entities", "http://xml.org/sax/features/external-parameter-entities")) {
                    runCatching { factory.setFeature(feature, feature.endsWith("doctype-decl")) }
                }
                runCatching { factory.isExpandEntityReferences = false }
                val builder = factory.newDocumentBuilder()
                builder.setErrorHandler(object : org.xml.sax.ErrorHandler {
                    override fun warning(e: org.xml.sax.SAXParseException) = Unit
                    override fun error(e: org.xml.sax.SAXParseException) = throw e
                    override fun fatalError(e: org.xml.sax.SAXParseException) = throw e
                })
                builder.parse(InputSource(StringReader(text)))
            } catch (e: Exception) {
                return out
            }
            val seen = mutableSetOf<String>()
            val all = doc.getElementsByTagName("*")
            for (i in 0 until all.length) {
                val el = all.item(i) as? Element ?: continue
                if (localName(el) !in setOf("item", "entry")) continue
                val title = childText(el, "title")
                var link = linkOf(el)
                if (link.isNotEmpty()) link = runCatching { URL(URL(baseUrl), link).toString() }.getOrDefault(link)
                if (title.isEmpty() && link.isEmpty()) continue
                val key = link.ifEmpty { title }
                if (!seen.add(key)) continue
                val id = childText(el, "guid").ifEmpty { childText(el, "id") }.ifEmpty { key }
                out.put(item(id, title, link, summaryOf(el), dateOf(el)))
                if (out.length() >= limit) break
            }
            return out
        }

        /** 목록 페이지 → 같은 사이트 안의 링크 제목(12자 이상). */
        fun parseHtmlList(html: String, baseUrl: String, limit: Int): JSONArray {
            val out = JSONArray()
            val host = runCatching { URL(baseUrl).host }.getOrDefault("")
            val seen = mutableSetOf<String>()
            for (m in Regex("<a\\s[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).findAll(html)) {
                val title = HtmlText.inline(m.groupValues[2])
                if (title.length < 12) continue
                val url = runCatching { URL(URL(baseUrl), m.groupValues[1].trim()).toString() }.getOrNull() ?: continue
                if (!url.startsWith("http")) continue
                val linkHost = runCatching { URL(url).host }.getOrDefault("")
                if (host.isNotEmpty() && linkHost.isNotEmpty() && linkHost != host) continue
                if (!seen.add(url)) continue
                out.put(item(url, title, url, "", ""))
                if (out.length() >= limit) break
            }
            return out
        }

        private fun localName(n: Node) = (n.localName ?: n.nodeName).substringAfter(':')

        private fun children(el: Element) = (0 until el.childNodes.length).mapNotNull { el.childNodes.item(it) as? Element }

        private fun textOf(el: Element?) = el?.textContent.orEmpty().replace(Regex("\\s+"), " ").trim()

        private fun childText(el: Element, name: String) = textOf(children(el).firstOrNull { localName(it) == name })

        private fun linkOf(el: Element): String {
            var fallback = ""
            for (child in children(el).filter { localName(it) == "link" }) {
                val href = child.getAttribute("href").trim()
                val rel = child.getAttribute("rel").trim().ifEmpty { "alternate" }
                if (href.isNotEmpty() && rel == "alternate") return href
                if (href.isNotEmpty() && fallback.isEmpty()) fallback = href
                val text = child.textContent.orEmpty().trim()
                if (text.startsWith("http")) return text
                // 원본은 상대 경로 텍스트 링크를 버린다. 여기서는 피드 주소 기준으로 풀어 쓴다.
                if (href.isEmpty() && text.startsWith("/") && fallback.isEmpty()) fallback = text
            }
            return fallback
        }

        private fun summaryOf(el: Element): String {
            for (child in children(el)) {
                if (localName(child) !in setOf("description", "summary", "content", "encoded")) continue
                val text = textOf(child)
                if (text.isNotEmpty()) return if (text.contains('<')) HtmlText.extract(text).text.replace('\n', ' ') else text
            }
            return ""
        }

        private fun dateOf(el: Element): String {
            for (child in children(el)) {
                if (localName(child) !in setOf("pubDate", "published", "updated", "date", "created")) continue
                val raw = textOf(child)
                if (raw.isEmpty()) continue
                Regex("(\\d{4})-(\\d{2})-(\\d{2})").find(raw)?.let { return it.value }
                runCatching { return ZonedDateTime.parse(raw, DateTimeFormatter.RFC_1123_DATE_TIME).toLocalDate().toString() }
            }
            return ""
        }
    }
}

package com.daegu.curator.net

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.Charset

data class HttpRequest(
    val method: String,
    val url: String,
    val headers: Map<String, String> = emptyMap(),
    val body: String? = null,
    val timeoutMs: Int = 20_000,
)

/** 헤더 이름은 소문자로 둔다. */
data class HttpResponse(val status: Int, val headers: Map<String, String>, val body: String)

fun interface HttpTransport {
    @Throws(IOException::class)
    fun execute(request: HttpRequest): HttpResponse
}

/** 리다이렉트를 따라가지 않는 기본 전송(리다이렉트 검증은 호출부 책임). 응답 본문은 최대 [maxBytes]. */
class UrlConnectionTransport(private val maxBytes: Int = 4 * 1024 * 1024) : HttpTransport {
    override fun execute(request: HttpRequest): HttpResponse {
        val conn = URL(request.url).openConnection() as HttpURLConnection
        try {
            conn.instanceFollowRedirects = false
            conn.requestMethod = request.method
            conn.connectTimeout = request.timeoutMs
            conn.readTimeout = request.timeoutMs
            request.headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
            if (request.body != null) {
                conn.doOutput = true
                conn.outputStream.use { it.write(request.body.toByteArray(Charsets.UTF_8)) }
            }
            val status = conn.responseCode
            val headers = conn.headerFields.orEmpty()
                .filterKeys { it != null }
                .mapKeys { it.key.lowercase() }
                .mapValues { it.value.lastOrNull().orEmpty() }
            val stream = if (status >= 400) conn.errorStream else conn.inputStream
            val bytes = stream?.use { input ->
                val out = ByteArrayOutputStream()
                val buf = ByteArray(16 * 1024)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0 || out.size() >= maxBytes) break
                    out.write(buf, 0, minOf(n, maxBytes - out.size()))
                }
                out.toByteArray()
            } ?: ByteArray(0)
            return HttpResponse(status, headers, String(bytes, charsetOf(headers["content-type"])))
        } finally {
            conn.disconnect()
        }
    }

    private fun charsetOf(contentType: String?): Charset {
        val name = contentType?.split(';')?.map { it.trim() }
            ?.firstOrNull { it.startsWith("charset=", ignoreCase = true) }
            ?.substringAfter('=')?.trim('"', ' ')
        return runCatching { Charset.forName(name ?: "UTF-8") }.getOrDefault(Charsets.UTF_8)
    }
}

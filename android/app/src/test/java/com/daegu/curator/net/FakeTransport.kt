package com.daegu.curator.net

import java.net.InetAddress

/** 테스트 전용: 요청을 기록하고 미리 정한 응답(또는 예외)을 차례로 돌려준다. */
class FakeTransport(vararg responses: Any) : HttpTransport {
    private val queue = ArrayDeque(responses.toList())
    val requests = mutableListOf<HttpRequest>()

    override fun execute(request: HttpRequest): HttpResponse {
        requests += request
        val next = queue.removeFirstOrNull() ?: error("예상하지 못한 요청: ${request.method} ${request.url}")
        if (next is Exception) throw next
        return next as HttpResponse
    }
}

fun response(status: Int, body: String = "", headers: Map<String, String> = emptyMap()) =
    HttpResponse(status, headers.mapKeys { it.key.lowercase() }, body)

val publicGuard = UrlGuard { host -> listOf(InetAddress.getByAddress(host, byteArrayOf(93, 184.toByte(), 216.toByte(), 34))) }

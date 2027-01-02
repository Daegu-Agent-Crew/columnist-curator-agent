package com.daegu.curator.net

import com.daegu.curator.BlockedUrlException
import com.daegu.curator.UserFacingException
import java.net.Inet4Address
import java.net.Inet6Address
import java.net.InetAddress
import java.net.URI
import java.net.URL

/**
 * 공개 인터넷 주소만 허용한다(mini_app/app.py validate_public_url 과 같은 정책).
 * 한계: 검사 후 실제 연결 때 DNS 를 다시 풀기 때문에 DNS 리바인딩까지 막지는 못한다.
 */
class UrlGuard(private val resolve: (String) -> List<InetAddress> = { InetAddress.getAllByName(it).toList() }) {
    fun check(raw: String): URL {
        val uri = runCatching { URI(raw.trim()) }.getOrNull() ?: throw UserFacingException("URL 을 해석할 수 없습니다")
        val scheme = uri.scheme?.lowercase().orEmpty()
        if (scheme != "http" && scheme != "https") {
            throw BlockedUrlException("허용되지 않는 URL 스킴입니다(${scheme.ifEmpty { "없음" }}, http/https 만 허용)")
        }
        val host = uri.host?.lowercase()?.trimEnd('.').orEmpty()
        if (host.isEmpty()) throw BlockedUrlException("URL 에 호스트가 없습니다")
        if (host == "localhost" || host.endsWith(".localhost")) throw BlockedUrlException("내부 주소는 가져올 수 없습니다(localhost)")
        val addresses = try {
            resolve(host.trim('[', ']'))
        } catch (e: Exception) {
            throw UserFacingException("호스트를 확인하지 못했습니다(${e.javaClass.simpleName})")
        }
        if (addresses.isEmpty()) throw UserFacingException("호스트 주소를 찾지 못했습니다")
        addresses.firstOrNull { !isPublic(it) }?.let {
            throw BlockedUrlException("내부·사설 주소는 가져올 수 없습니다(${it.hostAddress})")
        }
        return uri.toURL()
    }

    companion object {
        fun isPublic(addr: InetAddress): Boolean {
            if (addr.isAnyLocalAddress || addr.isLoopbackAddress || addr.isLinkLocalAddress ||
                addr.isSiteLocalAddress || addr.isMulticastAddress
            ) return false
            val b = addr.address.map { it.toInt() and 0xff }
            return when (addr) {
                is Inet4Address -> !(
                    b[0] == 0 || // 0.0.0.0/8
                        (b[0] == 100 && b[1] in 64..127) || // CGNAT
                        (b[0] == 192 && b[1] == 0 && b[2] == 0) ||
                        (b[0] == 198 && b[1] in 18..19) ||
                        b[0] >= 240
                    )
                is Inet6Address -> (b[0] and 0xfe) != 0xfc // fc00::/7 고유 로컬
                else -> false
            }
        }
    }
}

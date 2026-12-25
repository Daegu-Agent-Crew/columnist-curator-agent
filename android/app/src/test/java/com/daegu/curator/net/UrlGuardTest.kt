package com.daegu.curator.net

import com.daegu.curator.UserFacingException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress

class UrlGuardTest {
    private fun guardResolving(vararg ips: String) = UrlGuard { host ->
        ips.map { InetAddress.getByAddress(host, InetAddress.getByName(it).address) }
    }

    @Test
    fun acceptsHttpsUrlResolvingToPublicAddress() {
        val url = guardResolving("93.184.216.34").check("https://example.com/a?b=1")
        assertEquals("example.com", url.host)
    }

    @Test
    fun rejectsNonHttpSchemes() {
        val err = assertThrows(UserFacingException::class.java) { guardResolving("93.184.216.34").check("file:///etc/hosts") }
        assertTrue(err.message!!.contains("http/https"))
    }

    @Test
    fun rejectsLocalhostNameWithoutResolving() {
        val guard = UrlGuard { error("localhost 는 이름만으로 거절해야 한다") }
        assertThrows(UserFacingException::class.java) { guard.check("http://localhost:8080/") }
        assertThrows(UserFacingException::class.java) { guard.check("http://api.localhost/") }
    }

    @Test
    fun rejectsHostsResolvingToPrivateOrLoopbackAddresses() {
        for (ip in listOf("127.0.0.1", "10.1.2.3", "192.168.0.7", "172.16.5.5", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1", "fd00::1", "fe80::1")) {
            assertThrows("$ip 는 내부 주소", UserFacingException::class.java) { guardResolving(ip).check("https://evil.example/") }
        }
    }

    @Test
    fun rejectsWhenAnyResolvedAddressIsPrivate() {
        assertThrows(UserFacingException::class.java) { guardResolving("93.184.216.34", "10.0.0.1").check("https://mixed.example/") }
    }

    @Test
    fun unresolvableHostIsUserFacingError() {
        val guard = UrlGuard { throw java.net.UnknownHostException(it) }
        val err = assertThrows(UserFacingException::class.java) { guard.check("https://nope.invalid/") }
        assertTrue(err.message!!.contains("호스트"))
    }
}

package com.daegu.curator.bridge

import com.daegu.curator.UserFacingException
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BridgeRouterTest {
    private val router = BridgeRouter(
        mapOf<String, Handler>(
            "echo" to { args: JSONObject -> args.getString("text") },
            "list" to { _: JSONObject -> JSONArray().put(1).put(2) },
            "nothing" to { _: JSONObject -> null },
            "user" to { _: JSONObject -> throw UserFacingException("키를 먼저 저장해 주세요") },
            "crash" to { _: JSONObject -> throw IllegalStateException("token=github_pat_SECRET") },
        ),
    )

    private fun call(method: String, args: String = "{}") = JSONObject(router.handle(method, args))

    @Test
    fun wrapsResultInOkEnvelope() {
        val out = call("echo", "{\"text\":\"안녕\"}")
        assertTrue(out.getBoolean("ok"))
        assertEquals("안녕", out.getString("data"))
        assertEquals(2, call("list").getJSONArray("data").length())
        assertTrue(call("nothing").isNull("data"))
    }

    @Test
    fun userFacingErrorsKeepTheirMessage() {
        val out = call("user")
        assertFalse(out.getBoolean("ok"))
        assertEquals("키를 먼저 저장해 주세요", out.getString("error"))
    }

    @Test
    fun unexpectedErrorsHideTheirMessage() {
        val out = call("crash")
        assertFalse(out.getBoolean("ok"))
        assertFalse(out.getString("error").contains("SECRET"))
        assertTrue(out.getString("error").contains("IllegalStateException"))
    }

    @Test
    fun unknownMethodAndBadJsonAreErrors() {
        assertFalse(call("drop.tables").getBoolean("ok"))
        assertFalse(call("echo", "{not json").getBoolean("ok"))
    }
}

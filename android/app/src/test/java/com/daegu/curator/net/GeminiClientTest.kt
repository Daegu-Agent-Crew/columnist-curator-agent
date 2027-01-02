package com.daegu.curator.net

import com.daegu.curator.UserFacingException
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class GeminiClientTest {
    private val key = "AIzaTEST-SECRET-KEY"

    private fun ok(text: String) = response(
        200,
        JSONObject().put("candidates", org.json.JSONArray().put(JSONObject().put("content", JSONObject().put("parts", org.json.JSONArray().put(JSONObject().put("text", text)))))).toString(),
    )

    @Test
    fun sendsKeyOnlyInHeaderAndRequestsJsonWhenAsked() {
        val transport = FakeTransport(ok("{\"a\":1}"))
        val result = GeminiClient(transport).generate(key, "프롬프트 본문", json = true)
        assertEquals("{\"a\":1}", result.text)
        assertEquals("gemini-3.1-flash-lite", result.model)
        val req = transport.requests.single()
        assertEquals("POST", req.method)
        assertEquals(key, req.headers["x-goog-api-key"])
        assertFalse(req.url.contains(key))
        val body = JSONObject(req.body!!)
        assertEquals("프롬프트 본문", body.getJSONArray("contents").getJSONObject(0).getJSONArray("parts").getJSONObject(0).getString("text"))
        assertEquals("application/json", body.getJSONObject("generationConfig").getString("responseMimeType"))
    }

    @Test
    fun plainTextModeOmitsJsonMimeType() {
        val transport = FakeTransport(ok("초안"))
        GeminiClient(transport).generate(key, "p", json = false)
        assertFalse(JSONObject(transport.requests.single().body!!).getJSONObject("generationConfig").has("responseMimeType"))
    }

    @Test
    fun fallsBackToNextModelOnRateLimitServerErrorAndTimeout() {
        val transport = FakeTransport(response(429), java.net.SocketTimeoutException(), ok("세 번째"))
        val result = GeminiClient(transport, listOf("m1", "m2", "m3")).generate(key, "p", json = false)
        assertEquals("m3", result.model)
        assertEquals(listOf("m1", "m2", "m3"), transport.requests.map { it.url.substringAfter("models/").substringBefore(":") })
    }

    @Test
    fun emptyCandidateTriesNextModel() {
        val transport = FakeTransport(response(200, "{\"candidates\":[{\"finishReason\":\"SAFETY\"}]}"), ok("ok"))
        assertEquals("m2", GeminiClient(transport, listOf("m1", "m2")).generate(key, "p", json = false).model)
    }

    @Test
    fun rejectedKeyStopsImmediatelyWithoutLeakingKeyOrBody() {
        val transport = FakeTransport(response(400, "{\"error\":{\"message\":\"API key not valid: $key\"}}"))
        val err = assertThrows(UserFacingException::class.java) { GeminiClient(transport, listOf("m1", "m2")).generate(key, "p", json = false) }
        assertEquals(1, transport.requests.size)
        assertTrue(err.message!!.contains("HTTP 400"))
        assertFalse(err.message!!.contains(key))
        assertFalse(err.message!!.contains("not valid"))
    }

    @Test
    fun allModelsFailingSummarisesAttemptsWithoutKey() {
        val transport = FakeTransport(response(503), response(429))
        val err = assertThrows(UserFacingException::class.java) { GeminiClient(transport, listOf("m1", "m2")).generate(key, "p", json = false) }
        assertTrue(err.message!!.contains("m1=HTTP503"))
        assertTrue(err.message!!.contains("m2=HTTP429"))
        assertFalse(err.message!!.contains(key))
    }

    @Test
    fun blankKeyAsksUserToSaveOne() {
        val err = assertThrows(UserFacingException::class.java) { GeminiClient(FakeTransport()).generate("  ", "p", json = false) }
        assertTrue(err.message!!.contains("Gemini 키"))
    }
}

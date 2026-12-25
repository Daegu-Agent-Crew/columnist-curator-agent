package com.daegu.curator

import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** 실제 AppServices 브리지 표를 거쳐 새 메서드(문서·수집·내보내기)를 부른다. 외부 네트워크에는 나가지 않는다. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AppServicesTest {
    private lateinit var services: AppServices

    @Before
    fun open() {
        services = AppServices(RuntimeEnvironment.getApplication())
    }

    @After
    fun close() = services.store.close()

    private fun call(method: String, args: JSONObject = JSONObject()) = JSONObject(services.router.handle(method, args.toString()))

    @Test
    fun docsRoundTripWithVersionConflict() {
        val first = call("docs.put", JSONObject().put("key", "enrichment:M-1").put("doc", JSONObject().put("messages", org.json.JSONArray())).put("expectVersion", 0))
        assertTrue(first.getBoolean("ok"))
        assertEquals(1, call("docs.get", JSONObject().put("key", "enrichment:M-1")).getJSONObject("data").getInt("version"))
        val stale = call("docs.put", JSONObject().put("key", "enrichment:M-1").put("doc", JSONObject()).put("expectVersion", 0))
        assertFalse(stale.getBoolean("ok"))
        assertTrue(stale.getString("error").contains("자료 상태가 바뀌었습니다"))
        assertFalse(call("docs.put", JSONObject().put("key", "secret:x").put("doc", JSONObject())).getBoolean("ok"))
    }

    @Test
    fun mediaFetchOfInternalAddressIsBlockedWithoutNetworkAndWithoutThrowing() {
        val out = call("fetch.media", JSONObject().put("url", "http://127.0.0.1/admin"))
        assertTrue(out.getBoolean("ok"))
        assertEquals("fetch_blocked", out.getJSONObject("data").getString("status"))
        val feed = call("sources.fetch", JSONObject().put("source", JSONObject().put("type", "rss").put("url", "http://localhost/feed")))
        assertTrue(feed.getJSONObject("data").getString("error").contains("피드를 가져오지 못했습니다"))
    }

    @Test
    fun staleMaterialSaveThroughBridgeIsRefused() {
        val saved = call("materials.save", JSONObject().put("material", JSONObject().put("title", "t"))).getJSONObject("data")
        call("materials.save", JSONObject().put("material", JSONObject(saved.toString()).put("status", "held")))
        val stale = call("materials.save", JSONObject().put("material", saved).put("expectUpdatedAt", saved.getString("updated_at")))
        assertFalse(stale.getBoolean("ok"))
    }

    @Test
    fun shareAndBackupNeverCarrySecrets() {
        call("secrets.set", JSONObject().put("name", "gemini").put("value", "AIzaSECRET-1234"))
        call("docs.put", JSONObject().put("key", "run:J-1").put("doc", JSONObject().put("status", "completed")))
        val backup = call("backup.export").getString("data")
        assertFalse(backup.contains("AIzaSECRET"))
        assertTrue(backup.contains("run:J-1"))
        assertTrue(call("share.text", JSONObject().put("title", "run.json").put("text", "{}")).getBoolean("ok"))
        assertTrue(call("secrets.status").getJSONObject("data").getBoolean("gemini"))
    }
}

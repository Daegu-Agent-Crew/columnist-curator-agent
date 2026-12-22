package com.daegu.curator.data

import com.daegu.curator.UserFacingException
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class SqliteStoreTest {
    private lateinit var store: SqliteStore

    @Before
    fun open() {
        store = SqliteStore(RuntimeEnvironment.getApplication(), dbName = null) // 메모리 DB
    }

    @After
    fun close() = store.close()

    @Test
    fun savedMaterialGetsIdAndRoundTrips() {
        val saved = store.saveMaterial(JSONObject().put("title", "야간 분류").put("body", "본문").put("status", "new"))
        val id = saved.getString("id")
        assertTrue(id.startsWith("M-"))
        val loaded = store.getMaterial(id)!!
        assertEquals("야간 분류", loaded.getString("title"))
        assertTrue(loaded.has("created_at"))
    }

    @Test
    fun updatingMaterialKeepsCreatedAt() {
        val first = store.saveMaterial(JSONObject().put("title", "a"))
        val updated = store.saveMaterial(JSONObject(first.toString()).put("status", "analyzed"))
        assertEquals(first.getString("created_at"), updated.getString("created_at"))
        assertEquals("analyzed", store.getMaterial(first.getString("id"))!!.getString("status"))
        assertEquals(1, store.listMaterials().size)
    }

    @Test
    fun materialsAreListedNewestFirst() {
        val a = store.saveMaterial(JSONObject().put("title", "먼저"))
        val b = store.saveMaterial(JSONObject().put("title", "나중"))
        assertEquals(listOf(b.getString("id"), a.getString("id")), store.listMaterials().map { it.getString("id") })
    }

    @Test
    fun draftRevisionsAreAppendOnlyAndContentFollowsLatest() {
        val draft = store.createDraft("M-1", "제목", "현장 증언", "첫 본문", "메모")
        val id = draft.getString("draft_id")
        store.addRevision(id, "revise", "둘째 본문", "짧게")
        val restored = store.addRevision(id, "restore", "첫 본문", "1번 복원")
        val revisions = restored.getJSONArray("revisions")
        assertEquals(3, revisions.length())
        assertEquals(listOf("draft", "revise", "restore"), (0 until 3).map { revisions.getJSONObject(it).getString("kind") })
        assertEquals("첫 본문", restored.getString("content"))
        assertEquals(revisions.getJSONObject(2).getString("rev_id"), restored.getString("revision_id"))
    }

    @Test
    fun addingRevisionToUnknownDraftFails() {
        assertThrows(UserFacingException::class.java) { store.addRevision("D-missing", "revise", "x", "") }
    }

    @Test
    fun publicationIsFoundByFingerprintAndListedWithSearch() {
        store.savePublication(JSONObject().put("fingerprint", "fp1").put("title", "물류 자동화").put("draft_id", "D-1").put("published_at", "2026-12-22T10:00:00+09:00"))
        store.savePublication(JSONObject().put("fingerprint", "fp2").put("title", "다른 글").put("draft_id", "D-2").put("published_at", "2026-12-22T11:00:00+09:00"))
        assertNotNull(store.findPublication("fp1"))
        assertNull(store.findPublication("nope"))
        assertEquals(listOf("fp2", "fp1"), store.listPublications("", 20).map { it.getString("fingerprint") })
        assertEquals(listOf("fp1"), store.listPublications("물류", 20).map { it.getString("fingerprint") })
        assertTrue(store.draftPublication("D-1")!!.getString("fingerprint") == "fp1")
    }

    @Test
    fun settingsNeverPersistSecretLookingKeys() {
        store.saveSettings(JSONObject().put("audience", "독자").put("geminiKey", "AIza-x").put("github_pat", "p").put("apiToken", "t"))
        val settings = store.getSettings()
        assertEquals("독자", settings.getString("audience"))
        assertFalse(settings.has("geminiKey"))
        assertFalse(settings.has("github_pat"))
        assertFalse(settings.has("apiToken"))
    }

    @Test
    fun exportContainsWorkButNoSecrets() {
        store.saveMaterial(JSONObject().put("title", "t"))
        store.createDraft("M-1", "d", "", "본문", "")
        val dump = store.exportAll()
        assertEquals(1, dump.getJSONArray("materials").length())
        assertEquals(1, dump.getJSONArray("drafts").getJSONObject(0).getJSONArray("revisions").length())
        assertTrue(dump.has("settings"))
    }
}

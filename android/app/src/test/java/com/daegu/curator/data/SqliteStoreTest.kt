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

    private fun refs(vararg quotes: String) =
        JSONObject().put("title", "원문").put("url", "https://news.example/a").put("quotes", org.json.JSONArray(quotes.toList()))

    @Test
    fun draftDisplayDefaultsOffAndReferencesFollowTheLatestVersion() {
        val draft = store.createDraft("M-1", "제목", "", "첫 본문", "", refs("가"))
        assertEquals(false, draft.getJSONObject("display").getBoolean("source"))
        assertEquals(false, draft.getJSONObject("display").getBoolean("quotes"))
        assertEquals("가", draft.getJSONObject("references").getJSONArray("quotes").getString(0))
        val id = draft.getString("draft_id")
        val revised = store.addRevision(id, "revise", "둘째", "", refs("나"))
        assertEquals("나", revised.getJSONObject("references").getJSONArray("quotes").getString(0))
        assertEquals("가", revised.getJSONArray("revisions").getJSONObject(0).getJSONObject("references").getJSONArray("quotes").getString(0))
    }

    @Test
    fun draftWithoutSavedReferencesReportsNull() {
        val draft = store.createDraft("M-1", "제목", "", "본문", "")
        assertTrue(draft.isNull("references"))
        assertFalse(draft.getJSONArray("revisions").getJSONObject(0).has("references"))
    }

    @Test
    fun revisingFreezesLegacyLatestVersionOnlyWhenAsked() {
        val id = store.createDraft("M-1", "제목", "", "본문", "").getString("draft_id")
        store.addRevision(id, "restore", "본문", "", refs("가"))
        var revs = store.getDraft(id)!!.getJSONArray("revisions")
        assertFalse(revs.getJSONObject(0).has("references"))
        val id2 = store.createDraft("M-1", "제목", "", "본문", "").getString("draft_id")
        store.addRevision(id2, "revise", "둘째", "", refs("나"), freezeLatest = true)
        revs = store.getDraft(id2)!!.getJSONArray("revisions")
        assertEquals("나", revs.getJSONObject(0).getJSONObject("references").getJSONArray("quotes").getString(0))
    }

    @Test
    fun displayTogglesPersistPerDraft() {
        val id = store.createDraft("M-1", "제목", "", "본문", "", refs("가")).getString("draft_id")
        val other = store.createDraft("M-1", "제목", "", "본문", "", refs("가")).getString("draft_id")
        val saved = store.setDraftDisplay(id, JSONObject().put("source", true).put("quotes", false), null)
        assertEquals(true, saved.getJSONObject("display").getBoolean("source"))
        assertEquals(true, store.getDraft(id)!!.getJSONObject("display").getBoolean("source"))
        assertEquals(false, store.getDraft(other)!!.getJSONObject("display").getBoolean("source"))
    }

    @Test
    fun displayRequiresBooleansAndAnExistingDraft() {
        val id = store.createDraft("M-1", "제목", "", "본문", "").getString("draft_id")
        val e = assertThrows(UserFacingException::class.java) { store.setDraftDisplay(id, JSONObject().put("source", "yes").put("quotes", false), null) }
        assertEquals("출처·인용 표시 여부를 선택해 주세요.", e.message)
        val missing = assertThrows(UserFacingException::class.java) { store.setDraftDisplay("D-missing", JSONObject().put("source", true).put("quotes", true), null) }
        assertEquals("초안을 찾지 못했습니다.", missing.message)
    }

    @Test
    fun displayFreezesLegacyReferencesOnFirstUseButNeverOverwrites() {
        val legacy = store.createDraft("M-1", "제목", "", "본문", "").getString("draft_id")
        val frozen = store.setDraftDisplay(legacy, JSONObject().put("source", true).put("quotes", false), refs("가"))
        assertEquals("가", frozen.getJSONObject("references").getJSONArray("quotes").getString(0))
        val again = store.setDraftDisplay(legacy, JSONObject().put("source", false).put("quotes", true), refs("다른"))
        assertEquals("가", again.getJSONObject("references").getJSONArray("quotes").getString(0))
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
    fun publicationSearchCoversPublishedBodySummary() {
        store.savePublication(JSONObject().put("fingerprint", "fp1").put("title", "Night Post").put("summary", "야간 분류 자동화 사례").put("published_at", "2026-12-22T10:00:00+09:00"))
        store.savePublication(JSONObject().put("fingerprint", "fp2").put("title", "예전 글").put("published_at", "2026-12-22T11:00:00+09:00"))
        assertEquals(listOf("fp1"), store.listPublications("분류 자동화", 20).map { it.getString("fingerprint") })
        assertEquals(listOf("fp1"), store.listPublications("night", 20).map { it.getString("fingerprint") })
        assertEquals(listOf("fp2"), store.listPublications("예전", 20).map { it.getString("fingerprint") })
        assertEquals(listOf("fp2", "fp1"), store.listPublications("  ", 20).map { it.getString("fingerprint") })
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

    @Test
    fun exportedBackupImportsIntoAFreshStoreAndConflictsChangeNothing() {
        val m = store.saveMaterial(JSONObject().put("title", "야간 분류").put("body", "본문"))
        val d = store.createDraft(m.getString("id"), "초안", "방향", "본문", "", refs("인용"))
        store.addRevision(d.getString("draft_id"), "revise", "고친 본문", "")
        store.savePublication(JSONObject().put("fingerprint", "fp1").put("title", "초안").put("draft_id", d.getString("draft_id")).put("summary", "고친 본문"))
        store.putDoc("run:J-1", JSONObject().put("run_id", "J-1"), null)
        store.saveSettings(JSONObject().put("tone", "건조하게"))
        val text = store.exportAll().toString(2)

        val fresh = SqliteStore(RuntimeEnvironment.getApplication(), dbName = null)
        try {
            val summary = fresh.importAll(text)
            assertEquals(1, summary.getInt("materials"))
            assertEquals(2, summary.getInt("revisions"))
            val draft = fresh.getDraft(d.getString("draft_id"))!!
            assertEquals("고친 본문", draft.getString("content"))
            assertEquals(listOf("draft", "revise"), (0 until 2).map { draft.getJSONArray("revisions").getJSONObject(it).getString("kind") })
            assertEquals("fp1", draft.getJSONObject("publication").getString("fingerprint"))
            assertEquals(listOf("fp1"), fresh.listPublications("고친", 20).map { it.getString("fingerprint") })
            assertNotNull(fresh.getDoc("run:J-1"))
            assertEquals("건조하게", fresh.getSettings().getString("tone"))
            assertEquals(0, fresh.importAll(text).getInt("materials")) // 같은 백업 다시: 변화 없음

            val conflicting = JSONObject(text)
            conflicting.getJSONArray("materials").getJSONObject(0).put("title", "다른 제목")
            conflicting.put("drafts", org.json.JSONArray()).put("docs", JSONObject().put("run:J-2", JSONObject()))
            val other = SqliteStore(RuntimeEnvironment.getApplication(), dbName = null)
            try {
                other.saveMaterial(JSONObject(m.toString()))
                assertThrows(UserFacingException::class.java) { other.importAll(conflicting.toString()) }
                assertNull("충돌이면 다른 항목도 들어가지 않는다", other.getDoc("run:J-2"))
                assertEquals("야간 분류", other.listMaterials().single().getString("title"))
            } finally {
                other.close()
            }
        } finally {
            fresh.close()
        }
    }

    @Test
    fun staleMaterialSaveIsRejectedAndUpdatedAtAlwaysAdvances() {
        val first = store.saveMaterial(JSONObject().put("title", "a"))
        val second = store.saveMaterial(JSONObject(first.toString()).put("status", "held"), first.getString("updated_at"))
        assertTrue(second.getString("updated_at") > first.getString("updated_at"))
        val err = assertThrows(UserFacingException::class.java) {
            store.saveMaterial(JSONObject(first.toString()).put("status", "rejected"), first.getString("updated_at"))
        }
        assertTrue(err.message!!.contains("자료 상태가 바뀌었습니다"))
        assertEquals("held", store.getMaterial(first.getString("id"))!!.getString("status"))
    }

    @Test
    fun docsAreVersionedAndRestrictedToKnownPrefixes() {
        assertNull(store.getDoc("enrichment:M-1"))
        val v1 = store.putDoc("enrichment:M-1", JSONObject().put("messages", org.json.JSONArray()), 0)
        assertEquals(1, v1.getInt("version"))
        val v2 = store.putDoc("enrichment:M-1", JSONObject(v1.toString()).put("x", 1), 1)
        assertEquals(2, v2.getInt("version"))
        assertThrows(UserFacingException::class.java) { store.putDoc("enrichment:M-1", JSONObject(), 1) }
        assertEquals(3, store.putDoc("enrichment:M-1", JSONObject(), null).getInt("version"))
        assertThrows(UserFacingException::class.java) { store.putDoc("settings", JSONObject(), null) }
        assertThrows(UserFacingException::class.java) { store.getDoc("secret:gemini") }
        store.putDoc("run:J-1", JSONObject().put("status", "completed"), null)
        val docs = store.exportAll().getJSONObject("docs")
        assertTrue(docs.has("enrichment:M-1"))
        assertEquals("completed", docs.getJSONObject("run:J-1").getString("status"))
    }

    @Test
    fun revisionMetaIsStoredPerVersionAndStaleRevisionsAreRefused() {
        val draft = store.createDraft("M-1", "제목", "방향", "첫 본문", "", null, JSONObject().put("score", JSONObject().put("total", 80.5)))
        val firstRev = draft.getString("revision_id")
        assertEquals(80.5, draft.getJSONArray("revisions").getJSONObject(0).getJSONObject("meta").getJSONObject("score").getDouble("total"), 0.0)
        val revised = store.addRevision(draft.getString("draft_id"), "revise", "새 본문", "짧게", null, false, JSONObject().put("comment", "줄임"), firstRev)
        assertEquals("줄임", revised.getJSONArray("revisions").getJSONObject(1).getJSONObject("meta").getString("comment"))
        val err = assertThrows(UserFacingException::class.java) {
            store.addRevision(draft.getString("draft_id"), "revise", "또 다른 본문", "", null, false, null, firstRev)
        }
        assertTrue(err.message!!.contains("작성 중 초안이나 원자료가 바뀌었습니다"))
        assertEquals(2, store.getDraft(draft.getString("draft_id"))!!.getJSONArray("revisions").length())
    }
}

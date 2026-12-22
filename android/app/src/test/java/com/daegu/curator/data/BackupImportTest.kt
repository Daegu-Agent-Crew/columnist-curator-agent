package com.daegu.curator.data

import com.daegu.curator.UserFacingException
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class BackupImportTest {
    private val empty = JSONObject().put("format", BackupImport.FORMAT).put("materials", JSONArray()).put("drafts", JSONArray())
        .put("publications", JSONArray()).put("settings", JSONObject()).put("docs", JSONObject())

    private fun material(id: String, title: String = "글감 $id") =
        JSONObject().put("id", id).put("title", title).put("body", "본문").put("created_at", "2026-12-01T00:00:00Z").put("updated_at", "2026-12-01T00:00:00Z")

    private fun draft(id: String, materialId: String) = JSONObject().put("draft_id", id).put("material_id", materialId).put("title", "초안")
        .put("angle_label", "방향").put("note", "").put("created_at", "2026-12-02T00:00:00Z").put("updated_at", "2026-12-02T00:00:00Z")
        .put("revisions", JSONArray().put(JSONObject().put("rev_id", "R-$id").put("kind", "draft").put("content", "본문").put("note", "").put("created_at", "2026-12-02T00:00:00Z")))
        .put("display", JSONObject().put("source", true).put("quotes", false))
        .put("publication", JSONObject().put("fingerprint", "fp-$id"))

    private fun backup() = JSONObject(empty.toString())
        .put("materials", JSONArray().put(material("M-1")))
        .put("drafts", JSONArray().put(draft("D-1", "M-1")))
        .put("publications", JSONArray().put(JSONObject().put("fingerprint", "fp-D-1").put("draft_id", "D-1").put("title", "초안").put("published_at", "2026-12-03T00:00:00Z").put("summary", "요약")))
        .put("settings", JSONObject().put("tone", "건조하게").put("geminiKey", "x").put("github_pat", "y"))
        .put("docs", JSONObject().put("run:J-1", JSONObject().put("run_id", "J-1").put("version", 1)))

    private fun rejects(pattern: String, block: () -> Unit) {
        val e = assertThrows(UserFacingException::class.java) { block() }
        assertTrue("'${e.message}' 에 '$pattern' 없음", Regex(pattern).containsMatchIn(e.message.orEmpty()))
    }

    @Test
    fun backupIntoEmptyStorePlansAllWorkAndDropsSecretLookingSettings() {
        val plan = BackupImport.plan(backup(), empty)
        assertEquals(listOf("M-1"), plan.materials.map { it.getString("id") })
        assertEquals(listOf("D-1"), plan.drafts.map { it.getString("draft_id") })
        assertTrue("발행 기록은 초안 안이 아니라 원장으로만 들어간다", plan.drafts.none { it.has("publication") })
        assertEquals(listOf("fp-D-1"), plan.publications.map { it.getString("fingerprint") })
        assertEquals(setOf("run:J-1"), plan.docs.keys)
        assertEquals("{\"tone\":\"건조하게\"}", plan.settings.toString())
        assertEquals(listOf("geminiKey", "github_pat"), plan.droppedSecretKeys)
        val summary = plan.summary()
        assertEquals(1, summary.getInt("materials"))
        assertEquals(1, summary.getInt("revisions"))
        assertEquals(0, summary.getInt("skipped"))
    }

    @Test
    fun reimportingTheSameBackupChangesNothing() {
        val current = JSONObject(backup().toString()).put("settings", JSONObject().put("tone", "건조하게"))
        val plan = BackupImport.plan(backup(), current)
        assertTrue(plan.materials.isEmpty() && plan.drafts.isEmpty() && plan.publications.isEmpty() && plan.docs.isEmpty())
        assertNull(plan.settings)
        assertEquals(4, plan.summary().getInt("skipped"))
    }

    @Test
    fun legacyPublicationWithoutJsonTimestampStillImports() {
        val legacy = backup()
        legacy.getJSONArray("publications").getJSONObject(0).remove("published_at")
        assertEquals(1, BackupImport.plan(legacy, empty).publications.size)
    }

    @Test
    fun anyConflictWithExistingDataRejectsTheWholeImport() {
        val current = JSONObject(empty.toString()).put("materials", JSONArray().put(material("M-1", "기기에서 고친 제목")))
        rejects("글감 M-1") { BackupImport.plan(backup(), current) }
        val otherSettings = JSONObject(empty.toString()).put("settings", JSONObject().put("tone", "길게"))
        rejects("설정") { BackupImport.plan(backup(), otherSettings) }
        val otherDoc = JSONObject(empty.toString()).put("docs", JSONObject().put("run:J-1", JSONObject().put("run_id", "J-1").put("version", 2)))
        rejects("run:J-1") { BackupImport.plan(backup(), otherDoc) }
    }

    @Test
    fun malformedBackupsAreRejected() {
        rejects("JSON") { BackupImport.parse("{not json") }
        rejects("형식") { BackupImport.plan(JSONObject(backup().toString()).put("format", "other/1"), empty) }
        rejects("materials") { BackupImport.plan(JSONObject(backup().toString()).put("materials", JSONObject()), empty) }
        rejects("id") { BackupImport.plan(JSONObject(backup().toString()).put("materials", JSONArray().put(JSONObject().put("title", "x"))), empty) }
        rejects("글감 M-1 body") { BackupImport.plan(JSONObject(backup().toString()).put("materials", JSONArray().put(JSONObject().put("id", "M-1").put("title", "x"))), empty) }
        rejects("발행 기록 fp-x title") { BackupImport.plan(JSONObject(backup().toString()).put("publications", JSONArray().put(JSONObject().put("fingerprint", "fp-x").put("draft_id", "D-1").put("published_at", "2026-12-03"))), empty) }
        rejects("M-1.*두 번") { BackupImport.plan(JSONObject(backup().toString()).put("materials", JSONArray().put(material("M-1")).put(material("M-1"))), empty) }
        rejects("M-404") { BackupImport.plan(JSONObject(backup().toString()).put("drafts", JSONArray().put(draft("D-1", "M-404"))), empty) }
        val noRevisions = draft("D-1", "M-1").put("revisions", JSONArray())
        rejects("버전") { BackupImport.plan(JSONObject(backup().toString()).put("drafts", JSONArray().put(noRevisions)), empty) }
        rejects("secret:x") { BackupImport.plan(JSONObject(backup().toString()).put("docs", JSONObject().put("secret:x", JSONObject())), empty) }
        rejects("fingerprint") { BackupImport.plan(JSONObject(backup().toString()).put("publications", JSONArray().put(JSONObject().put("title", "t"))), empty) }
    }

    @Test
    fun oversizedBackupsAreRejectedBeforeParsingOrPlanning() {
        rejects("너무 큽니다") { BackupImport.parse(" ".repeat(BackupImport.MAX_CHARS + 1)) }
        val many = JSONArray().apply { repeat(BackupImport.MAX_MATERIALS + 1) { put(material("M-$it")) } }
        rejects("글감.*너무 많") { BackupImport.plan(JSONObject(backup().toString()).put("materials", many).put("drafts", JSONArray()), empty) }
    }

    @Test
    fun credentialLookingValuesAnywhereRejectTheImport() {
        val leaked = JSONObject(backup().toString()).put("materials", JSONArray().put(material("M-1").put("note", "AIza" + "A".repeat(35))))
        rejects("키·토큰") { BackupImport.plan(leaked, empty) }
        val pat = JSONObject(backup().toString()).put("docs", JSONObject().put("run:J-1", JSONObject().put("x", "ghp_" + "a".repeat(36))))
        rejects("키·토큰") { BackupImport.plan(pat, empty) }
    }
}

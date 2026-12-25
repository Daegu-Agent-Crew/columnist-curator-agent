package com.daegu.curator.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import com.daegu.curator.PublicationLedger
import com.daegu.curator.UserFacingException
import org.json.JSONArray
import org.json.JSONObject
import java.time.OffsetDateTime
import java.util.UUID

/**
 * 기기 안 SQLite 저장소. 글감은 JSON 문서로, 초안 본문은 덧붙이기만 하는 버전 표로 보관한다.
 * Gemini 키·PAT 같은 비밀은 여기에 두지 않는다([SecretStore] 담당).
 */
class SqliteStore(context: Context, dbName: String? = "curator.db") :
    SQLiteOpenHelper(context, dbName, null, 1), PublicationLedger {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE materials(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        db.execSQL("CREATE TABLE drafts(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, material_id TEXT NOT NULL, title TEXT NOT NULL, angle_label TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        db.execSQL("CREATE TABLE revisions(seq INTEGER PRIMARY KEY AUTOINCREMENT, rev_id TEXT UNIQUE NOT NULL, draft_id TEXT NOT NULL, kind TEXT NOT NULL, content TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL)")
        db.execSQL("CREATE INDEX revisions_draft ON revisions(draft_id, seq)")
        db.execSQL("CREATE TABLE publications(seq INTEGER PRIMARY KEY AUTOINCREMENT, fingerprint TEXT UNIQUE NOT NULL, draft_id TEXT NOT NULL, title TEXT NOT NULL, published_at TEXT NOT NULL, json TEXT NOT NULL)")
        db.execSQL("CREATE TABLE kv(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) = Unit

    // ---------------------------------------------------------------- 글감
    /**
     * [expectUpdatedAt] 를 주면 저장된 글감의 updated_at 이 같을 때만 저장한다(작성·분석·보강 중 바뀐 자료를 덮지 않게).
     * updated_at 은 저장할 때마다 반드시 바뀐다.
     */
    fun saveMaterial(material: JSONObject, expectUpdatedAt: String? = null): JSONObject {
        val db = writableDatabase
        val doc = JSONObject(material.toString())
        val id = doc.optString("id").ifEmpty { newId("M") }
        db.transaction {
            val existing = getMaterial(id)
            if (!expectUpdatedAt.isNullOrEmpty() && existing != null && existing.optString("updated_at") != expectUpdatedAt) {
                throw UserFacingException("자료 상태가 바뀌었습니다. 다시 열어 주세요.")
            }
            val now = nowAfter(existing?.optString("updated_at"))
            doc.put("id", id).put("created_at", existing?.optString("created_at") ?: now).put("updated_at", now)
            val values = ContentValues().apply {
                put("json", doc.toString())
                put("updated_at", now)
            }
            if (existing != null) {
                update("materials", values, "id = ?", arrayOf(id))
            } else {
                values.put("id", id)
                values.put("created_at", doc.getString("created_at"))
                insertOrThrow("materials", null, values)
            }
        }
        return doc
    }

    // ---------------------------------------------------------------- 보조 문서(대화·실행 기록·수집 기록)
    /** 글감별 보강 대화(enrichment:), 분석 실행 기록(run:), 수집 기록(collect:) 만 허용한다. 비밀은 여기 두지 않는다. */
    fun getDoc(key: String): JSONObject? {
        checkDocKey(key)
        return kvGet(readableDatabase, DOC_PREFIX + key)?.let { JSONObject(it) }
    }

    /** [expectVersion] 이 현재 버전과 다르면 거절한다. 저장할 때 version 을 1 올린다. */
    fun putDoc(key: String, doc: JSONObject, expectVersion: Int?): JSONObject {
        checkDocKey(key)
        val out = JSONObject(doc.toString())
        writableDatabase.transaction {
            val current = kvGet(this, DOC_PREFIX + key)?.let { JSONObject(it).optInt("version", 0) } ?: 0
            if (expectVersion != null && expectVersion != current) throw UserFacingException("자료 상태가 바뀌었습니다. 다시 열어 주세요.")
            out.put("version", current + 1)
            kvPut(this, DOC_PREFIX + key, out.toString(), replace = true)
        }
        return out
    }

    private fun checkDocKey(key: String) {
        if (!DOC_KEY_RE.matches(key)) throw UserFacingException("저장할 수 없는 문서입니다")
    }

    private fun allDocs(): JSONObject = JSONObject().also { out ->
        readableDatabase.rawQuery("SELECT key, value FROM kv WHERE key LIKE ?", arrayOf("$DOC_PREFIX%")).use { c ->
            while (c.moveToNext()) out.put(c.getString(0).removePrefix(DOC_PREFIX), JSONObject(c.getString(1)))
        }
    }

    fun getMaterial(id: String): JSONObject? =
        readableDatabase.rawQuery("SELECT json FROM materials WHERE id = ?", arrayOf(id)).use { c ->
            if (c.moveToFirst()) JSONObject(c.getString(0)) else null
        }

    fun listMaterials(): List<JSONObject> =
        readableDatabase.rawQuery("SELECT json FROM materials ORDER BY seq DESC", null).use { c ->
            buildList { while (c.moveToNext()) add(JSONObject(c.getString(0))) }
        }

    // ---------------------------------------------------------------- 초안·버전
    /** [references]는 원문 그대로의 출처·짧은 인용으로, 생성 본문과 따로 버전별로 보관한다(mini_app draft_context). */
    fun createDraft(materialId: String, title: String, angleLabel: String, content: String, note: String, references: JSONObject? = null, meta: JSONObject? = null): JSONObject {
        val id = newId("D")
        val now = now()
        writableDatabase.transaction {
            insertOrThrow("drafts", null, ContentValues().apply {
                put("id", id); put("material_id", materialId); put("title", title); put("angle_label", angleLabel)
                put("note", note); put("created_at", now); put("updated_at", now)
            })
            val revId = insertRevision(this, id, "draft", content, note, now)
            if (references != null) putReferences(this, revId, references, replace = true)
            if (meta != null) kvPut(this, META_PREFIX + revId, meta.toString(), replace = true)
        }
        return getDraft(id)!!
    }

    /**
     * 기존 버전을 고치지 않고 새 버전을 덧붙인다. 복원도 새 버전(kind=restore)으로 남는다.
     * [freezeLatest]면 참조가 없던 직전 버전을 같은 참조로 고정한다(다시 쓰기 전 원문 기준 보존).
     */
    fun addRevision(
        draftId: String, kind: String, content: String, note: String, references: JSONObject? = null, freezeLatest: Boolean = false,
        meta: JSONObject? = null, expectRevisionId: String? = null,
    ): JSONObject {
        if (getDraft(draftId) == null) throw UserFacingException("초안 $draftId 를 찾지 못했습니다")
        val now = now()
        writableDatabase.transaction {
            val latest = latestRevisionId(this, draftId)
            // 작성하는 동안 다른 버전이 생겼으면 새 버전을 덧붙이지 않는다(원본 stale_draft).
            if (!expectRevisionId.isNullOrEmpty() && latest != expectRevisionId) {
                throw UserFacingException("작성 중 초안이나 원자료가 바뀌었습니다. 새로고침 후 다시 써 주세요.")
            }
            if (freezeLatest && references != null) latest?.let { putReferences(this, it, references, replace = false) }
            val revId = insertRevision(this, draftId, kind, content, note, now)
            if (references != null) putReferences(this, revId, references, replace = true)
            if (meta != null) kvPut(this, META_PREFIX + revId, meta.toString(), replace = true)
            update("drafts", ContentValues().apply { put("updated_at", now) }, "id = ?", arrayOf(draftId))
        }
        return getDraft(draftId)!!
    }

    /** 초안별 출처·짧은 인용 표시 토글(mini_app api_draft_display). 이전 초안은 처음 쓸 때 참조를 고정한다. */
    fun setDraftDisplay(draftId: String, display: JSONObject, legacyReferences: JSONObject?): JSONObject {
        val source = display.opt("source")
        val quotes = display.opt("quotes")
        if (source !is Boolean || quotes !is Boolean) throw UserFacingException("출처·인용 표시 여부를 선택해 주세요.")
        if (getDraft(draftId) == null) throw UserFacingException("초안을 찾지 못했습니다.")
        writableDatabase.transaction {
            kvPut(this, DISPLAY_PREFIX + draftId, JSONObject().put("source", source).put("quotes", quotes).toString(), replace = true)
            if (legacyReferences != null) latestRevisionId(this, draftId)?.let { putReferences(this, it, legacyReferences, replace = false) }
        }
        return getDraft(draftId)!!
    }

    fun getDraft(id: String): JSONObject? =
        readableDatabase.rawQuery("SELECT id, material_id, title, angle_label, note, created_at, updated_at FROM drafts WHERE id = ?", arrayOf(id)).use { c ->
            if (c.moveToFirst()) draftFrom(c) else null
        }

    fun listDrafts(): List<JSONObject> =
        readableDatabase.rawQuery("SELECT id, material_id, title, angle_label, note, created_at, updated_at FROM drafts ORDER BY seq DESC", null).use { c ->
            buildList { while (c.moveToNext()) add(draftFrom(c)) }
        }

    private fun draftFrom(c: android.database.Cursor): JSONObject {
        val id = c.getString(0)
        val revisions = JSONArray()
        readableDatabase.rawQuery("SELECT rev_id, kind, content, note, created_at FROM revisions WHERE draft_id = ? ORDER BY seq", arrayOf(id)).use { r ->
            while (r.moveToNext()) {
                val rev = JSONObject().put("rev_id", r.getString(0)).put("kind", r.getString(1)).put("content", r.getString(2)).put("note", r.getString(3)).put("created_at", r.getString(4))
                kvGet(readableDatabase, CONTEXT_PREFIX + r.getString(0))?.let { rev.put("references", JSONObject(it).getJSONObject("references")) }
                kvGet(readableDatabase, META_PREFIX + r.getString(0))?.let { rev.put("meta", JSONObject(it)) }
                revisions.put(rev)
            }
        }
        val latest = revisions.optJSONObject(revisions.length() - 1)
        val display = kvGet(readableDatabase, DISPLAY_PREFIX + id)?.let { JSONObject(it) } ?: JSONObject().put("source", false).put("quotes", false)
        return JSONObject()
            .put("draft_id", id).put("material_id", c.getString(1)).put("title", c.getString(2))
            .put("angle_label", c.getString(3)).put("note", c.getString(4))
            .put("created_at", c.getString(5)).put("updated_at", c.getString(6))
            .put("content", latest?.optString("content").orEmpty())
            .put("revision_id", latest?.optString("rev_id").orEmpty())
            .put("revisions", revisions)
            .put("references", latest?.optJSONObject("references") ?: JSONObject.NULL)
            .put("display", display)
            .put("publication", draftPublication(id) ?: JSONObject.NULL)
    }

    private fun insertRevision(db: SQLiteDatabase, draftId: String, kind: String, content: String, note: String, now: String): String {
        val revId = newId("R")
        db.insertOrThrow("revisions", null, ContentValues().apply {
            put("rev_id", revId); put("draft_id", draftId); put("kind", kind)
            put("content", content); put("note", note); put("created_at", now)
        })
        return revId
    }

    private fun latestRevisionId(db: SQLiteDatabase, draftId: String): String? =
        db.rawQuery("SELECT rev_id FROM revisions WHERE draft_id = ? ORDER BY seq DESC LIMIT 1", arrayOf(draftId)).use { c ->
            if (c.moveToFirst()) c.getString(0) else null
        }

    /** replace=false 면 이미 고정된 참조를 덮지 않는다. */
    private fun putReferences(db: SQLiteDatabase, revId: String, references: JSONObject, replace: Boolean) =
        kvPut(db, CONTEXT_PREFIX + revId, JSONObject().put("references", references).toString(), replace)

    private fun kvGet(db: SQLiteDatabase, key: String): String? =
        db.rawQuery("SELECT value FROM kv WHERE key = ?", arrayOf(key)).use { c -> if (c.moveToFirst()) c.getString(0) else null }

    private fun kvPut(db: SQLiteDatabase, key: String, value: String, replace: Boolean) {
        db.insertWithOnConflict("kv", null, ContentValues().apply { put("key", key); put("value", value) },
            if (replace) SQLiteDatabase.CONFLICT_REPLACE else SQLiteDatabase.CONFLICT_IGNORE)
    }

    // ---------------------------------------------------------------- 발행 원장
    override fun findPublication(fingerprint: String): JSONObject? =
        readableDatabase.rawQuery("SELECT json FROM publications WHERE fingerprint = ?", arrayOf(fingerprint)).use { c ->
            if (c.moveToFirst()) JSONObject(c.getString(0)) else null
        }

    override fun savePublication(record: JSONObject) {
        writableDatabase.insertWithOnConflict("publications", null, ContentValues().apply {
            put("fingerprint", record.getString("fingerprint"))
            put("draft_id", record.optString("draft_id"))
            put("title", record.optString("title"))
            put("published_at", record.optString("published_at").ifEmpty { now() })
            put("json", record.toString())
        }, SQLiteDatabase.CONFLICT_REPLACE)
    }

    /** 검색어가 있으면 제목·발행 본문 요약에서 찾는다([PublicationSearch], 원본 api_publications). */
    fun listPublications(query: String, limit: Int): List<JSONObject> {
        val q = PublicationSearch.query(query)
        val sql = "SELECT json FROM publications ORDER BY published_at DESC, seq DESC" + if (q.isEmpty()) " LIMIT ?" else ""
        val args = if (q.isEmpty()) arrayOf(limit.toString()) else null
        return readableDatabase.rawQuery(sql, args).use { c ->
            buildList {
                while (c.moveToNext() && size < limit) JSONObject(c.getString(0)).let { if (PublicationSearch.matches(it, q)) add(it) }
            }
        }
    }

    fun draftPublication(draftId: String): JSONObject? =
        readableDatabase.rawQuery("SELECT json FROM publications WHERE draft_id = ? ORDER BY seq DESC LIMIT 1", arrayOf(draftId)).use { c ->
            if (c.moveToFirst()) JSONObject(c.getString(0)) else null
        }

    // ---------------------------------------------------------------- 설정·백업
    fun getSettings(): JSONObject =
        readableDatabase.rawQuery("SELECT value FROM kv WHERE key = 'settings'", null).use { c ->
            if (c.moveToFirst()) JSONObject(c.getString(0)) else JSONObject()
        }

    /** 비밀처럼 보이는 키는 버린다 — 비밀은 SQLite·백업에 들어가지 않는다. */
    fun saveSettings(settings: JSONObject): JSONObject {
        val clean = JSONObject()
        settings.keys().forEach { k -> if (!SECRET_KEY_RE.containsMatchIn(k)) clean.put(k, settings.get(k)) }
        writableDatabase.insertWithOnConflict("kv", null, ContentValues().apply {
            put("key", "settings"); put("value", clean.toString())
        }, SQLiteDatabase.CONFLICT_REPLACE)
        return clean
    }

    fun exportAll(): JSONObject = JSONObject()
        .put("format", BackupImport.FORMAT)
        .put("exported_at", now())
        .put("materials", JSONArray(listMaterials()))
        .put("drafts", JSONArray(listDrafts()))
        .put("publications", JSONArray(listPublications("", 10_000)))
        .put("settings", getSettings())
        .put("docs", allDocs())

    /**
     * [exportAll] 백업을 한 트랜잭션으로 가져온다([BackupImport] 가 검사·충돌 판정). 하나라도 실패하면 아무것도 바뀌지 않는다.
     * 기존 항목은 덮어쓰지 않고, 비밀 저장소([SecretStore])는 건드리지 않는다.
     */
    fun importAll(text: String): JSONObject {
        val backup = BackupImport.parse(text)
        lateinit var plan: ImportPlan
        writableDatabase.transaction {
            plan = BackupImport.plan(backup, exportAll())
            // 목록은 최신 먼저 내보내므로 오래된 것부터 넣어 순서(seq)를 지킨다.
            plan.materials.asReversed().forEach { m ->
                val now = now()
                insertOrThrow("materials", null, ContentValues().apply {
                    put("id", m.getString("id")); put("json", m.toString())
                    put("created_at", m.optString("created_at").ifEmpty { now }); put("updated_at", m.optString("updated_at").ifEmpty { now })
                })
            }
            plan.drafts.asReversed().forEach { d ->
                val id = d.getString("draft_id")
                insertOrThrow("drafts", null, ContentValues().apply {
                    put("id", id); put("material_id", d.getString("material_id")); put("title", d.getString("title"))
                    put("angle_label", d.getString("angle_label")); put("note", d.getString("note"))
                    put("created_at", d.getString("created_at").ifEmpty { now() }); put("updated_at", d.getString("updated_at").ifEmpty { now() })
                })
                val revs = d.getJSONArray("revisions")
                for (i in 0 until revs.length()) {
                    val r = revs.getJSONObject(i)
                    val revId = r.getString("rev_id")
                    insertOrThrow("revisions", null, ContentValues().apply {
                        put("rev_id", revId); put("draft_id", id); put("kind", r.getString("kind"))
                        put("content", r.getString("content")); put("note", r.getString("note")); put("created_at", r.getString("created_at"))
                    })
                    r.optJSONObject("references")?.let { putReferences(this, revId, it, replace = false) }
                    r.optJSONObject("meta")?.let { kvPut(this, META_PREFIX + revId, it.toString(), replace = false) }
                }
                d.optJSONObject("display")?.let { kvPut(this, DISPLAY_PREFIX + id, it.toString(), replace = false) }
            }
            plan.publications.forEach { p ->
                insertOrThrow("publications", null, ContentValues().apply {
                    put("fingerprint", p.getString("fingerprint")); put("draft_id", p.optString("draft_id")); put("title", p.optString("title"))
                    put("published_at", p.optString("published_at").ifEmpty { now() }); put("json", p.toString())
                })
            }
            plan.docs.forEach { (k, v) -> kvPut(this, DOC_PREFIX + k, v.toString(), replace = false) }
            plan.settings?.let { kvPut(this, "settings", it.toString(), replace = true) }
        }
        return plan.summary()
    }

    private inline fun SQLiteDatabase.transaction(block: SQLiteDatabase.() -> Unit) {
        beginTransaction()
        try {
            block()
            setTransactionSuccessful()
        } finally {
            endTransaction()
        }
    }

    companion object {
        private val SECRET_KEY_RE = BackupImport.SECRET_KEY_RE
        private const val CONTEXT_PREFIX = "draft_context:"
        private const val DISPLAY_PREFIX = "draft_display:"
        private const val META_PREFIX = "revision_meta:"
        private const val DOC_PREFIX = "doc:"
        private val DOC_KEY_RE = BackupImport.DOC_KEY_RE
        private fun now() = OffsetDateTime.now().toString()

        /** 직전 값보다 반드시 뒤인 시각(같은 밀리초 안에 두 번 저장해도 충돌 검사가 동작하게). */
        internal fun nowAfter(previous: String?): String {
            val now = OffsetDateTime.now()
            val prev = previous?.let { runCatching { OffsetDateTime.parse(it) }.getOrNull() } ?: return now.toString()
            return (if (now.isAfter(prev)) now else prev.plusNanos(1_000_000)).toString()
        }
        private fun newId(prefix: String) = "$prefix-" + UUID.randomUUID().toString().replace("-", "").take(12)
    }
}

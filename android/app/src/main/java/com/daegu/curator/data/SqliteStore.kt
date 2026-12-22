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
    fun saveMaterial(material: JSONObject): JSONObject {
        val db = writableDatabase
        val now = now()
        val doc = JSONObject(material.toString())
        val id = doc.optString("id").ifEmpty { newId("M") }
        val existing = getMaterial(id)
        doc.put("id", id).put("created_at", existing?.optString("created_at") ?: now).put("updated_at", now)
        val values = ContentValues().apply {
            put("json", doc.toString())
            put("updated_at", now)
        }
        if (existing != null) {
            db.update("materials", values, "id = ?", arrayOf(id))
        } else {
            values.put("id", id)
            values.put("created_at", doc.getString("created_at"))
            db.insertOrThrow("materials", null, values)
        }
        return doc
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
    fun createDraft(materialId: String, title: String, angleLabel: String, content: String, note: String): JSONObject {
        val id = newId("D")
        val now = now()
        writableDatabase.transaction {
            insertOrThrow("drafts", null, ContentValues().apply {
                put("id", id); put("material_id", materialId); put("title", title); put("angle_label", angleLabel)
                put("note", note); put("created_at", now); put("updated_at", now)
            })
            insertRevision(this, id, "draft", content, note, now)
        }
        return getDraft(id)!!
    }

    /** 기존 버전을 고치지 않고 새 버전을 덧붙인다. 복원도 새 버전(kind=restore)으로 남는다. */
    fun addRevision(draftId: String, kind: String, content: String, note: String): JSONObject {
        if (getDraft(draftId) == null) throw UserFacingException("초안 $draftId 를 찾지 못했습니다")
        val now = now()
        writableDatabase.transaction {
            insertRevision(this, draftId, kind, content, note, now)
            update("drafts", ContentValues().apply { put("updated_at", now) }, "id = ?", arrayOf(draftId))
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
                revisions.put(JSONObject().put("rev_id", r.getString(0)).put("kind", r.getString(1)).put("content", r.getString(2)).put("note", r.getString(3)).put("created_at", r.getString(4)))
            }
        }
        val latest = revisions.optJSONObject(revisions.length() - 1)
        return JSONObject()
            .put("draft_id", id).put("material_id", c.getString(1)).put("title", c.getString(2))
            .put("angle_label", c.getString(3)).put("note", c.getString(4))
            .put("created_at", c.getString(5)).put("updated_at", c.getString(6))
            .put("content", latest?.optString("content").orEmpty())
            .put("revision_id", latest?.optString("rev_id").orEmpty())
            .put("revisions", revisions)
            .put("publication", draftPublication(id) ?: JSONObject.NULL)
    }

    private fun insertRevision(db: SQLiteDatabase, draftId: String, kind: String, content: String, note: String, now: String) {
        db.insertOrThrow("revisions", null, ContentValues().apply {
            put("rev_id", newId("R")); put("draft_id", draftId); put("kind", kind)
            put("content", content); put("note", note); put("created_at", now)
        })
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

    fun listPublications(query: String, limit: Int): List<JSONObject> {
        val q = query.trim()
        val sql = "SELECT json FROM publications" + (if (q.isNotEmpty()) " WHERE title LIKE ? ESCAPE '\\'" else "") + " ORDER BY published_at DESC, seq DESC LIMIT ?"
        val like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        val args = if (q.isNotEmpty()) arrayOf(like, limit.toString()) else arrayOf(limit.toString())
        return readableDatabase.rawQuery(sql, args).use { c -> buildList { while (c.moveToNext()) add(JSONObject(c.getString(0))) } }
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
        .put("format", "columnist-desk-android/1")
        .put("exported_at", now())
        .put("materials", JSONArray(listMaterials()))
        .put("drafts", JSONArray(listDrafts()))
        .put("publications", JSONArray(listPublications("", 10_000)))
        .put("settings", getSettings())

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
        private val SECRET_KEY_RE = Regex("(?i)(key|token|secret|password|pat$)")
        private fun now() = OffsetDateTime.now().toString()
        private fun newId(prefix: String) = "$prefix-" + UUID.randomUUID().toString().replace("-", "").take(12)
    }
}

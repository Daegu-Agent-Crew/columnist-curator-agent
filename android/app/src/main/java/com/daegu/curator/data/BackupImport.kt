package com.daegu.curator.data

import com.daegu.curator.UserFacingException
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** 가져올 항목. 이미 같은 내용으로 있는 항목은 빠져 있다(skipped 로만 센다). */
data class ImportPlan(
    val materials: List<JSONObject>,
    val drafts: List<JSONObject>,
    val publications: List<JSONObject>,
    val docs: Map<String, JSONObject>,
    /** null 이면 설정을 바꾸지 않는다. */
    val settings: JSONObject?,
    val skipped: Int,
    val droppedSecretKeys: List<String>,
) {
    fun summary(): JSONObject = JSONObject()
        .put("materials", materials.size)
        .put("drafts", drafts.size)
        .put("revisions", drafts.sumOf { it.getJSONArray("revisions").length() })
        .put("publications", publications.size)
        .put("docs", docs.size)
        .put("settings", settings != null)
        .put("skipped", skipped)
        .put("dropped_secret_keys", droppedSecretKeys.size)
}

/**
 * [SqliteStore.exportAll] 백업 JSON 을 검사해 가져올 항목을 정한다(저장은 [SqliteStore.importAll] 이 한 트랜잭션으로).
 * - 형식·필드·크기를 검사하고 하나라도 어긋나면 전부 거절한다.
 * - 기존 자료는 덮어쓰지 않는다. 같은 id 가 같은 내용이면 건너뛰고, 다르면 전부 거절한다.
 * - 비밀처럼 보이는 설정 키는 버리고, 키·토큰처럼 보이는 값이 어디든 있으면 거절한다. 비밀 저장소는 건드리지 않는다.
 */
object BackupImport {
    const val FORMAT = "columnist-desk-android/1"
    const val MAX_CHARS = 10_000_000
    const val MAX_MATERIALS = 5_000
    const val MAX_DRAFTS = 5_000
    const val MAX_REVISIONS = 1_000
    const val MAX_PUBLICATIONS = 10_000
    const val MAX_DOCS = 20_000

    internal val SECRET_KEY_RE = Regex("(?i)(key|token|secret|password|pat$)")
    internal val DOC_KEY_RE = Regex("^(enrichment|run|collect):[A-Za-z0-9_.:-]{1,100}$")
    private val ID_RE = Regex("^[A-Za-z0-9_.:-]{1,120}$")
    private val CREDENTIAL_RE = Regex("AIza[0-9A-Za-z_-]{35}|\\bgh[pousr]_[A-Za-z0-9]{36,}|\\bgithub_pat_[A-Za-z0-9_]{22,}")

    fun parse(text: String): JSONObject {
        if (text.length > MAX_CHARS) throw UserFacingException("백업이 너무 큽니다(최대 ${MAX_CHARS / 1_000_000}백만 자).")
        return try {
            JSONObject(text.trim())
        } catch (e: JSONException) {
            throw UserFacingException("백업 JSON 을 읽지 못했습니다. 내보내기로 만든 내용을 그대로 붙여 넣어 주세요.")
        }
    }

    fun plan(backup: JSONObject, current: JSONObject): ImportPlan {
        if (backup.optString("format") != FORMAT) throw UserFacingException("이 앱의 백업 형식($FORMAT)이 아닙니다.")
        if (CREDENTIAL_RE.containsMatchIn(backup.toString())) {
            throw UserFacingException("백업에 키·토큰으로 보이는 값이 있어 가져오지 않았습니다. 해당 값을 지운 뒤 다시 시도해 주세요.")
        }
        val materials = objects(backup, "materials", "글감", MAX_MATERIALS)
        val drafts = objects(backup, "drafts", "초안", MAX_DRAFTS)
        val publications = objects(backup, "publications", "발행 기록", MAX_PUBLICATIONS)
        val settings = backup.opt("settings").let { if (it == null || it == JSONObject.NULL) JSONObject() else it as? JSONObject ?: bad("settings") }
        val docs = backup.opt("docs").let { if (it == null || it == JSONObject.NULL) JSONObject() else it as? JSONObject ?: bad("docs") }
        if (docs.length() > MAX_DOCS) throw UserFacingException("대화·실행 기록이 너무 많습니다(최대 $MAX_DOCS).")

        val have = Existing(current)
        val conflicts = mutableListOf<String>()
        var skipped = 0
        fun <T> keep(label: String, incoming: T, existing: T?, same: (T, T) -> Boolean): Boolean = when {
            existing == null -> true
            same(incoming, existing) -> { skipped++; false }
            else -> { conflicts += label; false }
        }

        val materialIds = unique(materials.map { m ->
            val materialId = id(m, "id", "글감")
            for (key in listOf("title", "body")) {
                if (m.opt(key) !is String) bad("글감 $materialId $key")
            }
            for (key in listOf("created_at", "updated_at")) {
                if (m.has(key) && m.opt(key) !is String) bad("글감 $materialId $key")
            }
            materialId
        }, "글감")
        val newMaterials = materials.filterIndexed { i, m -> keep("글감 ${materialIds[i]}", m, have.materials[materialIds[i]], ::sameJson) }

        val draftIds = unique(drafts.map { id(it, "draft_id", "초안") }, "초안")
        unique(drafts.flatMap { d -> revisions(d).map { id(it, "rev_id", "초안 버전") } }, "초안 버전")
        val knownMaterials = have.materials.keys + materialIds
        val newDrafts = drafts.mapIndexedNotNull { i, d ->
            val clean = cleanDraft(d, draftIds[i])
            if (clean.getString("material_id") !in knownMaterials) {
                throw UserFacingException("초안 ${draftIds[i]} 의 글감 ${clean.getString("material_id")} 이(가) 백업과 기기 어디에도 없습니다.")
            }
            clean.takeIf { keep("초안 ${draftIds[i]}", it, have.drafts[draftIds[i]], ::sameJson) }
        }

        val fingerprints = unique(publications.map { p ->
            val fingerprint = p.opt("fingerprint").let { it as? String ?: "" }.ifEmpty { bad("발행 기록 fingerprint") }
            // 예전 저장본은 발행 시각이 DB 열에만 있고 JSON 안에는 없을 수 있다.
            for (key in listOf("draft_id", "title")) {
                if (p.opt(key) !is String) bad("발행 기록 $fingerprint $key")
            }
            if (p.has("published_at") && p.opt("published_at") !is String) bad("발행 기록 $fingerprint published_at")
            fingerprint
        }, "발행 기록")
        val newPublications = publications.filterIndexed { i, p -> keep("발행 기록 ${fingerprints[i]}", p, have.publications[fingerprints[i]], ::sameJson) }

        val newDocs = linkedMapOf<String, JSONObject>()
        docs.keys().forEach { key ->
            if (!DOC_KEY_RE.matches(key)) throw UserFacingException("가져올 수 없는 기록 종류입니다($key).")
            val doc = docs.opt(key) as? JSONObject ?: bad("docs.$key")
            if (keep(key, doc, have.docs.optJSONObject(key), ::sameJson)) newDocs[key] = doc
        }

        val dropped = mutableListOf<String>()
        val cleanSettings = JSONObject()
        settings.keys().forEach { k -> if (SECRET_KEY_RE.containsMatchIn(k)) dropped += k else cleanSettings.put(k, settings.get(k)) }
        val newSettings = when {
            cleanSettings.length() == 0 || sameJson(cleanSettings, have.settings) -> null
            have.settings.length() == 0 -> cleanSettings
            else -> { conflicts += "설정"; null }
        }

        if (conflicts.isNotEmpty()) {
            val shown = conflicts.take(3).joinToString(", ") + if (conflicts.size > 3) " 외 ${conflicts.size - 3}개" else ""
            throw UserFacingException("기기에 이미 있는 항목과 내용이 달라 아무것도 가져오지 않았습니다: $shown")
        }
        return ImportPlan(newMaterials, newDrafts, newPublications, newDocs, newSettings, skipped, dropped.sorted())
    }

    /** 내보낸 초안에서 저장할 필드만 고른다. publication·content 등은 다른 표에서 계산되는 값이라 뺀다. */
    private fun cleanDraft(d: JSONObject, draftId: String): JSONObject {
        val out = JSONObject().put("draft_id", draftId)
        for (k in listOf("material_id", "title", "angle_label", "note", "created_at", "updated_at")) out.put(k, str(d, k, "초안 $draftId"))
        if (out.getString("material_id").isEmpty()) bad("초안 $draftId material_id")
        val revs = revisions(d)
        if (revs.isEmpty()) throw UserFacingException("초안 $draftId 에 버전이 없습니다.")
        if (revs.size > MAX_REVISIONS) throw UserFacingException("초안 $draftId 의 버전이 너무 많습니다(최대 $MAX_REVISIONS).")
        out.put("revisions", JSONArray(revs.map { r ->
            val rev = JSONObject().put("rev_id", id(r, "rev_id", "초안 버전"))
            for (k in listOf("kind", "content", "note", "created_at")) rev.put(k, str(r, k, "초안 $draftId 버전"))
            for (k in listOf("references", "meta")) r.opt(k)?.takeIf { it != JSONObject.NULL }?.let { rev.put(k, it as? JSONObject ?: bad("초안 $draftId 버전 $k")) }
            rev
        }))
        d.opt("display")?.takeIf { it != JSONObject.NULL }?.let { v ->
            val disp = v as? JSONObject ?: bad("초안 $draftId display")
            if (disp.opt("source") !is Boolean || disp.opt("quotes") !is Boolean) bad("초안 $draftId display")
            out.put("display", JSONObject().put("source", disp.getBoolean("source")).put("quotes", disp.getBoolean("quotes")))
        }
        return out
    }

    private fun revisions(d: JSONObject): List<JSONObject> =
        (d.opt("revisions") as? JSONArray ?: bad("초안 revisions")).let { arr -> (0 until arr.length()).map { arr.opt(it) as? JSONObject ?: bad("초안 revisions") } }

    private fun objects(backup: JSONObject, key: String, label: String, max: Int): List<JSONObject> {
        val arr = backup.opt(key).let { if (it == null || it == JSONObject.NULL) JSONArray() else it as? JSONArray ?: bad(key) }
        if (arr.length() > max) throw UserFacingException("$label 이(가) 너무 많습니다(최대 $max).")
        return (0 until arr.length()).map { arr.opt(it) as? JSONObject ?: bad("$key[$it]") }
    }

    private fun id(o: JSONObject, key: String, label: String): String {
        val v = o.opt(key) as? String ?: bad("$label $key")
        if (!ID_RE.matches(v)) bad("$label $key")
        return v
    }

    private fun str(o: JSONObject, key: String, label: String): String =
        when (val v = o.opt(key)) { null, JSONObject.NULL -> ""; is String -> v; else -> bad("$label $key") }

    private fun unique(ids: List<String>, label: String): List<String> {
        val seen = HashSet<String>()
        ids.forEach { if (!seen.add(it)) throw UserFacingException("백업에 $label $it 이(가) 두 번 들어 있습니다.") }
        return ids
    }

    private fun bad(field: String): Nothing = throw UserFacingException("백업 형식이 잘못됐습니다($field).")

    /** 키 순서와 무관한 비교. */
    private fun sameJson(a: JSONObject, b: JSONObject) = canonical(a) == canonical(b)

    private fun canonical(v: Any?): String = when (v) {
        is JSONObject -> v.keys().asSequence().sorted().joinToString(",", "{", "}") { JSONObject.quote(it) + ":" + canonical(v.opt(it)) }
        is JSONArray -> (0 until v.length()).joinToString(",", "[", "]") { canonical(v.opt(it)) }
        is String -> JSONObject.quote(v)
        null -> "null"
        else -> if (v == JSONObject.NULL) "null" else v.toString()
    }

    /** 현재 기기 자료([SqliteStore.exportAll] 모양)를 id 로 찾기 쉽게. 초안은 [cleanDraft] 모양으로 맞춘다. */
    private class Existing(current: JSONObject) {
        val materials = index(current.optJSONArray("materials"), "id")
        val drafts = index(current.optJSONArray("drafts"), "draft_id").mapValues { (k, d) -> cleanDraft(d, k) }
        val publications = index(current.optJSONArray("publications"), "fingerprint")
        val docs: JSONObject = current.optJSONObject("docs") ?: JSONObject()
        val settings: JSONObject = current.optJSONObject("settings") ?: JSONObject()

        private fun index(arr: JSONArray?, key: String): Map<String, JSONObject> =
            if (arr == null) emptyMap() else (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }.associateBy { it.optString(key) }
    }
}

package com.daegu.curator.data

import org.json.JSONObject

/**
 * 발행 기록 검색 — 원본 mini_app api_publications 의 `instr(lower(title || ' ' || summary), lower(?)) > 0`.
 * SQLite lower() 처럼 ASCII 대소문자만 접는다(기기 SQLite 의 ICU 여부와 무관하게 같은 결과).
 * 요약이 없는 예전 기록은 제목만으로 찾는다.
 */
object PublicationSearch {
    private const val QUERY_LIMIT = 200

    fun query(raw: String): String = raw.trim().take(QUERY_LIMIT)

    fun matches(record: JSONObject, rawQuery: String): Boolean {
        val q = query(rawQuery)
        if (q.isEmpty()) return true
        val hay = record.optString("title") + " " + record.optString("summary")
        return asciiLower(hay).contains(asciiLower(q))
    }

    private fun asciiLower(s: String) = buildString(s.length) { s.forEach { append(if (it in 'A'..'Z') it + 32 else it) } }
}

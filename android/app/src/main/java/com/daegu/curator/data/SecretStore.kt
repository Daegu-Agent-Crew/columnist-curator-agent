package com.daegu.curator.data

import android.content.Context

/**
 * Gemini 키·GitHub PAT 보관(앱 전용 SharedPreferences, 백업 제외).
 * 값은 Kotlin 안에서만 읽고 JS 에는 "저장됨" 여부만 알려 준다.
 */
class SecretStore(context: Context) {
    private val prefs = context.getSharedPreferences("secrets", Context.MODE_PRIVATE)

    fun geminiKey(): String = prefs.getString(GEMINI, "").orEmpty()
    fun pat(): String = prefs.getString(PAT, "").orEmpty()

    /** 빈 값 저장은 기존 값을 지우지 않는다(데스크톱 미니앱과 같은 동작). 지우기는 [clear]. */
    fun setGeminiKey(value: String) = set(GEMINI, value)
    fun setPat(value: String) = set(PAT, value)

    fun clear(name: String) {
        require(name == GEMINI || name == PAT)
        prefs.edit().remove(name).apply()
    }

    fun status() = mapOf("gemini" to geminiKey().isNotEmpty(), "pat" to pat().isNotEmpty())

    private fun set(name: String, value: String) {
        val v = value.trim()
        if (v.isNotEmpty()) prefs.edit().putString(name, v).apply()
    }

    companion object {
        const val GEMINI = "gemini"
        const val PAT = "pat"
    }
}

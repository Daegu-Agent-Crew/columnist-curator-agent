package com.daegu.curator.net

import com.daegu.curator.UserFacingException
import org.json.JSONArray
import org.json.JSONObject

data class GeminiResult(val text: String, val model: String)

/**
 * Gemini REST 직접 호출. 키는 `x-goog-api-key` 헤더로만 보내고 URL·오류 메시지에 넣지 않는다.
 * 429·5xx·404·시간 초과·빈 응답이면 다음 모델로 넘어가고, 키 거절(400/401/403)은 바로 멈춘다.
 */
class GeminiClient(
    private val transport: HttpTransport,
    private val models: List<String> = DEFAULT_MODELS,
) {
    fun generate(apiKey: String, prompt: String, json: Boolean, maxTokens: Int = 8192, temperature: Double = 0.25): GeminiResult {
        val parts = JSONArray().put(JSONObject().put("text", prompt))
        return run(apiKey, parts, json, maxTokens, temperature.coerceIn(0.0, 1.0), models, 90_000)
    }

    /**
     * 공개 YouTube 영상을 Gemini 공식 영상 입력(file_data.file_uri)으로 받아쓴다(원본 gemini_video_transcript).
     * 자막이 없을 때만 한 번 쓰며, 비공개·연령 제한·길이 제한은 모델을 바꿔도 같아 오류로 끝난다.
     */
    fun videoTranscript(apiKey: String, url: String): GeminiResult {
        val parts = JSONArray()
            .put(JSONObject().put("text", FILE_DATA_PROMPT))
            .put(JSONObject().put("file_data", JSONObject().put("mime_type", "video/*").put("file_uri", url)))
        return run(apiKey, parts, false, 8192, 0.0, models.take(2), 60_000)
    }

    private fun run(apiKey: String, parts: JSONArray, json: Boolean, maxTokens: Int, temperature: Double, chain: List<String>, timeoutMs: Int): GeminiResult {
        val key = apiKey.trim()
        if (key.isEmpty()) throw UserFacingException("설정에서 Gemini 키를 먼저 저장해 주세요")
        val tried = mutableListOf<String>()
        for (model in chain) {
            val config = JSONObject().put("temperature", temperature).put("maxOutputTokens", maxTokens)
            if (json) config.put("responseMimeType", "application/json")
            val body = JSONObject()
                .put("contents", JSONArray().put(JSONObject().put("role", "user").put("parts", parts)))
                .put("generationConfig", config)
            val res = try {
                transport.execute(
                    HttpRequest(
                        "POST",
                        "$BASE/$model:generateContent",
                        mapOf("x-goog-api-key" to key, "Content-Type" to "application/json"),
                        body.toString(),
                        timeoutMs = timeoutMs,
                    ),
                )
            } catch (e: Exception) {
                tried += "$model=${e.javaClass.simpleName}"
                continue
            }
            when {
                res.status in setOf(400, 401, 403) ->
                    throw UserFacingException("Gemini 가 요청을 거절했습니다(HTTP ${res.status}). 설정의 Gemini 키와 권한을 확인해 주세요.")
                res.status >= 300 -> {
                    tried += "$model=HTTP${res.status}"
                    continue
                }
            }
            val text = runCatching { textOf(JSONObject(res.body)) }.getOrDefault("")
            if (text.isBlank()) {
                tried += "$model=빈 응답"
                continue
            }
            return GeminiResult(text.trim(), model)
        }
        throw UserFacingException(("Gemini 호출 실패 · 시도 " + tried.joinToString(" · ")).take(300))
    }

    private fun textOf(data: JSONObject): String {
        val parts = data.optJSONArray("candidates")?.optJSONObject(0)?.optJSONObject("content")?.optJSONArray("parts") ?: return ""
        return (0 until parts.length()).joinToString("") { parts.optJSONObject(it)?.optString("text").orEmpty() }
    }

    companion object {
        const val BASE = "https://generativelanguage.googleapis.com/v1beta/models"
        const val FILE_DATA_PROMPT =
            "이 유튜브 영상의 말을 받아쓰기 하듯 한국어로 옮기고, 이어서 핵심을 요약하라.\n" +
                "1) 화자 구분 없이 문단으로 정리한 전사문. 들리지 않는 말은 [불명]으로 적는다.\n" +
                "2) 빈 줄 하나 뒤에 '핵심 요약' 한 줄을 두고, 영상의 주장·근거·수치를 '- ' 목록 3~5줄로 적는다.\n" +
                "3) 판단에 필요한 화면 글자가 있으면 [화면] 표시로 짧게 적는다.\n" +
                "전사와 요약을 섞지 말고, 영상에 없는 내용을 만들지 마라."
        val DEFAULT_MODELS = listOf("gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-flash-lite-latest", "gemini-flash-latest")
    }
}

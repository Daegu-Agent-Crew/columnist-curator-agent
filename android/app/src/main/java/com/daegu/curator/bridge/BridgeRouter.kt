package com.daegu.curator.bridge

import com.daegu.curator.UserFacingException
import org.json.JSONObject

typealias Handler = (JSONObject) -> Any?

/**
 * JS → Kotlin 호출을 이름으로 나눠 실행하고 `{ok, data|error}` JSON 으로 감싼다.
 * 예상하지 못한 예외는 메시지를 버리고 종류만 알린다(키·토큰이 섞여 나가지 않게).
 */
class BridgeRouter(private val handlers: Map<String, Handler>) {
    fun handle(method: String, argsJson: String): String {
        val out = JSONObject()
        try {
            val handler = handlers[method] ?: throw UserFacingException("알 수 없는 요청입니다($method)")
            val args = try {
                if (argsJson.isBlank()) JSONObject() else JSONObject(argsJson)
            } catch (e: org.json.JSONException) {
                throw UserFacingException("요청 형식이 잘못됐습니다")
            }
            out.put("ok", true).put("data", handler(args) ?: JSONObject.NULL)
        } catch (e: UserFacingException) {
            out.put("ok", false).put("error", e.message)
        } catch (e: Exception) {
            out.put("ok", false).put("error", "내부 오류가 발생했습니다(${e.javaClass.simpleName})")
        }
        return out.toString()
    }
}

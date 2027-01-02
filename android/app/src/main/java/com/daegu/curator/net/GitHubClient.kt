package com.daegu.curator.net

import com.daegu.curator.UserFacingException
import org.json.JSONObject
import java.net.URLEncoder
import java.util.Base64

data class RemoteFile(val text: String, val sha: String)

/** GitHub Contents API. PAT 는 Authorization 헤더로만 보내고 오류 메시지에 넣지 않는다. */
class GitHubClient(private val transport: HttpTransport) {
    fun readFile(repo: String, path: String, branch: String, pat: String): RemoteFile? {
        val res = send(HttpRequest("GET", contentsUrl(repo, path) + "?ref=" + encode(branch), headers(pat)), "읽기")
        if (res.status == 404) return null
        if (res.status >= 400) throw failure("읽기", res)
        val data = JSONObject(res.body)
        val text = runCatching {
            String(Base64.getMimeDecoder().decode(data.optString("content")), Charsets.UTF_8)
        }.getOrDefault("")
        return RemoteFile(text, data.optString("sha"))
    }

    /** 파일을 만들거나 덮어쓰고 커밋 SHA 를 돌려준다. */
    fun putFile(repo: String, path: String, text: String, branch: String, pat: String, message: String): String {
        val existing = readFile(repo, path, branch, pat)
        val body = JSONObject()
            .put("message", message)
            .put("content", Base64.getEncoder().encodeToString(text.toByteArray(Charsets.UTF_8)))
            .put("branch", branch)
        if (existing != null && existing.sha.isNotEmpty()) body.put("sha", existing.sha)
        val res = send(
            HttpRequest("PUT", contentsUrl(repo, path), headers(pat) + ("Content-Type" to "application/json"), body.toString(), 25_000),
            "쓰기",
        )
        if (res.status >= 400) throw failure("쓰기", res)
        return runCatching { JSONObject(res.body).optJSONObject("commit")?.optString("sha").orEmpty() }.getOrDefault("")
    }

    private fun send(request: HttpRequest, action: String): HttpResponse = try {
        transport.execute(request)
    } catch (e: Exception) {
        throw UserFacingException("GitHub $action 실패(${e.javaClass.simpleName})")
    }

    private fun failure(action: String, res: HttpResponse): UserFacingException {
        val detail = runCatching { JSONObject(res.body).optString("message") }.getOrDefault("").take(160)
        return UserFacingException("GitHub $action 실패(HTTP ${res.status}${if (detail.isNotEmpty()) ", $detail" else ""})")
    }

    private fun headers(pat: String) = mapOf(
        "Authorization" to "Bearer ${pat.trim()}",
        "Accept" to "application/vnd.github+json",
        "X-GitHub-Api-Version" to "2022-11-28",
        "User-Agent" to "ColumnistDeskAndroid/0.1",
    )

    companion object {
        private val REPO_RE = Regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
        private val SEGMENT_RE = Regex("^[A-Za-z0-9가-힣_. -]+$")

        fun checkRepo(repo: String): String {
            val r = repo.trim()
            if (!REPO_RE.matches(r) || r.split('/').any { it == "." || it == ".." }) {
                throw UserFacingException("저장소는 owner/repository 형식으로 적어 주세요")
            }
            return r
        }

        fun checkPath(path: String): List<String> {
            val segments = path.split('/')
            if (path.startsWith("/") || segments.any { it.isEmpty() || it == "." || it == ".." || !SEGMENT_RE.matches(it) }) {
                throw UserFacingException("허용되지 않는 파일 경로입니다")
            }
            return segments
        }

        private fun encode(value: String) = URLEncoder.encode(value, "UTF-8").replace("+", "%20")

        private fun contentsUrl(repo: String, path: String) =
            "https://api.github.com/repos/${checkRepo(repo)}/contents/" + checkPath(path).joinToString("/") { encode(it) }
    }
}

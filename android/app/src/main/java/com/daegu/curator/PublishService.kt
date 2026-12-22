package com.daegu.curator

import com.daegu.curator.net.GitHubClient
import org.json.JSONArray
import org.json.JSONObject
import java.time.OffsetDateTime
import java.util.concurrent.atomic.AtomicBoolean

interface PublicationLedger {
    fun findPublication(fingerprint: String): JSONObject?
    fun savePublication(record: JSONObject)
}

data class PublishFile(val path: String, val text: String)

data class PublishRequest(
    val draftId: String,
    val fingerprint: String,
    val repo: String,
    val branch: String,
    /** core.js buildPublishPayload 의 entry(slug·title·url 등). */
    val entry: JSONObject,
    /** core.js publishFiles 결과. 모두 docs/posts/ 아래여야 한다. */
    val files: List<PublishFile>,
    val pat: String,
)

data class PublishResult(val alreadyPublished: Boolean, val url: String, val commit: String, val record: JSONObject)

/**
 * 사용자가 누른 발행만 수행한다. 같은 지문(초안 버전·제목·본문·대상)이 이미 발행됐으면 다시 올리지 않고,
 * 동시 발행을 막고, 모든 파일 업로드가 성공한 뒤에만 원장에 기록한다.
 */
class PublishService(private val ledger: PublicationLedger, private val github: GitHubClient) {
    private val inFlight = AtomicBoolean(false)

    fun publish(req: PublishRequest): PublishResult {
        val pat = req.pat.trim()
        if (pat.isEmpty()) throw UserFacingException("발행하려면 대상 저장소에 쓰기 권한이 있는 GitHub PAT 를 입력해 주세요")
        val repo = GitHubClient.checkRepo(req.repo)
        if (req.files.isEmpty()) throw UserFacingException("발행할 파일이 없습니다")
        req.files.forEach {
            GitHubClient.checkPath(it.path)
            if (!it.path.startsWith(POSTS_DIR)) throw UserFacingException("docs/posts/ 밖의 파일은 발행하지 않습니다(${it.path})")
        }
        ledger.findPublication(req.fingerprint)?.let {
            return PublishResult(true, it.optString("url"), it.optString("commit"), it)
        }
        if (!inFlight.compareAndSet(false, true)) throw UserFacingException("발행이 진행 중입니다. 완료 후 다시 확인해 주세요.")
        try {
            val message = "publish: ${req.entry.optString("title")}".take(120)
            var commit = ""
            for (file in req.files) commit = github.putFile(repo, file.path, file.text, req.branch, pat, message)
            val record = JSONObject(req.entry.toString())
                .put("fingerprint", req.fingerprint)
                .put("draft_id", req.draftId)
                .put("target", "$repo:${req.branch}:${req.files.first().path}")
                .put("published_at", OffsetDateTime.now().toString())
                .put("method", "github_api")
                .put("commit", commit)
                .put("files", JSONArray(req.files.map { it.path }))
            ledger.savePublication(record)
            return PublishResult(false, record.optString("url"), commit, record)
        } finally {
            inFlight.set(false)
        }
    }

    companion object {
        const val POSTS_DIR = "docs/posts/"
    }
}

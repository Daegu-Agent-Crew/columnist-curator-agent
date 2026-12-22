package com.daegu.curator

import com.daegu.curator.net.FakeTransport
import com.daegu.curator.net.GitHubClient
import com.daegu.curator.net.response
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class PublishServiceTest {
    /** 테스트 전용 메모리 원장. */
    private class MemoryLedger : PublicationLedger {
        val saved = mutableMapOf<String, JSONObject>()
        override fun findPublication(fingerprint: String) = saved[fingerprint]
        override fun savePublication(record: JSONObject) {
            saved[record.getString("fingerprint")] = record
        }
    }

    private fun request(pat: String = "github_pat_X", files: List<PublishFile> = defaultFiles) = PublishRequest(
        draftId = "D-1",
        fingerprint = "fp-1",
        repo = "me/blog",
        branch = "main",
        entry = JSONObject().put("slug", "2026-12-22-post").put("title", "Post").put("url", "https://me.github.io/blog/posts/2026-12-22-post.html"),
        files = files,
        pat = pat,
    )

    private val defaultFiles = listOf(
        PublishFile("docs/posts/2026-12-22-post.md", "md"),
        PublishFile("docs/posts/index.json", "[]"),
    )

    private fun putOk(sha: String) = arrayOf<Any>(response(404), response(201, "{\"commit\":{\"sha\":\"$sha\"}}"))

    @Test
    fun publishesEveryFileThenRecordsPublication() {
        val ledger = MemoryLedger()
        val transport = FakeTransport(*putOk("c1"), *putOk("c2"))
        val result = PublishService(ledger, GitHubClient(transport)).publish(request())
        assertFalse(result.alreadyPublished)
        assertEquals("c2", result.commit)
        assertEquals("https://me.github.io/blog/posts/2026-12-22-post.html", result.url)
        assertEquals(4, transport.requests.size)
        val record = ledger.saved.getValue("fp-1")
        assertEquals("D-1", record.getString("draft_id"))
        assertEquals("me/blog:main:docs/posts/2026-12-22-post.md", record.getString("target"))
        assertFalse(record.toString().contains("github_pat_X"))
    }

    @Test
    fun samePublicationFingerprintIsNotPublishedTwice() {
        val ledger = MemoryLedger().apply { saved["fp-1"] = JSONObject().put("fingerprint", "fp-1").put("url", "https://old") }
        val transport = FakeTransport()
        val result = PublishService(ledger, GitHubClient(transport)).publish(request())
        assertTrue(result.alreadyPublished)
        assertEquals("https://old", result.url)
        assertTrue(transport.requests.isEmpty())
    }

    @Test
    fun missingPatIsExplainedBeforeAnyNetworkCall() {
        val transport = FakeTransport()
        val err = assertThrows(UserFacingException::class.java) { PublishService(MemoryLedger(), GitHubClient(transport)).publish(request(pat = " ")) }
        assertTrue(err.message!!.contains("PAT"))
        assertTrue(transport.requests.isEmpty())
    }

    @Test
    fun filesOutsideDocsPostsAreRefused() {
        val files = listOf(PublishFile(".github/workflows/evil.yml", "x"))
        assertThrows(UserFacingException::class.java) { PublishService(MemoryLedger(), GitHubClient(FakeTransport())).publish(request(files = files)) }
    }

    @Test
    fun failedUploadIsNotRecordedAsPublished() {
        val ledger = MemoryLedger()
        val transport = FakeTransport(*putOk("c1"), response(404), response(409, "{\"message\":\"conflict\"}"))
        assertThrows(UserFacingException::class.java) { PublishService(ledger, GitHubClient(transport)).publish(request()) }
        assertNull(ledger.findPublication("fp-1"))
    }

    @Test
    fun concurrentPublishIsRejectedWhileOneIsInFlight() {
        val ledger = MemoryLedger()
        lateinit var service: PublishService
        var nested: Throwable? = null
        val transport = object : com.daegu.curator.net.HttpTransport {
            var calls = 0
            override fun execute(req: com.daegu.curator.net.HttpRequest): com.daegu.curator.net.HttpResponse {
                if (calls++ == 0) nested = runCatching { service.publish(request()) }.exceptionOrNull()
                return if (req.method == "GET") response(404) else response(201, "{\"commit\":{\"sha\":\"s\"}}")
            }
        }
        service = PublishService(ledger, GitHubClient(transport))
        service.publish(request())
        assertTrue(nested is UserFacingException)
        assertTrue(nested!!.message!!.contains("진행 중"))
    }
}

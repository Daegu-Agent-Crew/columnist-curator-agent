package com.daegu.curator.net

import com.daegu.curator.UserFacingException
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Base64

class GitHubClientTest {
    private val pat = "github_pat_SECRET"

    @Test
    fun readFileDecodesContentAndSendsBearerHeader() {
        val content = Base64.getMimeEncoder().encodeToString("[{\"slug\":\"a\"}]".toByteArray())
        val transport = FakeTransport(response(200, JSONObject().put("content", content).put("sha", "abc").toString()))
        val file = GitHubClient(transport).readFile("me/blog", "docs/posts/index.json", "main", pat)!!
        assertEquals("[{\"slug\":\"a\"}]", file.text)
        assertEquals("abc", file.sha)
        val req = transport.requests.single()
        assertEquals("https://api.github.com/repos/me/blog/contents/docs/posts/index.json?ref=main", req.url)
        assertEquals("Bearer $pat", req.headers["Authorization"])
        assertFalse(req.url.contains(pat))
    }

    @Test
    fun readMissingFileReturnsNull() {
        assertNull(GitHubClient(FakeTransport(response(404))).readFile("me/blog", "docs/posts/index.json", "main", pat))
    }

    @Test
    fun putFileSendsBase64ContentAndExistingSha() {
        val transport = FakeTransport(
            response(200, JSONObject().put("content", "").put("sha", "old-sha").toString()),
            response(200, JSONObject().put("commit", JSONObject().put("sha", "c0ffee")).toString()),
        )
        val commit = GitHubClient(transport).putFile("me/blog", "docs/posts/a b.md", "한글 본문", "main", pat, "publish: a")
        assertEquals("c0ffee", commit)
        val put = transport.requests[1]
        assertEquals("PUT", put.method)
        assertEquals("https://api.github.com/repos/me/blog/contents/docs/posts/a%20b.md", put.url)
        val body = JSONObject(put.body!!)
        assertEquals("한글 본문", String(Base64.getDecoder().decode(body.getString("content"))))
        assertEquals("old-sha", body.getString("sha"))
        assertEquals("main", body.getString("branch"))
    }

    @Test
    fun putNewFileOmitsSha() {
        val transport = FakeTransport(response(404), response(201, "{\"commit\":{\"sha\":\"n1\"}}"))
        GitHubClient(transport).putFile("me/blog", "docs/posts/new.md", "x", "main", pat, "m")
        assertFalse(JSONObject(transport.requests[1].body!!).has("sha"))
    }

    @Test
    fun writeFailureReportsStatusAndGitHubMessageButNotToken() {
        val transport = FakeTransport(response(404), response(403, "{\"message\":\"Resource not accessible by personal access token\"}"))
        val err = assertThrows(UserFacingException::class.java) {
            GitHubClient(transport).putFile("me/blog", "docs/posts/a.md", "x", "main", pat, "m")
        }
        assertTrue(err.message!!.contains("HTTP 403"))
        assertTrue(err.message!!.contains("Resource not accessible"))
        assertFalse(err.message!!.contains(pat))
    }

    @Test
    fun rejectsMalformedRepoAndTraversalPaths() {
        val client = GitHubClient(FakeTransport())
        assertThrows(UserFacingException::class.java) { client.readFile("me/blog/../x", "docs/posts/a.md", "main", pat) }
        assertThrows(UserFacingException::class.java) { client.readFile("me/blog", "docs/../.github/workflows/x.yml", "main", pat) }
        assertThrows(UserFacingException::class.java) { client.readFile("me/blog", "/etc/passwd", "main", pat) }
    }
}

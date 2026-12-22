package com.daegu.curator

import android.content.Context
import com.daegu.curator.bridge.BridgeRouter
import com.daegu.curator.bridge.Handler
import com.daegu.curator.data.SecretStore
import com.daegu.curator.data.SqliteStore
import com.daegu.curator.net.GeminiClient
import com.daegu.curator.net.GitHubClient
import com.daegu.curator.net.PageFetcher
import com.daegu.curator.net.UrlConnectionTransport
import org.json.JSONArray
import org.json.JSONObject

/** 기기 안 서비스 묶음과 JS 브리지 메서드 표. 원격 백엔드는 없다. */
class AppServices(context: Context) {
    val store = SqliteStore(context)
    private val secrets = SecretStore(context)
    private val transport = UrlConnectionTransport()
    private val fetcher = PageFetcher(transport)
    private val gemini = GeminiClient(transport)
    private val github = GitHubClient(transport)
    private val publisher = PublishService(store, github)

    val router = BridgeRouter(handlers())

    private infix fun String.handles(handler: Handler) = this to handler

    private fun handlers(): Map<String, Handler> = mapOf(
        "materials.list" handles { JSONArray(store.listMaterials()) },
        "materials.get" handles { a -> store.getMaterial(a.getString("id")) },
        "materials.save" handles { a -> store.saveMaterial(a.getJSONObject("material")) },

        "drafts.list" handles { JSONArray(store.listDrafts()) },
        "drafts.get" handles { a -> store.getDraft(a.getString("id")) },
        "drafts.create" handles { a ->
            store.createDraft(a.getString("materialId"), a.optString("title"), a.optString("angleLabel"), a.getString("content"), a.optString("note"), a.optJSONObject("references"))
        },
        "drafts.addRevision" handles { a ->
            store.addRevision(a.getString("draftId"), a.getString("kind"), a.getString("content"), a.optString("note"), a.optJSONObject("references"), a.optBoolean("freezeLatest"))
        },
        "drafts.setDisplay" handles { a -> store.setDraftDisplay(a.getString("draftId"), a, a.optJSONObject("legacyReferences")) },

        "publications.list" handles { a -> JSONArray(store.listPublications(a.optString("query"), a.optInt("limit", 20))) },

        "settings.get" handles { store.getSettings() },
        "settings.save" handles { a -> store.saveSettings(a.getJSONObject("settings")) },

        "secrets.status" handles { JSONObject(secrets.status()) },
        "secrets.set" handles { a ->
            when (a.getString("name")) {
                SecretStore.GEMINI -> secrets.setGeminiKey(a.getString("value"))
                SecretStore.PAT -> secrets.setPat(a.getString("value"))
                else -> throw UserFacingException("알 수 없는 비밀 항목입니다")
            }
            JSONObject(secrets.status())
        },
        "secrets.clear" handles { a ->
            val name = a.getString("name")
            if (name != SecretStore.GEMINI && name != SecretStore.PAT) throw UserFacingException("알 수 없는 비밀 항목입니다")
            secrets.clear(name)
            JSONObject(secrets.status())
        },

        "fetch.url" handles { a ->
            val page = fetcher.fetch(a.getString("url"))
            JSONObject().put("finalUrl", page.finalUrl).put("title", page.title).put("text", page.text).put("truncated", page.truncated)
        },
        "gemini.generate" handles { a ->
            val r = gemini.generate(secrets.geminiKey(), a.getString("prompt"), a.optBoolean("json"), a.optInt("maxTokens", 8192))
            JSONObject().put("text", r.text).put("model", r.model)
        },

        "github.index" handles { a ->
            val pat = patFrom(a)
            if (pat.isEmpty()) throw UserFacingException("발행하려면 GitHub PAT 를 입력해 주세요")
            github.readFile(a.getString("repo"), "docs/posts/index.json", a.getString("branch"), pat)?.text.orEmpty()
        },
        "github.publish" handles { a ->
            val pat = patFrom(a)
            val arr = a.getJSONArray("files")
            val files = (0 until arr.length()).map { i -> arr.getJSONObject(i).let { f -> PublishFile(f.getString("path"), f.getString("text")) } }
            val result = publisher.publish(
                PublishRequest(a.getString("draftId"), a.getString("fingerprint"), a.getString("repo"), a.getString("branch"), a.getJSONObject("entry"), files, pat),
            )
            // 업로드가 성공한 PAT 만, 사용자가 "기억"을 고른 경우에만 저장한다.
            if (a.optBoolean("remember") && a.optString("pat").isNotBlank()) secrets.setPat(a.optString("pat"))
            JSONObject().put("alreadyPublished", result.alreadyPublished).put("url", result.url).put("commit", result.commit).put("record", result.record)
        },

        "backup.export" handles { store.exportAll().toString(2) },
    )

    /** 이번 요청에 입력한 PAT 가 우선, 없으면 기기에 저장한 PAT. */
    private fun patFrom(a: JSONObject) = a.optString("pat").trim().ifEmpty { secrets.pat() }
}

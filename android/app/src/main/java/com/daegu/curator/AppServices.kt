package com.daegu.curator

import android.content.Context
import android.content.Intent
import com.daegu.curator.bridge.BridgeRouter
import com.daegu.curator.bridge.Handler
import com.daegu.curator.data.SecretStore
import com.daegu.curator.data.SqliteStore
import com.daegu.curator.net.FeedFetcher
import com.daegu.curator.net.GeminiClient
import com.daegu.curator.net.GitHubClient
import com.daegu.curator.net.MediaFetcher
import com.daegu.curator.net.PageFetcher
import com.daegu.curator.net.UrlConnectionTransport
import org.json.JSONArray
import org.json.JSONObject

/** 기기 안 서비스 묶음과 JS 브리지 메서드 표. 원격 백엔드는 없다. */
class AppServices(context: Context) {
    private val appContext = context.applicationContext
    val store = SqliteStore(context)
    private val secrets = SecretStore(context)
    private val transport = UrlConnectionTransport()
    private val fetcher = PageFetcher(transport)
    private val gemini = GeminiClient(transport)
    private val media = MediaFetcher(fetcher, gemini)
    private val feeds = FeedFetcher(fetcher)
    private val github = GitHubClient(transport)
    private val publisher = PublishService(store, github)

    val router = BridgeRouter(handlers())

    private infix fun String.handles(handler: Handler) = this to handler

    private fun handlers(): Map<String, Handler> = mapOf(
        "materials.list" handles { JSONArray(store.listMaterials()) },
        "materials.get" handles { a -> store.getMaterial(a.getString("id")) },
        "materials.save" handles { a -> store.saveMaterial(a.getJSONObject("material"), a.optString("expectUpdatedAt").ifEmpty { null }) },

        "drafts.list" handles { JSONArray(store.listDrafts()) },
        "drafts.get" handles { a -> store.getDraft(a.getString("id")) },
        "drafts.create" handles { a ->
            store.createDraft(a.getString("materialId"), a.optString("title"), a.optString("angleLabel"), a.getString("content"), a.optString("note"), a.optJSONObject("references"), a.optJSONObject("meta"))
        },
        "drafts.addRevision" handles { a ->
            store.addRevision(
                a.getString("draftId"), a.getString("kind"), a.getString("content"), a.optString("note"), a.optJSONObject("references"),
                a.optBoolean("freezeLatest"), a.optJSONObject("meta"), a.optString("expectRevisionId").ifEmpty { null },
            )
        },
        "drafts.setDisplay" handles { a -> store.setDraftDisplay(a.getString("draftId"), a, a.optJSONObject("legacyReferences")) },

        // 보강 대화·실행 기록·수집 기록. expectVersion 이 있으면 버전이 같을 때만 저장한다.
        "docs.get" handles { a -> store.getDoc(a.getString("key")) },
        "docs.put" handles { a ->
            val expect = if (a.has("expectVersion") && !a.isNull("expectVersion")) a.getInt("expectVersion") else null
            store.putDoc(a.getString("key"), a.getJSONObject("doc"), expect)
        },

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
        // 수집 실패는 예외가 아니라 status·note 로 돌려준다(화면이 붙여넣기를 안내). 키는 결과에 넣지 않는다.
        "fetch.media" handles { a -> media.fetch(a.getString("url"), secrets.geminiKey()) },
        "sources.fetch" handles { a -> feeds.fetch(a.getJSONObject("source")) },
        "gemini.generate" handles { a ->
            val r = gemini.generate(secrets.geminiKey(), a.getString("prompt"), a.optBoolean("json"), a.optInt("maxTokens", 8192), a.optDouble("temperature", 0.25))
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
                PublishRequest(
                    a.getString("draftId"), a.getString("fingerprint"), a.getString("repo"), a.getString("branch"), a.getJSONObject("entry"), files, pat,
                    a.optJSONObject("ledger") ?: JSONObject(),
                ),
            )
            // 업로드가 성공한 PAT 만, 사용자가 "기억"을 고른 경우에만 저장한다.
            if (a.optBoolean("remember") && a.optString("pat").isNotBlank()) secrets.setPat(a.optString("pat"))
            JSONObject().put("alreadyPublished", result.alreadyPublished).put("url", result.url).put("commit", result.commit).put("record", result.record)
        },

        "backup.export" handles { store.exportAll().toString(2) },
        // 덧붙이기만 한다(기존 항목 덮어쓰기 없음). 검사·충돌에 걸리면 아무것도 바꾸지 않는다. 키·PAT 는 가져오지 않는다.
        "backup.import" handles { a -> store.importAll(a.getString("text")) },

        // 실행 기록·백업 JSON 을 다른 앱(파일·메일 등)으로 보낸다. 무엇을 보낼지는 사용자가 고른다.
        "share.text" handles { a ->
            val text = a.getString("text")
            if (text.length > 900_000) throw UserFacingException("내보낼 내용이 너무 큽니다. 복사 상자를 이용해 주세요.")
            val send = Intent(Intent.ACTION_SEND).setType("application/json")
                .putExtra(Intent.EXTRA_SUBJECT, a.optString("title").take(120))
                .putExtra(Intent.EXTRA_TEXT, text)
            appContext.startActivity(Intent.createChooser(send, a.optString("title").take(120)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        },
    )

    /** 이번 요청에 입력한 PAT 가 우선, 없으면 기기에 저장한 PAT. */
    private fun patFrom(a: JSONObject) = a.optString("pat").trim().ifEmpty { secrets.pat() }
}

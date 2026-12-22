package com.daegu.curator

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.util.Log
import android.webkit.ConsoleMessage
import android.webkit.WebResourceError
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import com.daegu.curator.bridge.JsBridge
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * 앱 번들 안의 화면(file:///android_asset/web/)만 WebView 에 띄운다.
 * 다른 주소로의 이동은 막고 외부 브라우저로 넘긴다 — 원격 페이지가 JS 브리지를 만지지 못하게.
 */
class MainActivity : Activity() {
    private lateinit var webView: WebView
    private lateinit var services: AppServices
    private val executor: ExecutorService = Executors.newFixedThreadPool(3)

    @SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        services = AppServices(applicationContext)
        webView = WebView(this)
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false // android_asset 은 이 설정과 무관하게 열린다
            allowContentAccess = false
            setGeolocationEnabled(false)
        }
        webView.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView, url: String, favicon: android.graphics.Bitmap?) {
                Log.i("CCAWebView", "page started: " + url.substringBefore('?'))
            }

            override fun onPageFinished(view: WebView, url: String) {
                Log.i("CCAWebView", "page finished: " + url.substringBefore('?'))
                view.evaluateJavascript("document.body ? document.body.innerText.length : -1") { length ->
                    Log.i("CCAWebView", "body text length: $length")
                }
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                Log.e("CCAWebView", "load error: ${request.url.path} code=${error.errorCode} description=${error.description}")
            }

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url
                if (url.toString().startsWith(APP_ORIGIN)) return false
                if (url.scheme == "http" || url.scheme == "https") {
                    runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url.toString()))) }
                }
                return true
            }
        }
        webView.webChromeClient = object : WebChromeClient() {
            override fun onConsoleMessage(message: ConsoleMessage): Boolean {
                Log.i("CCAWebView", "console ${message.messageLevel()} ${message.sourceId().substringAfterLast('/')} :${message.lineNumber()} ${message.message()}")
                return true
            }
        } // confirm()/prompt() 기본 대화상자
        webView.addJavascriptInterface(JsBridge(webView, services.router, executor), "CCANative")
        setContentView(webView)
        Log.i("CCAWebView", "loading bundled app")
        if (savedInstanceState == null) webView.loadUrl(APP_ORIGIN + "index.html") else webView.restoreState(savedInstanceState)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        webView.saveState(outState)
    }

    @Deprecated("Activity 기본 뒤로 가기 대신 화면 안 이동을 먼저 되돌린다")
    override fun onBackPressed() {
        webView.evaluateJavascript("window.CCAApp ? window.CCAApp.back() : false") { handled ->
            if (handled != "true") {
                @Suppress("DEPRECATION")
                super.onBackPressed()
            }
        }
    }

    override fun onDestroy() {
        executor.shutdown()
        webView.destroy()
        services.store.close()
        super.onDestroy()
    }

    companion object {
        const val APP_ORIGIN = "file:///android_asset/web/"
    }
}

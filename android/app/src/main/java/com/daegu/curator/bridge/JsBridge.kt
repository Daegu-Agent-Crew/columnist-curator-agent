package com.daegu.curator.bridge

import android.webkit.JavascriptInterface
import android.webkit.WebView
import org.json.JSONObject
import java.util.concurrent.ExecutorService

/**
 * `window.CCANative.call(id, method, argsJson)` → 백그라운드에서 [BridgeRouter] 실행 →
 * 메인 스레드에서 `CCABridge.resolve(id, resultJson)` 로 돌려준다(네트워크 중 화면이 멈추지 않게).
 */
class JsBridge(
    private val webView: WebView,
    private val router: BridgeRouter,
    private val executor: ExecutorService,
) {
    @JavascriptInterface
    fun call(id: String, method: String, argsJson: String) {
        executor.execute {
            val result = router.handle(method, argsJson)
            webView.post {
                webView.evaluateJavascript("window.CCABridge && window.CCABridge.resolve(${JSONObject.quote(id)}, ${JSONObject.quote(result)})", null)
            }
        }
    }
}

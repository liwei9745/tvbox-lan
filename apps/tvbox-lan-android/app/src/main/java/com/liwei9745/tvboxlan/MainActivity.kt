package com.liwei9745.tvboxlan

import android.annotation.SuppressLint
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.view.KeyEvent
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.appcompat.app.AppCompatActivity
import java.net.HttpURLConnection
import java.net.URL

/** 主界面：启动本地服务端（前台服务），轮询 127.0.0.1:18090/api/state 就绪后用 WebView 打开工作台。 */
class MainActivity : AppCompatActivity() {

    private lateinit var web: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        web = WebView(this)
        setContentView(web)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.mediaPlaybackRequiresUserGesture = false
        web.settings.allowFileAccess = true
        web.settings.allowContentAccess = true
        web.settings.loadWithOverviewMode = true
        web.settings.useWideViewPort = true
        web.settings.cacheMode = WebSettings.LOAD_DEFAULT
        web.webChromeClient = WebChromeClient()
        web.webViewClient = WebViewClient()

        val remote = intent?.getStringExtra("url")
        if (!remote.isNullOrBlank()) {
            web.loadUrl(remote + "/app")
            return
        }

        android.util.Log.i("TVBoxLan", "starting ServerService")
        startForegroundService(Intent(this, ServerService::class.java))
        val waiting = "<html><body style='background:#0F172A;color:#E6EDF9;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0'><div style='text-align:center'><h2>TVBox-LAN</h2><p>正在启动内置服务端…</p></div></body></html>"
        web.loadDataWithBaseURL(null, waiting, "text/html", "utf-8", null)

        Thread({
            val base = "http://127.0.0.1:" + ServerService.ADMIN_PORT
            var ok = false
            for (i in 0 until 40) {
                if (probe(base + "/api/state")) { ok = true; break }
                Thread.sleep(500)
            }
            runOnUiThread {
                if (ok) {
                    web.loadUrl(base + "/app")
                } else {
                    val fail = "<html><body style='background:#0F172A;color:#E6EDF9;font-family:sans-serif;padding:24px'><h2>服务启动失败</h2><p>请检查存储权限或重启应用。</p><p>" + (ServerService.lastError ?: "") + "</p></body></html>"
                    web.loadDataWithBaseURL(null, fail, "text/html", "utf-8", null)
                }
            }
        }, "wait-ready").start()
    }

    private fun probe(url: String): Boolean {
        return try {
            val c = URL(url).openConnection() as HttpURLConnection
            c.connectTimeout = 1000
            c.readTimeout = 1000
            c.responseCode == 200
        } catch (e: Exception) { false }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_BACK && web.canGoBack()) {
            web.goBack(); return true
        }
        return super.onKeyDown(keyCode, event)
    }
}

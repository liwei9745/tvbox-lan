package com.liwei9745.tvboxlan

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.KeyEvent
import android.webkit.ValueCallback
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
    private var filePathCallback: ValueCallback<Array<Uri>>? = null

    companion object {
        private const val FILE_CHOOSER_REQUEST = 4101
    }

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

        // WebView 内 <input type="file"> 默认点了没反应：必须由宿主接管文件选择器，
        // 否则「导入源 → 点击选择」在 Android 上无法调起手机本地文件目录。
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                callback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?
            ): Boolean {
                // 同一个 WebView 再次触发时，先取消上一次未完成的选择，避免页面一直等待。
                this@MainActivity.filePathCallback?.onReceiveValue(null)
                this@MainActivity.filePathCallback = callback
                return try {
                    val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "*/*"
                        if (fileChooserParams?.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) {
                            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                        }
                    }
                    @Suppress("DEPRECATION")
                    startActivityForResult(Intent.createChooser(intent, "选择要导入的文件"), FILE_CHOOSER_REQUEST)
                    true
                } catch (e: Exception) {
                    android.util.Log.e("TVBoxLan", "open file chooser failed", e)
                    this@MainActivity.filePathCallback = null
                    false
                }
            }
        }
        // 更新页在页面内显示下载进度；完成后调用本桥接，把 HTTP 下载地址交给系统浏览器保存 APK。
        // Android WebView 对 blob: 下载支持不可靠，交给浏览器下载可获得系统下载进度与安装流程。
        web.addJavascriptInterface(object {
            @android.webkit.JavascriptInterface
            fun openDownload(url: String) {
                if (!url.startsWith("http://") && !url.startsWith("https://")) return
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                } catch (e: Exception) {
                    android.util.Log.e("TVBoxLan", "open download failed", e)
                    android.widget.Toast.makeText(this@MainActivity, "未找到可用浏览器，请手动打开 " + url, android.widget.Toast.LENGTH_LONG).show()
                }
            }
        }, "TVBoxAndroid")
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

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != FILE_CHOOSER_REQUEST) return
        val cb = filePathCallback
        filePathCallback = null
        if (cb == null) return
        if (resultCode != Activity.RESULT_OK) {
            cb.onReceiveValue(null)
            return
        }
        val uris = ArrayList<Uri>()
        val clip = data?.clipData
        if (clip != null) {
            for (i in 0 until clip.itemCount) {
                clip.getItemAt(i)?.uri?.let { uris.add(it) }
            }
        } else {
            data?.data?.let { uris.add(it) }
        }
        cb.onReceiveValue(if (uris.isEmpty()) null else uris.toTypedArray())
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

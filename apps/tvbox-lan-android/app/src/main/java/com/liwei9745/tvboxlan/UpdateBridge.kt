package com.liwei9745.tvboxlan

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.util.UUID
import kotlin.concurrent.thread

/** UI 状态只在主线程更新。WebView 的同步查询只读取不可变快照。 */
internal class UpdateBridge(
    private val activity: Activity,
    private val web: WebView,
    saved: Bundle?
) : WebViewClient() {
    private val apk = File(activity.cacheDir, "updates/update.apk")
    private var active: ApkDownload? = null
    private var asset = ""
    private var source = ""
    private var received = 0L
    private var total = 0L
    private var status = "idle"
    private var cached = false
    private var foreground = false
    @Volatile private var token = ""
    @Volatile private var snapshot = ""

    init {
        if (saved != null && saved.containsKey("updateAsset") && apk.isFile) {
            asset = saved.getString("updateAsset").orEmpty()
            source = saved.getString("updateSource").orEmpty()
            received = saved.getLong("updateSize")
            total = received
            cached = true
            if (saved.getBoolean("updatePermission")) publish("permission", "等待安装授权")
            else publish("ready", "安装包已缓存，可重新安装")
        } else publish("idle", "")
        web.addJavascriptInterface(this, "_TVBoxUpdate")
        // 不要在这里覆盖 webViewClient：MainActivity 负责设置客户端并把
        // onPageStarted/onPageFinished 转发给本类，否则更新桥不会注入。
    }

    private fun local(url: String?): Boolean {
        val address = url?.substringBefore('#')?.substringBefore('?') ?: return false
        return address == "$ADMIN_ORIGIN/app" || address.startsWith("$ADMIN_ORIGIN/app/")
    }

    override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
        token = ""
        stopMediaCheck()
        mediaSnapshot = "{}"
    }

    override fun onPageFinished(view: WebView, url: String?) {
        if (!local(url) || !local(view.url)) return
        // A repeated page-finished callback rotates the bridge even without page-started.
        stopMediaCheck()
        // addJavascriptInterface 对所有 frame 可见，只有本机顶层工作台得到本次导航的调用令牌。
        token = UUID.randomUUID().toString()
        view.evaluateJavascript("""
            (function(key, native) {
                if (location.origin !== '$ADMIN_ORIGIN' || !/^\/app(\/|$)/.test(location.pathname)) return;
                window.TVBoxAndroid = {
                    startMediaCheck: function() { native.startMediaCheck(key); },
                    cancelMediaCheck: function() { native.cancelMediaCheck(key); },
                    mediaCheckStatus: function() { return native.mediaCheckStatus(key); },
                    startUpdate: function(a, s) { native.startUpdate(key, a, s || 'auto'); },
                    cancelUpdate: function() { native.cancelUpdate(key); },
                    retryInstall: function() { native.retryInstall(key); },
                    updateStatus: function() { return native.updateStatus(key); }
                };
                window.dispatchEvent(new Event('tvbox-media-ready'));
                if (typeof window.onTVBoxUpdate === 'function') window.onTVBoxUpdate($snapshot);
            })('$token', window._TVBoxUpdate);
        """.trimIndent(), null)
    }

    private fun command(key: String?, action: () -> Unit) {
        activity.runOnUiThread {
            if (foreground && token.isNotEmpty() && key == token && local(web.url)) action()
        }
    }

    private var mediaRun = 0L
    private var mediaCheck: OfflineMediaCheck? = null
    @Volatile private var mediaSnapshot = "{}"

    private fun stopMediaCheck() {
        mediaCheck?.cancel()
        mediaCheck = null
    }

    @JavascriptInterface fun mediaCheckStatus(key: String?): String =
        if (token.isNotEmpty() && key == token) mediaSnapshot else "{}"

    @JavascriptInterface fun cancelMediaCheck(key: String?) = command(key) { stopMediaCheck() }

    @JavascriptInterface fun startMediaCheck(key: String?) = command(key) {
        val route = Uri.parse(web.url ?: "").fragment?.substringBefore('?')
        if (mediaCheck != null || (route != "/browser" && route != "/stage")) return@command
        mediaRun++
        mediaSnapshot = JSONObject().put("run", mediaRun).put("status", "running").toString()
        val check = OfflineMediaCheck(activity) { report ->
            mediaCheck = null
            val provider = runCatching {
                if (Build.VERSION.SDK_INT >= 26) WebView.getCurrentWebViewPackage()?.versionName else null
            }.getOrNull()
            mediaSnapshot = JSONObject().put("run", mediaRun).put("status", report.getString("status"))
                .put("page", report.getBoolean("page")).put("request", report.getBoolean("request"))
                .put("manifestSuite", report.getInt("manifestSuite"))
                .put("hls", report.getBoolean("hls")).put("dash", report.getBoolean("dash"))
                .put("rejectedFake", report.getBoolean("rejectedFake")).put("denied", report.getBoolean("denied"))
                .put("playbackVerified", false)
                .put("elapsedMs", report.getLong("elapsedMs", -1L))
                .put("provider", provider.orEmpty())
                // 主页面加载/HTTP 错误诊断字段：始终存在，无错误时为空/0，不改变既有字段语义。
                .put("errorKind", report.getString("errorKind", ""))
                .put("errorCode", report.getInt("errorCode", 0))
                .put("httpStatus", report.getInt("httpStatus", 0))
                .put("errorDescription", report.getString("errorDescription", ""))
                .put("errorUrl", report.getString("errorUrl", ""))
                .put("errorStage", report.getString("errorStage", "")).toString()
        }
        mediaCheck = check
        check.start()
    }

    @JavascriptInterface fun updateStatus(key: String?): String =
        if (token.isNotEmpty() && key == token) snapshot else "{}"

    @JavascriptInterface fun startUpdate(key: String?, name: String?, route: String?) = command(key) {
        if (active != null || status == "permission" || status == "installing") return@command
        if (cached && asset == name) {
            prepare(retry = true)
            return@command
        }
        asset = name.orEmpty().take(128)
        source = route.orEmpty().take(64)
        cached = false
        received = 0
        total = 0
        prepare(retry = false)
    }

    @JavascriptInterface fun cancelUpdate(key: String?) = command(key) {
        active?.cancel() ?: return@command
        active = null
        publish("cancelled", "更新已取消")
    }

    @JavascriptInterface fun retryInstall(key: String?) = command(key) {
        if (active == null && cached && status != "permission" && status != "installing") prepare(retry = true)
    }

    private fun publish(state: String, message: String) {
        status = state
        snapshot = JSONObject().put("status", state).put("message", message)
            .put("asset", asset).put("source", source).put("received", received).put("total", total)
            .put("canRetryInstall", cached && state in setOf("ready", "error", "cancelled")).toString()
        if (token.isNotEmpty() && local(web.url)) {
            web.evaluateJavascript("if(location.origin==='$ADMIN_ORIGIN' && typeof window.onTVBoxUpdate==='function') window.onTVBoxUpdate($snapshot);", null)
        }
    }

    private fun prepare(retry: Boolean) {
        val job = ApkDownload()
        active = job
        val name = asset
        val route = source
        val size = received
        if (retry) publish("verifying", "正在校验已下载的安装包")
        else publish("downloading", "正在下载安装包")
        thread(name = "apk-update") {
            var temp: File? = null
            try {
                val file = if (retry) {
                    check(apk.isFile && size > 0 && apk.length() == size) { "安装包缓存已失效，请重新下载" }
                    apk
                } else {
                    val part = File.createTempFile("update-", ".apk", activity.cacheDir)
                    temp = part
                    job.fetch(name, route, part) { bytes, length ->
                        activity.runOnUiThread {
                            if (active === job) {
                                received = bytes
                                total = length
                                publish("downloading", "正在下载安装包")
                            }
                        }
                    }
                    activity.runOnUiThread {
                        if (active === job) publish("verifying", "正在校验安装包和签名")
                    }
                    part
                }
                verifyUpdate(activity, file, name)
                activity.runOnUiThread {
                    if (active !== job) {
                        if (!retry) file.delete()
                        return@runOnUiThread
                    }
                    active = null
                    if (!retry) {
                        apk.parentFile?.mkdirs()
                        if (!file.renameTo(apk)) {
                            file.delete()
                            publish("error", "无法保存安装包，请检查可用空间")
                            return@runOnUiThread
                        }
                    }
                    cached = true
                    install()
                }
            } catch (e: Exception) {
                temp?.delete()
                activity.runOnUiThread {
                    if (active === job) {
                        active = null
                        cached = false
                        if (retry) apk.delete()
                        publish("error", if (e is IllegalStateException || e is IllegalArgumentException)
                            e.message ?: "安装包校验失败" else "下载或读取失败，请检查线路与可用空间后重试")
                    }
                }
            }
        }
    }

    private fun needsPermission() = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
        !runCatching { activity.packageManager.canRequestPackageInstalls() }.getOrDefault(false)

    @Suppress("DEPRECATION")
    private fun install() {
        if (!foreground || activity.isFinishing || activity.isDestroyed ||
            (token.isEmpty() && web.url?.startsWith("http") == true && !local(web.url))) {
            publish("ready", "安装包已就绪，请点击安装")
            return
        }
        try {
            if (needsPermission()) {
                publish("permission", "请允许此应用安装未知应用，返回后继续")
                activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${activity.packageName}")))
                return
            }
            val uri = FileProvider.getUriForFile(activity, "${activity.packageName}.updates", apk)
            publish("installing", "请在系统安装器中确认安装")
            try {
                activity.startActivity(Intent(Intent.ACTION_INSTALL_PACKAGE, uri)
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
            } catch (_: ActivityNotFoundException) {
                activity.startActivity(Intent(Intent.ACTION_VIEW)
                    .setDataAndType(uri, "application/vnd.android.package-archive")
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
            }
        } catch (_: Exception) {
            publish("error", if (status == "permission") "请在系统设置中允许安装未知应用后重试"
                else "无法打开系统安装器，请检查安装权限后重试")
        }
    }

    fun onResume() {
        foreground = true
        when (status) {
            "permission" -> if (needsPermission()) publish("ready", "未获得安装权限，请重试安装")
                else prepare(retry = true)
            "installing" -> publish("ready", "已返回工作台，如未安装可重试")
        }
    }

    fun onPause() {
        foreground = false
        stopMediaCheck()
    }

    fun save(out: Bundle) {
        if (!cached) return
        out.putString("updateAsset", asset)
        out.putString("updateSource", source)
        out.putLong("updateSize", received)
        out.putBoolean("updatePermission", status == "permission")
    }

    fun close() {
        token = ""
        stopMediaCheck()
        active?.cancel()
        active = null
        web.removeJavascriptInterface("_TVBoxUpdate")
    }
}

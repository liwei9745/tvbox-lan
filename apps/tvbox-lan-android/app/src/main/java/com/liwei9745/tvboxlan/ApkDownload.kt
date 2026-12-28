package com.liwei9745.tvboxlan

import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import java.io.File
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URL
import java.security.MessageDigest
import kotlin.concurrent.thread

internal const val ADMIN_ORIGIN = "http://127.0.0.1:${ServerService.ADMIN_PORT}"
private const val MAX_BYTES = 512L * 1024 * 1024
private const val APK_TYPE = "application/vnd.android.package-archive"

/** 每次下载独立持有连接；取消后即使旧线程迟到，也不会发布文件。 */
internal class ApkDownload {
    @Volatile private var cancelled = false
    @Volatile private var connection: HttpURLConnection? = null

    fun cancel() {
        cancelled = true
        val active = connection ?: return
        thread(name = "cancel-update") { runCatching { active.disconnect() } }
    }

    fun fetch(asset: String, source: String, file: File, progress: (Long, Long) -> Unit) {
        // 仅接受本项目的 Android 安装包：兼容旧的 -android.apk 与新的 -android-{mobile|tv}-{abi}.apk。
        require(Regex("TVBox-LAN-[0-9][A-Za-z0-9.+_-]{0,79}-android(?:-(?:mobile|tv)-(?:arm64-v8a|armeabi-v7a|x86_64|universal))?[.]apk").matches(asset) &&
            Regex("[A-Za-z0-9_-]{1,40}").matches(source)) { "无效的安装包名称或线路" }
        val url = Uri.parse("$ADMIN_ORIGIN/api/update/download").buildUpon()
            .appendQueryParameter("asset", asset).appendQueryParameter("source", source).build()
        val conn = URL(url.toString()).openConnection(Proxy.NO_PROXY) as HttpURLConnection
        connection = conn
        try {
            check(!cancelled)
            conn.instanceFollowRedirects = false
            conn.useCaches = false
            conn.connectTimeout = 5_000
            conn.readTimeout = 90_000
            conn.setRequestProperty("Accept-Encoding", "identity")
            val code = conn.responseCode
            check(code == HttpURLConnection.HTTP_OK) { "下载失败（HTTP $code），请重新检测线路" }
            val type = conn.contentType?.substringBefore(';')?.trim()?.lowercase()
            check(type == APK_TYPE || type == "application/octet-stream") { "后台未返回 APK 文件" }
            check(conn.getHeaderField("Content-Disposition") == "attachment; filename=\"$asset\"") {
                "后台返回的安装包名称不匹配，请重新检查更新"
            }
            val sizes = listOfNotNull(conn.getHeaderField("Content-Length"),
                conn.getHeaderField("X-TVBox-Update-Size")).map { it.toLongOrNull() ?: -1L }
            check(sizes.all { it in 1..MAX_BYTES } && sizes.distinct().size <= 1) { "安装包大小异常" }
            val expected = sizes.firstOrNull() ?: 0L
            val sha = conn.getHeaderField("X-TVBox-Update-SHA256")
            check(sha == null || sha.matches(Regex("[a-fA-F0-9]{64}"))) { "安装包摘要格式错误" }
            check(expected > 0 || sha != null) { "无法确认安装包完整性，请更换线路" }
            val digest = MessageDigest.getInstance("SHA-256")
            var received = 0L
            var last = 0L
            conn.inputStream.use { input ->
                file.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (!cancelled) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        received += count
                        check(received <= MAX_BYTES && (expected == 0L || received <= expected)) { "安装包超出预计大小" }
                        output.write(buffer, 0, count)
                        digest.update(buffer, 0, count)
                        val now = SystemClock.elapsedRealtime()
                        if (now - last >= 150) {
                            progress(received, expected)
                            last = now
                        }
                    }
                }
            }
            check(!cancelled)
            check(received > 0 && file.length() == received && (expected == 0L || received == expected)) {
                "安装包下载不完整，请重新下载"
            }
            if (sha != null) {
                val actual = digest.digest().joinToString("") { "%02x".format(it) }
                check(actual.equals(sha, ignoreCase = true)) { "安装包 SHA-256 校验失败" }
            }
            progress(received, received)
        } finally {
            connection = null
            conn.disconnect()
        }
    }
}

@Suppress("DEPRECATION")
internal fun verifyUpdate(context: Context, apk: File, asset: String) {
    val pm = context.packageManager
    val flags = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES
        else PackageManager.GET_SIGNATURES
    val installed = pm.getPackageInfo(context.packageName, flags)
    val candidate = pm.getPackageArchiveInfo(apk.absolutePath, flags) ?: error("无法解析或验证安装包")
    check(candidate.packageName == context.packageName) { "安装包包名不匹配" }
    fun PackageInfo.signers() = if (Build.VERSION.SDK_INT >= 28)
        signingInfo?.apkContentsSigners?.toSet() else signatures?.toSet()
    val trusted = installed.signers()
    check(!trusted.isNullOrEmpty() && trusted == candidate.signers()) { "安装包签名与当前应用不符" }
    fun PackageInfo.code() = if (Build.VERSION.SDK_INT >= 28) longVersionCode else versionCode.toLong()
    check(candidate.code() > installed.code()) { "安装包版本不高于当前应用" }
    val vn = candidate.versionName ?: ""
    check(vn.isNotEmpty() && Regex("TVBox-LAN-" + Regex.escape(vn) + "-android(?:-(?:mobile|tv)-(?:arm64-v8a|armeabi-v7a|x86_64|universal))?[.]apk").matches(asset)) {
        "安装包版本与所选更新不符"
    }
}

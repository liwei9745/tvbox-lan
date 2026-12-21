package com.liwei9745.tvboxlan

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.os.Build
import android.os.IBinder
import android.util.Log
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File

/** 在 Chaquopy Python 里启动 TVBox-LAN 服务端（admin + player），Android 前台服务保活（dataSync）。 */
class ServerService : Service() {

    companion object {
        const val TAG = "TVBoxLanServer"
        const val CHANNEL_ID = "tvboxlan-server"
        const val NOTIFICATION_ID = 1001
        const val ADMIN_PORT = 18090
        const val PLAYER_PORT = 18091
        @Volatile var running = false
        @Volatile var lastError: String? = null
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createChannel()
        try {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(applicationContext))
            }
        } catch (e: Throwable) {
            lastError = "Python 初始化失败: " + (e.message ?: e.toString())
            Log.e(TAG, "Python.start failed", e)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFICATION_ID, buildNotification(),
                android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(NOTIFICATION_ID, buildNotification())
        }
        if (!running) {
            running = true
            Thread({
                try {
                    startPythonServer()
                } catch (e: Throwable) {
                    lastError = e.message ?: e.toString()
                    Log.e(TAG, "python server init failed", e)
                }
            }, "tvboxlan-python").start()
        }
        return START_STICKY
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val chan = NotificationChannel(CHANNEL_ID, "TVBox-LAN 服务", NotificationManager.IMPORTANCE_LOW)
            chan.description = "本机 TVBox-LAN 服务端运行状态"
            getSystemService(NotificationManager::class.java).createNotificationChannel(chan)
        }
    }

    private fun buildNotification(): Notification {
        val b = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            Notification.Builder(this, CHANNEL_ID) else Notification.Builder(this)
        return b.setContentTitle("TVBox-LAN 运行中")
            .setContentText("后台地址 http://127.0.0.1:" + ADMIN_PORT + "/app")
            .setSmallIcon(android.R.drawable.stat_sys_upload)
            .build()
    }

    private fun startPythonServer() {
        val py = Python.getInstance()
        val dataDir = File(filesDir, "tvbox-data")
        dataDir.mkdirs()
        val resDir = File(filesDir, "tvbox-res")
        extractAssets(resDir)
        val boot = py.getModule("tvbox_boot")
        val tv = (resources.configuration.uiMode and android.content.res.Configuration.UI_MODE_TYPE_MASK) ==
            android.content.res.Configuration.UI_MODE_TYPE_TELEVISION
        boot.callAttr("boot", resDir.absolutePath, dataDir.absolutePath, ADMIN_PORT, PLAYER_PORT, tv)
    }

    private fun extractAssets(target: File) {
        // 只复制 assets/tvbox/ 到 filesDir/tvbox-res/<相对路径>（admin/, player/, tools/）
        // 旧逻辑只判断 .ready 存在：升级 APK 后永远用旧的前端/脚本，新功能看不到。
        // 改为用当前 versionName 作为版本戳，每次安装新版本强制重新解包；tvbox-data 用户数据目录不受影响。
        val stamp = try { packageManager.getPackageInfo(packageName, 0).versionName ?: "" } catch (e: Exception) { "" }
        val ready = File(target, ".ready")
        if (stamp.isNotEmpty() && ready.exists() && ready.readText().trim() == stamp) return
        if (target.exists()) target.deleteRecursively()
        target.mkdirs()
        val am = assets
        fun copyDir(assetPath: String, outDir: File) {
            val children = am.list(assetPath) ?: return
            for (name in children) {
                val full = if (assetPath.isEmpty()) name else assetPath + "/" + name
                val out = File(outDir, name)
                val kids = am.list(full) ?: emptyArray()
                if (kids.isNotEmpty()) {
                    out.mkdirs()
                    copyDir(full, out)
                } else {
                    out.parentFile?.mkdirs()
                    am.open(full).use { input -> out.outputStream().use { output -> input.copyTo(output) } }
                }
            }
        }
        copyDir("tvbox", target)
        ready.writeText(stamp.ifEmpty { "ok" })
    }

    override fun onDestroy() {
        running = false
        super.onDestroy()
    }
}

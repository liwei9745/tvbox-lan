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
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForeground(NOTIFICATION_ID, buildNotification())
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
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(this))
        }
        val py = Python.getInstance()
        val dataDir = File(filesDir, "tvbox-data")
        dataDir.mkdirs()
        val resDir = File(filesDir, "tvbox-res")
        extractAssets(resDir)
        val boot = py.getModule("tvbox_boot")
        boot.callAttr("boot", resDir.absolutePath, dataDir.absolutePath, ADMIN_PORT, PLAYER_PORT)
    }

    private fun extractAssets(target: File) {
        if (File(target, ".ready").exists()) return
        val am = assets
        fun copyDir(path: String) {
            val children = am.list(path) ?: return
            for (name in children) {
                val full = if (path.isEmpty()) name else path + "/" + name
                val out = File(target, full)
                val kids = am.list(full) ?: emptyArray()
                if (kids.isNotEmpty()) {
                    out.mkdirs()
                    copyDir(full)
                } else {
                    out.parentFile?.mkdirs()
                    am.open(full).use { input -> out.outputStream().use { output -> input.copyTo(output) } }
                }
            }
        }
        copyDir("")
        File(target, ".ready").writeText("ok")
    }

    override fun onDestroy() {
        running = false
        super.onDestroy()
    }
}

package com.liwei9745.tvboxlan

import android.content.Context
import android.system.Os
import android.util.Log
import org.json.JSONObject
import java.io.File
import java.net.InetSocketAddress
import java.net.Socket

object NodeBridge {
    private const val TAG = "TVBoxNodeBridge"
    private const val PORT = 18097

    init {
        System.loadLibrary("native-lib")
        System.loadLibrary("node")
    }

    private external fun startNodeWithArguments(arguments: Array<String>): Int

    @Volatile private var started = false

    private fun writeStatus(ctx: Context, state: String, message: String = "", exitCode: Int? = null) {
        try {
            val dir = File(ctx.filesDir, "tvbox-data").apply { mkdirs() }
            val o = JSONObject()
            o.put("state", state)
            o.put("message", message)
            o.put("updated_at", System.currentTimeMillis())
            if (exitCode != null) o.put("exit_code", exitCode)
            File(dir, "node_executor.json").writeText(o.toString())
        } catch (t: Throwable) { Log.w(TAG, "write node status failed", t) }
    }

    /** Start nodejs-mobile once per app process; node::Start cannot be called twice. */
    fun ensureStarted(ctx: Context): Boolean {
        if (started) return true
        synchronized(this) {
            if (started) return true
            val res = File(ctx.filesDir, "tvbox-res")
            val worker = File(res, "tools/jsdev/worker.mjs")
            if (!worker.isFile) {
                Log.e(TAG, "embedded jsdev worker missing: ${worker.absolutePath}")
                writeStatus(ctx, "failed", "缺少内置 JS worker 文件（tools/jsdev/worker.mjs）")
                return false
            }
            writeStatus(ctx, "starting", "")
            try {
                Os.setenv("TMPDIR", ctx.cacheDir.absolutePath, true)
                Os.setenv("HOME", ctx.filesDir.absolutePath, true)
                Os.setenv("PORT", PORT.toString(), true)
                Os.setenv("JSDEV_HOST", "127.0.0.1", true)
                Os.setenv("ALLOW_PRIVATE", "1", true)
                Os.setenv("TVBOX_JSDEV_EMBEDDED", "1", true)
                Os.setenv("NODE_OPTIONS", "--max-old-space-size=384", true)
            } catch (t: Throwable) {
                Log.w(TAG, "setenv failed", t)
            }
            started = true
            Thread({
                try {
                    val rc = startNodeWithArguments(arrayOf("node", worker.absolutePath))
                    Log.i(TAG, "embedded node exited: $rc")
                    writeStatus(ctx, if (rc == 0) "exited" else "failed", "node::Start 返回 $rc", rc)
                } catch (t: Throwable) {
                    Log.e(TAG, "embedded node failed", t)
                    writeStatus(ctx, "failed", "Node 启动异常：" + (t.message ?: t.toString()))
                }
            }, "tvboxlan-node").start()
            // Give the worker a short head start so /api/runtime sees nodeRunner immediately.
            for (i in 0 until 30) {
                try {
                    Socket().use { it.connect(InetSocketAddress("127.0.0.1", PORT), 200); writeStatus(ctx, "running", ""); return true }
                } catch (_: Throwable) {}
                try { Thread.sleep(200) } catch (_: InterruptedException) { break }
            }
            writeStatus(ctx, "starting", "等待内置 Node 端口就绪超时，请稍后刷新能力或重新打开 App")
            Log.w(TAG, "embedded node worker not listening yet")
            return false
        }
    }
}

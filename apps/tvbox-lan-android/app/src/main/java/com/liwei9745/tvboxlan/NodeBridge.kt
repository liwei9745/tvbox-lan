package com.liwei9745.tvboxlan

import android.content.Context
import android.os.Process
import android.os.SystemClock
import android.system.Os
import android.util.Log
import org.json.JSONObject
import java.io.File
import java.net.InetSocketAddress
import java.net.Socket

object NodeBridge {
    private const val TAG = "TVBoxNodeBridge"
    private const val PORT = 18097
    private const val START_TIMEOUT_MS = 6000L

    private external fun startNodeWithArguments(arguments: Array<String>): Int

    @Volatile private var state = "dormant"
    private var startedAt = 0L

    // State writes are serialized by the bridge monitor; readers see complete JSON.
    private fun setState(ctx: Context, next: String, message: String = "", exitCode: Int? = null) {
        state = next
        try {
            val dir = File(ctx.filesDir, "tvbox-data").apply { mkdirs() }
            val target = File(dir, "node_executor.json")
            val tmp = File(dir, "node_executor.json.tmp")
            val o = JSONObject()
            o.put("state", next)
            o.put("message", message)
            o.put("pid", Process.myPid())
            o.put("updated_at", System.currentTimeMillis())
            if (exitCode != null) o.put("exit_code", exitCode)
            tmp.writeText(o.toString())
            if (!tmp.renameTo(target)) Log.w(TAG, "could not publish node status")
        } catch (t: Throwable) { Log.w(TAG, "write node status failed", t) }
    }

    /** Publish dormant without loading either native library. */
    @Synchronized fun prepareOnDemand(ctx: Context) {
        if (state == "dormant") setState(ctx, "dormant")
    }

    /** Start nodejs-mobile once per service process; the same deadline is shared by all callers. */
    fun ensureStarted(ctx: Context): Boolean {
        val deadline = synchronized(this) {
            when (state) {
                "running" -> return true
                "failed", "exited" -> return false
                "dormant" -> {
                    val worker = File(ctx.filesDir, "tvbox-res/tools/jsdev/worker.mjs")
                    if (!worker.isFile) {
                        setState(ctx, "failed", "缺少内置 JS worker 文件（tools/jsdev/worker.mjs）")
                        return false
                    }
                    startedAt = SystemClock.elapsedRealtime()
                    setState(ctx, "starting")
                    try {
                        Thread({ runNode(ctx, worker) }, "tvboxlan-node").start()
                    } catch (t: Throwable) {
                        setState(ctx, "failed", "无法启动内置 Node 线程")
                        Log.e(TAG, "could not start node thread", t)
                        return false
                    }
                }
            }
            startedAt + START_TIMEOUT_MS
        }
        do {
            if (state == "running") return true
            if (state != "starting") return false
            try {
                Socket().use { it.connect(InetSocketAddress("127.0.0.1", PORT), 150) }
                return synchronized(this) {
                    if (state == "starting") setState(ctx, "running")
                    state == "running"
                }
            } catch (_: java.io.IOException) {}
            if (SystemClock.elapsedRealtime() >= deadline) break
            try { Thread.sleep(100) } catch (_: InterruptedException) {
                Thread.currentThread().interrupt()
                return false
            }
        } while (true)
        // A late listener can still become healthy; never start a second native instance.
        return false
    }

    private fun runNode(ctx: Context, worker: File) {
        try {
            System.loadLibrary("native-lib")
            System.loadLibrary("node")
            // Avoid changing the already-running Python service's PORT or HOME.
            Os.setenv("TVBOX_JSDEV_HOME", ctx.filesDir.absolutePath, true)
            Os.setenv("TVBOX_JSDEV_PORT", PORT.toString(), true)
            Os.setenv("TMPDIR", ctx.cacheDir.absolutePath, true)
            Os.setenv("JSDEV_HOST", "127.0.0.1", true)
            Os.setenv("ALLOW_PRIVATE", "1", true)
            Os.setenv("TVBOX_JSDEV_EMBEDDED", "1", true)
            Os.setenv("NODE_OPTIONS", "--max-old-space-size=384", true)
            val rc = startNodeWithArguments(arrayOf("node", worker.absolutePath))
            Log.i(TAG, "embedded node exited: $rc")
            synchronized(this) { setState(ctx, if (rc == 0) "exited" else "failed", "node::Start 返回 $rc", rc) }
        } catch (t: Throwable) {
            Log.e(TAG, "embedded node failed", t)
            synchronized(this) { setState(ctx, "failed", "内置 Node 启动失败，请尝试重载") }
        }
    }
}

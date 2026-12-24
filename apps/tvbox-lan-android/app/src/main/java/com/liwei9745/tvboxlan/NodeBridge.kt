package com.liwei9745.tvboxlan

import android.content.Context
import android.system.Os
import android.util.Log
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

    /** Start nodejs-mobile once per app process; node::Start cannot be called twice. */
    fun ensureStarted(ctx: Context): Boolean {
        if (started) return true
        synchronized(this) {
            if (started) return true
            val res = File(ctx.filesDir, "tvbox-res")
            val worker = File(res, "tools/jsdev/worker.mjs")
            if (!worker.isFile) {
                Log.e(TAG, "embedded jsdev worker missing: ${worker.absolutePath}")
                return false
            }
            try {
                Os.setenv("TMPDIR", ctx.cacheDir.absolutePath, true)
                Os.setenv("HOME", ctx.filesDir.absolutePath, true)
                Os.setenv("PORT", PORT.toString(), true)
                Os.setenv("JSDEV_HOST", "127.0.0.1", true)
                Os.setenv("ALLOW_PRIVATE", "1", true)
                Os.setenv("TVBOX_JSDEV_EMBEDDED", "1", true)
                Os.setenv("NODE_OPTIONS", "--max-old-space-size=384", true)
                Os.chdir(ctx.filesDir.absolutePath)
            } catch (t: Throwable) {
                Log.w(TAG, "setenv failed", t)
            }
            started = true
            Thread({
                try {
                    val rc = startNodeWithArguments(arrayOf("node", worker.absolutePath))
                    Log.i(TAG, "embedded node exited: $rc")
                } catch (t: Throwable) {
                    Log.e(TAG, "embedded node failed", t)
                }
            }, "tvboxlan-node").start()
            // Give the worker a short head start so /api/runtime sees nodeRunner immediately.
            for (i in 0 until 30) {
                try {
                    Socket().use { it.connect(InetSocketAddress("127.0.0.1", PORT), 200); return true }
                } catch (_: Throwable) {}
                try { Thread.sleep(200) } catch (_: InterruptedException) { break }
            }
            Log.w(TAG, "embedded node worker not listening yet")
            return false
        }
    }
}

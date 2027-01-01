package com.liwei9745.tvboxlan

import android.annotation.SuppressLint
import android.app.ActivityManager
import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Bundle
import android.view.KeyEvent
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import java.net.HttpURLConnection
import java.net.URL

/** 主界面：启动本地服务端（前台服务），轮询 127.0.0.1:18090/api/state 就绪后用 WebView 打开工作台。 */
class MainActivity : AppCompatActivity() {

    private lateinit var web: WebView
    private lateinit var safeRoot: android.widget.FrameLayout
    private var updates: UpdateBridge? = null
    private var panel: ServicePanel? = null
    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    @Volatile private var adminPageActive = false
    private val returnHandler = Handler(Looper.getMainLooper())
    private var pendingReturnToFront: PlayerHandoff? = null

    // 对象身份就是本次交接的代次。先消费再校验，失败也不允许重试或跨代返回。
    private inner class PlayerHandoff(val route: String, val player: String, val ownerTask: Int) : Runnable {
        override fun run() {
            if (pendingReturnToFront !== this) return
            cancelPendingReturnToFront()
            try {
                if (!canUseAdminPage() || web.url != route || taskId != ownerTask) return
                if (!playerStillInFront()) return
                startActivity(Intent(this@MainActivity, MainActivity::class.java).addFlags(
                    Intent.FLAG_ACTIVITY_REORDER_TO_FRONT or Intent.FLAG_ACTIVITY_SINGLE_TOP))
            } catch (e: RuntimeException) {
                android.util.Log.w("TVBoxLan", "Player return unavailable; return manually", e)
            }
        }

        @Suppress("DEPRECATION")
        private fun playerStillInFront(): Boolean {
            // getRunningTasks 可能只返回本应用的任务；仅排第一不证明可见。
            // API 33 前没有公开的 TaskInfo.isVisible()，无法确认时请用户手动返回。
            if (Build.VERSION.SDK_INT < 33 || isInMultiWindowMode || isInPictureInPictureMode) return false
            if (getSystemService(android.os.PowerManager::class.java)?.isInteractive != true) return false
            if (getSystemService(android.app.KeyguardManager::class.java)?.isKeyguardLocked != false) return false
            val top = getSystemService(ActivityManager::class.java)?.getRunningTasks(1)?.singleOrNull()
                ?: return false
            return top.taskId == ownerTask && top.isRunning && top.isVisible() &&
                top.topActivity?.packageName == player
        }
    }

    private fun isAdminUrl(url: String?): Boolean {
        val address = url?.substringBefore('#')?.substringBefore('?') ?: return false
        return address == "$ADMIN_ORIGIN/app" || address.startsWith("$ADMIN_ORIGIN/app/")
    }

    private fun canUseAdminPage(): Boolean =
        adminPageActive && !isFinishing && !isDestroyed && ::web.isInitialized && isAdminUrl(web.url)

    companion object {
        private const val FILE_CHOOSER_REQUEST = 4101
        // 播放器成功启动后等待其完成前台切换/开始缓冲，再由原生 Handler 延迟一次回管理台。
        private const val PLAYER_RETURN_DELAY_MS = 2000L
    }

    /** 播放器成功启动后由原生主线程 Handler 延迟回前台；不等待 JS 请求、不依赖 WebView 计时器。 */
    private fun launchPlayerAndReturnToAdmin(launch: Intent, label: String) {
        runOnUiThread {
            if (!canUseAdminPage() || !hasWindowFocus() ||
                !lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED)) return@runOnUiThread
            cancelPendingReturnToFront()
            val route = web.url ?: return@runOnUiThread
            val player = launch.component?.packageName ?: return@runOnUiThread
            val ownerTask = taskId
            if (ownerTask < 0 || player == packageName) return@runOnUiThread
            val pending = PlayerHandoff(route, player, ownerTask)
            try {
                startActivity(launch)
                pendingReturnToFront = pending
                if (!returnHandler.postDelayed(pending, PLAYER_RETURN_DELAY_MS)) cancelPendingReturnToFront()
            } catch (e: RuntimeException) {
                cancelPendingReturnToFront()
                android.util.Log.e("TVBoxLan", "launch $label failed", e)
            }
        }
    }

    private fun cancelPendingReturnToFront() {
        pendingReturnToFront?.let { returnHandler.removeCallbacks(it) }
        pendingReturnToFront = null
    }

    /**
     * 让 WebView 外的系统栏/挖孔区域与当前 UI 主题一致：
     * classic 使用深色 #0F172A + 浅色图标；apple 使用浅色 #F2F2F7 + 深色图标。
     * Edge-to-edge（Android 15+ 强制）下系统栏颜色可能被忽略，因此同时给 safeRoot 设背景色，padding 区域即安全区。
     */
    @Suppress("DEPRECATION")
    private fun applySystemBarTheme(theme: String) {
        val apple = theme == "apple"
        val barColor = android.graphics.Color.parseColor(if (apple) "#F2F2F7" else "#0F172A")
        safeRoot.setBackgroundColor(barColor)
        window.statusBarColor = barColor
        window.navigationBarColor = barColor
        val controller = WindowInsetsControllerCompat(window, window.decorView)
        controller.isAppearanceLightStatusBars = apple
        controller.isAppearanceLightNavigationBars = apple
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        web = WebView(this)
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) WebView.setWebContentsDebuggingEnabled(true)
        // WebView ignores its own padding for CSS layout, so system-bar insets must live on a parent container.
        safeRoot = android.widget.FrameLayout(this)
        safeRoot.addView(web, android.widget.FrameLayout.LayoutParams(
            android.view.ViewGroup.LayoutParams.MATCH_PARENT, android.view.ViewGroup.LayoutParams.MATCH_PARENT))
        setContentView(safeRoot)
        web.addJavascriptInterface(object {
            @android.webkit.JavascriptInterface
            fun restartApp(): Boolean {
                if (!adminPageActive) return false
                val activity = this@MainActivity
                runOnUiThread {
                    if (activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                    Toast.makeText(activity, "正在重载内置 Node…", Toast.LENGTH_SHORT).show()
                    activity.getSharedPreferences("tvbox-service", 0).edit().putBoolean("stopped", false).apply()
                    val amgr = activity.applicationContext.getSystemService(android.content.Context.ACTIVITY_SERVICE) as ActivityManager
                    val oldPid = amgr.runningAppProcesses?.firstOrNull {
                        it.processName == activity.applicationContext.packageName + ":server"
                    }?.pid ?: -1
                    activity.stopService(Intent(activity, ServerService::class.java))
                    Thread({
                        // Only :server hosts the embedded Node runtime. Wait for its normal stop to end it,
                        // then start a fresh process and redraw this Activity. No background activity launch needed.
                        var alive = oldPid > 0
                        val deadline = android.os.SystemClock.elapsedRealtime() + 4000
                        if (alive) {
                            while (alive && android.os.SystemClock.elapsedRealtime() < deadline) {
                                alive = amgr.runningAppProcesses?.any { it.pid == oldPid } == true
                                if (alive) { try { Thread.sleep(50) } catch (_: InterruptedException) { break } }
                            }
                        } else {
                            try { Thread.sleep(300) } catch (_: InterruptedException) {}
                        }
                        if (alive) {
                            android.os.Process.killProcess(oldPid)
                            try { Thread.sleep(200) } catch (_: InterruptedException) {}
                        }
                        activity.runOnUiThread {
                            if (activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                            val start = Intent(activity, ServerService::class.java).setAction(ServerService.ACTION_START)
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) activity.startForegroundService(start) else activity.startService(start)
                            activity.recreate()
                        }
                    }, "tvbox-reload-node").start()
                }
                return true
            }

            @android.webkit.JavascriptInterface
            fun showKeyboard() {
                runOnUiThread {
                    val imm = getSystemService(INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager
                    imm.showSoftInput(web, android.view.inputmethod.InputMethodManager.SHOW_IMPLICIT)
                }
            }

            @android.webkit.JavascriptInterface
            fun launchPlayerClient(uid: Int): Boolean {
                if (!adminPageActive) return false
                val pkgs = packageManager.getPackagesForUid(uid)
                val target = pkgs?.firstOrNull { it != packageName } ?: return false
                val launch = packageManager.getLaunchIntentForPackage(target) ?: return false
                // 放进当前 task：测试结束才能以 REORDER_TO_FRONT 回到本 Activity，
                // 不做跨 task 的后台 startActivity（Android 10+ 会拦截）。
                launch.flags = launch.flags and Intent.FLAG_ACTIVITY_NEW_TASK.inv()
                launchPlayerAndReturnToAdmin(launch, "player client")
                return true
            }

            @android.webkit.JavascriptInterface
            fun launchKnownPlayerClient(): Boolean {
                if (!adminPageActive) return false
                // Android 13 can deny apps access to /proc/net/tcp6, so the socket UID
                // may be unavailable. Fall back to the FongMi-family mobile package.
                for (target in listOf("com.fongmi.android.tv", "com.fongmi.android.tv.debug")) {
                    if (target == packageName) continue
                    val launch = packageManager.getLaunchIntentForPackage(target) ?: continue
                    launch.flags = launch.flags and Intent.FLAG_ACTIVITY_NEW_TASK.inv()
                    launchPlayerAndReturnToAdmin(launch, "known player client")
                    return true
                }
                return false
            }

            @android.webkit.JavascriptInterface
            fun launchPlayerClientPackage(target: String): Boolean {
                if (!adminPageActive) return false
                if (target == packageName) return false
                val launch = packageManager.getLaunchIntentForPackage(target) ?: return false
                launch.flags = launch.flags and Intent.FLAG_ACTIVITY_NEW_TASK.inv()
                launchPlayerAndReturnToAdmin(launch, "player client package")
                return true
            }

            @android.webkit.JavascriptInterface
            fun playerClientPackageForUid(uid: Int): String {
                val pkgs = packageManager.getPackagesForUid(uid)
                return pkgs?.firstOrNull { it != packageName } ?: ""
            }

            @android.webkit.JavascriptInterface
            fun playerClientCandidates(): String {
                val out = org.json.JSONArray()
                try {
                    val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
                    val keywords = Regex("(?i)(fongmi|ok影视|oktv|ok影音|影视仓|tvbox|catvod|猫影视|天光云影)")
                    val known = setOf("com.fongmi.android.tv", "com.fongmi.android.tv.debug")
                    val seen = HashSet<String>()
                    for (ri in packageManager.queryIntentActivities(intent, 0)) {
                        val ai = ri.activityInfo.applicationInfo
                        val pkg = ai.packageName
                        if (pkg == packageName || !seen.add(pkg)) continue
                        val label = packageManager.getApplicationLabel(ai).toString()
                        if (pkg in known || keywords.containsMatchIn(label) || keywords.containsMatchIn(pkg)) {
                            out.put(org.json.JSONObject().put("packageName", pkg).put("label", label).put("uid", ai.uid))
                        }
                    }
                } catch (_: Exception) {}
                return out.toString()
            }

            @android.webkit.JavascriptInterface
            // 保留旧 JS 接口；无代次的请求不能触发或取消任何交接。
            fun returnToApp() = Unit

            @android.webkit.JavascriptInterface
            fun lanAddresses(): String {
                val out = org.json.JSONArray()
                try {
                    val en = java.net.NetworkInterface.getNetworkInterfaces() ?: return "[]"
                    while (en.hasMoreElements()) {
                        val nif = en.nextElement()
                        if (!nif.isUp || nif.isLoopback) continue
                        val addrs = nif.inetAddresses
                        while (addrs.hasMoreElements()) {
                            val a = addrs.nextElement()
                            if (a.isLoopbackAddress || a.isLinkLocalAddress) continue
                            val host = a.hostAddress ?: continue
                            out.put(org.json.JSONObject().put("iface", nif.name).put("address", host)
                                .put("family", if (a is java.net.Inet4Address) "ipv4" else "ipv6"))
                        }
                    }
                } catch (_: Exception) {}
                return out.toString()
            }

            @android.webkit.JavascriptInterface
            fun permissionState(): String {
                val notif = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                    checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) == android.content.pm.PackageManager.PERMISSION_GRANTED
                val power = getSystemService(POWER_SERVICE) as android.os.PowerManager
                val battery = power.isIgnoringBatteryOptimizations(packageName)
                val cm = getSystemService(CONNECTIVITY_SERVICE) as android.net.ConnectivityManager
                val caps = cm.activeNetwork?.let { cm.getNetworkCapabilities(it) }
                val network = caps?.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
                val validated = caps?.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true
                return org.json.JSONObject()
                    .put("edition", BuildConfig.EDITION)
                    .put("mobile", BuildConfig.EDITION == "mobile")
                    .put("notification", notif)
                    .put("battery", battery)
                    .put("network", network)
                    .put("validated", validated)
                    .put("sdk", Build.VERSION.SDK_INT)
                    .toString()
            }

            @android.webkit.JavascriptInterface
            fun requestNotificationPermission(): Boolean {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                    checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                    runOnUiThread { requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1) }
                }
                return true
            }

            @android.webkit.JavascriptInterface
            fun requestIgnoreBatteryOptimization(): Boolean {
                val power = getSystemService(POWER_SERVICE) as android.os.PowerManager
                if (power.isIgnoringBatteryOptimizations(packageName)) return true
                val intent = Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:$packageName"))
                runOnUiThread {
                    try {
                        // Android TV exposes a real Settings handler plus a *tv.settings* empty stub.
                        // Prefer the explicit com.android.settings handler to avoid an unusable chooser.
                        val handlers = packageManager.queryIntentActivities(intent, 0)
                        val preferred = handlers.firstOrNull { it.activityInfo?.packageName == "com.android.settings" }?.activityInfo
                        when {
                            preferred != null -> startActivity(Intent(intent).setClassName(preferred.packageName, preferred.name))
                            handlers.size == 1 -> startActivity(intent)
                            else -> try { startActivity(Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) } catch (_: Exception) { openBackgroundSettings() }
                        }
                    } catch (_: Exception) { openBackgroundSettings() }
                }
                return true
            }

            @android.webkit.JavascriptInterface
            fun openAppDetails(): Boolean {
                runOnUiThread {
                    try { startActivity(Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:$packageName"))) } catch (_: Exception) {}
                }
                return true
            }

            @android.webkit.JavascriptInterface
            fun openNetworkSettings(): Boolean {
                runOnUiThread {
                    try { startActivity(Intent(android.provider.Settings.ACTION_WIRELESS_SETTINGS)) }
                    catch (_: Exception) { try { startActivity(Intent(android.provider.Settings.ACTION_WIFI_SETTINGS)) } catch (_: Exception) {} }
                }
                return true
            }

            @android.webkit.JavascriptInterface
            fun setUiTheme(theme: String) {
                val t = if (theme == "apple") "apple" else "classic"
                runOnUiThread { applySystemBarTheme(t) }
            }
        }, "TVBoxHost")
        WindowCompat.setDecorFitsSystemWindows(window, false)
        ViewCompat.setOnApplyWindowInsetsListener(safeRoot) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
        ViewCompat.requestApplyInsets(safeRoot)
        applySystemBarTheme("classic")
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

        val remote = intent?.getStringExtra("url")
        if (!remote.isNullOrBlank()) {
            web.webViewClient = WebViewClient()
            web.loadUrl(remote + "/app")
            return
        }

        updates = UpdateBridge(this, web, savedInstanceState)
        panel = ServicePanel(this) { handleServiceAction(it) }
        android.util.Log.i("TVBoxLan", "starting ServerService")
        if (!getSharedPreferences("tvbox-service",0).getBoolean("stopped", false)) {
            val service = Intent(this, ServerService::class.java).setAction(ServerService.ACTION_START)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(service)
        }
        val waiting = "<html><body style='background:#0F172A;color:#E6EDF9;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0'><div style='text-align:center'><h2>TVBox-LAN</h2><p>正在启动内置服务端…</p></div></body></html>"
        web.loadDataWithBaseURL(null, waiting, "text/html", "utf-8", null)

        var startupHistoryCleared = false
        web.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                super.onPageStarted(view, url, favicon)
                // UpdateBridge 也需要页面开始/结束回调来重置令牌并注入 window.TVBoxAndroid。
                view?.let { updates?.onPageStarted(it, url, favicon) }
                adminPageActive = false
                cancelPendingReturnToFront()
            }
            override fun doUpdateVisitedHistory(view: WebView?, url: String?, isReload: Boolean) {
                super.doUpdateVisitedHistory(view, url, isReload)
                if (pendingReturnToFront?.route != url) cancelPendingReturnToFront()
            }
            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                view?.let { updates?.onPageFinished(it, url) }
                adminPageActive = isAdminUrl(url) && isAdminUrl(view?.url)
                if (!adminPageActive) cancelPendingReturnToFront()
                if (!startupHistoryCleared && adminPageActive) {
                    startupHistoryCleared = true
                    view?.clearHistory()
                }
            }
        }

        if (getSharedPreferences("tvbox-service",0).getBoolean("stopped", false)) {
            web.loadDataWithBaseURL(null, "<html><body style=\"background:#0F172A;color:#E6EDF9;font-family:sans-serif;padding:24px\"><h2>服务已停止</h2><p>按返回键打开服务中心并选择启动。</p></body></html>", "text/html", "utf-8", null)
            return
        }
        Thread({
            val base = ADMIN_ORIGIN
            var ok = false
            for (i in 0 until 40) {
                if (probe(base + "/api/state")) { ok = true; break }
                Thread.sleep(500)
            }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                if (ok) {
                    web.loadUrl(base + "/app")
                } else {
                    val fail = "<html><body style='background:#0F172A;color:#E6EDF9;font-family:sans-serif;padding:24px'><h2>服务启动失败</h2><p>请检查存储权限或重启应用。</p><p>" + (ServerService.lastError ?: "") + "</p></body></html>"
                    web.loadDataWithBaseURL(null, fail, "text/html", "utf-8", null)
                }
            }
        }, "wait-ready").start()
    }

    override fun onResume() {
        super.onResume()
        // 用户手动返回或原生返回后，不再响应上次启动的延迟回调和迟到的 JS 兜底。
        cancelPendingReturnToFront()
        updates?.onResume()
        if (panel?.showing == true) showServicePanel()
        notifyWebResumed()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        notifyWebResumed()
    }

    private fun notifyWebResumed() {
        if (::web.isInitialized) web.post { try { web.evaluateJavascript("window.dispatchEvent(new Event('tvbox-resume'))", null) } catch (_: Exception) {} }
    }

    override fun onPause() {
        updates?.onPause()
        super.onPause()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        updates?.save(outState)
        super.onSaveInstanceState(outState)
    }

    override fun onDestroy() {
        updates?.close()
        cancelPendingReturnToFront()
        panel?.dismiss()
        super.onDestroy()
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

    private fun handleServiceAction(action:String){
        when(action){
            "start" -> { getSharedPreferences("tvbox-service",0).edit().putBoolean("stopped", false).apply(); val i=Intent(this,ServerService::class.java).setAction(ServerService.ACTION_START); if(Build.VERSION.SDK_INT>=26) startForegroundService(i) else startService(i); Handler(Looper.getMainLooper()).postDelayed({ if(!isFinishing && !isDestroyed) recreate() }, 600) }
            "open" -> web.loadUrl(ADMIN_ORIGIN + "/app")
            "restart" -> { val i=Intent(this,ServerService::class.java).setAction(ServerService.ACTION_RESTART); startService(i); Handler(Looper.getMainLooper()).postDelayed({ val s=Intent(this,ServerService::class.java).setAction(ServerService.ACTION_START); if(Build.VERSION.SDK_INT>=26) startForegroundService(s) else startService(s); Toast.makeText(this,"正在重启本机服务",Toast.LENGTH_SHORT).show() }, 700) }
            "stop" -> { getSharedPreferences("tvbox-service",0).edit().putBoolean("stopped", true).apply(); stopService(Intent(this,ServerService::class.java)); Toast.makeText(this,"服务已停止，可重新启动",Toast.LENGTH_SHORT).show() }
            "exit" -> { getSharedPreferences("tvbox-service",0).edit().putBoolean("stopped", true).apply(); stopService(Intent(this,ServerService::class.java)); finish() }
            "background" -> moveTaskToBack(true)
            "background-settings" -> openBackgroundSettings()
            "boot-toggle" -> { val pref=getSharedPreferences("tvbox-service",0); if(Build.VERSION.SDK_INT >= 35){ pref.edit().putBoolean("start_at_boot",false).apply(); Toast.makeText(this,"Android 15+ 不允许从开机广播启动此类型前台服务，请打开应用后手动启动",Toast.LENGTH_LONG).show() } else { val on=!pref.getBoolean("start_at_boot",false); pref.edit().putBoolean("start_at_boot",on).apply(); Toast.makeText(this, if(on) "已启用开机自启（系统仍可能限制）" else "已关闭开机自启", Toast.LENGTH_LONG).show() } }
        }
    }
    private fun showServicePanel(exit: Boolean = false) {
        panel?.show(exit)
        Thread({ val health = ServerService.readHealth(this); runOnUiThread { val phase=if(health.admin||health.player) "服务运行中" else "服务未运行"; panel?.render(phase, health.message, health.admin, health.player, health.uptimeMs, health.retries) } }, "service-health").start()
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_BACK && !web.canGoBack()) { showServicePanel(); return true }
        if (keyCode == KeyEvent.KEYCODE_BACK && web.canGoBack()) {
            web.goBack(); return true
        }
        return super.onKeyDown(keyCode, event)
    }
    private fun openBackgroundSettings() {
        val candidates = listOf(Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.parse("package:$packageName")), Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS), Intent(android.provider.Settings.ACTION_SETTINGS))
        var opened = false
        for (intent in candidates) {
            try { startActivity(intent); opened = true; break } catch (_: Exception) {}
        }
        Toast.makeText(this, if (opened) "请按厂商设置允许后台运行、自启动和关闭电池优化；系统可能限制常驻" else "无法打开系统设置，请手动进入应用电池设置", Toast.LENGTH_LONG).show()
    }
}

package com.liwei9745.tvboxlan

import android.app.Activity
import android.app.AlertDialog
import android.graphics.Color
import android.widget.LinearLayout
import android.widget.TextView

/** Native service controls: no WebView required, usable by phone touch and TV D-pad. */
internal class ServicePanel(private val activity: Activity, private val onAction: (String) -> Unit) {
    private var dialog: AlertDialog? = null
    private var status: TextView? = null
    val showing: Boolean get() = dialog?.isShowing == true

    fun show(exit: Boolean = false) {
        if (dialog?.isShowing == true) return
        val box = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL; setPadding(32, 16, 32, 16) }
        status = TextView(activity).apply { text = "正在读取服务状态…"; textSize = 15f; setTextColor(Color.LTGRAY); setPadding(0, 16, 0, 20) }
        val buttons = if (exit) arrayOf("保持后台运行", "停止服务并退出", "取消")
            else arrayOf("启动服务", "打开管理台", "重启服务", "停止服务", "停止服务并退出", "后台权限", "切换开机自启", "返回桌面", "取消")
        dialog = AlertDialog.Builder(activity).setTitle(if (exit) "退出 TVBox-LAN？" else "TVBox-LAN 服务中心").setView(box).setItems(buttons) { _, which ->
            when (buttons[which]) {
                "保持后台运行", "返回桌面" -> onAction("background")
                "停止服务并退出" -> onAction("exit")
                "启动服务" -> onAction("start")
                "打开管理台" -> onAction("open")
                "重启服务" -> onAction("restart")
                "停止服务" -> onAction("stop")
                "后台权限" -> onAction("background-settings")
                "切换开机自启" -> onAction("boot-toggle")
            }
        }.create().also { d -> d.setOnDismissListener { dialog = null }; box.addView(status); d.show(); d.listView?.let { list -> list.setSelection(0); list.requestFocus() } }
    }

    fun render(phase: String, detail: String, admin: Boolean, player: Boolean, uptimeMs: Long, retries: Int = 0) {
        val mins = uptimeMs / 60000
        status?.text = "$phase\n管理端口：${if (admin) "正常" else "未就绪"} · 播放端口：${if (player) "正常" else "未就绪"}\n已运行：${mins} 分钟 · 重试：$retries\n$detail"
    }

    fun dismiss() { dialog?.dismiss(); dialog = null }
}

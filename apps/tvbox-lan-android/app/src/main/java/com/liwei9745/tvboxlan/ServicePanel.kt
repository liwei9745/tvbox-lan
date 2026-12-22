package com.liwei9745.tvboxlan

import android.app.Activity
import android.app.AlertDialog
import android.content.DialogInterface
import android.graphics.Color
import android.widget.LinearLayout
import android.widget.TextView

internal class ServicePanel(private val activity:Activity, private val onAction:(String)->Unit){
    private var dialog:AlertDialog?=null
    val showing:Boolean get()=dialog?.isShowing==true
    fun show(exit:Boolean=false){
        val box=LinearLayout(activity);box.orientation=LinearLayout.VERTICAL;box.setPadding(28,12,28,8)
        val title=TextView(activity);title.text="TVBox-LAN 服务中心";title.textSize=20f;title.setTextColor(Color.WHITE);box.addView(title)
        val info=TextView(activity);info.text="前台服务可在后台继续运行";info.setTextColor(Color.LTGRAY);info.setPadding(0,18,0,18);box.addView(info)
        val buttons=if(exit) arrayOf("保持后台运行","停止服务并退出","取消") else arrayOf("启动服务","打开管理台","重启服务","停止服务","返回桌面","取消")
        val d=AlertDialog.Builder(activity).setTitle(if(exit) "退出 TVBox-LAN？" else "服务控制").setView(box).setItems(buttons){_,which->
            when(buttons[which]){ "保持后台运行","返回桌面"->onAction("background");"停止服务并退出"->onAction("exit");"启动服务"->onAction("start");"打开管理台"->onAction("open");"重启服务"->onAction("restart");"停止服务"->onAction("stop") }
        }.create()
        d.setOnDismissListener{dialog=null};dialog=d;d.show()
    }
    fun render(phase:String,detail:String,admin:Boolean,player:Boolean,uptimeMs:Long){}
    fun dismiss(){dialog?.dismiss()}
}

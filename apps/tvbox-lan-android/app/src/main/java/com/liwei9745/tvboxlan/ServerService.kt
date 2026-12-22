package com.liwei9745.tvboxlan

import android.app.*
import android.app.PendingIntent
import android.content.Intent
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.PendingIntent
import com.chaquo.python.Python
import com.chaquo.python.PyObject
import com.chaquo.python.android.AndroidPlatform
import java.io.File

class ServerService : Service() {
    companion object {
        const val ACTION_START="com.liwei9745.tvboxlan.START"
        const val ACTION_STOP="com.liwei9745.tvboxlan.STOP"
        const val ACTION_RESTART="com.liwei9745.tvboxlan.RESTART"
        const val TAG="TVBoxLanServer"; const val CHANNEL_ID="tvboxlan-server"; const val NOTIFICATION_ID=1001
        const val ADMIN_PORT=18090; const val PLAYER_PORT=18091
        @Volatile var running=false; @Volatile var lastError:String?=null
    }
    private var bootModule:PyObject?=null
    override fun onBind(intent:Intent?):IBinder?=null
    override fun onCreate(){ super.onCreate(); createChannel(); try{ if(!Python.isStarted()) Python.start(AndroidPlatform(applicationContext)) }catch(e:Throwable){ lastError="Python 初始化失败: "+(e.message?:e.toString());Log.e(TAG,"Python.start failed",e)} }
    override fun onStartCommand(intent:Intent?,flags:Int,startId:Int):Int {
        val action=intent?.action ?: ACTION_START
        if(action==ACTION_STOP){ getSharedPreferences("tvbox-service",MODE_PRIVATE).edit().putBoolean("stopped",true).apply(); stopInternal(); return START_NOT_STICKY }
        if(action==ACTION_RESTART) stopInternal()
        if(Build.VERSION.SDK_INT>=Build.VERSION_CODES.Q) startForeground(NOTIFICATION_ID,buildNotification(),android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else startForeground(NOTIFICATION_ID,buildNotification())
        if(!running){ running=true; Thread({try{ startPythonServer()}catch(e:Throwable){ lastError=e.message?:e.toString();running=false;Log.e(TAG,"python server init failed",e);stopSelf()}},"tvboxlan-python").start() }
        return START_STICKY
    }
    private fun createChannel(){ if(Build.VERSION.SDK_INT>=Build.VERSION_CODES.O){ val c=NotificationChannel(CHANNEL_ID,"TVBox-LAN 服务",NotificationManager.IMPORTANCE_LOW);c.description="本机 TVBox-LAN 服务端运行状态";getSystemService(NotificationManager::class.java).createNotificationChannel(c)}}
    private fun buildNotification():Notification {
        val flags=PendingIntent.FLAG_UPDATE_CURRENT or if(Build.VERSION.SDK_INT>=23) PendingIntent.FLAG_IMMUTABLE else 0
        val open=PendingIntent.getActivity(this,1,Intent(this,MainActivity::class.java),flags)
        val stop=PendingIntent.getService(this,2,Intent(this,ServerService::class.java).setAction(ACTION_STOP),flags)
        return NotificationCompat.Builder(this,CHANNEL_ID).setContentTitle("TVBox-LAN 服务运行中").setContentText("管理 18090 · 播放 18091").setSmallIcon(android.R.drawable.stat_sys_upload).setContentIntent(open).setOngoing(true).addAction(android.R.drawable.ic_media_pause,"停止服务",stop).build()
    }
    private fun startPythonServer(){
        val py=Python.getInstance();val dataDir=File(filesDir,"tvbox-data");dataDir.mkdirs();val resDir=File(filesDir,"tvbox-res");extractAssets(resDir)
        val tv=(resources.configuration.uiMode and android.content.res.Configuration.UI_MODE_TYPE_MASK)==android.content.res.Configuration.UI_MODE_TYPE_TELEVISION
        bootModule=py.getModule("tvbox_boot");bootModule!!.callAttr("boot",resDir.absolutePath,dataDir.absolutePath,ADMIN_PORT,PLAYER_PORT,tv)
    }
    private fun stopInternal(){ try{bootModule?.callAttr("stop")}catch(e:Throwable){Log.w(TAG,"python stop failed",e)};bootModule=null;running=false;stopForeground(STOP_FOREGROUND_REMOVE);stopSelf() }
    private fun extractAssets(target:File){ val stamp=try{packageManager.getPackageInfo(packageName,0).versionName?:""}catch(_:Exception){""};val ready=File(target,".ready");if(stamp.isNotEmpty()&&ready.exists()&&ready.readText().trim()==stamp)return;if(target.exists())target.deleteRecursively();target.mkdirs();val am=assets
        fun copyDir(ap:String,out:File){for(n in am.list(ap)?:return){val full=if(ap.isEmpty())n else "$ap/$n";val dest=File(out,n);if((am.list(full)?:emptyArray()).isNotEmpty()){dest.mkdirs();copyDir(full,dest)}else{dest.parentFile?.mkdirs();am.open(full).use{input->dest.outputStream().use{output->input.copyTo(output)}}}}}
        copyDir("tvbox",target);ready.writeText(stamp.ifEmpty{"ok"})
    }
    override fun onDestroy(){try{bootModule?.callAttr("stop")}catch(_:Throwable){};bootModule=null;running=false;super.onDestroy()}
}

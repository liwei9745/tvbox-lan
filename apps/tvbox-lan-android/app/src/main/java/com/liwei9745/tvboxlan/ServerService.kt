package com.liwei9745.tvboxlan

import android.app.*
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.Process
import android.util.Log
import androidx.core.app.NotificationCompat
import com.chaquo.python.Python
import com.chaquo.python.PyObject
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Callable

class ServerService : Service() {
    companion object {
        const val ACTION_START="com.liwei9745.tvboxlan.START"
        const val ACTION_STOP="com.liwei9745.tvboxlan.STOP"
        const val ACTION_RESTART="com.liwei9745.tvboxlan.RESTART"
        const val TAG="TVBoxLanServer"; const val CHANNEL_ID="tvboxlan-server"; const val NOTIFICATION_ID=1001
        const val ADMIN_PORT=18090; const val PLAYER_PORT=18091
        const val HEALTH_FILE="service-health.json"
        @Volatile var running=false; @Volatile var lastError:String?=null

        data class HealthSnapshot(val admin:Boolean, val player:Boolean, val uptimeMs:Long, val retries:Int, val message:String)
        fun readHealth(context:Context):HealthSnapshot {
            val pref=context.getSharedPreferences("tvbox-service",Context.MODE_PRIVATE)
            if(pref.getBoolean("stopped",false)) return HealthSnapshot(false,false,0,pref.getInt("retry_count",0),"服务未运行")
            return try {
                val obj=JSONObject(File(context.filesDir,HEALTH_FILE).readText())
                HealthSnapshot(obj.optBoolean("admin"),obj.optBoolean("player"),obj.optLong("uptimeMs"),obj.optInt("retries"),obj.optString("message"))
            } catch (e:Exception) {
                HealthSnapshot(false,false,0,pref.getInt("retry_count",0),lastError ?: "尚未取得服务健康状态")
            }
        }
    }

    private var bootModule:PyObject?=null
    @Volatile private var worker:Thread?=null
    @Volatile private var startedAt:Long=0L
    @Volatile private var healthScheduled:Boolean=false

    override fun onBind(intent:Intent?):IBinder?=null
    override fun onCreate(){
        super.onCreate(); createChannel()
        try{ if(!Python.isStarted()) Python.start(AndroidPlatform(applicationContext)) }
        catch(e:Throwable){ lastError="Python 初始化失败: "+(e.message?:e.toString());Log.e(TAG,"Python.start failed",e) }
    }

    private fun recoverySettings():Pair<Boolean,Int>{
        val pref=getSharedPreferences("tvbox-service",MODE_PRIVATE)
        var auto=pref.getBoolean("auto_recover",true)
        var limit=pref.getInt("max_retries",3).coerceIn(0,5)
        try{
            val f=File(File(filesDir,"tvbox-data"),"data/service.json")
            if(f.isFile){
                val o=JSONObject(f.readText())
                auto=o.optBoolean("auto_recover",auto)
                limit=o.optInt("max_retries",limit).coerceIn(0,5)
            }
        }catch(_:Throwable){}
        return auto to limit
    }

    override fun onStartCommand(intent:Intent?,flags:Int,startId:Int):Int {
        val action=intent?.action
        if(action==ACTION_STOP){ stopWithFlag(true); return START_NOT_STICKY }
        if(action==ACTION_RESTART){ stopInternal(); return START_NOT_STICKY }
        val pref=getSharedPreferences("tvbox-service",MODE_PRIVATE)
        val manual=action==ACTION_START
        if(manual){ pref.edit().putBoolean("stopped",false).putInt("retry_count",0).apply() }
        if(pref.getBoolean("stopped",false)){ stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(); return START_NOT_STICKY }
        val policy=recoverySettings()
        if(!policy.first && !manual){ lastError="自动恢复已关闭，未自动重试"; publishHealth(false); stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(); return START_NOT_STICKY }
        if(Build.VERSION.SDK_INT>=Build.VERSION_CODES.Q) startForeground(NOTIFICATION_ID,buildNotification(),android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else startForeground(NOTIFICATION_ID,buildNotification())
        if(!running) startAttempt()
        val limit=policy.second
        if(!running && pref.getInt("retry_count",0)>=limit) return START_NOT_STICKY
        return START_STICKY
    }

    private fun startAttempt(){
        val pref=getSharedPreferences("tvbox-service",MODE_PRIVATE)
        val failures=pref.getInt("retry_count",0)+1
        pref.edit().putInt("retry_count",failures).apply()
        running=true
        worker=Thread({
            try{
                startPythonServer(); startedAt=System.currentTimeMillis(); lastError=null
                pref.edit().putInt("retry_count",0).apply(); publishHealth(true); scheduleHealthRefresh()
            } catch(e:Throwable){
                lastError=e.message?:e.toString(); running=false; Log.e(TAG,"python server init failed",e)
                val now=pref.getInt("retry_count",0)
                val policy=recoverySettings(); val auto=policy.first; val limit=policy.second
                publishHealth(false)
                if(auto && now<limit && !pref.getBoolean("stopped",false) && !Thread.currentThread().isInterrupted){
                    val shift=(now-1).coerceIn(0,4)
                    try{ Thread.sleep(minOf(30000L,2000L*(1L shl shift))) }catch(_:InterruptedException){ return@Thread }
                    if(!pref.getBoolean("stopped",false) && !Thread.currentThread().isInterrupted) startAttempt()
                } else {
                    Handler(Looper.getMainLooper()).post{ stopForeground(STOP_FOREGROUND_REMOVE); stopSelf() }
                }
            }
        },"tvboxlan-python")
        worker?.start()
    }

    private fun scheduleHealthRefresh(){
        if(healthScheduled) return
        healthScheduled=true
        Handler(Looper.getMainLooper()).postDelayed({
            healthScheduled=false
            if(running){ publishHealth(true); scheduleHealthRefresh() }
        },5000)
    }

    private fun stopWithFlag(stopped:Boolean){
        getSharedPreferences("tvbox-service",MODE_PRIVATE).edit().putBoolean("stopped",stopped).apply()
        stopInternal()
    }

    private fun stopInternal(){
        running=false; worker?.interrupt(); worker=null
        try{ bootModule?.callAttr("stop") }catch(e:Throwable){ Log.w(TAG,"python stop failed",e) }
        bootModule=null; startedAt=0L; publishHealth(false)
        stopForeground(STOP_FOREGROUND_REMOVE); stopSelf()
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
        val ctx = applicationContext
        val starter = if (BuildConfig.JSDEV_ON_DEMAND) {
            NodeBridge.prepareOnDemand(ctx)
            Callable<Boolean> { running && NodeBridge.ensureStarted(ctx) }
        } else {
            NodeBridge.ensureStarted(ctx)
            null
        }
        // Separate TV/mobile flavors: the server label follows the published edition, not the device form factor.
        val tv = BuildConfig.IS_TV_EDITION
        // 在线更新按当前版本选择手机/TV 与 ABI 对应的 APK；universal 安装包也以设备主 ABI 为准。
        val abi = Build.SUPPORTED_ABIS.firstOrNull() ?: ""
        bootModule=py.getModule("tvbox_boot");bootModule!!.callAttr("boot",resDir.absolutePath,dataDir.absolutePath,ADMIN_PORT,PLAYER_PORT,tv,starter,abi)
    }
    private fun publishHealth(isRunning:Boolean){
        try {
            val h: Map<String, Any> = if(isRunning) serviceHealth() else emptyMap()
            val pref=getSharedPreferences("tvbox-service",MODE_PRIVATE)
            val uptime=if(isRunning && startedAt>0) System.currentTimeMillis()-startedAt else 0L
            val adminUp=healthBool(h,"admin"); val playerUp=healthBool(h,"player")
            val obj=JSONObject(); obj.put("admin",adminUp); obj.put("player",playerUp); obj.put("uptimeMs",uptime); obj.put("retries",pref.getInt("retry_count",0)); obj.put("message",lastError ?: if(isRunning) "本机服务" else "服务未运行")
            val target=File(filesDir,HEALTH_FILE); val tmp=File(filesDir,HEALTH_FILE+".tmp"); tmp.writeText(obj.toString()); if(!tmp.renameTo(target)){ target.writeText(obj.toString()); tmp.delete() }
        } catch (_:Throwable) {}
    }
    private fun extractAssets(target:File){ val pi=try{packageManager.getPackageInfo(packageName,0)}catch(_:Exception){null}; val stamp=if(pi==null) "" else (pi.versionName?:"") + "|" + pi.versionCode + "|" + pi.lastUpdateTime; val ready=File(target,".ready");if(stamp.isNotEmpty()&&ready.exists()&&ready.readText().trim()==stamp)return;if(target.exists())target.deleteRecursively();target.mkdirs();val am=assets
        fun copyDir(ap:String,out:File){for(n in am.list(ap)?:return){val full=if(ap.isEmpty())n else "$ap/$n";val dest=File(out,n);if((am.list(full)?:emptyArray()).isNotEmpty()){dest.mkdirs();copyDir(full,dest)}else{dest.parentFile?.mkdirs();am.open(full).use{input->dest.outputStream().use{output->input.copyTo(output)}}}}}
        copyDir("tvbox",target);ready.writeText(stamp.ifEmpty{"ok"})
    }
    override fun onDestroy(){ running=false; worker?.interrupt(); try{bootModule?.callAttr("stop")}catch(_:Throwable){}; bootModule=null; startedAt=0L; publishHealth(false); super.onDestroy()
        // The embedded Node runtime shares this dedicated :server process and keeps 18097 bound
        // after stopSelf(). Python listeners are already closed above; end the process so the OS
        // tears down Node too and the next service start gets a fresh runtime.
        Process.killProcess(Process.myPid())
    }

    // Method is resolved by Android 15 framework when target SDK enables the timeout callback.
    override fun onTimeout(startId:Int, fgsType:Int){
        lastError="Android 15 后台服务时间达到上限，已停止；请手动重新启动"
        stopWithFlag(true)
    }

    private fun serviceHealth():Map<String,Any>{
        return try{
            val raw=bootModule?.callAttr("listener_health_json")?.toString() ?: return emptyMap()
            val obj=JSONObject(raw)
            val data=mutableMapOf<String,Any>()
            val keys=obj.keys()
            while(keys.hasNext()){ val k=keys.next(); data[k]=obj.get(k) }
            data
        }catch(e:Throwable){ Log.w(TAG,"listener health unavailable",e); emptyMap() }
    }

    private fun healthBool(h:Map<String,Any>, key:String):Boolean{
        val v=h[key] ?: return false
        return when(v){ is Boolean -> v; is Number -> v.toInt()!=0; else -> v.toString().equals("true",ignoreCase=true) }
    }
}
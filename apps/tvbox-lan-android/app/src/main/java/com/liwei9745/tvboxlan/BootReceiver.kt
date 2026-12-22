package com.liwei9745.tvboxlan

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build

/** Only starts the local service after an explicit preference was saved. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != Intent.ACTION_BOOT_COMPLETED) return
        val prefs = context.getSharedPreferences("tvbox-service", Context.MODE_PRIVATE)
        if (Build.VERSION.SDK_INT >= 35) return  // Android 15+ blocks dataSync launches from BOOT_COMPLETED
        if (!prefs.getBoolean("start_at_boot", false) || prefs.getBoolean("stopped", false)) return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            try {
                context.startForegroundService(Intent(context, ServerService::class.java).setAction(ServerService.ACTION_START))
            } catch (_: Exception) {
                // Android 15 and later may reject starts from boot receivers. No retry loop here.
            }
        } else {
            context.startService(Intent(context, ServerService::class.java).setAction(ServerService.ACTION_START))
        }
    }
}

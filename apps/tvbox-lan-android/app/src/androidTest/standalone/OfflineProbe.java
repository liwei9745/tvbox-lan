package org.example.offlineprobe;

import android.app.Activity;
import android.app.Instrumentation;
import android.os.Bundle;
import com.liwei9745.tvboxlan.OfflineMediaCheck;

public final class OfflineProbe extends Instrumentation {
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    @Override public void onStart() {
        runOnMainSync(() -> {
            // Cancel after loadDataWithBaseURL but before the UI thread handles page callbacks.
            final int[] calls = {0};
            final Bundle cancelled = new Bundle();
            OfflineMediaCheck first = new OfflineMediaCheck(getTargetContext(), report -> {
                calls[0]++;
                cancelled.putAll(report);
            });
            first.start();
            first.cancel();
            first.cancel();
            first.start(); // A completed check must stay terminal.
            new OfflineMediaCheck(getTargetContext(), report -> {
                report.putString("firstStatus", cancelled.getString("status", "missing"));
                report.putInt("firstCallbacks", calls[0]);
                boolean ok = calls[0] == 1 && "cancelled".equals(report.getString("firstStatus"))
                        && !cancelled.getBoolean("hls") && !cancelled.getBoolean("dash")
                        && !cancelled.getBoolean("rejectedFake") && !cancelled.getBoolean("denied")
                        && report.getInt("manifestSuite") == 1
                        && report.getBoolean("hls") && report.getBoolean("dash")
                        && report.getBoolean("rejectedFake") && report.getBoolean("denied")
                        && !report.getBoolean("playbackVerified", true)
                        && "pass".equals(report.getString("status")) && report.getBoolean("page")
                        && report.getBoolean("request") && report.getLong("elapsedMs", -1L) >= 0;
                finish(ok ? Activity.RESULT_OK : Activity.RESULT_CANCELED, report);
            }).start();
        });
    }
}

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
        runOnMainSync(() -> new OfflineMediaCheck(getTargetContext(), report -> {
            boolean ok = "pass".equals(report.getString("status"));
            finish(ok ? Activity.RESULT_OK : Activity.RESULT_CANCELED, report);
        }).start());
    }
}

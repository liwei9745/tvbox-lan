package org.example.geckoprobe;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.mozilla.geckoview.GeckoRuntime;
import org.mozilla.geckoview.GeckoSession;
import org.mozilla.geckoview.GeckoSessionSettings;
import org.mozilla.geckoview.GeckoView;

import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** Standalone experiment: bundled GeckoView renders only a loopback fixed fixture. */
public final class MainActivity extends Activity {
    private static final String TAG = "GeckoProbe";
    private static final String RESULT = "result.txt";

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Object gate = new Object();
    private final Runnable timeout = () -> finishProbe("timeout", "");
    private GeckoRuntime runtime;
    private GeckoSession session;
    private FixtureServer server;
    private TextView status;
    private long startedAt;
    private boolean finished;

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        startedAt = SystemClock.elapsedRealtime();
        status = new TextView(this);
        status.setTextColor(Color.rgb(232, 238, 245));
        status.setTextSize(15);
        status.setPadding(28, 28, 28, 28);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(16, 22, 31));
        root.setFitsSystemWindows(true);
        root.addView(status, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        GeckoView view = new GeckoView(this);
        root.addView(view, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        setContentView(root);
        try {
            server = new FixtureServer(getAssets());
            server.start();
            runtime = GeckoRuntime.create(getApplicationContext());
            session = new GeckoSession(new GeckoSessionSettings.Builder().usePrivateMode(true).build());
            session.setContentDelegate(new GeckoSession.ContentDelegate() {
                @Override public void onTitleChange(GeckoSession source, String title) {
                    if (title == null || !title.startsWith("gecko-")) return;
                    int separator = title.indexOf('|');
                    String state = separator < 0 ? title.substring(6) : title.substring(6, separator);
                    if ("pass".equals(state) || "fail".equals(state)) {
                        finishProbe(state, separator < 0 ? "" : title.substring(separator + 1));
                    }
                }
                @Override public void onCrash(GeckoSession source) { finishProbe("crash", ""); }
            });
            session.open(runtime);
            view.setSession(session);
            status.setText("GeckoView " + version() + "\nstatus=starting\nrequests=none\nUA=pending");
            session.loadUri(server.origin() + "/probe.html");
            main.postDelayed(timeout, 60000);
        } catch (Throwable error) {
            Log.e(TAG, "start failed: " + error.getClass().getSimpleName());
            finishProbe("engine-error", "");
        }
    }

    private static String version() {
        try { return org.mozilla.geckoview.BuildConfig.MOZ_APP_VERSION; }
        catch (Throwable error) { return "unknown"; }
    }

    private void finishProbe(String manifest, String userAgent) {
        synchronized (gate) {
            if (finished) return;
            finished = true;
        }
        main.removeCallbacks(timeout);
        boolean requestsOk = server != null && server.complete();
        String outcome = "pass".equals(manifest) && !requestsOk ? "evidence-mismatch" : manifest;
        String ua = userAgent == null ? "" : userAgent.replace('\r', ' ').replace('\n', ' ');
        String requested = server == null ? "" : server.summary();
        int unexpected = server == null ? 0 : server.unexpected();
        long elapsed = Math.max(0, SystemClock.elapsedRealtime() - startedAt);
        String text = "engine=geckoview\nversion=" + version() + "\nstatus=" + outcome
                + "\nmanifest=" + manifest + "\nrequestsOk=" + requestsOk
                + "\nunexpected=" + unexpected + "\nrequested=" + requested
                + "\nelapsedMs=" + elapsed + "\nuserAgent=" + ua + "\n";
        // Publish the UI update before exposing the result file to the host test.
        showStatus("GeckoView " + version() + "\nstatus=" + outcome
                + "\nrequests=" + requested + "\n" + elapsed + " ms");
        Log.i(TAG, text.replace('\n', ' '));
        try (FileOutputStream out = openFileOutput(RESULT, MODE_PRIVATE)) {
            out.write(text.getBytes(StandardCharsets.UTF_8));
        } catch (IOException error) {
            Log.e(TAG, "result write failed: " + error.getClass().getSimpleName());
        }
    }

    private void showStatus(String text) {
        main.post(() -> {
            if (!isFinishing() && !isDestroyed() && status != null) status.setText(text);
        });
    }

    @Override protected void onDestroy() {
        main.removeCallbacks(timeout);
        if (session != null) { try { session.close(); } catch (RuntimeException ignored) {} session = null; }
        if (server != null) { server.close(); server = null; }
        super.onDestroy();
    }
}

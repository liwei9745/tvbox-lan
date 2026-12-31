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

import org.json.JSONObject;
import org.mozilla.geckoview.GeckoResult;
import org.mozilla.geckoview.GeckoRuntime;
import org.mozilla.geckoview.GeckoSession;
import org.mozilla.geckoview.GeckoSessionSettings;
import org.mozilla.geckoview.GeckoView;
import org.mozilla.geckoview.WebExtension;
import org.mozilla.geckoview.WebExtensionController;

import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Standalone experiment: bundled GeckoView plus a fixed allowlist extension. */
public final class MainActivity extends Activity {
    private static final String TAG = "GeckoProbe";
    private static final String RESULT = "result.txt";
    private static final String EXTENSION_LOCATION = "resource://android/assets/probe-extension/";
    private static final String EXTENSION_ID = "probe-policy@example.com";
    private static final String BLOCKED_DIRECT = "/blocked.m3u8";
    private static final String BLOCKED_REDIRECT = "/blocked-redirect.m3u8";
    private static final String BLOCKED_WEBSOCKET = "/blocked.ws";

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Object gate = new Object();
    private final Object policyGate = new Object();
    private final Runnable timeout = () -> finishProbe("timeout", "");
    private GeckoRuntime runtime;
    private GeckoSession session;
    private FixtureServer server;
    private TextView status;
    private WebExtension policyExtension;
    private String faultMode = "normal";
    private volatile long startedAt;
    private volatile boolean finished;
    private volatile boolean policyReady;
    private final Set<String> blockedPaths = new HashSet<>();
    private volatile boolean pageStarted;
    private volatile boolean pagePassed;
    private volatile String pageUserAgent = "";
    private boolean watchStarted;

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        startedAt = SystemClock.elapsedRealtime();
        // Debug-only fault injection for lifecycle negative tests; never accepts a URL or script.
        String requestedFault = getIntent().getStringExtra("fault");
        if ("missing".equals(requestedFault) || "disabled-after-ready".equals(requestedFault)
                || "disabled-after-start".equals(requestedFault)) {
            faultMode = requestedFault;
        }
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
                    String ua = separator < 0 ? "" : title.substring(separator + 1);
                    if ("pass".equals(state)) {
                        pageUserAgent = ua;
                        pagePassed = true;
                        maybeComplete();
                    } else if ("fail".equals(state)) {
                        finishProbe("fail", ua);
                    }
                }
                @Override public void onCrash(GeckoSession source) { finishProbe("crash", ""); }
            });
            session.open(runtime);
            view.setSession(session);
            if ("missing".equals(faultMode)) {
                status.setText("GeckoView " + version() + "\nstatus=starting\npolicy=missing-fault");
                verifyExtensionAndStart();
            } else {
                status.setText("GeckoView " + version() + "\nstatus=starting\npolicy=installing");
                runtime.getWebExtensionController().ensureBuiltIn(EXTENSION_LOCATION, EXTENSION_ID)
                        .accept(extension -> {
                            policyExtension = extension;
                            extension.setMessageDelegate(new WebExtension.MessageDelegate() {
                                @Override public GeckoResult<Object> onMessage(String nativeApp, Object message, WebExtension.MessageSender sender) {
                                    onPolicyMessage(message);
                                    return null;
                                }
                            }, "browser");
                            main.postDelayed(() -> {
                                if (!pageStarted) finishProbe("policy-timeout", "");
                            }, 20000);
                        }, error -> {
                            Log.e(TAG, "policy install failed: " + (error == null ? "unknown" : error.getClass().getSimpleName()));
                            finishProbe("policy-error", "");
                        });
            }
            main.postDelayed(timeout, 90000);
        } catch (Throwable error) {
            Log.e(TAG, "start failed: " + error.getClass().getSimpleName());
            finishProbe("engine-error", "");
        }
    }

    private static String version() {
        try { return org.mozilla.geckoview.BuildConfig.MOZ_APP_VERSION; }
        catch (Throwable error) { return "unknown"; }
    }

    private void onPolicyMessage(Object message) {
        if (!(message instanceof JSONObject)) return;
        JSONObject data = (JSONObject) message;
        String kind = data.optString("type", "");
        if ("ready".equals(kind)) {
            boolean first;
            synchronized (policyGate) {
                first = !policyReady;
                policyReady = true;
            }
            if (!first) return;
            if ("disabled-after-ready".equals(faultMode)) {
                WebExtension target = policyExtension;
                if (target == null) { finishProbe("policy-error", ""); return; }
                main.post(() -> runtime.getWebExtensionController()
                        .disable(target, WebExtensionController.EnableSource.APP)
                        .accept(disabled -> {
                            Log.i(TAG, "policy disabled for fault injection");
                            verifyExtensionAndStart();
                        }, error -> finishProbe("policy-error", "")));
            } else {
                verifyExtensionAndStart();
            }
        } else if ("blocked".equals(kind)) {
            String host = data.optString("host", "");
            String port = data.optString("port", "");
            String path = data.optString("path", "");
            if ("127.0.0.1".equals(host) && "46761".equals(port)
                    && (BLOCKED_DIRECT.equals(path) || BLOCKED_REDIRECT.equals(path) || BLOCKED_WEBSOCKET.equals(path))) {
                synchronized (policyGate) { blockedPaths.add(path); }
                Log.i(TAG, "policy blocked path=" + path + " via webRequest");
                maybeComplete();
            }
        }
    }

    /** Do not load any page until the installed extension is present and enabled. */
    private void verifyExtensionAndStart() {
        main.post(() -> {
            if (finished) return;
            runtime.getWebExtensionController().list().accept(extensions -> {
                if (!extensionActive(extensions)) {
                    finishProbe(policyReady ? "policy-disabled" : "policy-unavailable", "");
                    return;
                }
                startPage();
            }, error -> finishProbe("policy-error", ""));
        });
    }

    private static boolean extensionActive(List<WebExtension> extensions) {
        if (extensions == null) return false;
        for (WebExtension item : extensions) {
            if (EXTENSION_ID.equals(item.id) && item.metaData != null && item.metaData.enabled) return true;
        }
        return false;
    }

    /** Detect an explicitly withdrawn extension while a page is active, then stop the session. */
    private void startPolicyWatch() {
        synchronized (policyGate) {
            if (watchStarted) return;
            watchStarted = true;
        }
        Runnable poll = new Runnable() {
            @Override public void run() {
                if (finished) return;
                try {
                    runtime.getWebExtensionController().list().accept(extensions -> {
                        if (finished) return;
                        if (!extensionActive(extensions)) {
                            Log.i(TAG, "policy watcher detected disabled extension");
                            finishProbe("policy-disabled-midrun", "");
                            return;
                        }
                        main.postDelayed(this, 150);
                    }, error -> finishProbe("policy-lost", ""));
                } catch (RuntimeException error) {
                    finishProbe("policy-lost", "");
                }
            }
        };
        main.postDelayed(poll, 200);
    }

    private void startPage() {
        synchronized (policyGate) {
            if (pageStarted || finished) return;
            pageStarted = true;
        }
        main.post(() -> {
            if (isFinishing() || isDestroyed() || finished) return;
            status.setText("GeckoView " + version() + "\nstatus=starting\npolicy=exact-allowlist");
            session.loadUri(server.origin() + "/probe.html");
            startPolicyWatch();
            if ("disabled-after-start".equals(faultMode)) {
                main.postDelayed(() -> {
                    WebExtension target = policyExtension;
                    if (target != null) runtime.getWebExtensionController()
                            .disable(target, WebExtensionController.EnableSource.APP)
                            .accept(disabled -> Log.i(TAG, "policy disabled mid-run for fault injection"),
                                    error -> Log.e(TAG, "mid-run disable injection failed"));
                }, 300);
            }
        });
    }

    private void maybeComplete() {
        synchronized (policyGate) {
            if (finished || !pageStarted || !pagePassed
                    || !blockedPaths.contains(BLOCKED_DIRECT) || !blockedPaths.contains(BLOCKED_REDIRECT)
                    || !blockedPaths.contains(BLOCKED_WEBSOCKET)) return;
        }
        finishProbe("pass", pageUserAgent);
    }

    private void finishProbe(String manifest, String userAgent) {
        synchronized (gate) {
            if (finished) return;
            finished = true;
        }
        main.removeCallbacks(timeout);
        boolean requestsOk = server != null && server.complete();
        boolean policyOk;
        int policyCount;
        synchronized (policyGate) {
            policyOk = blockedPaths.contains(BLOCKED_DIRECT) && blockedPaths.contains(BLOCKED_REDIRECT)
                    && blockedPaths.contains(BLOCKED_WEBSOCKET);
            policyCount = blockedPaths.size();
        }
        String outcome = "pass".equals(manifest) ? (requestsOk && policyOk ? "pass" : "evidence-mismatch") : manifest;
        String ua = userAgent == null ? "" : userAgent.replace('\r', ' ').replace('\n', ' ');
        String requested = server == null ? "" : server.summary();
        int unexpected = server == null ? 0 : server.unexpected();
        if (!"pass".equals(outcome)) {
            main.post(() -> {
                if (session != null) { try { session.close(); } catch (RuntimeException ignored) {} }
            });
        }
        long elapsed = Math.max(0, SystemClock.elapsedRealtime() - startedAt);
        String text = "engine=geckoview\nversion=" + version() + "\nstatus=" + outcome
                + "\nmanifest=" + manifest + "\nrequestsOk=" + requestsOk
                + "\npolicyReady=" + policyReady + "\npolicyBlocked=" + policyOk
                + "\npolicyBlockedPaths=" + policyCount
                + "\nunexpected=" + unexpected + "\nrequested=" + requested
                + "\npageStarted=" + pageStarted + "\nfaultMode=" + faultMode
                + "\nelapsedMs=" + elapsed + "\nuserAgent=" + ua + "\n";
        // Publish the UI update before exposing the result file to the host test.
        showStatus("GeckoView " + version() + "\nstatus=" + outcome
                + "\nrequests=" + requested + "\npolicy=" + (policyOk ? "blocked-unlisted" : "unconfirmed")
                + "\n" + elapsed + " ms");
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

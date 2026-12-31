package com.liwei9745.tvboxlan;

import android.content.Context;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicBoolean;

/** One-shot, UI-thread-only check. No remote inputs, JS bridge or network access. */
public final class OfflineMediaCheck {
    public interface Listener { void finished(Bundle report); }
    private final Context context;
    private final Listener listener;

    private static final String PAGE = "https://fixture.invalid/probe.html";
    private static final String MEDIA = "https://fixture.invalid/silence.wav";
    private static final String STATE =
            "(function(){var a=document.getElementById('sample');" +
            "if(document.title!=='offline-fixture'||!a)return -1;" +
            "if(a.error)return -2;" +
            "var m=document.documentElement.dataset.manifestState;" +
            "if(m==='fail')return -3;if(m!=='pass')return 0;" +
            "return a.currentSrc==='" + MEDIA + "' && a.paused && a.readyState>=1 && " +
            "Math.abs(a.duration-1)<0.01 ? 1 : 0;})()";

    private final AtomicBoolean requested = new AtomicBoolean();
    private final OfflineManifestProbe manifests = new OfflineManifestProbe();
    private final Handler main = new Handler(Looper.getMainLooper());
    private WebView view;
    private boolean loaded;
    private boolean done;
    private long startedAt = -1;

    public OfflineMediaCheck(Context context, Listener listener) {
        this.context = context;
        this.listener = listener;
    }

    public void start() {
        if (done || view != null) return;
        startedAt = SystemClock.elapsedRealtime();
        try (InputStream in = context.getAssets().open("diagnostics/probe.html")) {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] buffer = new byte[1024];
            int count;
            while ((count = in.read(buffer)) != -1) bytes.write(buffer, 0, count);
            open(bytes.toString("UTF-8"));
        } catch (IOException e) {
            end("asset-error");
        } catch (RuntimeException e) {
            end("webview-error");
        }
    }

    public void cancel() { end("cancelled"); }

    private void open(String html) {
        main.postDelayed(() -> end("timeout"), 15000);
        view = new WebView(context);
        WebSettings settings = view.getSettings();
        settings.setBlockNetworkLoads(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setJavaScriptEnabled(true); // CSP pins the bundled script. No native JS interface.
        view.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return true;
            }

            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                if (!r.isForMainFrame() && "GET".equals(r.getMethod()) && MEDIA.equals(r.getUrl().toString())) {
                    requested.set(true);
                    return new WebResourceResponse("audio/wav", null, new ByteArrayInputStream(silence()));
                }
                OfflineManifestProbe.Resource resource = manifests.intercept(
                        r.isForMainFrame(), r.getMethod(), r.getUrl().toString());
                if (resource != null) {
                    return new WebResourceResponse(resource.mime, "UTF-8",
                            new ByteArrayInputStream(resource.body.getBytes(StandardCharsets.UTF_8)));
                }
                return new WebResourceResponse("text/plain", "UTF-8", 403, "Denied", null,
                        new ByteArrayInputStream(new byte[0]));
            }

            @Override public void onPageFinished(WebView v, String url) {
                if (!done && !loaded && PAGE.equals(url) && "offline-fixture".equals(v.getTitle())) {
                    loaded = true;
                    checkState();
                }
            }
        });
        view.loadDataWithBaseURL(PAGE, html, "text/html", "UTF-8", PAGE);
    }

    private void checkState() {
        if (done) return;
        try {
            view.evaluateJavascript(STATE, result -> {
                if (done) return;
                if ("1".equals(result)) end(requested.get() && manifests.complete() ? "pass" : "missing-request");
                else if ("-3".equals(result)) end("manifest-error");
                else if ("0".equals(result)) main.postDelayed(this::checkState, 150);
                else end("-2".equals(result) ? "media-error" : "state-error");
            });
        } catch (RuntimeException e) {
            end("webview-error");
        }
    }

    private void end(String status) {
        if (done) return;
        done = true;
        main.removeCallbacksAndMessages(null);
        if (view != null) {
            try { view.destroy(); } catch (RuntimeException ignored) { status = "webview-error"; }
            view = null;
        }
        Bundle report = new Bundle();
        report.putBoolean("page", loaded);
        report.putBoolean("request", requested.get());
        report.putString("status", status);
        // A partial or cancelled check must not certify any part of the manifest suite.
        boolean verified = "pass".equals(status);
        report.putInt("manifestSuite", 1);
        report.putBoolean("hls", verified);
        report.putBoolean("dash", verified);
        report.putBoolean("rejectedFake", verified);
        report.putBoolean("denied", verified);
        report.putBoolean("playbackVerified", false);
        if (startedAt >= 0) report.putLong("elapsedMs", SystemClock.elapsedRealtime() - startedAt);
        listener.finished(report);
    }

    // PCM16 mono, 8 kHz, one second of zero samples.
    private static byte[] silence() {
        return ByteBuffer.allocate(16044).order(ByteOrder.LITTLE_ENDIAN)
                .put("RIFF".getBytes(StandardCharsets.US_ASCII)).putInt(16036)
                .put("WAVEfmt ".getBytes(StandardCharsets.US_ASCII)).putInt(16)
                .putShort((short) 1).putShort((short) 1).putInt(8000).putInt(16000)
                .putShort((short) 2).putShort((short) 16)
                .put("data".getBytes(StandardCharsets.US_ASCII)).putInt(16000).array();
    }
}

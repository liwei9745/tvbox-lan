package org.example.offlineprobe;

import android.app.Activity;
import android.app.Instrumentation;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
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

public final class OfflineProbe extends Instrumentation {
    private static final String PAGE = "https://fixture.invalid/probe.html";
    private static final String MEDIA = "https://fixture.invalid/silence.wav";
    private static final String STATE =
            "(function(){var a=document.getElementById('sample');" +
            "if(document.title!=='offline-fixture'||!a)return -1;" +
            "if(a.error)return -2;" +
            "return a.currentSrc==='" + MEDIA + "' && a.paused && a.readyState>=1 && " +
            "Math.abs(a.duration-1)<0.01 ? 1 : 0;})()";

    private final AtomicBoolean requested = new AtomicBoolean();
    private final Handler main = new Handler(Looper.getMainLooper());
    private WebView view;
    private boolean loaded;
    private boolean done;

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    @Override public void onStart() {
        try (InputStream in = getContext().getAssets().open("probe.html")) {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] buffer = new byte[1024];
            int n;
            while ((n = in.read(buffer)) != -1) bytes.write(buffer, 0, n);
            String html = bytes.toString("UTF-8");
            main.post(() -> open(html));
        } catch (IOException e) {
            main.post(() -> end("asset-error"));
        }
    }

    private void open(String html) {
        main.postDelayed(() -> end("timeout"), 15000);
        view = new WebView(getTargetContext());
        WebSettings settings = view.getSettings();
        settings.setBlockNetworkLoads(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setJavaScriptEnabled(true); // Only the fixed, read-only STATE expression.
        view.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return true;
            }

            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                if (!r.isForMainFrame() && "GET".equals(r.getMethod()) && MEDIA.equals(r.getUrl().toString())) {
                    requested.set(true);
                    return new WebResourceResponse("audio/wav", null, new ByteArrayInputStream(silence()));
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
        view.evaluateJavascript(STATE, result -> {
            if (done) return;
            if ("1".equals(result)) end(requested.get() ? "pass" : "missing-request");
            else if ("0".equals(result)) main.postDelayed(this::checkState, 150);
            else end("-2".equals(result) ? "media-error" : "state-error");
        });
    }

    private void end(String status) {
        if (done) return;
        done = true;
        main.removeCallbacksAndMessages(null);
        if (view != null) view.destroy();
        Bundle report = new Bundle();
        report.putBoolean("page", loaded);
        report.putBoolean("request", requested.get());
        report.putString("status", status);
        finish("pass".equals(status) ? Activity.RESULT_OK : Activity.RESULT_CANCELED, report);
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

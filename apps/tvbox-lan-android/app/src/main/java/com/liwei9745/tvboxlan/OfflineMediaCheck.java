package com.liwei9745.tvboxlan;

import android.content.Context;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.webkit.WebResourceError;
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
    // WebView 83 可对 loadDataWithBaseURL 的空占位地址报告主框架 403。它不是 PAGE。
    private static final String EMPTY_DOCUMENT = "data:text/html;charset=utf-8;base64,";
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
    private final AtomicBoolean emptyDocumentDenied = new AtomicBoolean();
    private final OfflineManifestProbe manifests = new OfflineManifestProbe();
    private final Handler main = new Handler(Looper.getMainLooper());
    private volatile WebView view;
    private boolean pageFinished;
    private boolean loaded;
    private boolean done;
    private long startedAt = -1;
    // 主页面错误诊断；回调都在 UI 线程写入，随结果 Bundle 交给 UpdateBridge。
    private String errorKind = "";
    private int errorCode;
    private int httpStatus;
    private String errorDescription = "";
    private String errorUrl = "";
    private String errorStage = "";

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
            open(bytes.toByteArray());
        } catch (IOException e) {
            end("asset-error");
        } catch (RuntimeException e) {
            end("webview-error");
        }
    }

    public void cancel() { end("cancelled"); }

    private void open(final byte[] pageBytes) {
        String html = new String(pageBytes, StandardCharsets.UTF_8);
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
                // 若内核也拦截主页面，只允许精确的本地 GET；保留原 loadDataWithBaseURL 路径。
                if (r.isForMainFrame() && "GET".equals(r.getMethod())
                        && PAGE.equals(r.getUrl().toString())) {
                    return new WebResourceResponse("text/html", "UTF-8", 200, "OK", null,
                            new ByteArrayInputStream(pageBytes));
                }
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
                if (v == view && r.isForMainFrame() && "GET".equals(r.getMethod())
                        && EMPTY_DOCUMENT.equals(r.getUrl().toString())) {
                    emptyDocumentDenied.set(true);
                }
                return new WebResourceResponse("text/plain", "UTF-8", 403, "Denied", null,
                        new ByteArrayInputStream(new byte[0]));
            }

            // 仅主页面（主框架）加载错误立即判非通过并保留原因；子资源/预期 403 仍由 STATE/清单/请求证据判定。
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r == null || !r.isForMainFrame()) return;
                if (done || v != view) return;
                errorKind = "page-load";
                errorStage = "main-frame";
                errorCode = e != null ? e.getErrorCode() : 0;
                errorDescription = e != null && e.getDescription() != null ? e.getDescription().toString() : "";
                errorUrl = r.getUrl() != null ? r.getUrl().toString() : "";
                end("page-load-error");
            }

            // 仅主页面（主框架）HTTP 错误立即判非通过；旧 WebView 83 的 denied.m3u8=403 是子资源，不会落到这里。
            @Override public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
                if (r == null || !r.isForMainFrame()) return;
                if (done || v != view) return;
                // 仍由拦截器拒绝该请求。仅忽略本次空占位的 Denied 回报；
                // 不认定页面已加载，不停止超时，不接受任何携带正文的 data URL。
                if (e != null && e.getStatusCode() == 403 && "Denied".equals(e.getReasonPhrase())
                        && "GET".equals(r.getMethod()) && r.getUrl() != null
                        && EMPTY_DOCUMENT.equals(r.getUrl().toString())
                        && emptyDocumentDenied.compareAndSet(true, false)) return;
                errorKind = "page-http";
                errorStage = "main-frame";
                httpStatus = e != null ? e.getStatusCode() : 0;
                String reason = e != null ? e.getReasonPhrase() : null;
                errorDescription = reason != null && !reason.isEmpty()
                        ? reason : (httpStatus > 0 ? "HTTP " + httpStatus : "");
                errorUrl = r.getUrl() != null ? r.getUrl().toString() : "";
                end("page-http-error");
            }

            @Override public void onPageFinished(WebView v, String url) {
                if (v != view) return;
                if (!done && !pageFinished && PAGE.equals(url)) {
                    pageFinished = true;
                    checkTitle();
                }
            }
        });
        view.loadDataWithBaseURL(PAGE, html, "text/html", "UTF-8", PAGE);
    }

    // 页面完成和标题更新可能不同步。仅启动一条轮询链，共用原来的 15 秒截止时间。
    private void checkTitle() {
        if (done) return;
        try {
            if (!"offline-fixture".equals(view.getTitle())) {
                main.postDelayed(this::checkTitle, 150);
                return;
            }
            loaded = true;
            checkState();
        } catch (RuntimeException e) {
            end("webview-error");
        }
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
        if ("timeout".equals(status)) {
            errorStage = !pageFinished ? "page-load" : !loaded ? "page-title" : "probe-state";
        }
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
        report.putString("errorKind", errorKind);
        report.putInt("errorCode", errorCode);
        report.putInt("httpStatus", httpStatus);
        report.putString("errorDescription", errorDescription);
        report.putString("errorUrl", errorUrl);
        report.putString("errorStage", errorStage);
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

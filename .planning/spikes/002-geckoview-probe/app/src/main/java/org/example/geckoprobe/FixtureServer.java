package org.example.geckoprobe;

import android.content.res.AssetManager;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.TreeSet;

/** Loopback-only synthetic HTTP fixture for one GeckoView renderer. No external targets. */
final class FixtureServer {
    private static final String TAG = "GeckoProbe";
    private static final String HLS = "#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nsegment.ts\n#EXT-X-ENDLIST\n";
    private static final String DASH = "<MPD xmlns=\"urn:mpeg:dash:schema:mpd:2011\" type=\"static\" mediaPresentationDuration=\"PT1S\">"
            + "<Period><AdaptationSet><Representation id=\"sample\" bandwidth=\"8000\">"
            + "<BaseURL>segment.mp4</BaseURL></Representation></AdaptationSet></Period></MPD>";
    private static final String HTML_ERROR = "<!doctype html><html><body>Not a playlist</body></html>";
    private static final String[] REQUIRED = {"probe.html", "index.m3u8", "manifest.mpd", "fake.m3u8", "denied.m3u8", "redirect.m3u8"};
    private static final int PORT = 46761;

    private final byte[] html;
    private final ServerSocket listener;
    private final Thread acceptor;
    private final List<String> seen = new ArrayList<>();
    private volatile boolean running = true;
    private int unexpected;

    FixtureServer(AssetManager assets) throws IOException {
        try (InputStream in = assets.open("probe.html")) {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            byte[] block = new byte[4096];
            int count;
            while ((count = in.read(block)) != -1) buffer.write(block, 0, count);
            html = buffer.toByteArray();
        }
        // Fixed only for this loopback experiment so the extension can pin exact URLs.
        listener = new ServerSocket(PORT, 16, InetAddress.getByName("127.0.0.1"));
        acceptor = new Thread(this::serve, "gecko-fixture-http");
        acceptor.setDaemon(true);
    }

    String origin() { return "http://127.0.0.1:" + listener.getLocalPort(); }

    void start() { acceptor.start(); }

    void close() {
        running = false;
        try { listener.close(); } catch (IOException ignored) {}
        acceptor.interrupt();
    }

    synchronized boolean complete() {
        if (unexpected != 0) return false;
        for (String path : REQUIRED) if (!seen.contains(path)) return false;
        return true;
    }

    synchronized String summary() { return String.join(",", new TreeSet<>(seen)); }

    synchronized int unexpected() { return unexpected; }

    private void serve() {
        while (running) {
            try (Socket socket = listener.accept()) {
                socket.setSoTimeout(5000);
                handle(socket);
            } catch (IOException error) {
                if (running) Log.w(TAG, "fixture socket: " + error.getClass().getSimpleName());
            }
        }
    }

    private void handle(Socket socket) throws IOException {
        InputStream input = socket.getInputStream();
        OutputStream output = socket.getOutputStream();
        StringBuilder line = new StringBuilder();
        String method = "", path = "";
        int value;
        // Consume the complete request headers before closing, avoiding a reset response.
        while ((value = input.read()) != -1) {
            if (value == '\n') {
                String current = line.toString().trim();
                line.setLength(0);
                if (current.isEmpty()) {
                    if (!method.isEmpty()) respond(output, method, path);
                    return;
                }
                if (method.isEmpty()) {
                    String[] parts = current.split(" ");
                    if (parts.length < 2) return;
                    method = parts[0];
                    String target = parts[1];
                    path = target.contains("?") ? target.substring(0, target.indexOf('?')) : target;
                    if (path.startsWith("/")) path = path.substring(1);
                }
            } else if (value != '\r') {
                line.append((char) value);
            }
        }
    }

    private void respond(OutputStream output, String method, String path) throws IOException {
        if ("favicon.ico".equals(path)) {
            respond(output, 204, "No Content", "text/plain", new byte[0]);
            return;
        }
        if ("blocked.ws".equals(path)) {
            // A non-upgraded response still proves an unblocked WebSocket reached us.
            synchronized (this) { unexpected++; }
            respond(output, 400, "Bad Request", "text/plain", "WebSocket reached the fixture".getBytes(StandardCharsets.UTF_8));
            return;
        }
        if ("blocked.m3u8".equals(path) || "blocked-redirect.m3u8".equals(path)) {
            // Reachable over loopback but intentionally absent from the extension allowlist.
            // Returning valid HLS exposes a missing policy without relying on DNS failure.
            synchronized (this) { unexpected++; }
            respond(output, 200, "OK", "application/vnd.apple.mpegurl", HLS.getBytes(StandardCharsets.UTF_8));
            return;
        }
        if (!"GET".equals(method) || !isRequired(path)) {
            synchronized (this) { unexpected++; }
            respond(output, 404, "Not Found", "text/plain", "Not Found".getBytes(StandardCharsets.UTF_8));
            return;
        }
        synchronized (this) { seen.add(path); }
        if ("probe.html".equals(path)) {
            respond(output, 200, "OK", "text/html; charset=utf-8", html);
        } else if ("index.m3u8".equals(path)) {
            respond(output, 200, "OK", "application/vnd.apple.mpegurl", HLS.getBytes(StandardCharsets.UTF_8));
        } else if ("manifest.mpd".equals(path)) {
            respond(output, 200, "OK", "application/dash+xml", DASH.getBytes(StandardCharsets.UTF_8));
        } else if ("redirect.m3u8".equals(path)) {
            // The first hop is allowed; the destination is not. Policy must inspect the redirect.
            respondRedirect(output, "/blocked-redirect.m3u8");
        } else if ("fake.m3u8".equals(path)) {
            // Deliberately misleading MIME: the browser must still detect HTML.
            respond(output, 200, "OK", "application/vnd.apple.mpegurl", HTML_ERROR.getBytes(StandardCharsets.UTF_8));
        } else {
            respond(output, 403, "Forbidden", "text/plain", "Forbidden".getBytes(StandardCharsets.UTF_8));
        }
    }

    private static boolean isRequired(String path) {
        for (String item : REQUIRED) if (item.equals(path)) return true;
        return false;
    }

    private static void respondRedirect(OutputStream output, String path) throws IOException {
        String header = "HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:" + PORT + path
                + "\r\nContent-Type: text/plain\r\nContent-Length: 8\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n";
        output.write(header.getBytes(StandardCharsets.US_ASCII));
        output.write("Redirect".getBytes(StandardCharsets.US_ASCII));
        output.flush();
    }

    private static void respond(OutputStream output, int code, String reason, String type, byte[] body) throws IOException {
        String header = "HTTP/1.1 " + code + " " + reason + "\r\nContent-Type: " + type
                + "\r\nContent-Length: " + body.length + "\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n";
        output.write(header.getBytes(StandardCharsets.US_ASCII));
        if (body.length > 0) output.write(body);
        output.flush();
    }
}

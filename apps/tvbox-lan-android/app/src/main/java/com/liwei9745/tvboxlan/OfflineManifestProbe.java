package com.liwei9745.tvboxlan;

import java.util.EnumSet;

/** Per-check allowlist. Only the bundled page can consume these in-memory responses. */
final class OfflineManifestProbe {
    private static final String ORIGIN = "https://fixture.invalid/";
    private static final String PLAYLIST = "application/vnd.apple.mpegurl";

    enum Resource {
        HLS("index.m3u8", PLAYLIST, "#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nsegment.ts\n#EXT-X-ENDLIST\n"),
        DASH("manifest.mpd", "application/dash+xml",
                "<MPD xmlns=\"urn:mpeg:dash:schema:mpd:2011\" type=\"static\" mediaPresentationDuration=\"PT1S\">" +
                "<Period><AdaptationSet><Representation id=\"sample\" bandwidth=\"8000\">" +
                "<BaseURL>segment.mp4</BaseURL></Representation></AdaptationSet></Period></MPD>"),
        // Both the extension and MIME are deliberately misleading.
        FAKE("fake.m3u8", PLAYLIST, "<html><body>Not a playlist</body></html>"),
        DENIED("denied.m3u8", "text/plain", "");

        final String url;
        final String mime;
        final String body;

        Resource(String path, String mime, String body) {
            this.url = ORIGIN + path;
            this.mime = mime;
            this.body = body;
        }
    }

    private final EnumSet<Resource> seen = EnumSet.noneOf(Resource.class);

    // WebView intercepts on worker threads; the UI reads the result. No counters to inflate on retry.
    synchronized Resource intercept(boolean mainFrame, String method, String url) {
        if (mainFrame || !"GET".equals(method)) return null;
        for (Resource r : Resource.values()) {
            if (r.url.equals(url)) {
                seen.add(r);
                return r == Resource.DENIED ? null : r;
            }
        }
        return null;
    }

    synchronized boolean complete() {
        return seen.size() == Resource.values().length;
    }
}

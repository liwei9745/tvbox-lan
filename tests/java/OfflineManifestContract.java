package com.liwei9745.tvboxlan;

/** Plain JVM check; no Android runtime or device access. */
public final class OfflineManifestContract {
    public static void main(String[] args) {
        OfflineManifestProbe p = new OfflineManifestProbe();
        String root = "https://fixture.invalid/";
        for (String path : new String[]{"index.m3u8", "manifest.mpd", "fake.m3u8", "denied.m3u8"}) {
            String url = root + path;
            assert p.intercept(true, "GET", url) == null;
            assert p.intercept(false, "POST", url) == null;
            assert p.intercept(false, "HEAD", url) == null;
            assert p.intercept(false, "GET", url + "?next=x") == null;
            assert p.intercept(false, "GET", url + "#x") == null;
            assert p.intercept(false, "GET", "https://other.invalid/" + path) == null;
            assert p.intercept(false, "GET", "http://fixture.invalid/" + path) == null;
            assert p.intercept(false, "GET", "file:///" + path) == null;
        }
        assert !p.complete();
        for (int i = 0; i < 8; i++) {
            assert p.intercept(false, "GET", root + "index.m3u8") == OfflineManifestProbe.Resource.HLS;
        }
        assert !p.complete();
        assert p.intercept(false, "GET", root + "manifest.mpd") == OfflineManifestProbe.Resource.DASH;
        assert p.intercept(false, "GET", root + "fake.m3u8") == OfflineManifestProbe.Resource.FAKE;
        assert !p.complete();
        assert p.intercept(false, "GET", root + "denied.m3u8") == null;
        assert p.complete();
        assert !new OfflineManifestProbe().complete();
        assert OfflineManifestProbe.Resource.FAKE.mime.equals(OfflineManifestProbe.Resource.HLS.mime);
        assert OfflineManifestProbe.Resource.FAKE.body.startsWith("<html>");
    }
}

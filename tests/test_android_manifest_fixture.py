"""Run the APK diagnostic page against synthetic, fully intercepted manifests."""
import io
import os
import unittest
import wave
from pathlib import Path

try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
        raise
    sync_playwright = None


PROBE = (Path(__file__).resolve().parents[1] / "apps/tvbox-lan-android/app/src/main"
         / "assets/diagnostics/probe.html")
ORIGIN = "https://fixture.invalid"
HLS = "#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nsegment.ts\n#EXT-X-ENDLIST\n"
DASH = ('<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"><Period><AdaptationSet>'
        '<Representation id="sample" bandwidth="8000"><BaseURL>segment.mp4</BaseURL>'
        "</Representation></AdaptationSet></Period></MPD>")
HTML_ERROR = "<!doctype html><html><body>Not a playlist</body></html>"
HLS_TYPE = "application/vnd.apple.mpegurl"


def silence_wav():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\x00\x00" * 8000)
    return buffer.getvalue()


@unittest.skipUnless(sync_playwright, "Playwright is required for manifest browser tests")
class AndroidManifestFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = sync_playwright().start()
        cls.addClassCleanup(p.stop)
        if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
            cls.browser = p.chromium.launch()
        else:
            for channel in (None, "chrome", "msedge"):
                try:
                    cls.browser = p.chromium.launch(channel=channel)
                    break
                except Error:
                    continue
            else:
                raise unittest.SkipTest("No local Chromium browser is available")
        cls.addClassCleanup(cls.browser.close)

    def _assert_probe(self, expected, changed=None, *, body=None, status=None, abort=False):
        # Keep the advertised media type unchanged when only the payload is wrong.
        responses = {
            "/index.m3u8": (200, HLS_TYPE, HLS),
            "/manifest.mpd": (200, "application/dash+xml", DASH),
            "/fake.m3u8": (200, HLS_TYPE, HTML_ERROR),
            "/denied.m3u8": (403, "text/plain", "Forbidden"),
            "/silence.wav": (200, "audio/wav", silence_wav()),
        }
        seen, unexpected, errors = set(), [], []
        context = self.browser.new_context(service_workers="block", offline=True)
        self.addCleanup(context.close)

        def handle(route):
            req = route.request
            if req.method == "GET" and req.url == ORIGIN + "/probe.html" and not seen:
                seen.add("/probe.html")
                return route.fulfill(path=PROBE, content_type="text/html; charset=utf-8")
            path = req.url.removeprefix(ORIGIN)
            if req.method != "GET" or path not in responses:
                unexpected.append((req.method, req.url))
                return route.abort()
            seen.add(path)
            code, mime, payload = responses[path]
            if path == changed:
                if abort:
                    return route.abort("failed")
                if status is not None:
                    code = status
                if body is not None:
                    payload = body
            route.fulfill(status=code, content_type=mime, body=payload)

        context.route("**/*", handle)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(ORIGIN + "/probe.html", wait_until="domcontentloaded", timeout=10000)
        state = page.wait_for_function("""() => {
            const value = document.documentElement.dataset.manifestState;
            return (value === "pass" || value === "fail") && value;
        }""", timeout=10000).json_value()
        self.assertEqual(unexpected, [])
        self.assertEqual(errors, [])
        self.assertEqual(state, expected)
        if changed:
            self.assertIn(changed, seen)
        else:
            self.assertTrue(responses.keys() - {"/silence.wav"} <= seen, seen)

    def test_expected_manifests_and_negative_controls_pass(self):
        self._assert_probe("pass")

    def test_html_instead_of_hls_fails(self):
        self._assert_probe("fail", "/index.m3u8", body=HTML_ERROR)

    def test_non_mpd_xml_fails(self):
        self._assert_probe("fail", "/manifest.mpd", body=DASH.replace("MPD", "NotMPD"))

    def test_real_playlist_at_fake_endpoint_fails(self):
        self._assert_probe("fail", "/fake.m3u8", body=HLS)

    def test_success_at_denied_endpoint_fails(self):
        self._assert_probe("fail", "/denied.m3u8", status=200)

    def test_hls_request_failure_fails(self):
        self._assert_probe("fail", "/index.m3u8", abort=True)

    def test_valid_hls_with_not_found_status_fails(self):
        self._assert_probe("fail", "/index.m3u8", status=404)


if __name__ == "__main__":
    unittest.main()

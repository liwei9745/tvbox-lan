"""P0-2 deep-check probe downgrade rules and integration."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin  # noqa: E402

HLS_BODY = (b"#EXTM3U\n"
            b"#EXT-X-STREAM-INF:BANDWIDTH=800000,CODECS=\"avc1.4d401f\"\n"
            b"seg1.ts\n")


class DeepProbeRuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.mod.ensure_dirs()

    def test_hard_and_env_codes(self):
        for code in self.mod._MEDIA_HARD_FAIL_CODES:
            self.assertTrue(self.mod._should_downgrade_probe({"ok": False, "error_code": code}, True), code)
            self.assertTrue(self.mod._should_downgrade_probe({"ok": False, "error_code": code}, False), code)
        for code in self.mod._MEDIA_PROBE_ENV_CODES:
            self.assertFalse(self.mod._should_downgrade_probe({"ok": False, "error_code": code}, True), code)
            self.assertFalse(self.mod._should_downgrade_probe({"ok": False, "error_code": code}, False), code)
        self.assertFalse(self.mod._should_downgrade_probe({"ok": True}, True))
        self.assertFalse(self.mod._should_downgrade_probe({"ok": None}, True))
        self.assertFalse(self.mod._should_downgrade_probe(None, True))

    def test_legacy_unknown_error_depends_on_hls(self):
        legacy = {"ok": False, "error": "Invalid data found when processing input"}
        self.assertTrue(self.mod._should_downgrade_probe(legacy, True))
        self.assertTrue(self.mod._should_downgrade_probe(legacy, False))
        unknown = {"ok": False, "error": "something odd"}
        self.assertFalse(self.mod._should_downgrade_probe(unknown, True))
        self.assertTrue(self.mod._should_downgrade_probe(unknown, False))

    def _deep(self, probe):
        hls = {"ok": True, "ct": "application/vnd.apple.mpegurl", "final": "https://cdn.example.com/v.m3u8",
               "body": HLS_BODY, "error": ""}
        seg = {"ok": True, "ct": "video/mp2t", "final": "https://cdn.example.com/seg1.ts",
               "body": b"TSDATA", "error": ""}
        def fake_fetch(url, headers=None, timeout=18, rng="bytes=0-4095"):
            return seg if str(url).endswith(".ts") else hls
        def fake_pj(url, payload=None, timeout=90):
            if "/api/home" in url:
                return {"list": [{"vod_id": 1}]}
            if "/api/detail" in url:
                return {"vod": {"lines": [{"name": "L1", "episodes": [{"url": "ep1"}]}]}}
            if "/api/play" in url:
                return {"url": "https://cdn.example.com/v.m3u8", "mode": "", "header": {}}
            raise AssertionError(url)
        with patch.object(self.mod, "_pj", side_effect=fake_pj), \
             patch.object(self.mod, "_fetch_head", side_effect=fake_fetch), \
             patch.object(self.mod, "_probe_media", return_value=probe):
            return self.mod._deep_check_one("cms_a")

    def test_deep_check_downgrades_on_hard_probe_error(self):
        r = self._deep({"ok": False, "error_code": "HTTP_FORBIDDEN",
                        "error": "Server returned 403 Forbidden (access denied)"})
        self.assertEqual(r["probe_error_code"], "HTTP_FORBIDDEN")
        self.assertEqual(r["probe"]["error_code"], "HTTP_FORBIDDEN")
        self.assertEqual(r["tier"], "weak")
        self.assertIn("403", r["fail"])
        self.assertEqual(r["score"], 60)

    def test_probe_error_urls_are_redacted(self):
        r = self._deep({"ok": False, "error_code": "HTTP_FORBIDDEN",
                        "error": "https://cdn.example.com/v.m3u8?token=secret: Server returned 403 Forbidden"})
        self.assertNotIn("token", r["fail"])
        self.assertNotIn("token", r["probe"]["error"])
        self.assertIn("[url]", r["fail"])
        self.assertIn("[url]", r["probe"]["error"])

    def test_deep_check_keeps_tier_on_probe_timeout(self):
        r = self._deep({"ok": False, "error_code": "FFMPEG_TIMEOUT", "error": "ffprobe timeout"})
        self.assertEqual(r["probe_error_code"], "FFMPEG_TIMEOUT")
        self.assertEqual(r["probe"]["error_code"], "FFMPEG_TIMEOUT")
        self.assertEqual(r["tier"], "direct")
        self.assertEqual(r["score"], 80)
        self.assertEqual(r["fail"], "")

    def test_deep_check_keeps_tier_when_probe_unavailable(self):
        r = self._deep({"ok": None, "error_code": "PROBE_UNAVAILABLE", "error": "down"})
        self.assertEqual(r["tier"], "direct")
        self.assertEqual(r["probe_error_code"], "PROBE_UNAVAILABLE")
        self.assertEqual(r["score"], 80)


if __name__ == "__main__":
    unittest.main()

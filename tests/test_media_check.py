"""P0-2 tests for _media_check / MEDIA_PROBE wiring and CMS media_error."""
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import CmsMock, load_admin  # noqa: E402


class ProbeMock:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []
        owner = self
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                owner.calls.append(self.path)
                body = json.dumps(owner.payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.s.server_address[1]
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
    @property
    def base(self):
        return "http://127.0.0.1:%d" % self.port
    def close(self):
        self.s.shutdown(); self.s.server_close()


class MediaCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.mod.ensure_dirs()

    def test_media_check_uses_media_probe_and_returns_probe_metrics(self):
        probe = ProbeMock({"ok": True, "video": "h264", "audio": "aac", "width": 1920,
                           "height": 1080, "fps": 25.0, "bit_rate": 4000000,
                           "format": "hls", "duration": "", "error": "", "error_code": "OK"})
        self.addCleanup(probe.close)
        self.mod.MEDIA_PROBE = probe.base
        fail = {"ok": False, "ct": "", "final": "", "body": b"", "error": "range failed"}
        with patch.object(self.mod, "_fetch_head", return_value=fail), \
             patch.object(self.mod, "net_proxy_url", return_value=""):
            res = self.mod._media_check_detail("https://cdn.example.com/v.m3u8")
            ok, ct = self.mod._media_check("https://cdn.example.com/v.m3u8")
        self.assertTrue(res["ok"])
        self.assertEqual(res["via"], "ffprobe")
        self.assertEqual(res["error_code"], "OK")
        self.assertEqual(res["probe"]["video"], "h264")
        self.assertEqual(res["probe"]["height"], 1080)
        self.assertTrue(ok)
        self.assertTrue(any("/probe?" in c for c in probe.calls))

    def test_media_check_head_fast_path(self):
        head = {"ok": True, "ct": "video/mp4", "final": "https://cdn.example.com/v.mp4",
                "body": b"video", "error": ""}
        with patch.object(self.mod, "_fetch_head", return_value=head), \
             patch.object(self.mod, "_probe_media") as pm:
            res = self.mod._media_check_detail("https://cdn.example.com/v.mp4")
            ok, ct = self.mod._media_check("https://cdn.example.com/v.mp4")
        self.assertTrue(res["ok"])
        self.assertEqual(res["via"], "head")
        self.assertEqual(res["ct"], "video/mp4")
        self.assertTrue(ok); self.assertEqual(ct, "video/mp4")
        pm.assert_not_called()

    def test_probe_success_ignores_non_media_head_content_type(self):
        probe = ProbeMock({"ok": True, "video": "h264", "audio": "aac", "width": 1280,
                           "height": 720, "fps": 25.0, "bit_rate": 2000000, "format": "hls",
                           "duration": "", "error": "", "error_code": "OK"})
        self.addCleanup(probe.close)
        self.mod.MEDIA_PROBE = probe.base
        head = {"ok": True, "ct": "text/html; charset=utf-8", "final": "https://cdn.example.com/v.m3u8",
                "body": b"<html>challenge</html>", "error": ""}
        with patch.object(self.mod, "_fetch_head", return_value=head), \
             patch.object(self.mod, "net_proxy_url", return_value=""):
            res = self.mod._media_check_detail("https://cdn.example.com/v.m3u8")
        self.assertTrue(res["ok"])
        self.assertEqual(res["via"], "ffprobe")
        self.assertEqual(res["ct"], "hls")

    def test_media_check_probe_failure_carries_error_code(self):
        probe = ProbeMock({"ok": False, "video": "", "audio": "", "width": 0, "height": 0,
                           "fps": 0.0, "bit_rate": 0, "format": "", "duration": "", "streams": 0,
                           "error": "Server returned 403 Forbidden (access denied)",
                           "error_code": "HTTP_FORBIDDEN", "elapsed_ms": 12})
        self.addCleanup(probe.close)
        self.mod.MEDIA_PROBE = probe.base
        fail = {"ok": False, "ct": "", "final": "", "body": b"", "error": "range failed"}
        with patch.object(self.mod, "_fetch_head", return_value=fail), \
             patch.object(self.mod, "net_proxy_url", return_value=""):
            res = self.mod._media_check_detail("https://cdn.example.com/v.m3u8")
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], "HTTP_FORBIDDEN")
        self.assertIn("403", res["probe"]["error"])

    def test_media_check_probe_unreachable_is_not_fatal(self):
        fail = {"ok": False, "ct": "", "final": "", "body": b"", "error": "range failed"}
        with patch.object(self.mod, "_fetch_head", return_value=fail), \
             patch.object(self.mod, "_probe_media", return_value={"ok": None, "error": "down", "error_code": "PROBE_UNAVAILABLE"}), \
             patch.object(self.mod, "net_proxy_url", return_value=""):
            res = self.mod._media_check_detail("https://cdn.example.com/v.m3u8")
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], "PROBE_UNAVAILABLE")

    def test_cms_probe_records_media_error_code(self):
        m = CmsMock("good"); self.addCleanup(m.close)
        bad = {"ok": False, "ct": "", "via": "", "error_code": "HTTP_FORBIDDEN", "probe": {}, "error": "403"}
        with patch.object(self.mod, "_media_check_detail", return_value=bad):
            r = self.mod.cms_probe(m.api, timeout=1.0)
        self.assertTrue(r["engine_ok"])
        self.assertFalse(r["media_ok"])
        self.assertEqual(r["media_error"], "HTTP_FORBIDDEN")
        self.assertTrue(r["detail_ok"])


if __name__ == "__main__":
    unittest.main()

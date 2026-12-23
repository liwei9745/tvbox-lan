"""P1 CMS search gate: self-search, pollution, transient classification and unified status."""
import importlib.util
import json
import os
import sys
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))


def load_admin(tmp):
    spec = importlib.util.spec_from_file_location("cms_search_gate_fixture", ROOT / "admin" / "admin.py")
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=tmp):
        spec.loader.exec_module(mod)
    return mod


class CmsMock:
    def __init__(self, mode="good"):
        self.mode = mode
        self.requests = []
        owner = self
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _send(self, obj=None, code=200, ctype="application/json; charset=utf-8", raw=None):
                b = raw if raw is not None else json.dumps(obj or {}, ensure_ascii=False).encode("utf-8")
                self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            def do_GET(self):
                self._handle()
            def do_HEAD(self):
                self._handle(head=True)
            def _handle(self, head=False):
                u = urllib.parse.urlsplit(self.path); q = urllib.parse.parse_qs(u.query)
                owner.requests.append(self.path)
                if u.path == "/video.mp4":
                    if head: self.send_response(200); self.send_header("Content-Type", "video/mp4"); self.send_header("Content-Length", "100"); self.end_headers(); return
                    return self._send(raw=b"video", ctype="video/mp4")
                if u.path != "/api.php": return self._send({"error":"no"}, 404)
                ac = (q.get("ac") or [""])[0]
                if ac == "list": return self._send({"list":[{"vod_id":1,"vod_name":"测试样本标题"}]})
                if ac == "detail": return self._send({"list":[{"vod_id":1,"vod_name":"测试样本标题","vod_play_url":"第1集$http://127.0.0.1:%d/video.mp4" % owner.port}]})
                if ac == "videolist":
                    wd = (q.get("wd") or [""])[0]
                    if owner.mode == "search500": return self._send({"error":"bad"}, 500)
                    if owner.mode == "polluting": return self._send({"list":[{"vod_id":1,"vod_name":"垃圾"}]})
                    if owner.mode == "unsearchable": return self._send({"list":[]})
                    if owner.mode == "list_null_negative": return self._send({"list":[{"vod_id":1,"vod_name":"测试样本标题"}] if wd == "测试样本标题" else None})
                    if owner.mode == "fallback": return self._send({"list":[{"vod_id":1,"vod_name":"测试样本标题"}] if wd == "你好" else []})
                    if owner.mode == "list_null_positive": return self._send({"list":[{"vod_id":1,"vod_name":"测试样本标题"}] if wd == "你好" else None})
                    return self._send({"list":[{"vod_id":1,"vod_name":"测试样本标题"}] if wd == "测试样本标题" else []})
                return self._send({"list":[]})
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), H); self.port = self.s.server_address[1]
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
    def close(self): self.s.shutdown(); self.s.server_close()
    @property
    def api(self): return "http://127.0.0.1:%d/api.php" % self.port


class CmsSearchGateTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)

    def run_probe(self, mode):
        m = CmsMock(mode); self.addCleanup(m.close)
        return self.mod.cms_probe(m.api, timeout=1.0), m

    def test_good_source_self_search_and_zero_pollution(self):
        r, m = self.run_probe("good")
        self.assertEqual(r["search_state"], "ok"); self.assertTrue(r["search_checked"]); self.assertGreater(r["search_items"], 0)
        self.assertTrue(any("wd=" in x for x in m.requests)); self.assertTrue(r["search_checked"])

    def test_polluting_unsearchable_and_list_only(self):
        r, _ = self.run_probe("polluting"); self.assertEqual(r["search_state"], "polluting"); self.assertGreater(r["pollution_items"], 0)
        r, _ = self.run_probe("unsearchable"); self.assertEqual(r["search_state"], "unsearchable")
        r, _ = self.run_probe("search500"); self.assertEqual(r["search_state"], "list_only")

    def test_null_negative_is_zero_not_unknown(self):
        r, _ = self.run_probe("list_null_negative")
        self.assertEqual(r["search_state"], "ok"); self.assertEqual(r["pollution_items"], 0)

    def test_title_miss_falls_back_to_hello(self):
        r, _ = self.run_probe("fallback")
        self.assertEqual(r["search_state"], "ok"); self.assertFalse(r["search_self_ok"]); self.assertEqual(r["search_keyword"], "你好")

    def test_null_positive_falls_back_then_ok(self):
        r, _ = self.run_probe("list_null_positive")
        self.assertEqual(r["search_state"], "ok"); self.assertFalse(r["search_self_ok"])

    def test_search_timeout_is_unknown_not_dead(self):
        m = CmsMock("good"); self.addCleanup(m.close)
        real = self.mod._fetch_json
        def fake(url, timeout=20):
            if "wd=" in url: raise TimeoutError("timed out")
            return real(url, timeout=timeout)
        with patch.object(self.mod, "_fetch_json", side_effect=fake):
            r = self.mod.cms_probe(m.api, timeout=1.0)
        self.assertEqual(r["search_state"], "unknown"); self.assertTrue(r["search_checked"])

    def test_load_engine_preserves_search_fields(self):
        import json, os
        os.makedirs(os.path.join(self.tmp.name, "data"), exist_ok=True)
        with open(self.mod.ENGINE_FILE, "w", encoding="utf-8") as f:
            json.dump({"ts":1,"results":[{"key":"k","search_state":"polluting","search_checked":True,"search_items":2,"pollution_items":5,"search_error":"x","search_keyword":"bad","search_self_ok":True,"transient":True}]}, f)
        e = self.mod.load_engine()["items"]["k"]
        self.assertEqual(e["search_state"], "polluting"); self.assertEqual(e["pollution_items"], 5)
        self.assertTrue(e["search_checked"]); self.assertTrue(e["transient"]); self.assertTrue(e["search_self_ok"])

    def test_unified_status_never_marks_search_bad_or_transient_ok(self):
        s = {"key":"k","name":"x"}; u = self.mod.unified_status
        for st in ("polluting", "unsearchable", "list_only"):
            self.assertEqual(u(s, {"media_ok": True, "search_state": st}), ("searchbad", u(s, {"media_ok": True, "search_state": st})[1]))
        self.assertEqual(u(s, {"media_ok": True, "search_state": "unknown"})[0], "unknown")
        self.assertEqual(u(s, {"media_ok": True, "transient": True})[0], "unknown")
        self.assertEqual(u(s, {"media_ok": True, "search_state": "ok"})[0], "ok")
        self.assertEqual(u(s, {"media_ok": True})[0], "ok")

if __name__ == "__main__": unittest.main()
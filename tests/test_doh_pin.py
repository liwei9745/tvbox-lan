"""P0-3 DoH resolution + pinned HTTP(S) fetch tests (local mocks only)."""
import gzip
import json
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
import doh_pin  # noqa: E402


class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=None):
        return self.payload


class PinnedServer:
    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()
        owner = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _send(self, body, code=200, headers=None):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for k, v in (headers or {}).items(): self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                with owner.lock:
                    owner.calls.append((self.path, self.headers.get("Host")))
                path = self.path.split("?", 1)[0]
                if path == "/json":
                    return self._send(json.dumps({"ok": True}).encode())
                if path == "/gzip":
                    raw = gzip.compress(json.dumps({"ok": "gzip"}).encode())
                    return self._send(raw, headers={"Content-Encoding": "gzip"})
                if path == "/gzipbomb":
                    raw = gzip.compress(b"x" * 1000)
                    return self._send(raw, headers={"Content-Encoding": "gzip"})
                if path == "/start":
                    return self._send(b"", code=302,
                                      headers={"Location": "http://b.test:%d/final" % owner.port})
                if path == "/final":
                    return self._send(json.dumps({"done": True}).encode())
                if path == "/loop":
                    return self._send(b"", code=302,
                                      headers={"Location": "http://a.test:%d/loop" % owner.port})
                return self._send(b"{}", code=404)
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.s.server_address[1]
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def close(self):
        self.s.shutdown(); self.s.server_close()


class DohPinTests(unittest.TestCase):
    def setUp(self):
        self.srv = PinnedServer(); self.addCleanup(self.srv.close)

    def _resolve(self, host):
        return ["127.0.0.1"]

    def test_doh_resolve_tries_next_endpoint(self):
        called = []
        payload = json.dumps({"Status": 0, "Answer": [{"name": "example.com", "type": 1, "data": "1.2.3.4"}]}).encode()
        def fake_open(url, timeout=4):
            full = getattr(url, "full_url", url)
            called.append(full)
            if "doh.pub" in full:
                raise OSError("blocked")
            return _Resp(payload)
        with patch.object(doh_pin, "urlopen", side_effect=fake_open):
            ips = doh_pin.doh_resolve("example.com")
        self.assertEqual(ips, ["1.2.3.4"])
        self.assertEqual(len(called), 2)
        self.assertIn("name=example.com", called[1])
        self.assertIn("type=A", called[1])

    def test_doh_resolve_all_failures_raise(self):
        with patch.object(doh_pin, "urlopen", side_effect=OSError("down")):
            with self.assertRaises(doh_pin.DohResolveError):
                doh_pin.doh_resolve("example.com", endpoints=("https://a", "https://b"))

    def test_pinned_fetch_preserves_host_and_uses_ip(self):
        url = "http://a.test:%d/json" % self.srv.port
        res = doh_pin.fetch(url, resolve=self._resolve, timeout=2)
        self.assertEqual(res["status"], 200)
        self.assertEqual(res["ip"], "127.0.0.1")
        self.assertEqual(res["via"], "doh")
        self.assertEqual(res["hops"], 0)
        self.assertEqual(json.loads(res["body"]), {"ok": True})
        self.assertIn(("a.test:%d" % self.srv.port), [h for _, h in self.srv.calls])

    def test_cross_domain_redirect_reresolves(self):
        hosts = []
        def resolve(host):
            hosts.append(host)
            return ["127.0.0.1"]
        url = "http://a.test:%d/start" % self.srv.port
        res = doh_pin.fetch(url, resolve=resolve, timeout=2)
        self.assertEqual(res["status"], 200)
        self.assertEqual(res["hops"], 1)
        self.assertEqual(res["final"], "http://b.test:%d/final" % self.srv.port)
        self.assertEqual(hosts, ["a.test", "b.test"])
        self.assertEqual(json.loads(res["body"]), {"done": True})

    def test_gzip_response_is_decoded(self):
        url = "http://a.test:%d/gzip" % self.srv.port
        res = doh_pin.fetch(url, resolve=self._resolve, timeout=2)
        self.assertEqual(json.loads(res["body"]), {"ok": "gzip"})

    def test_gzip_output_is_bounded(self):
        url = "http://a.test:%d/gzipbomb" % self.srv.port
        with self.assertRaises(doh_pin.DohFetchError):
            doh_pin.fetch(url, resolve=self._resolve, timeout=2, max_bytes=100)

    def test_deadline_exceeded(self):
        url = "http://a.test:%d/json" % self.srv.port
        with self.assertRaises(doh_pin.DohFetchError):
            doh_pin.fetch(url, resolve=self._resolve, timeout=2, deadline=time.monotonic() - 1)

    def test_redirect_limit(self):
        url = "http://a.test:%d/loop" % self.srv.port
        with self.assertRaises(doh_pin.DohFetchError):
            doh_pin.fetch(url, resolve=self._resolve, timeout=2, max_hops=2)
        self.assertEqual(len(self.srv.calls), 3)

    def test_fetch_json_rejects_non_200(self):
        url = "http://a.test:%d/missing" % self.srv.port
        with self.assertRaises(doh_pin.DohFetchError):
            doh_pin.fetch_json(url, resolve=self._resolve, timeout=2)

    def test_fetch_json_parses_200(self):
        url = "http://a.test:%d/json" % self.srv.port
        self.assertEqual(doh_pin.fetch_json(url, resolve=self._resolve, timeout=2), {"ok": True})

    def test_disabled_flag(self):
        with patch.object(doh_pin, "ENABLED", False):
            with self.assertRaises(doh_pin.DohFetchError):
                doh_pin.fetch("http://a.test/", resolve=self._resolve)

    def test_parse_doh_answer_filters_non_a(self):
        payload = json.dumps({"Answer": [{"type": 5, "data": "alias.example."},
                                          {"type": 1, "data": "5.6.7.8"},
                                          {"type": 1, "data": "bad"}]}).encode()
        self.assertEqual(doh_pin._parse_doh_answer(payload), ["5.6.7.8"])


if __name__ == "__main__":
    unittest.main()

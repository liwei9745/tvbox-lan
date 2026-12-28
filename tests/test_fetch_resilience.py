"""P0-3 _fetch_json resilience tests against a local HTTP mock server."""
import gzip
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin  # noqa: E402


class FetchMock:
    def __init__(self):
        self.counts = {}
        self.lock = threading.Lock()
        owner = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _count(self, key):
                with owner.lock:
                    owner.counts[key] = owner.counts.get(key, 0) + 1
                    return owner.counts[key]

            def _send(self, obj, code=200, headers=None, raw=None):
                body = raw if raw is not None else json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path == "/gzip":
                    self._count("gzip")
                    raw = gzip.compress(json.dumps({"list": [1, 2]}).encode("utf-8"))
                    return self._send(None, headers={"Content-Encoding": "gzip"}, raw=raw)
                if path == "/retry429":
                    n = self._count("retry429")
                    if n == 1:
                        return self._send(None, code=429, headers={"Retry-After": "0.05"}, raw=b"{}")
                    return self._send({"list": [429]})
                if path == "/retry500":
                    n = self._count("retry500")
                    if n == 1:
                        return self._send(None, code=500, raw=b"err")
                    return self._send({"list": [500]})
                if path == "/always429":
                    self._count("always429")
                    return self._send(None, code=429, raw=b"{}")
                if path == "/notfound":
                    self._count("notfound")
                    return self._send(None, code=404, raw=b"{}")
                if path == "/retryafter":
                    n = self._count("retryafter")
                    if n == 1:
                        return self._send(None, code=429, headers={"Retry-After": "1.5"}, raw=b"{}")
                    return self._send({"list": ["after"]})
                if path == "/retryafter10":
                    n = self._count("retryafter10")
                    if n == 1:
                        return self._send(None, code=429, headers={"Retry-After": "10"}, raw=b"{}")
                    return self._send({"list": ["capped"]})
                if path == "/gzipbomb":
                    self._count("gzipbomb")
                    raw = gzip.compress(b"x" * 1000)
                    return self._send(None, headers={"Content-Encoding": "gzip"}, raw=raw)
                if path == "/badgzip":
                    n = self._count("badgzip")
                    if n == 1:
                        raw = gzip.compress(json.dumps({"list": ["fixed"]}).encode("utf-8"))[:8]
                        return self._send(None, headers={"Content-Encoding": "gzip"}, raw=raw)
                    raw = gzip.compress(json.dumps({"list": ["fixed"]}).encode("utf-8"))
                    return self._send(None, headers={"Content-Encoding": "gzip"}, raw=raw)
                if path == "/trunc":
                    n = self._count("trunc")
                    if n == 1:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", "100")
                        self.end_headers()
                        self.wfile.write(b"{\"list\": [")
                        self.wfile.flush()
                        self.close_connection = True
                        return
                    return self._send({"list": ["fixed"]})
                if path == "/slow":
                    self._count("slow")
                    time.sleep(0.3)
                    try:
                        return self._send({"list": ["slow"]})
                    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
                        return
                return self._send(None, code=404, raw=b"{}")
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.s.server_address[1]
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def close(self):
        self.s.shutdown(); self.s.server_close()


class FetchResilienceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.mod.ensure_dirs()
        self.mock = FetchMock(); self.addCleanup(self.mock.close)

    def test_gzip_response_is_decoded(self):
        doc = self.mod._fetch_json(self.mock.url("/gzip"), timeout=2)
        self.assertEqual(doc, {"list": [1, 2]})
        self.assertEqual(self.mock.counts.get("gzip"), 1)

    def test_429_then_200_retries(self):
        doc = self.mod._fetch_json(self.mock.url("/retry429"), timeout=2, retries=1, backoff=0)
        self.assertEqual(doc, {"list": [429]})
        self.assertEqual(self.mock.counts.get("retry429"), 2)

    def test_500_then_200_retries(self):
        doc = self.mod._fetch_json(self.mock.url("/retry500"), timeout=2, retries=1, backoff=0)
        self.assertEqual(doc, {"list": [500]})
        self.assertEqual(self.mock.counts.get("retry500"), 2)

    def test_429_exhausted_raises_http_error_with_code(self):
        with self.assertRaises(HTTPError) as cm:
            self.mod._fetch_json(self.mock.url("/always429"), timeout=2, retries=1, backoff=0)
        self.assertEqual(cm.exception.code, 429)
        self.assertEqual(self.mock.counts.get("always429"), 2)

    def test_404_is_not_retried(self):
        with self.assertRaises(HTTPError) as cm:
            self.mod._fetch_json(self.mock.url("/notfound"), timeout=2, retries=2, backoff=0)
        self.assertEqual(cm.exception.code, 404)
        self.assertEqual(self.mock.counts.get("notfound"), 1)

    def test_retry_after_is_honored_and_capped(self):
        with patch.object(self.mod.time, "sleep") as slp:
            doc = self.mod._fetch_json(self.mock.url("/retryafter"), timeout=2, retries=1, backoff=0)
        self.assertEqual(doc, {"list": ["after"]})
        self.assertTrue(slp.call_args_list)
        self.assertEqual(slp.call_args_list[0].args[0], 1.5)

    def test_truncated_response_is_re_read(self):
        doc = self.mod._fetch_json(self.mock.url("/trunc"), timeout=2, retries=1, backoff=0)
        self.assertEqual(doc, {"list": ["fixed"]})
        self.assertEqual(self.mock.counts.get("trunc"), 2)

    def test_retry_after_is_capped_at_two_seconds(self):
        with patch.object(self.mod.time, "sleep") as slp:
            doc = self.mod._fetch_json(self.mock.url("/retryafter10"), timeout=2, retries=1, backoff=0)
        self.assertEqual(doc, {"list": ["capped"]})
        self.assertEqual(slp.call_args_list[0].args[0], 2.0)

    def test_gzip_output_is_bounded(self):
        with self.assertRaises(self.mod._TruncatedBody):
            self.mod._http_get_bytes(self.mock.url("/gzipbomb"), timeout=2, retries=0, limit=100)

    def test_truncated_gzip_is_retried(self):
        doc = self.mod._fetch_json(self.mock.url("/badgzip"), timeout=2, retries=1, backoff=0)
        self.assertEqual(doc, {"list": ["fixed"]})
        self.assertEqual(self.mock.counts.get("badgzip"), 2)

    def test_timeout_is_retried_then_fails(self):
        with self.assertRaises((TimeoutError, OSError)):
            self.mod._fetch_json(self.mock.url("/slow"), timeout=0.05, retries=1, backoff=0)
        self.assertEqual(self.mock.counts.get("slow"), 2)


if __name__ == "__main__":
    unittest.main()

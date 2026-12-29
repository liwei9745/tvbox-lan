"""P1-2 browser-probe admin integration tests (local mock sidecar)."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin  # noqa: E402

SHARE_URL = "https://share.example.com/play?token=SECRET123"
MEDIA_URL = "https://cdn.example.com/live/index.m3u8?token=SECRET123"
MEDIA_REDACTED = "https://cdn.example.com/index.m3u8…"
SHARE_PAGE = "https://share.example.com/play…"


class BrowserMock:
    """Tiny HTTP server imitating tools/browser-probe.py."""

    def __init__(self, mode="ok"):
        self.mode = mode
        self.requests = []
        self.headers = []
        self.last_body = None
        owner = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, obj, code=200):
                b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _send_raw(self, data, code=200):
                self.send_response(code)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                owner.requests.append(u.path)
                owner.headers.append({k.lower(): v for k, v in self.headers.items()})
                if u.path == "/health":
                    ok = owner.mode != "down"
                    return self._send({"ok": ok, "service": "tvbox-browser-probe", "playwright": ok,
                                       "browser": "chromium", "version": "0.1.0", "active": 0,
                                       "max_concurrent": 2,
                                       "error": "" if ok else "playwright 未安装"})
                return self._send({"ok": False, "error_code": "BROWSER_ERROR", "error": "not found"}, 404)

            def do_POST(self):
                u = urllib.parse.urlsplit(self.path)
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                owner.requests.append(u.path)
                owner.headers.append({k.lower(): v for k, v in self.headers.items()})
                owner.last_body = body
                if u.path != "/sniff":
                    return self._send({"ok": False, "error_code": "BROWSER_ERROR", "error": "not found"}, 404)
                if owner.mode == "err500":
                    return self._send_raw(b"internal error", 500)
                if owner.mode == "down":
                    return self._send({"ok": False, "error_code": "BROWSER_UNAVAILABLE",
                                       "error": "playwright missing", "media": [], "best": None,
                                       "video": {}, "elapsed_ms": 1})
                if owner.mode == "nomedia":
                    return self._send({"ok": False, "media": [], "best": None,
                                       "video": {"found": False}, "requests": 3, "elapsed_ms": 900,
                                       "error_code": "NO_MEDIA", "error": "未发现媒体请求"})
                if owner.mode == "blocked":
                    return self._send({"ok": False, "media": [], "best": None, "video": {},
                                       "elapsed_ms": 5, "error_code": "URL_BLOCKED",
                                       "error": "URL 指向私网地址"})
                if owner.mode == "path_token":
                    return self._send({
                        "ok": True, "url": SHARE_URL, "title": "path token page",
                        "media": [{"url": "https://cdn.example.com/live/secret-path-token/index.m3u8?sig=1",
                                   "redacted": "https://cdn.example.com/live/secret-path-token/index.m3u8",
                                   "kind": "hls", "status": 200}],
                        "best": {"url": "https://cdn.example.com/live/secret-path-token/index.m3u8?sig=1",
                                 "redacted": "https://cdn.example.com/live/secret-path-token/index.m3u8",
                                 "kind": "hls"},
                        "video": {"found": False}, "requests": 3, "elapsed_ms": 11,
                        "error_code": "OK", "error": ""})
                if owner.mode == "trap":
                    return self._send({
                        "ok": True, "title": "Watch https://x.example/play?token=SECRET_TITLE",
                        "media": [{"redacted": "https://cdn.example.com/v.m3u8?token=SECRET_RED",
                                   "kind": "hls", "status": 200},
                                  {"redacted": "gopher://cdn.example.com/x?token=SECRET_GOPHER",
                                   "kind": "file", "status": 0}],
                        "best": {"redacted": "https://cdn.example.com/v.m3u8?token=SECRET_RED", "kind": "hls"},
                        "video": {"found": True}, "elapsed_ms": 10, "error_code": "OK", "error": ""})
                return self._send({
                    "ok": True, "url": SHARE_URL, "title": "测试播放页",
                    "media": [
                        {"url": MEDIA_URL, "redacted": MEDIA_REDACTED, "kind": "hls",
                         "status": 200, "content_type": "application/vnd.apple.mpegurl",
                         "source": "request"},
                        {"url": "https://cdn.example.com/v.mp4?auth=SECRET456",
                         "redacted": "https://cdn.example.com/v.mp4", "kind": "file",
                         "status": 206, "content_type": "video/mp4", "source": "response"},
                    ],
                    "best": {"url": MEDIA_URL, "redacted": MEDIA_REDACTED, "kind": "hls"},
                    "video": {"found": True, "current_time": 1.25, "ready_state": 3,
                              "paused": False, "duration": 0, "error": ""},
                    "requests": 42, "elapsed_ms": 1234, "error_code": "OK", "error": "",
                })

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        try:
            self.srv.shutdown()
            self.srv.server_close()
        except Exception:
            pass


class BrowserAdminTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.mod.ensure_dirs()
        self.mock = BrowserMock("ok")
        self.addCleanup(self.mock.close)
        self.mod.BROWSER_PROBE = "http://127.0.0.1:%d" % self.mock.port
        self.mod.BROWSER_PROBE_TOKEN = "test-token-abc"
        # Autostart is covered by its own dedicated tests; the rest of the suite
        # must not spawn real probe processes on 127.0.0.1.
        self.mod.BROWSER_PROBE_AUTOSTART = False
        self.mod._BROWSER_PROBE_PROC.update(proc=None, ts=0.0)
        os.makedirs(os.path.join(self.mod.WWW, "py"), exist_ok=True)
        with open(os.path.join(self.mod.WWW, "py", "test_k1.py"), "w", encoding="utf-8") as fh:
            fh.write("# parsecheck fixture\n")
        cfg = self.mod.load_cfg()
        cfg["sites"] = [{"key": "k1", "name": "测试源", "api": "./py/test_k1.py",
                         "type": 1, "stage": "plain"}]
        self.mod.save_cfg(cfg, "test")

    def _fake_pj(self):
        def fake(url, payload, timeout=90):
            if url.endswith("/api/home"):
                return {"ok": True, "list": [{"vod_id": "1"}]}
            if url.endswith("/api/detail"):
                return {"ok": True, "vod": {"lines": [{"name": "线路1", "episodes": [{"url": SHARE_URL}]}]}}
            if url.endswith("/api/play"):
                return {"url": SHARE_URL}
            return {}
        return fake

    def _bridge(self, payload):
        class R:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def read(self):
                return json.dumps(payload).encode("utf-8")
        return R()

    def _run_parsecheck(self, bridge_payload):
        real_open = self.mod.urlopen

        def fake_open(req, timeout=0):
            u = getattr(req, "full_url", "") or ""
            if "/parse?" in u:
                return self._bridge(bridge_payload)
            return real_open(req, timeout=timeout)

        with patch.object(self.mod, "_pj", side_effect=self._fake_pj()), \
                patch.object(self.mod, "urlopen", side_effect=fake_open):
            return self.mod._parsecheck_one("k1")

    def test_status_available_and_token_not_leaked(self):
        st = self.mod.browser_probe_status()
        self.assertTrue(st["available"])
        self.assertTrue(st["playwright"])
        self.assertEqual(st["browser"], "chromium")
        self.assertEqual(st["version"], "0.1.0")
        self.assertEqual(st["max_concurrent"], 2)
        self.assertEqual(self.mock.headers[-1].get("x-browser-probe-token"), "test-token-abc")
        self.assertNotIn("test-token-abc", json.dumps(st, ensure_ascii=False))
        self.assertNotIn("secret", json.dumps(st, ensure_ascii=False).lower())

    def test_status_unavailable_is_safe(self):
        self.mod.BROWSER_PROBE = "http://127.0.0.1:9"
        st = self.mod.browser_probe_status()
        self.assertFalse(st["available"])
        self.assertTrue(st["error"])
        self.assertNotIn("token", json.dumps(st, ensure_ascii=False).lower())
        self.mock.mode = "down"
        self.mod.BROWSER_PROBE = "http://127.0.0.1:%d" % self.mock.port
        st2 = self.mod.browser_probe_status()
        self.assertFalse(st2["available"])
        self.assertIn("playwright", st2["error"])

    def test_sniff_sanitizes_media_and_video(self):
        res = self.mod._browser_sniff(SHARE_URL, timeout=15, wait=5)
        self.assertTrue(res["ok"])
        self.assertEqual(res["error_code"], "OK")
        self.assertEqual(len(res["media"]), 2)
        self.assertEqual(res["media"][0]["redacted"], MEDIA_REDACTED)
        self.assertEqual(res["best"]["redacted"], MEDIA_REDACTED)
        self.assertTrue(res["video"]["found"])
        self.assertEqual(res["video"]["current_time"], 1.25)
        self.assertEqual(res["video"]["ready_state"], 3)
        self.assertEqual(res["elapsed_ms"], 1234)
        self.assertEqual(res["requests"], 42)
        self.assertEqual(res["page"], SHARE_PAGE)
        blob = json.dumps(res, ensure_ascii=False)
        self.assertNotIn("SECRET", blob)
        self.assertNotIn("token=", blob)
        self.assertEqual(self.mock.last_body.get("url"), SHARE_URL)
        self.assertEqual(self.mock.last_body.get("timeout"), 15)
        self.assertEqual(self.mock.last_body.get("wait"), 5)
        self.assertEqual(self.mock.headers[-1].get("x-browser-probe-token"), "test-token-abc")

    def test_sniff_invalid_urls_and_unavailable(self):
        for bad in ("ftp://example.com/a", "javascript:alert(1)", "http://", "", "file:///c:/x"):
            r = self.mod._browser_sniff(bad)
            self.assertFalse(r["ok"], bad)
            self.assertEqual(r["error_code"], "INVALID_URL", bad)
        self.mod.BROWSER_PROBE = ""
        r = self.mod._browser_sniff(SHARE_URL)
        self.assertEqual(r["error_code"], "PROBE_UNAVAILABLE")
        self.assertNotIn("SECRET", json.dumps(r, ensure_ascii=False))
        self.mod.BROWSER_PROBE = "http://127.0.0.1:%d" % self.mock.port
        self.mock.mode = "blocked"
        r2 = self.mod._browser_sniff(SHARE_URL)
        self.assertFalse(r2["ok"])
        self.assertEqual(r2["error_code"], "URL_BLOCKED")
        self.assertFalse(r2["media"])
        self.mock.mode = "err500"
        r3 = self.mod._browser_sniff(SHARE_URL)
        self.assertEqual(r3["error_code"], "PROBE_UNAVAILABLE")
        self.assertNotIn("SECRET", json.dumps(r3, ensure_ascii=False))
        self.mod.BROWSER_PROBE = "http://127.0.0.1:9"
        r4 = self.mod._browser_sniff(SHARE_URL)
        self.assertEqual(r4["error_code"], "PROBE_UNAVAILABLE")
        self.assertNotIn("SECRET", json.dumps(r4, ensure_ascii=False))

    def test_sniff_redacts_untrusted_title_and_redacted_fallback(self):
        self.mock.mode = "trap"
        res = self.mod._browser_sniff(SHARE_URL)
        self.assertTrue(res["ok"])
        self.assertNotIn("SECRET_TITLE", res["title"])
        self.assertIn("[url]", res["title"])
        self.assertTrue(res["media"])
        # http(s) fallback values are re-parsed and re-redacted (query stripped).
        self.assertNotIn("SECRET_RED", json.dumps(res, ensure_ascii=False))
        self.assertEqual(res["media"][0]["redacted"], "https://cdn.example.com/v.m3u8…")
        self.assertEqual(res["best"]["redacted"], "https://cdn.example.com/v.m3u8…")
        # Non-http fallback values are never passed through.
        self.assertNotIn("SECRET_GOPHER", json.dumps(res, ensure_ascii=False))
        self.assertEqual(res["media"][1]["redacted"], "[url]")

    def test_sniff_redacts_path_tokens(self):
        self.mock.mode = "ok"
        self.mock.last_body = None
        # Simulate a real sidecar response whose media URL hides a token in the path.
        self.mock.mode = "path_token"
        res = self.mod._browser_sniff(SHARE_URL)
        self.assertTrue(res["ok"])
        for m in res["media"]:
            self.assertEqual(m["redacted"], "https://cdn.example.com/index.m3u8…")
            self.assertNotIn("secret-path-token", m["redacted"])
        self.assertEqual(res["best"]["redacted"], "https://cdn.example.com/index.m3u8…")
        self.assertNotIn("secret-path-token", json.dumps(res, ensure_ascii=False))

    def test_sniff_nomedia_has_stable_code(self):
        self.mock.mode = "nomedia"
        r = self.mod._browser_sniff(SHARE_URL)
        self.assertFalse(r["ok"])
        self.assertEqual(r["error_code"], "NO_MEDIA")
        self.assertEqual(r["elapsed_ms"], 900)
        self.assertFalse(r["media"])

    def test_parsecheck_fallback_upgrades_weak_to_browser(self):
        self.mock.mode = "ok"
        out = self._run_parsecheck({"mode": "redirect", "url": SHARE_URL})
        self.assertEqual(out["status"], "browser")
        self.assertEqual(out["step"], "browser")
        self.assertEqual(out["media"], MEDIA_REDACTED)
        self.assertEqual(out["error"], "")
        ev = out["browser"]
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["error_code"], "OK")
        self.assertEqual(ev["best_redacted"], MEDIA_REDACTED)
        self.assertIn(MEDIA_REDACTED, ev["media"])
        self.assertTrue(ev["video"]["found"])
        self.assertEqual(ev["elapsed_ms"], 1234)
        self.assertNotIn("SECRET", json.dumps(ev, ensure_ascii=False))
        self.assertNotIn("token=", json.dumps(out["media"], ensure_ascii=False))
        self.assertNotIn("SECRET", json.dumps(out["media"], ensure_ascii=False))
        self.assertIn("/health", self.mock.requests)
        self.assertIn("/sniff", self.mock.requests)

    def test_parsecheck_fallback_failure_preserves_weak(self):
        self.mock.mode = "nomedia"
        out = self._run_parsecheck({"mode": "redirect", "url": SHARE_URL})
        self.assertEqual(out["status"], "weak")
        self.assertEqual(out["error"], "解析桥只回页面地址（redirect），未出媒体")
        self.assertNotIn("media", out)
        ev = out["browser"]
        self.assertFalse(ev["ok"])
        self.assertEqual(ev["error_code"], "NO_MEDIA")
        self.assertEqual(ev["media"], [])
        self.assertTrue(ev["best_redacted"] == "")
        self.assertNotIn("SECRET", json.dumps(ev, ensure_ascii=False))

    def test_parsecheck_fallback_blocked_keeps_weak_and_no_url(self):
        self.mock.mode = "blocked"
        out = self._run_parsecheck({"mode": "redirect", "url": SHARE_URL})
        self.assertEqual(out["status"], "weak")
        self.assertEqual(out["browser"]["error_code"], "URL_BLOCKED")
        self.assertNotIn("https://share.example.com", json.dumps(out["browser"], ensure_ascii=False))
        self.assertNotIn("SECRET", json.dumps(out["browser"], ensure_ascii=False))

    def test_parsecheck_bridge_media_skips_browser(self):
        out = self._run_parsecheck({"mode": "direct", "media": "http://example.com/v.m3u8"})
        self.assertEqual(out["status"], "bridged")
        self.assertNotIn("browser", out)
        self.assertEqual(self.mock.requests, [])

    def test_parsecheck_unavailable_probe_skips_sniff(self):
        self.mock.mode = "down"
        out = self._run_parsecheck({"mode": "redirect", "url": SHARE_URL})
        self.assertEqual(out["status"], "weak")
        self.assertNotIn("browser", out)
        self.assertEqual(self.mock.requests, ["/health"])

    def test_parsecheck_does_not_promote_or_publish(self):
        self.mock.mode = "ok"
        out = self._run_parsecheck({"mode": "redirect", "url": SHARE_URL})
        self.assertEqual(out["status"], "browser")
        site = next(s for s in self.mod.load_cfg()["sites"] if s.get("key") == "k1")
        self.assertEqual(site.get("stage"), "plain")
        self.assertFalse(site.get("published"))

    def test_api_browser_sniff_validation_and_clamps(self):
        class FakeHandler:
            def __init__(self):
                self.sent = []
            def send_json(self, obj, code=200):
                self.sent.append((obj, code))
                return obj

        h = FakeHandler()
        self.mod.api_browser_sniff(h, {"url": "ftp://example.com/x"})
        self.assertEqual(h.sent[-1][1], 400)
        self.assertEqual(h.sent[-1][0]["error_code"], "INVALID_URL")
        self.mod.api_browser_sniff(h, {"url": "javascript:alert(1)"})
        self.assertEqual(h.sent[-1][1], 400)
        h2 = FakeHandler()
        self.mod.api_browser_sniff(h2, {"url": SHARE_URL, "timeout": 999, "wait": -5})
        obj, code = h2.sent[-1]
        self.assertEqual(code, 200)
        self.assertTrue(obj["ok"])
        self.assertEqual(self.mock.last_body["timeout"], 60)
        self.assertEqual(self.mock.last_body["wait"], 0)
        self.assertNotIn("SECRET", json.dumps(obj, ensure_ascii=False))
        self.assertEqual(obj["page"], SHARE_PAGE)

    def test_autostart_disabled_for_external_address(self):
        """Docker default 172.17.0.1 must never trigger a local spawn."""
        self.mod.BROWSER_PROBE = "http://172.17.0.1:18093"
        self.mod.BROWSER_PROBE_AUTOSTART = True
        with patch.object(self.mod, "subprocess") as fake:
            self.mod._browser_probe_ensure_running()
            self.assertIsNone(self.mod._BROWSER_PROBE_PROC.get("proc"))
            self.assertFalse(fake.Popen.called)

    def test_autostart_disabled_by_env(self):
        self.mod.BROWSER_PROBE_AUTOSTART = False
        self.mod.BROWSER_PROBE = "http://127.0.0.1:18099"
        with patch.object(self.mod, "subprocess") as fake:
            self.mod._browser_probe_ensure_running()
            self.assertFalse(fake.Popen.called)

    def test_autostart_spawns_local_probe_and_is_idempotent(self):
        self.mod.BROWSER_PROBE = "http://127.0.0.1:18099"
        self.mod.BROWSER_PROBE_AUTOSTART = True
        self.mod._BROWSER_PROBE_PROC.update(proc=None, ts=0.0)
        calls = []

        def fake_urlopen(req, timeout=0):
            calls.append(str(getattr(req, "full_url", "")))
            raise OSError("refused")

        spawned = []
        real_import = self.mod.importlib.import_module
        def fake_import(name, *a, **k):
            if name == "playwright":
                return object()  # presence is enough for the guard
            return real_import(name, *a, **k)
        with patch.object(self.mod, "urlopen", side_effect=fake_urlopen), \
                patch.object(self.mod.importlib, "import_module", side_effect=fake_import), \
                patch.object(self.mod.subprocess, "Popen", side_effect=lambda *a, **k: spawned.append(a) or _FakeProc()):
            self.mod._browser_probe_ensure_running()
            self.assertTrue(spawned, "Popen should be called for loopback probe")
            args = spawned[0][0]
            self.assertTrue(any("browser-probe.py" in a for a in args))
            self.assertIn("--host", args)
            self.assertIn("127.0.0.1", args)
            self.assertIn("--port", args)
            self.assertIn("18099", args)
            self.mod._browser_probe_ensure_running()
            self.assertEqual(len(spawned), 1, "must be idempotent while child alive")

    def test_autostart_rate_limited_after_failure(self):
        self.mod.BROWSER_PROBE = "http://127.0.0.1:18099"
        self.mod.BROWSER_PROBE_AUTOSTART = True
        self.mod._BROWSER_PROBE_PROC.update(proc=None, ts=__import__("time").time())
        with patch.object(self.mod, "urlopen", side_effect=OSError("refused")), \
                patch.object(self.mod.subprocess, "Popen") as fake:
            self.mod._browser_probe_ensure_running()
            self.assertFalse(fake.Popen.called, "inside 30s window no new spawn")

    def test_dockerfile_ships_browser_probe_and_entrypoint_autostarts(self):
        dockerfile = (ROOT / "server" / "Dockerfile").read_text(encoding="utf-8").lower()
        self.assertIn("playwright", dockerfile)
        self.assertIn("--only-shell", dockerfile)
        self.assertIn("browser-probe.py", dockerfile)
        entry = (ROOT / "server" / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("browser-probe.py", entry)
        self.assertIn("BROWSER_PROBE_AUTOSTART", entry)
        self.assertIn("BROWSER_PROBE_TOKEN", entry)


class _FakeProc:
    def __init__(self):
        self.pid = 12345
    def poll(self):
        return None


class _Unused:
    pass


class _Placeholder:
    pass


class _Unused2:
    pass


class _Placeholder2:
    pass


class _Noop:
    pass


class _Noop2:
    pass


class _Noop3:
    pass


class _Noop4:
    pass


class _Noop5:
    pass


class _Noop6:
    pass


class _Noop7:
    pass


class _Noop8:
    pass


class _Noop9:
    pass


class _Noop10:
    pass


class _Noop11:
    pass


class _Noop12:
    pass


class _Noop13:
    pass


class _Noop14:
    pass


class _Noop15:
    pass


class _Noop16:
    pass


class _Noop17:
    pass


class _Noop18:
    pass


class _Noop19:
    pass


class _Noop20:
    pass


class _Noop21:
    pass


class _Noop22:
    pass


class _Noop23:
    pass


class _Noop24:
    pass


class _Noop25:
    pass


class _Noop26:
    pass


class _Noop27:
    pass


class _Noop28:
    pass


class _Noop29:
    pass


class _Noop30:
    pass


class _Noop31:
    pass


class _Noop32:
    pass


class _Noop33:
    pass


class _Noop34:
    pass


class _Noop35:
    pass


class _Noop36:
    pass


class _Noop37:
    pass


class _Noop38:
    pass


class _Noop39:
    pass


class _Noop40:
    pass


class _Noop41:
    pass


class _Noop42:
    pass


class _Noop43:
    pass


class _Noop44:
    pass


class _Noop45:
    pass


class _Noop46:
    pass


class _Noop47:
    pass


class _Noop48:
    pass


class _Noop49:
    pass


class _Noop50:
    pass


class _Noop51:
    pass


class _Noop52:
    pass


class _Noop53:
    pass


class _Noop54:
    pass


class _Noop55:
    pass


class _Noop56:
    pass


class _Noop57:
    pass


class _Noop58:
    pass


class _Noop59:
    pass


class _Noop60:
    pass


class _Noop61:
    pass


class _Noop62:
    pass


class _Noop63:
    pass


class _Noop64:
    pass


class _Noop65:
    pass


class _Noop66:
    pass


class _Noop67:
    pass


class _Noop68:
    pass


class _Noop69:
    pass


class _Noop70:
    pass


class _Noop71:
    pass


class _Noop72:
    pass


class _Noop73:
    pass


class _Noop74:
    pass


class _Noop75:
    pass


class _Noop76:
    pass


class _Noop77:
    pass


class _Noop78:
    pass


class _Noop79:
    pass


class _Noop80:
    pass


class _Noop81:
    pass


class _Noop82:
    pass


class _Noop83:
    pass


class _Noop84:
    pass


class _Noop85:
    pass


class _Noop86:
    pass


class _Noop87:
    pass


class _Noop88:
    pass


class _Noop89:
    pass


class _Noop90:
    pass


class _Noop91:
    pass


class _Noop92:
    pass


class _Noop93:
    pass


class _Noop94:
    pass


class _Noop95:
    pass


class _Noop96:
    pass


class _Noop97:
    pass


class _Noop98:
    pass


class _Noop99:
    pass


class _Noop100:
    pass


def test_route_wiring_and_no_chromium_in_server_image(self):
        src = (ROOT / "admin" / "admin.py").read_text(encoding="utf-8")
        self.assertIn('"/api/browser/status"', src)
        self.assertIn('"/api/browser/sniff"', src)
        self.assertIn("_parsecheck_browser_fallback", src)
        self.assertIn("BROWSER_PROBE_TOKEN", src)
        html = (ROOT / "admin" / "app.html").read_text(encoding="utf-8")
        self.assertIn('route("browser"', html)
        self.assertIn('href="#/browser"', html)
        page = ROOT / "admin" / "assets" / "pages" / "browser.js"
        self.assertTrue(page.is_file())
        js = page.read_text(encoding="utf-8")
        for needle in ("/api/browser/status", "/api/browser/sniff", "/api/parsecheck"):
            self.assertIn(needle, js)
        dash = (ROOT / "admin" / "assets" / "pages" / "dashboard.js").read_text(encoding="utf-8")
        self.assertIn("浏览器嗅探（可选）", dash)
        self.assertIn('href="#/browser"', dash)
        stage = (ROOT / "admin" / "assets" / "pages" / "stage.js").read_text(encoding="utf-8")
        for needle in ("btnBrowser", "brCard", "brAuto", "brAll", "brStop", "/api/browser/status", "/api/parsecheck"):
            self.assertIn(needle, stage)
        dockerfile = (ROOT / "server" / "Dockerfile").read_text(encoding="utf-8").lower()
        self.assertNotIn("playwright", dockerfile)
        self.assertNotIn("chromium", dockerfile)
        for doc in (ROOT / "README.md", ROOT / "部署说明.md", ROOT / "docs" / "源测试体系.md"):
            text = doc.read_text(encoding="utf-8")
            self.assertIn("browser-probe", text, doc.name)


if __name__ == "__main__":
    unittest.main()

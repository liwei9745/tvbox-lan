"""P1-2 browser-probe sidecar tests.

Pure unit tests always run.  Browser tests use the local Playwright/Chrome
installation and are skipped when no browser is available.
"""
import base64
import contextlib
import importlib.util
import io
import ipaddress
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def _load_bp():
    spec = importlib.util.spec_from_file_location("browser_probe_service", ROOT / "tools" / "browser-probe.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BP = _load_bp()

WEBM_B64 = "GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAafEU2bdLpNu4tTq4QVSalmU6yBoU27i1OrhBZUrmtTrIHWTbuMU6uEElTDZ1OsggEjTbuMU6uEHFO7a1OsggaJ7AEAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmsCrXsYMPQkBNgIxMYXZmNjIuMy4xMDBXQYxMYXZmNjIuMy4xMDBEiYhAn0AAAAAAABZUrmvIrgEAAAAAAAA/14EBc8WIgzc4/x1W/GucgQAitZyDdW5kiIEAhoVWX1ZQOIOBASPjg4QCYloA4JCwgUC6gUCagQJVsIRVuYEBElTDZ/tzc59jwIBnyJlFo4dFTkNPREVSRIeMTGF2ZjYyLjMuMTAwc3PWY8CLY8WIgzc4/x1W/GtnyKFFo4dFTkNPREVSRIeUTGF2YzYyLjExLjEwMCBsaWJ2cHhnyKFFo4hEVVJBVElPTkSHkzAwOjAwOjAyLjAwMDAwMDAwMAAfQ7Z1RODngQCjw4EAAICQAwCdASpAAEAAAEcIhYWIhYSIAgICdaoD+AIG6EFcMdITAFVYAP7/TRL//FhX8WFfxYV/8WFf/PzO7cX85gCjloEAKADRAQABEBAAGAAYWC/0AAiOgACjloEAUADRAQABEBAAGAAYWC/0AAiOgACjloEAeADRAQABEBAAGAAYWC/0AAiOgACjloEAoADRAQABEBAAGAAYWC/0AAiOgACjloEAyADRAQABEBAAGAAYWC/0AAiOgACjloEA8ADRAQABEBAAGAAYWC/0AAiOgACjloEBGADRAQABEBAUYABhYL/QACI6AACjloEBQADRAQABEBAAGAAYWC/0AAiOgACjloEBaADRAQABEBAAGAAYWC/0AAiOgACjloEBkADRAQABEBAAGAAYWC/0AAiOgACjloEBuADRAQABEBAAGAAYWC/0AAiOgACjloEB4ADRAQABEBAAGAAYWC/0AAiOgACjloECCADRAQABEBAAGAAYWC/0AAiOgACjloECMADRAQABEBAAGAAYWC/0AAiOgACjloECWADRAQABEBAAGAAYWC/0AAiOgACjloECgADRAQABEBAAGAAYWC/0AAiOgACjloECqADRAQABEBAAGAAYWC/0AAiOgACjloEC0ADRAQABEBAUYABhYL/QACI6AACjloEC+ADRAQABEBAAGAAYWC/0AAiOgACjloEDIADRAQABEBAAGAAYWC/0AAiOgACjloEDSADRAQABEBAAGAAYWC/0AAiOgACjloEDcADRAQABEBAAGAAYWC/0AAiOgACjloEDmADRAQABEBAAGAAYWC/0AAiOgACjloEDwADRAQABEBAAGAAYWC/0AAiOgACjloED6ADRAQABEBAAGAAYWC/0AAiOgACjloEEEADRAQABEBAAGAAYWC/0AAiOgACjloEEOADRAQABEBAAGAAYWC/0AAiOgACjloEEYADRAQABEBAAGAAYWC/0AAiOgACjloEEiADRAQABEBAUYABhYL/QACI6AACjloEEsADRAQABEBAAGAAYWC/0AAiOgACjloEE2ADRAQABEBAAGAAYWC/0AAiOgACjloEFAADRAQABEBAAGAAYWC/0AAiOgACjloEFKADRAQABEBAAGAAYWC/0AAiOgACjloEFUADRAQABEBAAGAAYWC/0AAiOgACjloEFeADRAQABEBAAGAAYWC/0AAiOgACjloEFoADRAQABEBAAGAAYWC/0AAiOgACjloEFyADRAQABEBAAGAAYWC/0AAiOgACjloEF8ADRAQABEBAAGAAYWC/0AAiOgACjloEGGADRAQABEBAAGAAYWC/0AAiOgACjloEGQADRAQABEBAUYABhYL/Q... (line truncated to 2000 chars)"
WEBM = base64.b64decode(WEBM_B64)

PAGE_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>P1 Sniff Test</title></head><body>
<button class="play-btn">播放</button><div id="box"></div>
<script>
document.querySelector('.play-btn').addEventListener('click', function(){
  fetch('/media/index.m3u8?token=SECRET_M3U8').catch(function(){});
  var v = document.createElement('video');
  v.muted = true; v.autoplay = true; v.src = '/clip.mp4?token=SECRET_MP4';
  document.getElementById('box').appendChild(v);
  var pr = v.play(); if (pr && pr.catch) pr.catch(function(){});
});
</script></body></html>"""
NOMEDIA_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>No Media Page</title></head><body><div>nothing here</div></body></html>"""
DOM_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>DOM Fallback</title></head><body>
<video preload="none" muted><source src="/dom/index.m3u8?token=SECRET_DOM" type="application/vnd.apple.mpegurl"></video>
<script>var v = document.querySelector('video'); v.play = function(){ return Promise.reject(new Error('blocked')); };</script>
</body></html>"""


class MediaSite:
    """Local test website: JS play button, m3u8 request, small playable WebM."""

    def __init__(self):
        self.requests = []
        owner = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, body, ctype="text/html; charset=utf-8", code=200):
                if isinstance(body, str):
                    body = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except Exception:
                    pass

            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                owner.requests.append(self.path)
                if u.path == "/page.html":
                    return self._send(PAGE_HTML)
                if u.path == "/nomedia.html":
                    return self._send(NOMEDIA_HTML)
                if u.path == "/dom.html":
                    return self._send(DOM_HTML)
                if u.path == "/slow.html":
                    time.sleep(6)
                    return self._send(NOMEDIA_HTML)
                if u.path == "/redirect.html":
                    target = (urllib.parse.parse_qs(u.query).get("to") or [""])[0]
                    self.send_response(302)
                    self.send_header("Location", target)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if u.path == "/subresource.html":
                    target = (urllib.parse.parse_qs(u.query).get("to") or [""])[0]
                    js_target = json.dumps(target)
                    html = ('<!doctype html><html><head><meta charset="utf-8"><title>Subresource</title></head><body>'
                            '<script>fetch(' + js_target + ').catch(function(){}); '
                            'var v=document.createElement("video"); v.muted=true; v.src=' + js_target +
                            '; document.body.appendChild(v); var pr=v.play(); if(pr && pr.catch) pr.catch(function(){});</script></body></html>')
                    return self._send(html)
                if u.path == "/media/index.m3u8":
                    return self._send("#EXTM3U\n#EXT-X-VERSION:3\n", "application/vnd.apple.mpegurl")
                if u.path == "/clip.mp4":
                    return self._send(WEBM, "video/webm")
                return self._send("not found", "text/plain", 404)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def close(self):
        try:
            self.srv.shutdown()
            self.srv.server_close()
        except Exception:
            pass


def _browser_ok():
    try:
        pw, br, err = BP._browser_state({"channel": ""})
        return bool(pw and br)
    except Exception:
        return False


BROWSER_OK = _browser_ok()


def _http(method, url, payload=None, token=None, headers=None, timeout=45):
    h = dict(headers or {})
    if token:
        h["X-Browser-Probe-Token"] = token
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {"raw": body}


class PureUnitTests(unittest.TestCase):
    def test_media_kind_and_redact(self):
        self.assertEqual(BP.media_kind("https://cdn.example.com/live/index.m3u8?token=SECRET"), "hls")
        self.assertEqual(BP.media_kind("https://cdn.example.com/v.MP4?x=1"), "file")
        self.assertEqual(BP.media_kind("https://cdn.example.com/v.flv"), "file")
        self.assertEqual(BP.media_kind("https://cdn.example.com/m.mpd"), "dash")
        self.assertEqual(BP.media_kind("https://cdn.example.com/a", "application/vnd.apple.mpegurl"), "hls")
        self.assertEqual(BP.media_kind("https://cdn.example.com/a", "video/mp4"), "file")
        self.assertEqual(BP.media_kind("https://cdn.example.com/a.js", "application/javascript"), "")
        self.assertEqual(BP.media_kind("data:video/mp4;base64,AAAA"), "")
        self.assertEqual(BP.redact_url("https://u:p@cdn.example.com:8443/live/index.m3u8?token=SECRET#frag"),
                         "https://cdn.example.com:8443/…")
        self.assertEqual(BP.redact_url("https://cdn.example.com/live/secret-path-token/index.m3u8?token=Q"),
                         "https://cdn.example.com/…")
        self.assertEqual(BP.redact_url("not a url"), "[url]")
        self.assertNotIn("SECRET", BP.redact_url("https://cdn.example.com/x?token=SECRET"))

    def test_validate_url_blocks_private_and_metadata(self):
        for bad in ("http://127.0.0.1/x", "http://localhost:8080/x", "http://192.168.1.10/x",
                    "http://10.0.0.5/x", "http://172.16.0.1/x", "http://169.254.169.254/latest/meta-data",
                    "http://[::1]/x", "http://metadata.google.internal/computeMetadata/v1"):
            ok, code, msg = BP.validate_url(bad)
            self.assertFalse(ok, bad)
            self.assertEqual(code, "URL_BLOCKED", bad)
            self.assertTrue(msg)
        for bad in ("ftp://example.com/x", "file:///etc/passwd", "javascript:alert(1)", "http://", "",
                    "http://user:pass@example.com/x"):
            ok, code, msg = BP.validate_url(bad)
            self.assertFalse(ok, bad)
            self.assertEqual(code, "INVALID_URL", bad)
        self.assertEqual(BP.validate_url("https://example.com/x")[0], True)
        self.assertEqual(BP.validate_url("http://127.0.0.1:8080/x", allow_private=True)[0], True)
        ok, code, msg = BP.validate_url("http://metadata.google.internal/x", allow_private=True)
        self.assertFalse(ok)
        self.assertEqual(code, "URL_BLOCKED")
        ok, code, msg = BP.validate_url("http://169.254.169.254/x", allow_private=True)
        self.assertFalse(ok)
        self.assertEqual(code, "URL_BLOCKED")

    def test_validate_url_allows_clash_fake_ip_benchmark(self):
        fake = [ipaddress.ip_address("198.18.20.136")]
        with patch.object(BP, "_resolve_host", return_value=fake):
            ok, code, msg = BP.validate_url("https://example.com/watch/1")
            self.assertTrue(ok, code + msg)
            with patch.object(BP, "_ALLOW_BENCHMARK", False):
                ok2, code2, msg2 = BP.validate_url("https://example.com/watch/1")
                self.assertFalse(ok2)
                self.assertEqual(code2, "URL_BLOCKED")
        with patch.object(BP, "_resolve_host", return_value=[ipaddress.ip_address("192.168.1.7")]):
            ok3, code3, msg3 = BP.validate_url("https://private.example.com/watch/1")
            self.assertFalse(ok3)
            self.assertEqual(code3, "URL_BLOCKED")

    def test_validate_url_blocks_obfuscated_loopback_multicast_and_backslash(self):
        for bad in ("http://127.1:8000/api/health", "http://0xA9FEA9FE/latest/meta-data/",
                    "http://2852039166/latest/meta-data/", "http://0251.0376.0251.0376/latest/meta-data/",
                    "http://169.254.169.254./latest/meta-data/", "http://224.0.0.1/x",
                    "http://[ff02::1]/x", "http://[::ffff:127.0.0.1]/x"):
            ok, code, msg = BP.validate_url(bad)
            self.assertFalse(ok, bad)
            self.assertEqual(code, "URL_BLOCKED", bad)
        for bad in ("http://127.0.0.1\\x", "http://example.com/a b", "http://%31%32%37.0.0.1/x"):
            ok, code, msg = BP.validate_url(bad)
            self.assertFalse(ok, bad)
        ok, code, msg = BP.validate_url("http://127.0.0.1\\x")
        self.assertEqual(code, "INVALID_URL")

    def test_make_result_sanitizes_nonfinite_video(self):
        r = BP._make_result(True, [], {"found": True, "current_time": float("nan"),
                                       "ready_state": 3, "paused": False,
                                       "duration": float("inf"), "error": ""},
                            "t", "http://example.com/", 1, 5, "OK", "")
        self.assertEqual(r["video"]["duration"], 0.0)
        self.assertEqual(r["video"]["current_time"], 0.0)
        self.assertTrue(r["video"]["found"])
        text = json.dumps(r, allow_nan=False)
        self.assertNotIn("Infinity", text)
        self.assertNotIn("NaN", text)

    def test_clean_error_strips_urls_and_tokens(self):
        msg = BP._clean_error("Error loading https://cdn.example.com/x?token=SECRET123 timed out")
        self.assertNotIn("SECRET123", msg)
        self.assertIn("[url]", msg)
        self.assertEqual(BP._clean_error("x" * 500).__len__(), 240)

    def test_result_title_redacts_urls(self):
        r = BP._make_result(True, [], {}, "Watch https://share.example.com/x?token=SECRET_TITLE now",
                            "https://share.example.com", 1, 5, "OK", "")
        self.assertNotIn("SECRET_TITLE", r["title"])
        self.assertIn("[url]", r["title"])

    def test_slot_limiter(self):
        lim = BP.SlotLimiter(2)
        self.assertEqual(lim.active, 0)
        self.assertTrue(lim.acquire(timeout=0))
        self.assertTrue(lim.acquire(timeout=0))
        self.assertEqual(lim.active, 2)
        self.assertFalse(lim.acquire(timeout=0))
        lim.release()
        self.assertEqual(lim.active, 1)
        self.assertTrue(lim.acquire(timeout=0.2))
        self.assertEqual(lim.active, 2)
        lim.release(); lim.release()
        self.assertEqual(lim.active, 0)

    def test_config_env_and_cli_parsing(self):
        with patch.dict(os.environ, {"BROWSER_PROBE_ALLOW_PRIVATE": "1",
                                     "BROWSER_PROBE_TOKEN": "envtok",
                                     "BROWSER_PROBE_MAX_CONCURRENT": "3"}, clear=False):
            cfg = BP.load_config([])
        self.assertTrue(cfg["allow_private"])
        self.assertEqual(cfg["token"], "envtok")
        self.assertEqual(cfg["max_concurrent"], 3)
        self.assertFalse(cfg["print_health"])
        with patch.object(sys, "argv", ["browser-probe.py", "--print-health", "--port", "18099"]):
            cfg2 = BP.load_config(None)
        self.assertTrue(cfg2["print_health"])
        self.assertEqual(cfg2["port"], 18099)
        cfg3 = BP.load_config(["--max-concurrent", "99"])
        self.assertEqual(cfg3["max_concurrent"], 8)
        with patch.dict(os.environ, {"BROWSER_PROBE_PORT": "abc",
                                     "BROWSER_PROBE_MAX_CONCURRENT": "many"}, clear=False):
            cfg_bad = BP.load_config([])
        self.assertEqual(cfg_bad["port"], 18093)
        self.assertEqual(cfg_bad["max_concurrent"], 2)
        with patch.dict(os.environ, {"BROWSER_PROBE_PORT": "18099"}, clear=False):
            cfg_port = BP.load_config([])
        self.assertEqual(cfg_port["port"], 18099)

    def test_service_busy_when_concurrency_full(self):
        svc = BP.ProbeService({"allow_private": True, "max_concurrent": 1, "token": "", "channel": ""})
        gate = threading.Event()
        started = threading.Event()

        def slow(*a, **k):
            started.set()
            gate.wait(3)
            return BP._make_result(True, [], {}, "t", "http://127.0.0.1/", 1, 1, "OK", "")

        first = {}
        with patch.object(BP, "sniff_page", side_effect=slow):
            t1 = threading.Thread(target=lambda: first.update(v=svc.sniff("http://127.0.0.1:1234/page.html")))
            t1.start()
            self.assertTrue(started.wait(2))
            t0 = time.time()
            second = svc.sniff("http://127.0.0.1:1234/page.html")
            self.assertEqual(second["error_code"], "BUSY")
            self.assertLess(second["elapsed_ms"], 3000)
            gate.set()
            t1.join(5)
        self.assertTrue(first.get("v", {}).get("ok"))
        self.assertEqual(svc.limiter.active, 0)

    def test_health_shape_without_browser(self):
        with patch.object(BP, "_browser_state", return_value=(False, False, "no playwright")):
            svc = BP.ProbeService({"max_concurrent": 2})
            h = svc.health()
        self.assertFalse(h["ok"])
        self.assertFalse(h["playwright"])
        self.assertEqual(h["service"], "tvbox-browser-probe")
        self.assertEqual(h["browser"], "chromium")
        self.assertEqual(h["max_concurrent"], 2)
        self.assertIn("no playwright", h["error"])


@unittest.skipUnless(BROWSER_OK, "Playwright/Chromium 不可用，跳过浏览器嗅探测试")
class BrowserSniffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = MediaSite()

    @classmethod
    def tearDownClass(cls):
        cls.site.close()

    def test_sniff_finds_media_and_video_plays(self):
        res = BP.sniff_page(self.site.url("/page.html"), timeout=15, wait=6, allow_private=True)
        self.assertTrue(res["ok"], res.get("error_code", "") + " " + res.get("error", ""))
        self.assertEqual(res["error_code"], "OK")
        reds = [m["redacted"] for m in res["media"]]
        host_red = "http://127.0.0.1:%d/…" % self.site.port
        self.assertEqual(len(reds), 2)
        self.assertTrue(all(r == host_red for r in reds), reds)
        self.assertTrue(any("/media/index.m3u8" in r for r in self.site.requests), self.site.requests)
        self.assertTrue(any("/clip.mp4" in r for r in self.site.requests), self.site.requests)
        self.assertNotIn("SECRET", json.dumps(reds))
        self.assertNotIn("SECRET", res["best"]["redacted"])
        self.assertNotIn("SECRET", res.get("error", ""))
        self.assertTrue(res["best"])
        self.assertEqual(res["best"]["redacted"], host_red)
        self.assertEqual(res["best"]["kind"], "hls")
        self.assertTrue(res["video"]["found"])
        self.assertGreaterEqual(res["video"]["ready_state"], 2)
        self.assertGreater(res["video"]["current_time"], 0)
        self.assertGreater(res["requests"], 0)
        self.assertGreater(res["elapsed_ms"], 0)
        self.assertEqual(res["title"], "P1 Sniff Test")
        self.assertTrue(res["url"].startswith("http://127.0.0.1:%d/page.html" % self.site.port))

    def test_sniff_no_media(self):
        res = BP.sniff_page(self.site.url("/nomedia.html"), timeout=6, wait=0, allow_private=True)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], "NO_MEDIA")
        self.assertEqual(res["media"], [])
        self.assertIsNone(res["best"])
        self.assertFalse(res["video"]["found"])

    def test_sniff_dom_fallback(self):
        res = BP.sniff_page(self.site.url("/dom.html"), timeout=6, wait=0, allow_private=True)
        self.assertTrue(res["ok"], res.get("error_code", "") + " " + res.get("error", ""))
        reds = [m["redacted"] for m in res["media"]]
        host_red = "http://127.0.0.1:%d/…" % self.site.port
        self.assertTrue(reds and all(r == host_red for r in reds), reds)
        self.assertEqual(res["best"]["kind"], "hls")
        self.assertEqual(res["best"]["redacted"], host_red)
        self.assertNotIn("SECRET", json.dumps(reds))
        self.assertNotIn("SECRET", res["best"]["redacted"])

    def test_route_blocks_redirect_to_private_target(self):
        secret = MediaSite()
        self.addCleanup(secret.close)

        def validator(target):
            if (":%d/" % secret.port) in target:
                return False, "URL_BLOCKED", "test blocked"
            return BP.validate_url(target, allow_private=True)

        target = self.site.url("/redirect.html?to=" + urllib.parse.quote(secret.url("/page.html"), safe=""))
        res = BP.sniff_page(target, timeout=8, wait=1, allow_private=True, url_validator=validator)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], "URL_BLOCKED")
        self.assertEqual(res["media"], [])
        self.assertEqual(secret.requests, [])

    def test_route_blocks_subresource_to_private_target(self):
        secret = MediaSite()
        self.addCleanup(secret.close)

        def validator(target):
            if (":%d/" % secret.port) in target:
                return False, "URL_BLOCKED", "test blocked"
            return BP.validate_url(target, allow_private=True)

        sub = secret.url("/media/index.m3u8?token=SECRET_SUB")
        target = self.site.url("/subresource.html?to=" + urllib.parse.quote(sub, safe=""))
        res = BP.sniff_page(target, timeout=8, wait=2, allow_private=True, url_validator=validator)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], "URL_BLOCKED")
        self.assertEqual(res["media"], [])
        self.assertEqual(secret.requests, [])
        self.assertNotIn("SECRET", json.dumps(res, ensure_ascii=False))

    def test_sniff_timeout(self):
        res = BP.sniff_page(self.site.url("/slow.html"), timeout=2, wait=0, allow_private=True)
        self.assertFalse(res["ok"])
        self.assertIn(res["error_code"], ("NAVIGATION_TIMEOUT", "BROWSER_ERROR"))
        self.assertGreaterEqual(res["elapsed_ms"], 1500)

    def test_sniff_blocks_private_and_invalid(self):
        res = BP.sniff_page(self.site.url("/page.html"), timeout=5, wait=0, allow_private=False)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], "URL_BLOCKED")
        r2 = BP.sniff_page("ftp://example.com/x", allow_private=True)
        self.assertEqual(r2["error_code"], "INVALID_URL")

    def test_http_service_health_token_and_sniff(self):
        cfg = {"host": "127.0.0.1", "port": 0, "token": "tok-123", "allow_private": True,
               "max_concurrent": 2, "channel": ""}
        srv = BP.make_server("127.0.0.1", 0, cfg)
        port = srv.server_address[1]
        base = "http://127.0.0.1:%d" % port
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            st, h = _http("GET", base + "/health")
            self.assertEqual(st, 200)
            self.assertEqual(h["service"], "tvbox-browser-probe")
            self.assertTrue(h["playwright"])
            self.assertEqual(h["version"], BP.VERSION)
            self.assertEqual(h["max_concurrent"], 2)
            st, body = _http("GET", base + "/sniff?url=ftp%3A%2F%2Fexample.com%2Fx")
            self.assertEqual(st, 401)
            st, body = _http("POST", base + "/sniff", {"url": "ftp://example.com/x"}, token="wrong")
            self.assertEqual(st, 401)
            st, body = _http("POST", base + "/sniff", {"url": "ftp://example.com/x"}, token="tok-123")
            self.assertEqual(st, 200)
            self.assertEqual(body["error_code"], "INVALID_URL")
            st, body = _http("POST", base + "/sniff", {"url": "http://169.254.169.254/latest/meta-data"}, token="tok-123")
            self.assertEqual(st, 200)
            self.assertEqual(body["error_code"], "URL_BLOCKED")
            st, body = _http("POST", base + "/sniff", {"url": self.site.url("/page.html"), "timeout": 15, "wait": 6},
                             token="tok-123")
            self.assertEqual(st, 200, body if isinstance(body, dict) else "")
            self.assertTrue(body["ok"], body.get("error_code", ""))
            host_red = "http://127.0.0.1:%d/…" % self.site.port
            self.assertNotIn("SECRET", json.dumps([m["redacted"] for m in body["media"]]))
            self.assertNotIn("SECRET", (body.get("best") or {}).get("redacted", ""))
            self.assertTrue(body["media"] and all(m["redacted"] == host_red for m in body["media"]))
            self.assertEqual((body.get("best") or {}).get("redacted"), host_red)
            st, body = _http("GET", base + "/sniff?url=" + urllib.parse.quote(self.site.url("/page.html"), safe="") +
                             "&timeout=15&wait=6&token=tok-123")
            self.assertEqual(st, 200)
            self.assertTrue(body["ok"])
            self.assertNotIn("SECRET", json.dumps([m["redacted"] for m in body["media"]]))
            req = urllib.request.Request(base + "/sniff", data=b"{not json",
                                         headers={"Content-Type": "application/json", "X-Browser-Probe-Token": "tok-123"},
                                         method="POST")
            try:
                urllib.request.urlopen(req, timeout=10)
                self.fail("malformed JSON should return HTTP 400")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 400)
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                st, body = _http("GET", base + "/sniff?url=" + urllib.parse.quote(self.site.url("/page.html"), safe="") +
                                 "&timeout=15&wait=6&token=tok-123")
            self.assertEqual(st, 200)
            logged = buf.getvalue()
            self.assertNotIn("tok-123", logged)
            self.assertNotIn("token=", logged)
            self.assertNotIn("page.html", logged)
            self.assertIn("/sniff", logged)
            st, body = _http("GET", base + "/nope")
            self.assertEqual(st, 404)
        finally:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass


class HeadlessShellDetectionTests(unittest.TestCase):
    def test_detects_headless_shell_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            shell = Path(tmp) / "chromium_headless_shell-1260" / "chrome-linux" / "headless_shell"
            shell.parent.mkdir(parents=True)
            shell.write_text("#!/bin/sh\n", encoding="utf-8")
            with patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": tmp}):
                self.assertTrue(BP._headless_shell_installed())
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": tmp}):
                self.assertFalse(BP._headless_shell_installed())

    def test_health_accepts_headless_shell_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            shell = Path(tmp) / "chromium_headless_shell-1260" / "chrome-linux" / "headless_shell"
            shell.parent.mkdir(parents=True)
            shell.write_text("#!/bin/sh\n", encoding="utf-8")
            # CI does not install the playwright Python package; simulate it so
            # this test exercises only the headless-shell fallback logic.
            with patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": tmp}), \
                    patch.object(BP.importlib.util, "find_spec", return_value=object()), \
                    patch.object(BP, "_playwright_executable_path", return_value=""), \
                    patch.object(BP, "_system_browser_available", return_value=False), \
                    patch.object(BP, "_HEALTH_CACHE", {"ts": 0, "value": None}):
                value = BP._browser_state({"channel": ""})
        self.assertTrue(value[0])
        self.assertTrue(value[1], value[2])

if __name__ == "__main__":
    unittest.main()

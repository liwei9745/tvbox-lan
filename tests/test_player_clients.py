"""Mock FongMi local HTTP API: device discovery and playback verdict safety."""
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
import player_clients


def start_mock(state):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, text, ctype="text/plain; charset=utf-8", code=200):
            b = text.encode("utf-8"); self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            if self.path == "/device":
                return self._send(json.dumps({"uuid":"test-uuid", "name":"Mock FongMi", "ip":"http://192.0.2.5:9978", "type":0, "time":1}))
            if self.path == "/media":
                return self._send(json.dumps(state.get("media", {})))
            if self.path == "/log/info":
                return self._send(json.dumps({"lastPlaybackError": state.get("lastError")}))
            if self.path == "/html-only":
                return self._send("<html><title>Other app</title></html>", "text/html")
            return self._send("not found", code=404)
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            form = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"))
            q = {k: v[0] for k, v in form.items()}
            state.setdefault("actions", []).append(q)
            if self.path == "/action" and q.get("do") == "push":
                url = q.get("url", "")
                if state.get("mode") == "buffer": state["media"] = {"state":6, "url":url, "position":0, "duration":0}
                else: state["media"] = {"state":3, "url":url, "position":4200, "duration":60000}
                return self._send("OK")
            if self.path == "/action" and q.get("do") == "control" and q.get("type") == "stop":
                state["media"] = {}; return self._send("OK")
            return self._send("OK")
    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class PlayerClientTests(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.server = start_mock(self.state)
        self.addCleanup(self.server.server_close); self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]

    def test_probe_includes_uid(self):
        with patch.object(player_clients, "listening_owner", return_value=10114):
            got = player_clients.probe(self.port, timeout=1.0)
        self.assertEqual(got["uid"], 10114)

    def test_scan_verifies_json_device_and_rejects_html_port(self):
        found = player_clients.scan(ports=[self.port], timeout=1.0)
        self.assertEqual(len(found), 1); self.assertEqual(found[0]["port"], self.port)
        self.assertEqual(found[0]["modeName"], "TV")
        self.assertEqual(found[0]["url"], "http://127.0.0.1:%d" % self.port)
        # HTML-only host must not become a candidate.
        html_srv = None
        class Bad(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(b"<html>not FongMi</html>")
        html_srv = ThreadingHTTPServer(("127.0.0.1", 0), Bad)
        threading.Thread(target=html_srv.serve_forever, daemon=True).start(); self.addCleanup(html_srv.server_close); self.addCleanup(html_srv.shutdown)
        self.assertEqual(player_clients.scan(ports=[html_srv.server_address[1]], timeout=0.5), [])

    def test_probe_accepts_ipv6_only_fongmi_listener(self):
        import socket

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                if self.path != "/device":
                    self.send_response(404); self.end_headers(); return
                b = json.dumps({"uuid":"v6-uuid", "name":"Mock IPv6 FongMi", "ip":"http://192.0.2.5:9978", "type":1, "time":1}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        class V6Server(ThreadingHTTPServer):
            address_family = socket.AF_INET6

        srv = V6Server(("::1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        with patch.object(player_clients, "listening_owner", return_value=10114):
            got = player_clients.probe(port, timeout=1.0)
        self.assertIsNotNone(got, "IPv6-only OK影视 /device was not detected")
        self.assertEqual(got["port"], port); self.assertEqual(got["name"], "Mock IPv6 FongMi")
        self.assertEqual(got["modeName"], "手机")


    def test_proc_listener_uids_parser(self):
        txt = ("  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
               "   0: 00000000:26FA 00000000:0000 0A 00000000:00000000 00:00000000 00000000 10093        0 1 1 0\n"
               "   1: 00000000:270E 00000000:0000 0A 00000000:00000000 00:00000000 00000000 10114        0 2 1 0\n"
               "   2: 00000000:2710 00000000:0000 01 00000000:00000000 00:00000000 00000000 10114        0 3 1 0\n")
        m = player_clients._proc_listener_uids(txt)
        self.assertEqual(m.get(9978), 10093); self.assertEqual(m.get(9998), 10114); self.assertNotIn(10000, m)

    def test_start_delay_waits_before_push(self):
        import time
        t0 = time.monotonic()
        r = player_clients.test_playback(self.port, "https://example.com/v.mp4", timeout=1.5, poll=0.05, start_delay=0.15)
        self.assertTrue(r["ok"]); self.assertGreaterEqual(time.monotonic() - t0, 0.15)

    def test_push_polls_media_then_stops(self):
        r = player_clients.test_playback(self.port, "https://example.com/video.m3u8", timeout=1.5, poll=0.05)
        self.assertTrue(r["ok"]); self.assertEqual(r["verdict"], "passed")
        self.assertEqual(r["media"]["url"], "https://example.com/video.m3u8")
        acts = self.state["actions"]
        self.assertTrue(any(a.get("do") == "push" and a.get("url") == "https://example.com/video.m3u8" for a in acts))
        self.assertTrue(any(a.get("do") == "control" and a.get("type") == "stop" for a in acts))

    def test_busy_refuses_without_pushing_and_allow_interrupt_works(self):
        state = self.state
        state["media"] = {"state":3, "url":"https://other.example/playing.mp4", "position":100, "duration":1000}
        r = player_clients.test_playback(self.port, "https://example.com/v.mp4", timeout=0.5, poll=0.05)
        self.assertEqual(r["verdict"], "busy"); self.assertNotIn("push", [a.get("do") for a in state.get("actions", [])])
        r = player_clients.test_playback(self.port, "https://example.com/v.mp4", timeout=1.0, poll=0.05, allow_interrupt=True)
        self.assertTrue(r["ok"]); self.assertTrue(any(a.get("do") == "push" for a in state["actions"]))

    def test_ended_state_with_old_url_is_not_busy(self):
        self.state["media"] = {"state":1, "url":"https://old.example/ended.mp4", "position":5000, "duration":5000}
        r = player_clients.test_playback(self.port, "https://example.com/new.mp4", timeout=1.0, poll=0.05)
        self.assertTrue(r["ok"]); self.assertEqual(r["verdict"], "passed")
        self.assertTrue(any(a.get("url") == "https://example.com/new.mp4" for a in self.state["actions"]))

    def test_timeout_reads_last_playback_error(self):
        self.state["mode"] = "buffer"; self.state["lastError"] = "decoder failed: no video track"
        r = player_clients.test_playback(self.port, "https://example.com/bad.mp4", timeout=0.25, poll=0.05)
        self.assertFalse(r["ok"]); self.assertEqual(r["verdict"], "timeout")
        self.assertIn("decoder failed", r["message"])
        self.assertTrue(any(a.get("do") == "control" and a.get("type") == "stop" for a in self.state["actions"]))

    def test_rejects_non_http_url(self):
        r = player_clients.test_playback(self.port, "file:///sdcard/a.mp4")
        self.assertEqual(r["verdict"], "invalid")

def load_server(d):
    spec = importlib.util.spec_from_file_location("player_clients_api_fixture", ROOT / "admin" / "admin.py")
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=d):
        spec.loader.exec_module(mod)
    return mod


class PlayerClientApiTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_server(self.tmp.name)
        self.h = object.__new__(self.mod.Handler)
        self.h.send_json = lambda body, code=200: (code, body)
        self.h.client_address = ("127.0.0.1", 40000)

    def test_non_loopback_is_rejected(self):
        self.h.client_address = ("192.168.1.9", 40000)
        code, data = self.h.api_player_clients("scan", {})
        self.assertEqual(code, 403); self.assertFalse(data["ok"])

    def test_scan_test_validation_and_flags(self):
        with patch.object(player_clients, "scan", return_value=[{"port":9978}]):
            code, data = self.h.api_player_clients("scan", {})
        self.assertEqual(code, 200); self.assertEqual(data["clients"][0]["port"], 9978)
        code, data = self.h.api_player_clients("test", {"port":9999, "url":"https://x"})
        self.assertEqual(code, 400)
        with patch.object(player_clients, "probe", return_value=None):
            code, data = self.h.api_player_clients("test", {"port":9978, "url":"https://x/video.mp4"})
        self.assertEqual(code, 404)
        with patch.object(player_clients, "probe", return_value={"port":9978}), patch.object(player_clients, "test_playback", return_value={"ok":True,"verdict":"passed","message":"ok","elapsedMs":10}) as tp:
            code, data = self.h.api_player_clients("test", {"port":9978, "url":"https://x/video.mp4", "allowInterrupt":True, "timeout":100, "handoffDelayMs":1500})
        self.assertEqual(code, 200); self.assertTrue(data["ok"])
        self.assertEqual(tp.call_args.kwargs["allow_interrupt"], True)
        self.assertEqual(tp.call_args.kwargs["timeout"], 30.0)
        self.assertEqual(tp.call_args.kwargs["start_delay"], 1.5)

    def test_bind_persist_online_and_unbind(self):
        c={"port":9981,"uuid":"u-abc","name":"FongMi TV","type":0,"modeName":"TV","ip":"192.168.1.5"}
        with patch.object(player_clients,"probe",return_value=c):
            code,data=self.h.api_player_clients("bind", {"port":9981,"uuid":"u-abc","packageName":"com.fongmi.android.tv","autoWake":True})
        self.assertEqual(code,200); self.assertTrue(data["ok"]); self.assertEqual(data["saved"]["uuid"],"u-abc")
        saved=self.mod.player_clients.load_binding(self.mod.PLAYER_CLIENT_FILE)
        self.assertEqual(saved["port"],9981); self.assertEqual(saved["packageName"],"com.fongmi.android.tv"); self.assertTrue(saved["autoWake"])
        with patch.object(player_clients,"scan",return_value=[c]):
            code,data=self.h.api_player_clients("scan", {})
        self.assertEqual(code,200); self.assertTrue(data["saved"]["online"]); self.assertEqual(data["clients"][0]["uuid"],"u-abc")
        code,data=self.h.api_player_clients("autowake", {"autoWake":False})
        self.assertEqual(code,200); self.assertFalse(data["saved"]["autoWake"])
        self.assertFalse(self.mod.player_clients.load_binding(self.mod.PLAYER_CLIENT_FILE)["autoWake"])
        code,data=self.h.api_player_clients("unbind", {})
        self.assertEqual(code,200); self.assertIsNone(self.mod.player_clients.load_binding(self.mod.PLAYER_CLIENT_FILE))

    def test_bind_rejects_offline_and_changed_uuid(self):
        with patch.object(player_clients,"probe",return_value=None):
            code,data=self.h.api_player_clients("bind", {"port":9981,"uuid":"old"})
        self.assertEqual(code,404)
        with patch.object(player_clients,"probe",return_value={"port":9981,"uuid":"new-uuid"}):
            code,data=self.h.api_player_clients("bind", {"port":9981,"uuid":"old"})
        self.assertEqual(code,409)


if __name__ == "__main__": unittest.main()

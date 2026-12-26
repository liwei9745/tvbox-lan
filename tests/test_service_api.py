"""Offline regression for service status, preferences, sync and Docker gates."""
import builtins, importlib.util, json, os, sys, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))

def load_server(d):
    path = ROOT / "admin" / "admin.py"
    spec = importlib.util.spec_from_file_location("service_api_fixture", path)
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=d): spec.loader.exec_module(mod)
    return mod

class ServiceAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_server(self.tmp.name)
        self.mod.ensure_dirs()
        self.CFG = Path(self.mod.CFG); self.CFG.write_text(json.dumps({"sites":[],"lives":[]}))
        self.handler = object.__new__(self.mod.Handler)
        self.handler.send_json = lambda body, code=200: (code, body)

    def test_status_reports_runtime_health_and_policy(self):
        self.mod.service_state.mark_started("start")
        code, result = self.handler.api_service_status()
        self.assertEqual(code, 200)
        self.assertTrue(result["ok"]); self.assertIn("health", result); self.assertIn("actions", result)

    def test_preferences_reject_bad_limits_and_persist(self):
        code, result = self.handler.api_service_preferences({"max_retries": 10})
        self.assertEqual(code, 400)
        # The service policy resolves ROOT at call time, not when admin.py is imported.
        with patch.dict(os.environ, ROOT=self.tmp.name):
            code, result = self.handler.api_service_preferences({"auto_recover": False, "max_retries": 2})
        self.assertEqual(code, 200); self.assertEqual(result["max_retries"], 2)
        saved = json.loads(Path(self.tmp.name, "data", "service.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["max_retries"], 2)

    def test_docker_requires_opt_in(self):
        with patch.dict(os.environ, TVBOX_DOCKER_CONTROL="0"):
            code, result = self.handler.api_service_docker({"action":"restart"})
            self.assertEqual(code, 403)

    def test_sync_preview_marks_conflict_without_writing(self):
        from unittest.mock import patch
        with patch.object(self.mod.service_sync, "pull_backup", return_value=(b"zip", {"manifest":{"files":[{"path":"data/sites.json","sha256":"0"*64}]}, "scope":"settings"})):
            code, result = self.handler.api_sync_check({"url":"https://nas.invalid"})
        self.assertEqual(code, 200)
        self.assertTrue(result["compare"]["conflict"])
    def test_sync_apply_requires_confirm(self):
        code, result = self.handler.api_sync_apply({"url":"https://nas.invalid"})
        self.assertEqual(code, 400)
    def test_sync_apply_blocks_conflict_without_force(self):
        from unittest.mock import patch
        with patch.object(self.mod.service_sync, "pull_backup", return_value=(b"zip", {"manifest":{"files":[{"path":"data/sites.json","sha256":"0"*64}]}})):
            code, result = self.handler.api_sync_apply({"url":"https://nas.invalid", "confirm":True, "hash":self.mod.service_sync.fingerprint(b"zip")})
        self.assertEqual(code, 409)
        self.assertTrue(result["compare"]["conflict"])
    def test_sync_peer_removes_userinfo_before_network(self):
        self.assertEqual(self.mod.service_sync.normalize_peer("https://u:p@nas.invalid/"), "https://nas.invalid")
        code, result = self.handler.api_sync_check({"url": "ftp://nas.invalid"})
        self.assertEqual(code, 400)

    def test_main_retries_failed_bind_then_counts_restart(self):
        class FakeServer:
            def serve_forever(self): pass
            def server_close(self): pass
        self.mod.service_state.clear_uptime_for_tests()
        with patch.object(self.mod, "start_server", side_effect=[OSError("port busy"), FakeServer()]), patch.object(self.mod.time, "sleep") as sleep:
            with patch.object(self.mod.service_policy, "service_settings", return_value={"max_retries": 3, "auto_recover": True}):
                self.mod.main()
        st = self.mod.service_state.status()
        self.assertEqual(st["restarts"], 1)
        self.assertEqual(st["last_failures"], 0)
        sleep.assert_called_once_with(2.0)
        self.assertEqual(json.loads(Path(self.mod.ROOT, "data", "service_state.json").read_text(encoding="utf-8"))["restarts"], 1)
    def test_main_stops_retry_when_auto_recover_disabled(self):
        with patch.object(self.mod, "start_server", side_effect=OSError("port busy")):
            with patch.object(self.mod.service_policy, "service_settings", return_value={"max_retries": 3, "auto_recover": False}):
                with self.assertRaises(OSError):
                    self.mod.main()
        self.assertEqual(self.mod.service_state.status()["last_failures"], 1)

    def test_docker_action_uses_fixed_whitelist_and_returns_detail(self):
        import subprocess
        from types import SimpleNamespace
        with patch.object(self.mod.service_policy, "docker_control_available", return_value=True), patch.object(subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="tvbox-admin running\n", stderr="")) as run:
            code, result = self.handler.api_service_docker({"action":"restart"})
        self.assertEqual(code, 200); self.assertTrue(result["ok"])
        self.assertEqual(run.call_args.args[0], ["docker", "restart", "tvbox-admin", "tvbox-player"])
        self.assertEqual(run.call_args.kwargs["timeout"], 20)
        self.assertIn("tvbox-admin", result["detail"])

    def test_sync_check_apply_against_real_local_http_backup(self):
        import base64
        import json as jsonlib
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        password = "nas-pass"
        expected_auth = "Basic " + base64.b64encode(("admin:" + password).encode()).decode()
        class ZipHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                if not self.path.startswith("/api/backup/zip"): self.send_error(404); return
                if self.headers.get("Authorization") != expected_auth:
                    self.send_response(401); self.send_header("WWW-Authenticate", 'Basic realm="test"'); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Type", "application/zip"); self.send_header("Content-Length", str(len(archive))); self.end_headers(); self.wfile.write(archive)
            def log_message(self, *args): pass
        with tempfile.TemporaryDirectory() as remote:
            Path(remote, "data").mkdir()
            Path(remote, "data", "settings.json").write_text(jsonlib.dumps({"syncTest": True, "lang": "zh-CN"}, ensure_ascii=False), encoding="utf-8")
            archive, _name, manifest = self.mod.portable_backup.build_backup(remote, "0.3.30", "settings")
            self.assertIn("files", manifest)
            server = ThreadingHTTPServer(("127.0.0.1", 0), ZipHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                base = "http://127.0.0.1:%d" % server.server_port
                local = Path(self.mod.ROOT, "data", "settings.json")
                self.assertFalse(local.exists())
                with patch.dict(os.environ, {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}):
                    code, denied = self.handler.api_sync_check({"url": base})
                    self.assertEqual(code, 502); self.assertIn("认证失败", denied["error"])
                    code, preview = self.handler.api_sync_check({"url": base, "password": password})
                    self.assertEqual(code, 200, preview); self.assertTrue(preview["ok"])
                    self.assertIn("data/settings.json", preview["compare"]["new"])
                    self.assertFalse(preview["compare"]["conflict"]); self.assertFalse(local.exists())
                    applied_code, applied = self.handler.api_sync_apply({"url": base, "password": password, "confirm": True, "hash": preview["hash"]})
                    code, wrong = self.handler.api_sync_check({"url": base, "password": password, "scope": "sources"})
                    self.assertEqual(code, 502); self.assertIn("范围", wrong["error"])
                    code, bad = self.handler.api_sync_check({"url": base, "scope": "secrets"})
                    self.assertEqual(code, 400)
                self.assertEqual(applied_code, 200, applied); self.assertTrue(applied["ok"])
                self.assertEqual(local.read_text(encoding="utf-8"), Path(remote, "data", "settings.json").read_text(encoding="utf-8"))
                st = self.mod.service_sync.public_status(self.mod.ROOT)
                self.assertEqual(st["peers"][0]["url"], base)
                self.assertEqual(st["last"]["result"], "ok")
                self.assertNotIn(password, Path(self.mod.ROOT, "data", "sync.json").read_text(encoding="utf-8"))
                self.assertNotIn(password, jsonlib.dumps(st))
            finally:
                server.shutdown(); server.server_close(); thread.join(5)

    def test_main_retries_when_server_loop_dies(self):
        class FakeServer:
            def __init__(self, fail): self.fail = fail; self.closed = False
            def serve_forever(self):
                if self.fail: raise RuntimeError("loop died")
            def server_close(self): self.closed = True
        first, second = FakeServer(True), FakeServer(False)
        self.mod.service_state.clear_uptime_for_tests()
        with patch.object(self.mod, "start_server", side_effect=[first, second]), patch.object(self.mod.time, "sleep") as sleep:
            with patch.object(self.mod.service_policy, "service_settings", return_value={"max_retries": 3, "auto_recover": True}):
                self.mod.main()
        st = self.mod.service_state.status()
        self.assertEqual(st["restarts"], 1)
        self.assertEqual(st["last_failures"], 0)
        self.assertTrue(first.closed); self.assertTrue(second.closed)
        sleep.assert_called_once_with(2.0)

    def test_sync_sources_scope_writes_scripts_and_creates_rollback_zip(self):
        import threading, zipfile
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from urllib.parse import urlparse, parse_qs
        local = Path(self.mod.ROOT)
        scripts = local / "www" / "py"
        scripts.mkdir(parents=True, exist_ok=True)
        (scripts / "demo.py").write_text("print('old local')\n", encoding="utf-8")
        old_bytes = (scripts / "demo.py").read_bytes()
        with tempfile.TemporaryDirectory() as remote:
            rd = Path(remote)
            (rd / "data").mkdir(parents=True)
            (rd / "www" / "py").mkdir(parents=True)
            (rd / "data" / "settings.json").write_text('{"remoteSetting": true}\n', encoding="utf-8")
            (rd / "data" / "sites.json").write_text('{"sites":[{"key":"remote"}],"lives":[]}\n', encoding="utf-8")
            (rd / "www" / "py" / "demo.py").write_text("print('remote new')\n", encoding="utf-8")
            def archive(groups):
                return self.mod.portable_backup.build_backup(remote, "0.3.30", groups=groups)[0]
            arcs = {
                "settings": archive(["settings"]),
                "sources": archive(["sites", "scripts", "states"]),
                "settings+sources": archive(["settings", "sites", "scripts", "states"]),
            }
            class ScopeHandler(BaseHTTPRequestHandler):
                def do_GET(self):
                    q = parse_qs(urlparse(self.path).query)
                    if q.get("scope") == ["sources"]: data = arcs["sources"]
                    elif q.get("scope") == ["settings"]: data = arcs["settings"]
                    elif q.get("groups"): data = arcs["settings+sources"]
                    else: self.send_error(400); return
                    self.send_response(200); self.send_header("Content-Type", "application/zip"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
                def log_message(self, *args): pass
            server = ThreadingHTTPServer(("127.0.0.1", 0), ScopeHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                base = "http://127.0.0.1:%d" % server.server_port
                with patch.dict(os.environ, {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}):
                    code, bad = self.handler.api_sync_check({"url": base, "scope": "secrets"})
                    self.assertEqual(code, 400)
                    code, preview = self.handler.api_sync_check({"url": base, "scope": "sources"})
                    self.assertEqual(code, 200, preview); self.assertEqual(preview["scope"], "sources")
                    self.assertEqual(set(preview["preview"]["manifest"]["groups"]), {"sites", "scripts", "states"})
                    self.assertIn("www/py/demo.py", preview["compare"]["changed"])
                    self.assertIn("data/sites.json", preview["compare"]["changed"])
                    self.assertTrue(preview["compare"]["conflict"])
                    self.assertEqual((scripts / "demo.py").read_text(encoding="utf-8"), "print('old local')\n")
                    self.assertFalse((local / "data" / "settings.json").exists())
                    code, blocked = self.handler.api_sync_apply({"url": base, "scope": "sources", "confirm": True, "hash": preview["hash"]})
                    self.assertEqual(code, 409)
                    self.assertEqual((scripts / "demo.py").read_text(encoding="utf-8"), "print('old local')\n")
                    code, applied = self.handler.api_sync_apply({"url": base, "scope": "sources", "confirm": True, "hash": preview["hash"], "force": True})
                    self.assertEqual(code, 200, applied)
                    self.assertTrue(applied["ok"]); self.assertEqual(applied["scope"], "sources")
                    self.assertTrue(applied["preSyncBackup"])
                    self.assertEqual((scripts / "demo.py").read_text(encoding="utf-8"), "print('remote new')\n")
                    self.assertEqual(json.loads((local / "data" / "sites.json").read_text(encoding="utf-8"))["sites"][0]["key"], "remote")
                    self.assertFalse((local / "data" / "settings.json").exists())
                    backup = Path(self.mod.BACKUPS, applied["preSyncBackup"])
                    self.assertTrue(backup.is_file())
                    self.assertEqual(Path(self.mod.service_sync.rollback_backup_path(self.mod.BACKUPS, applied["preSyncBackup"])), backup)
                    self.assertEqual(self.mod.service_sync.rollback_backup_path(self.mod.BACKUPS, "../admin.py"), "")
                    self.assertEqual(self.mod.service_sync.rollback_backup_path(self.mod.BACKUPS, "sync-before-missing.zip"), "")
                    with zipfile.ZipFile(backup) as z:
                        self.assertIn("www/py/demo.py", z.namelist())
                        self.assertEqual(z.read("www/py/demo.py"), old_bytes)
                        self.assertNotIn("data/settings.json", z.namelist())
                    code, both = self.handler.api_sync_check({"url": base, "scope": "settings+sources"})
                    self.assertEqual(code, 200, both)
                    self.assertEqual(set(both["preview"]["manifest"]["groups"]), {"settings", "sites", "scripts", "states"})
                    self.assertIn("data/settings.json", both["compare"]["new"])
            finally:
                server.shutdown(); server.server_close(); thread.join(5)

if __name__ == "__main__": unittest.main()
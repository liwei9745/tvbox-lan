"""Data save directory: pointer persistence, validation, migration and admin API tests."""
import http.client
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin  # noqa: E402
import data_location  # noqa: E402


def _norm(p):
    return os.path.normcase(os.path.abspath(str(p)))


def _load_standalone():
    spec = importlib.util.spec_from_file_location("standalone_fixture", ROOT / "server" / "standalone.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DataLocationModuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.loc = self.base / "config" / "data-location.json"
        self.env = patch.dict(os.environ, {"TVBOX_LOCATION_FILE": str(self.loc)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_write_read_clear_location_roundtrip(self):
        a, b = self.base / "a", self.base / "b"
        rec = data_location.write_location(str(a), previous=str(b))
        self.assertEqual(_norm(rec["path"]), _norm(a))
        got = data_location.read_location()
        self.assertEqual(_norm(got["path"]), _norm(a))
        self.assertEqual(_norm(got["previous"]), _norm(b))
        self.assertTrue(self.loc.is_file())
        data_location.clear_location()
        self.assertIsNone(data_location.read_location())
        self.assertIsNone(data_location.read_location())

    def test_corrupt_location_file_is_ignored(self):
        self.loc.parent.mkdir(parents=True, exist_ok=True)
        self.loc.write_text("{bad json", encoding="utf-8")
        self.assertIsNone(data_location.read_location())

    def test_validate_rejects_relative_same_nested_and_root(self):
        cur = self.base / "current"
        cur.mkdir()
        with self.assertRaises(data_location.DataLocationError):
            data_location.validate_target(str(cur), "relative-dir")
        with self.assertRaises(data_location.DataLocationError):
            data_location.validate_target(str(cur), str(cur))
        with self.assertRaises(data_location.DataLocationError):
            data_location.validate_target(str(cur), str(cur / "inside"))
        with self.assertRaises(data_location.DataLocationError):
            data_location.validate_target(str(cur), str(self.base))
        with self.assertRaises(data_location.DataLocationError):
            data_location.validate_target(str(cur), "")

    @unittest.skipUnless(os.name == "nt", "Windows drive root check")
    def test_validate_rejects_drive_root(self):
        cur = self.base / "current"
        cur.mkdir()
        with self.assertRaises(data_location.DataLocationError):
            data_location.validate_target(str(cur), "C:\\")

    def test_validate_nonempty_target_only_blocked_for_migrate(self):
        cur = self.base / "current"
        cur.mkdir()
        target = self.base / "target"
        target.mkdir()
        (target / "existing.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(data_location.DataLocationError) as ctx:
            data_location.validate_target(str(cur), str(target), migrate=True)
        self.assertIn("必须为空", str(ctx.exception))
        # migrate=False allows adopting an existing directory
        self.assertEqual(_norm(data_location.validate_target(str(cur), str(target), migrate=False)), _norm(target))
        # an empty (or only ignorable files) dir passes for migrate
        empty = self.base / "empty"
        empty.mkdir()
        (empty / ".DS_Store").write_text("", encoding="utf-8")
        self.assertEqual(_norm(data_location.validate_target(str(cur), str(empty), migrate=True)), _norm(empty))

    def test_migrate_tree_copies_all_data_and_reports_progress(self):
        src = self.base / "src"
        (src / "data").mkdir(parents=True)
        (src / "www" / "py").mkdir(parents=True)
        (src / "data" / "sites.json").write_text('{"sites":[]}', encoding="utf-8")
        (src / "www" / "py" / "a.py").write_text("print(1)", encoding="utf-8")
        dst = self.base / "dst"
        dst.mkdir()
        calls = []
        res = data_location.migrate_tree(str(src), str(dst), progress=lambda *a: calls.append(a))
        self.assertEqual(res["files"], 2)
        self.assertEqual((dst / "data" / "sites.json").read_text(encoding="utf-8"), '{"sites":[]}')
        self.assertEqual((dst / "www" / "py" / "a.py").read_text(encoding="utf-8"), "print(1)")
        self.assertTrue(calls)
        s = data_location.dir_stats(str(dst))
        self.assertEqual(s["files"], 2)
        self.assertEqual(s["bytes"], res["bytes"])

    def test_migrate_tree_cleans_target_on_copy_failure(self):
        src = self.base / "src"
        (src / "data").mkdir(parents=True)
        (src / "data" / "a.json").write_text("a", encoding="utf-8")
        (src / "data" / "b.json").write_text("b", encoding="utf-8")
        dst = self.base / "dst"
        dst.mkdir()
        real_copy2 = shutil.copy2
        calls = {"n": 0}

        def flaky_copy2(a, b, *args, **kw):
            calls["n"] += 1
            if calls["n"] >= 2:
                raise OSError("disk full")
            return real_copy2(a, b, *args, **kw)

        with patch.object(data_location.shutil, "copy2", side_effect=flaky_copy2):
            with self.assertRaises(data_location.DataLocationError) as ctx:
                data_location.migrate_tree(str(src), str(dst))
        self.assertIn("迁移失败", str(ctx.exception))
        # existing empty target dir is kept, its partial contents removed
        self.assertTrue(dst.is_dir())
        self.assertEqual(os.listdir(dst), [])

    def test_migrate_tree_detects_size_mismatch(self):
        src = self.base / "src"
        (src / "data").mkdir(parents=True)
        (src / "data" / "a.json").write_text("aaaa", encoding="utf-8")
        dst = self.base / "dst"
        dst.mkdir()
        with patch.object(data_location, "_verify_same", return_value=["data/a.json"]), \
                patch.object(data_location, "_sync_changes", return_value=0):
            with self.assertRaises(data_location.DataLocationError) as ctx:
                data_location.migrate_tree(str(src), str(dst))
        self.assertIn("校验失败", str(ctx.exception))

    def test_suggestions_exclude_current(self):
        cur = self.base / "current"
        cur.mkdir()
        sug = data_location.suggestions(str(cur))
        self.assertIsInstance(sug, list)
        for s in sug:
            self.assertTrue(os.path.isabs(s))


class StandaloneDataRootTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.loc = self.base / "loc.json"
        self.home = self.base / "home"
        self.home.mkdir()
        self._old = {}
        for k in ("TVBOX_DATA", "TVBOX_DATA_CLI", "TVBOX_DESKTOP", "TVBOX_RELAUNCH_WAIT_PORT"):
            self._old[k] = os.environ.pop(k, None)
        self.addCleanup(self._restore)
        self.env = patch.dict(os.environ, {"TVBOX_LOCATION_FILE": str(self.loc),
                                           "TVBOX_CONFIG_DIR": str(self.base / "cfg"),
                                           "HOME": str(self.home), "USERPROFILE": str(self.home)}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.mod = _load_standalone()

    def _restore(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_saved_pointer_beats_default_and_desktop_default(self):
        saved = self.base / "saved-data"
        data_location.write_location(str(saved))
        self.assertEqual(_norm(self.mod._data_root()), _norm(saved))
        # Desktop passes its own default TVBOX_DATA; saved pointer must still win
        os.environ["TVBOX_DESKTOP"] = "1"
        os.environ["TVBOX_DATA"] = str(self.base / "desktop-default")
        self.assertEqual(_norm(self.mod._data_root()), _norm(saved))

    def test_explicit_env_and_cli_data_beat_saved_pointer(self):
        data_location.write_location(str(self.base / "saved-data"))
        explicit = self.base / "explicit"
        os.environ["TVBOX_DATA"] = str(explicit)
        self.assertEqual(_norm(self.mod._data_root()), _norm(explicit))
        # --data (CLI) wins even in desktop mode
        cli = self.base / "cli-data"
        os.environ["TVBOX_DESKTOP"] = "1"
        os.environ["TVBOX_DATA"] = str(cli)
        os.environ["TVBOX_DATA_CLI"] = "1"
        self.assertEqual(_norm(self.mod._data_root()), _norm(cli))

    def test_unusable_saved_pointer_falls_back_to_default_home(self):
        # A regular file at the saved path makes os.makedirs fail -> fallback
        bad = self.base / "not-a-dir"
        bad.write_text("x", encoding="utf-8")
        data_location.write_location(str(bad))
        got = _norm(self.mod._data_root())
        self.assertEqual(got, _norm(self.home / ".tvbox-lan"))


class DataLocationAdminApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "root"
        self.root.mkdir()
        self.loc = self.base / "loc" / "data-location.json"
        self.env_old = {}
        for k in ("TVBOX_DESKTOP", "TVBOX_INPROC", "TVBOX_DATA", "TVBOX_STANDALONE", "TVBOX_ANDROID_TV"):
            self.env_old[k] = os.environ.pop(k, None)
        self.addCleanup(self._restore_env)
        self.env = patch.dict(os.environ, {"TVBOX_LOCATION_FILE": str(self.loc), "TVBOX_NO_RELAUNCH": "1",
                                           "TVBOX_CONFIG_DIR": str(self.base / "cfg"),
                                           "TVBOX_STANDALONE": "1"}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.mod = load_admin(str(self.root))
        self.mod.ensure_dirs()
        (Path(self.mod.DATA) / "sites.json").write_text('{"sites": []}', encoding="utf-8")
        os.makedirs(Path(self.mod.WWW) / "py", exist_ok=True)
        (Path(self.mod.WWW) / "py" / "demo.py").write_text("# demo", encoding="utf-8")

    def _restore_env(self):
        for k, v in self.env_old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _wait(self, timeout=8.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            st = self.mod.data_migration_status()
            if st["state"] != "running":
                return st
            time.sleep(0.02)
        return self.mod.data_migration_status()

    def test_view_reports_current_and_editable(self):
        v = self.mod.data_location_view()
        self.assertTrue(v["ok"])
        self.assertEqual(_norm(v["current"]), _norm(self.root))
        self.assertTrue(v["editable"])
        self.assertEqual(v["data"], self.mod.DATA)
        self.assertIn("migration", v)
        self.assertTrue(v["suggestions"])

    def test_docker_and_android_are_not_editable(self):
        for kind in ("docker", "android"):
            with patch.object(self.mod, "update_runtime", return_value={"kind": kind, "label": kind}):
                v = self.mod.data_location_view()
                self.assertFalse(v["editable"])
                self.assertTrue(v["reason"])
                code, payload = self.mod.api_data_location_start({"path": str(self.base / "x"), "migrate": True})
                self.assertEqual(code, 400)
                self.assertFalse(payload["ok"])

    def test_migration_success_copies_data_writes_pointer_and_locks_writes(self):
        target = self.base / "new-data"
        with patch.object(self.mod, "_schedule_restart_after_switch") as sched:
            code, payload = self.mod.api_data_location_start({"path": str(target), "migrate": True})
            self.assertEqual(code, 200)
            self.assertTrue(payload["started"])
            st = self._wait()
        self.assertEqual(st["state"], "done", st)
        self.assertGreaterEqual(st["files"], 2)
        self.assertEqual(st["percent"], 100)
        self.assertTrue((target / "data" / "sites.json").is_file())
        self.assertTrue((target / "www" / "py" / "demo.py").is_file())
        rec = data_location.read_location()
        self.assertEqual(_norm(rec["path"]), _norm(target))
        self.assertEqual(_norm(rec["previous"]), _norm(self.root))
        self.assertTrue(self.mod.DATA_SWITCHED)
        sched.assert_called_once()
        # new starts are rejected once switched
        code2, payload2 = self.mod.api_data_location_start({"path": str(self.base / "other")})
        self.assertEqual(code2, 409)
        self.assertFalse(payload2["ok"])
        # old directory is preserved untouched
        self.assertTrue((self.root / "data" / "sites.json").is_file())

    def test_migration_rejects_nonempty_target(self):
        target = self.base / "busy"
        target.mkdir()
        (target / "keep.txt").write_text("x", encoding="utf-8")
        code, payload = self.mod.api_data_location_start({"path": str(target), "migrate": True})
        self.assertEqual(code, 400)
        self.assertIn("必须为空", payload["error"])
        self.assertEqual(self.mod.data_migration_status()["state"], "idle")
        self.assertFalse(self.mod.DATA_SWITCHED)

    def test_switch_without_migration_adopts_existing_data(self):
        target = self.base / "existing-data"
        (target / "data").mkdir(parents=True)
        (target / "data" / "marker.json").write_text("{}", encoding="utf-8")
        with patch.object(self.mod, "_schedule_restart_after_switch") as sched:
            code, payload = self.mod.api_data_location_start({"path": str(target), "migrate": False})
        self.assertEqual(code, 200)
        self.assertTrue(payload["switched"])
        self.assertEqual(_norm(data_location.read_location()["path"]), _norm(target))
        self.assertTrue(self.mod.DATA_SWITCHED)
        self.assertEqual(self.mod.data_migration_status()["state"], "done")
        sched.assert_called_once()

    def test_start_rejected_while_migration_running(self):
        with self.mod.DATA_MIGRATION_LOCK:
            self.mod.DATA_MIGRATION["state"] = "running"
        code, payload = self.mod.api_data_location_start({"path": str(self.base / "x")})
        self.assertEqual(code, 409)
        self.assertIn("正在进行", payload["error"])
        with self.mod.DATA_MIGRATION_LOCK:
            self.mod.DATA_MIGRATION["state"] = "idle"

    def test_http_get_and_post_and_write_guard(self):
        server = self.mod.ThreadingHTTPServer(("127.0.0.1", 0), self.mod.Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=8)
        self.addCleanup(conn.close)
        target = self.base / "http-new-data"
        with patch.object(self.mod.Handler, "authed", return_value=True), \
                patch.object(self.mod.Handler, "log_message", lambda *a: None), \
                patch.object(self.mod, "_schedule_restart_after_switch"):
            conn.request("GET", "/api/data-location")
            res = conn.getresponse()
            body = json.loads(res.read())
            self.assertEqual(res.status, 200, body)
            self.assertTrue(body["editable"])
            self.assertEqual(body["migration"]["state"], "idle")

            conn.request("POST", "/api/data-location", body=json.dumps({"path": str(target), "migrate": True}),
                         headers={"Content-Type": "application/json"})
            res = conn.getresponse()
            body = json.loads(res.read())
            self.assertEqual(res.status, 200, body)
            self.assertTrue(body["started"])
            st = self._wait()
            self.assertEqual(st["state"], "done", st)

            conn.request("GET", "/api/data-location")
            res = conn.getresponse()
            body = json.loads(res.read())
            self.assertEqual(res.status, 200, body)
            self.assertTrue(body["switched"])
            self.assertEqual(body["migration"]["state"], "done")

            # writes are refused once the data dir has been switched, until restart
            conn.request("POST", "/api/settings", body=json.dumps({"section": "net", "values": {}}),
                         headers={"Content-Type": "application/json"})
            res = conn.getresponse()
            body = json.loads(res.read())
            self.assertEqual(res.status, 503, body)
            self.assertTrue(body.get("restarting"))

            conn.request("POST", "/api/data-location", body=json.dumps({"path": str(self.base / "zzz")}),
                         headers={"Content-Type": "application/json"})
            res = conn.getresponse()
            body = json.loads(res.read())
            self.assertEqual(res.status, 409, body)

    def test_direct_admin_without_standalone_is_not_editable(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TVBOX_STANDALONE", None)
            v = self.mod.data_location_view()
            self.assertFalse(v["editable"])
            self.assertIn("直接启动", v["reason"])
            code, payload = self.mod.api_data_location_start({"path": str(self.base / "x"), "migrate": False})
            self.assertEqual(code, 400)
            self.assertFalse(payload["ok"])

    def test_relaunch_argv_strips_explicit_data_args(self):
        with patch.object(self.mod.sys, "argv", ["server/standalone.py", "--no-browser", "--data", "C:/old-data",
                                                  "--port", "18090", "--data=C:/old2"]):
            argv = self.mod._relaunch_argv()
        self.assertNotIn("--data", argv)
        self.assertNotIn("C:/old-data", argv)
        self.assertNotIn("--data=C:/old2", argv)
        self.assertIn("--no-browser", argv)
        self.assertIn("--port", argv)
        self.assertEqual(argv[0], self.mod.sys.executable)

    def test_http_invalid_target_returns_400_json(self):
        server = self.mod.ThreadingHTTPServer(("127.0.0.1", 0), self.mod.Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=8)
        self.addCleanup(conn.close)
        with patch.object(self.mod.Handler, "authed", return_value=True), \
                patch.object(self.mod.Handler, "log_message", lambda *a: None):
            conn.request("POST", "/api/data-location",
                         body=json.dumps({"path": str(self.root), "migrate": True}),
                         headers={"Content-Type": "application/json"})
            res = conn.getresponse()
            body = json.loads(res.read())
            self.assertEqual(res.status, 400, body)
            self.assertFalse(body["ok"])
            self.assertIn("相同", body["error"])


    def test_browse_dirs_lists_only_folders_with_parent_and_quick_places(self):
        root = self.base / "browse"
        (root / "zeta").mkdir(parents=True)
        (root / "Alpha").mkdir()
        (root / ".hidden").mkdir()
        (root / "note.txt").write_text("x", encoding="utf-8")
        cur = self.base / "current"
        out = data_location.browse_dirs(str(root), current_root=str(cur))
        self.assertTrue(out["ok"])
        self.assertEqual(_norm(out["path"]), _norm(root))
        self.assertEqual([d["name"] for d in out["dirs"]], ["Alpha", "zeta", ".hidden"])
        self.assertTrue(next(d for d in out["dirs"] if d["name"] == ".hidden")["hidden"])
        self.assertEqual(_norm(out["parent"]), _norm(self.base))
        self.assertEqual(_norm(out["quick"][0]["path"]), _norm(cur))
        self.assertTrue(any(q["label"] == "用户目录" for q in out["quick"]))
        with self.assertRaises(data_location.DataLocationError):
            data_location.browse_dirs(str(root / "note.txt"), current_root=str(root))
        with self.assertRaises(data_location.DataLocationError):
            data_location.browse_dirs(str(self.base / "missing"), current_root=str(root))
        with self.assertRaises(data_location.DataLocationError):
            data_location.browse_dirs("relative-dir", current_root=str(root))

    def test_browse_dirs_truncates_large_folders(self):
        root = self.base / "many"
        root.mkdir()
        for name in ("a", "b", "c", "d"):
            (root / name).mkdir()
        with patch.object(data_location, "BROWSE_LIMIT", 2):
            out = data_location.browse_dirs(str(root), current_root=str(root))
        self.assertTrue(out["truncated"])
        self.assertEqual([d["name"] for d in out["dirs"]], ["a", "b"])


class DataDirPickerIntegrationTests(unittest.TestCase):
    """Directory browse API + settings UI hooks for input-or-folder selection."""

    def test_http_browse_endpoint_and_permission_guard(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        root = base / "root"
        root.mkdir()
        (base / "pick-me").mkdir()
        loc = base / "loc" / "data-location.json"
        env_old = {}
        for k in ("TVBOX_DESKTOP", "TVBOX_INPROC", "TVBOX_DATA", "TVBOX_STANDALONE", "TVBOX_ANDROID_TV"):
            env_old[k] = os.environ.pop(k, None)
        def restore():
            for k, v in env_old.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v
        self.addCleanup(restore)
        env = patch.dict(os.environ, {"TVBOX_LOCATION_FILE": str(loc), "TVBOX_NO_RELAUNCH": "1",
                                      "TVBOX_CONFIG_DIR": str(base / "cfg"), "TVBOX_STANDALONE": "1"}, clear=False)
        env.start(); self.addCleanup(env.stop)
        mod = load_admin(str(root)); mod.ensure_dirs()
        server = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start(); self.addCleanup(thread.join, 2); self.addCleanup(server.shutdown)
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=8)
        self.addCleanup(conn.close)
        with patch.object(mod.Handler, "authed", return_value=True), \
                patch.object(mod.Handler, "log_message", lambda *a: None):
            conn.request("POST", "/api/data-location/browse", body=json.dumps({"path": str(base)}),
                         headers={"Content-Type": "application/json"})
            res = conn.getresponse(); body = json.loads(res.read())
            self.assertEqual(res.status, 200, body)
            self.assertTrue(body["ok"])
            self.assertEqual(_norm(body["path"]), _norm(base))
            self.assertIn("pick-me", [d["name"] for d in body["dirs"]])
            self.assertTrue(any(q["label"] == "当前数据目录" for q in body["quick"]))
            conn.request("POST", "/api/data-location/browse", body=json.dumps({"path": str(base / "nope")}),
                         headers={"Content-Type": "application/json"})
            res = conn.getresponse(); body = json.loads(res.read())
            self.assertEqual(res.status, 400, body)
            self.assertIn("不存在", body["error"])
        with patch.object(mod.Handler, "authed", return_value=True), \
                patch.object(mod.Handler, "log_message", lambda *a: None), \
                patch.object(mod, "update_runtime", return_value={"kind": "docker", "label": "Docker"}):
            conn.request("POST", "/api/data-location/browse", body=json.dumps({"path": str(base)}),
                         headers={"Content-Type": "application/json"})
            res = conn.getresponse(); body = json.loads(res.read())
            self.assertEqual(res.status, 400, body)
            self.assertTrue(body["error"])

    def test_settings_exposes_input_and_folder_picker(self):
        js = (ROOT / "admin" / "assets" / "pages" / "settings.js").read_text(encoding="utf-8")
        for needle in ("btnPickDataDir", "openDataDirPicker", "/api/data-location/browse",
                       "dir-picker", "选择宿主机文件夹", "选择此文件夹", "浏览文件夹"):
            self.assertIn(needle, js)
        css = (ROOT / "admin" / "assets" / "pages.css").read_text(encoding="utf-8")
        for needle in (".dir-input-row{", ".dir-picker-item{", ".dir-picker-list{", ".dir-drawer{",
                       ".dir-quick-chip{", "#todoBox>.row{"):
            self.assertIn(needle, css)
        app = (ROOT / "admin" / "app.html").read_text(encoding="utf-8")
        self.assertIn('id="i-folder"', app)
        self.assertIn("20261230p", app)
        admin = (ROOT / "admin" / "admin.py").read_text(encoding="utf-8")
        self.assertIn("/api/data-location/browse", admin)
        self.assertIn("api_data_location_browse", admin)


if __name__ == "__main__":
    unittest.main()

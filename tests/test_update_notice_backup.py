# -*- coding: utf-8 -*-
"""更新提醒缓存、更新前自动备份与下载前备份的端到端单元测试。"""
import hashlib
import http.client
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote, urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))


def load_server(d):
    path = ROOT / "admin" / "admin.py"
    spec = importlib.util.spec_from_file_location("update_notice_backup_fixture", path)
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=d):
        spec.loader.exec_module(mod)
    return mod


class Reply(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.status = status
        self.headers = headers or {}


ASSET = "TVBox-LAN-9.9.9-server-linux-x64.zip"
PAYLOAD = b"PK\x03\x04" + bytes(range(256)) * 64
SHA = hashlib.sha256(PAYLOAD).hexdigest()


class UpdateNoticeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mod = load_server(self.tmp.name)

    def test_notice_is_cached_and_previous_state_survives_network_error(self):
        latest = {"ok": True, "version": "9.9.9", "tag": "v9.9.9", "source": "fixture"}
        with patch.object(self.mod, "_up_latest", return_value=latest) as fetch:
            first = self.mod.refresh_update_notice(force=True)
            self.assertTrue(first["hasUpdate"])
            self.assertEqual(first["latest"], "9.9.9")
            second = self.mod.refresh_update_notice(force=False)
            self.assertEqual(second["latest"], "9.9.9")
            self.assertEqual(fetch.call_count, 1)
        with patch.object(self.mod, "_up_latest", return_value={"ok": False, "error": "offline"}):
            third = self.mod.refresh_update_notice(force=True)
        self.assertTrue(third["hasUpdate"], "上次已发现的新版本不应因一次网络失败被清除")
        self.assertEqual(third["latest"], "9.9.9")
        self.assertTrue(third["stale"])
        self.assertIn("offline", third["error"])

    def test_notice_view_reports_pending_until_first_check(self):
        with patch.dict(os.environ, TVBOX_UPDATE_CHECK="1"):
            view = self.mod.update_notice_view()
            self.assertTrue(view["pending"])
            self.assertFalse(view["hasUpdate"])
        with patch.dict(os.environ, TVBOX_UPDATE_CHECK="0"):
            self.assertFalse(self.mod.update_notice_view()["pending"])

    def test_notice_async_respects_disable_switch(self):
        self.mod._UPDATE_NOTICE.update({"data": None, "ts": 0.0, "running": False})
        with patch.dict(os.environ, TVBOX_UPDATE_CHECK="0"), \
             patch.object(self.mod.threading, "Thread") as thread:
            self.mod.ensure_update_notice_async()
            thread.assert_not_called()
        with patch.dict(os.environ, TVBOX_UPDATE_CHECK="1"), \
             patch.object(self.mod.threading, "Thread") as thread:
            self.mod.ensure_update_notice_async()
            thread.assert_called_once()


class UpdateBackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mod = load_server(self.tmp.name)
        self.mod.ensure_dirs()
        root = Path(self.tmp.name)
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "www" / "py").mkdir(parents=True, exist_ok=True)
        (root / "data" / "sites.json").write_text(json.dumps({"sites": [{"key": "k", "name": "n"}], "lives": []}), encoding="utf-8")
        (root / "data" / "settings.json").write_text("{}", encoding="utf-8")
        (root / "data" / "creds.json").write_text('{"secret":"do-not-backup"}', encoding="utf-8")
        (root / "www" / "py" / "demo.py").write_text("print('ok')\n", encoding="utf-8")

    def test_update_backup_contains_config_and_scripts_but_no_secrets(self):
        r = self.mod.create_update_backup("9.9.9")
        self.assertTrue(r["ok"], r)
        self.assertRegex(r["name"], r"^pre-update-v%s-to-v9\.9\.9-.+\.zip$" % re.escape(self.mod.RELEASE_VERSION))
        path = Path(self.mod.BACKUPS, r["name"])
        self.assertTrue(path.is_file())
        self.assertEqual(path.stat().st_size, r["size"])
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("data/sites.json", names)
            self.assertIn("data/settings.json", names)
            self.assertIn("www/py/demo.py", names)
            self.assertNotIn("data/creds.json", names)
        self.assertTrue(r["download"].startswith("/api/update/backup/download?name="))

    def test_backup_reuses_recent_same_target_and_retains_last_three(self):
        first = self.mod.create_update_backup("9.9.9")
        second = self.mod.create_update_backup("9.9.9")
        self.assertTrue(second.get("reused"))
        self.assertEqual(second["name"], first["name"])
        names = [first["name"]]
        for _ in range(4):
            time.sleep(0.004)
            r = self.mod.create_update_backup("9.9.9", force=True)
            self.assertTrue(r["ok"] and not r.get("reused"), r)
            names.append(r["name"])
        listed = self.mod.list_update_backups(limit=10)
        self.assertEqual(len(listed), self.mod.PRE_UPDATE_KEEP)
        self.assertEqual(listed[0]["name"], names[-1])
        self.assertTrue(all((Path(self.mod.BACKUPS, x["name"])).is_file() for x in listed))
        self.assertFalse((Path(self.mod.BACKUPS, names[0])).exists())

    def test_backup_download_endpoint_validates_name(self):
        r = self.mod.create_update_backup("9.9.9")
        handler = object.__new__(self.mod.Handler)
        handler.send_file = lambda data, name, ctype="": (name, len(data), ctype)
        handler.send_json = lambda body, code=200: (code, body)
        name, size, ctype = handler.api_update_backup_download("name=" + quote(r["name"]))
        self.assertEqual(name, r["name"])
        self.assertEqual(size, r["size"])
        self.assertEqual(ctype, "application/zip")
        self.assertEqual(handler.api_update_backup_download("name=..%2Fsites.json")[0], 400)
        self.assertEqual(handler.api_update_backup_download("name=pre-update-missing.zip")[0], 404)

    def test_download_endpoint_creates_backup_before_streaming(self):
        release = {"ok": True, "current": self.mod.RELEASE_VERSION, "latest": "9.9.9", "hasUpdate": True,
                   "asset": ASSET, "assetSize": len(PAYLOAD), "assetSha256": SHA,
                   "sources": [{"ok": True, "id": "direct", "url": "https://fixture.invalid/package"}]}
        server = self.mod.ThreadingHTTPServer(("127.0.0.1", 0), self.mod.Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        self.addCleanup(conn.close)
        with patch.object(self.mod, "gh_update_check", return_value=release), \
             patch.object(self.mod, "urlopen", return_value=Reply(PAYLOAD, headers={"Content-Length": str(len(PAYLOAD))})), \
             patch.object(self.mod.Handler, "authed", return_value=True):
            conn.request("GET", "/api/update/download?" + urlencode({"asset": ASSET, "source": "direct"}))
            res = conn.getresponse()
            body = res.read()
        self.assertEqual(res.status, 200, body[:200])
        self.assertEqual(body, PAYLOAD)
        backup = res.getheader("X-TVBox-Update-Backup")
        self.assertRegex(backup or "", r"^pre-update-v%s-to-v9\.9\.9-.+\.zip$" % re.escape(self.mod.RELEASE_VERSION))
        path = Path(self.mod.BACKUPS, backup)
        self.assertTrue(path.is_file())
        with zipfile.ZipFile(path) as z:
            self.assertIn("data/sites.json", z.namelist())


if __name__ == "__main__":
    unittest.main()

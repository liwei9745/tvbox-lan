# -*- coding: utf-8 -*-
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))


def load_admin(tmp):
    spec = importlib.util.spec_from_file_location("unified_import_fixture", ROOT / "admin" / "admin.py")
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=tmp):
        spec.loader.exec_module(mod)
    return mod


class UnifiedImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)

    def detect(self, url, body):
        with patch.object(self.mod, "fetch_url", return_value=body):
            return self.mod.subscribe_detect(url)

    def test_subscribe_detect_classifies_js_md5_js_spider_cms_and_tvbox(self):
        self.assertEqual(self.detect("https://x.test/index.js.md5", b"0" * 32)["format"], "js_md5")
        self.assertEqual(self.detect("https://x.test/spider.js", b"function homeContent(){return {}}")["format"], "js_spider")
        cms = json.dumps({"code": 1, "page": 1, "pagecount": 2, "list": [{"vod_id": 1}]}).encode()
        self.assertEqual(self.detect("https://x.test/api.php/provide/vod", cms)["format"], "cms_api")
        tv = json.dumps({"sites": [{"key": "a", "api": "http://x/a"} ]}).encode()
        self.assertEqual(self.detect("https://x.test/tvbox.json", tv)["format"], "tvbox_json")

    def test_multi_repo_items_include_url_for_auto_follow(self):
        doc = json.dumps({"urls": [{"name": "仓库一", "url": "https://x.test/a.json"}]}).encode()
        out = self.detect("https://x.test/repo.json", doc)
        self.assertEqual(out["format"], "multi_repo")
        self.assertEqual(out["items"][0]["url"], "https://x.test/a.json")

    def test_backup_does_not_use_copystat_metadata_on_android(self):
        cfg = Path(self.tmp.name) / "data" / "sites.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text('{"sites": []}', encoding="utf-8")
        self.mod.CFG = str(cfg)
        self.mod.BACKUPS = str(cfg.parent / "backups")
        src = (ROOT / "admin" / "admin.py").read_text(encoding="utf-8")
        self.assertIn("shutil.copyfile(CFG, dst)", src)
        self.assertNotIn("shutil.copy2(CFG, dst)", src)
        with patch.object(self.mod.shutil, "copystat", side_effect=PermissionError("utime denied")):
            name = self.mod.backup_cfg("unit-test")
        self.assertTrue((cfg.parent / "backups" / name).exists())

    def test_save_cfg_survives_backup_permission_error(self):
        cfg = Path(self.tmp.name) / "data" / "sites.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text('{"sites": []}', encoding="utf-8")
        self.mod.CFG = str(cfg)
        with patch.object(self.mod, "backup_cfg", side_effect=PermissionError("backup denied")):
            self.mod.save_cfg({"sites": [{"key": "x"}], "lives": []}, "unit-test")
        saved = json.loads(cfg.read_text(encoding="utf-8"))
        self.assertTrue(any(x.get("key") == "x" for x in saved.get("sites") or []))

    def test_unified_import_ui_and_auto_dispatch_wired(self):
        js = (ROOT / "admin/assets/pages/import.js").read_text(encoding="utf-8")
        self.assertIn("async function autoImportUrls()", js)
        self.assertIn('api("/api/subscribe"', js)
        self.assertIn('api("/api/import-js"', js)
        self.assertIn('api("/api/import-cms"', js)
        self.assertIn("cms_api", js)
        self.assertIn("自动识别并导入", js)
        self.assertIn("高级：按类型手动导入", js)
        self.assertIn('api("/api/cms-scan"', js)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""Bundled 4K-AV preset import tests; isolated temporary source library, no real network."""
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load_server(data_dir):
    spec = importlib.util.spec_from_file_location("bundled_preset_api_fixture", ROOT / "admin" / "admin.py")
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=data_dir):
        spec.loader.exec_module(mod)
    # The packaged resource lives beside the app code, not in the writable data root.
    mod.ADMIN_DIR = str(ROOT / "admin")
    mod.ensure_dirs()
    return mod

class BundledPresetImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_server(self.tmp.name)
        self.h = object.__new__(self.mod.Handler)
        self.h.headers = {"Host": "192.168.100.131:18090"}
        self.h.send_json = lambda body, code=200: (code, body)
        self.h.client_base = lambda: "http://192.168.100.131:18090"

    def test_xbpq_keeps_jar_and_ext_in_config_and_subscription(self):
        def no_network(*args, **kwargs):
            raise AssertionError("client JAR preset must not download the JAR on the server")
        self.mod.fetch_url = no_network
        code, body = self.h.api_import_preset({"id": "4k-av-xbpq", "origin": "预设接口目录"})
        self.assertEqual(code, 200)
        self.assertEqual([(r["status"], r["key"]) for r in body["results"]], [("imported", "4KAV")])
        cfg = self.mod.load_cfg()
        self.assertEqual(len(cfg["sites"]), 1)
        site = cfg["sites"][0]
        self.assertEqual((site["key"], site["api"], site["type"]), ("4KAV", "csp_XBPQ", 3))
        self.assertEqual(site["jar"], "https://gh-proxy.org/https://raw.githubusercontent.com/jinzhe333/huashijie-share/main/XYQ.jar")
        self.assertEqual(site["ext"]["主页url"], "https://4k-av.com/")
        self.assertEqual(site["ext"]["搜索url"], "https://4k-av.com/s?u={wd}")
        self.assertIn("2026", site["ext"]["分类值"])
        self.assertEqual(site["import_from"], "预设接口目录")
        self.assertIn("imported_at", site)
        # The published TVBox config must keep the fields TVBox/FongMi need to run the remote JAR.
        pub = json.loads(Path(self.mod.PUB).read_text(encoding="utf-8"))
        got = next(x for x in pub["sites"] if x["key"] == "4KAV")
        self.assertEqual(got["jar"], site["jar"])
        self.assertEqual(got["ext"], site["ext"])
        for internal in ("import_from", "import_url", "imported_at", "import_sources"):
            self.assertNotIn(internal, got)
        # Re-importing reports a duplicate and does not append another site.
        code, body = self.h.api_import_preset({"id": "4k-av-xbpq", "origin": "预设接口目录"})
        self.assertEqual(code, 200)
        self.assertEqual([(r["status"], r["key"]) for r in body["results"]], [("duplicate", "4KAV")])
        self.assertEqual(len(self.mod.load_cfg()["sites"]), 1)

    def test_py_uses_bundled_snapshot_offline_and_keeps_original_flags(self):
        py_code = (ROOT / "admin/assets/presets/4kav-jz.py").read_bytes()
        self.assertEqual(hashlib.sha256(py_code).hexdigest(), "8357c42484ed83c0a1c6f18e36c9bf237feb66d9eed997700f78280572f24078")
        def no_network(*args, **kwargs):
            raise AssertionError("bundled Python snapshot must be imported without network access")
        self.mod.fetch_url = no_network
        code, body = self.h.api_import_preset({"id": "4k-av-py", "origin": "预设接口目录"})
        self.assertEqual(code, 200)
        self.assertEqual(len(body["results"]), 1)
        result = body["results"][0]
        self.assertEqual(result["status"], "imported")
        self.assertEqual(result["key"], "py_8357c42484")
        cfg = self.mod.load_cfg()
        self.assertEqual(len(cfg["sites"]), 1)
        site = cfg["sites"][0]
        self.assertEqual(site["key"], result["key"])
        self.assertTrue(site["key"].startswith("py_"))
        self.assertEqual(site["name"], "4K-AV🟥🟨🔽4K HDR | JZ定制PY")
        self.assertRegex(site["api"], r"^\./py/py_[0-9a-f]{10}\.py$")
        self.assertEqual((site["searchable"], site["quickSearch"], site["filterable"]), (1, 1, 0))
        self.assertEqual(site["import_from"], "预设接口目录")
        saved_py = Path(self.mod.PYDIR) / Path(site["api"]).name
        self.assertEqual(saved_py.read_bytes(), py_code)
        pub = json.loads(Path(self.mod.PUB).read_text(encoding="utf-8"))
        got = next(x for x in pub["sites"] if x["key"] == site["key"])
        self.assertEqual(got["api"], site["api"])
        self.assertEqual(got["filterable"], 0)
        code, body = self.h.api_import_preset({"id": "4k-av-py", "origin": "预设接口目录"})
        self.assertEqual(code, 200)
        self.assertEqual(body["results"][0]["status"], "duplicate")
        self.assertEqual(len(self.mod.load_cfg()["sites"]), 1)

    def test_py_download_failure_is_reported_without_changing_sources(self):
        def fail(*args, **kwargs):
            raise OSError("fixture network down")
        self.mod.fetch_url = fail
        with patch.object(self.mod.source_catalog, "load_bundled_snapshot", return_value=None):
            code, body = self.h.api_import_preset({"id": "4k-av-py"})
        self.assertEqual(code, 200)
        self.assertEqual(body["results"][0]["status"], "invalid")
        self.assertIn("下载 py 失败", body["results"][0]["reason"])
        self.assertEqual(self.mod.load_cfg()["sites"], [])

    def test_invalid_snapshot_is_reported_without_network_fallback(self):
        def no_network(*args, **kwargs):
            raise AssertionError("a corrupt snapshot must not trigger a network download")
        self.mod.fetch_url = no_network
        with patch.object(self.mod.source_catalog, "load_bundled_snapshot",
                          side_effect=ValueError("内置脚本快照校验失败")):
            code, body = self.h.api_import_preset({"id": "4k-av-py"})
        self.assertEqual(code, 200)
        self.assertEqual(body["results"][0]["status"], "invalid")
        self.assertIn("内置 PY 快照不可用", body["results"][0]["reason"])
        self.assertIn("校验失败", body["results"][0]["reason"])
        self.assertEqual(self.mod.load_cfg()["sites"], [])

    def test_unknown_bundled_preset_is_rejected(self):
        code, body = self.h.api_import_preset({"id": "no-such-preset"})
        self.assertEqual(code, 400)
        self.assertIn("未知的内置预设", body["error"])

    def test_bundled_preset_file_is_ensured_in_android_artifacts(self):
        from tools import verify_android_apks as verifier
        self.assertIn("assets/tvbox/admin/assets/presets/4k-av-jz.json", verifier.ASSETS)
        self.assertIn("assets/tvbox/admin/assets/presets/4kav-jz.py", verifier.ASSETS)
        workflow = (ROOT / ".github/workflows/release-all.yml").read_text(encoding="utf-8")
        self.assertIn("assets/tvbox/admin/assets/presets/4k-av-jz.json", workflow)
        self.assertIn("assets/tvbox/admin/assets/presets/4kav-jz.py", workflow)
        spec = (ROOT / "server/pyinstaller.spec").read_text(encoding="utf-8")
        self.assertIn('(os.path.join(ADMIN, "assets"), "admin/assets")', spec)

if __name__ == '__main__':
    unittest.main()

# -*- coding: utf-8 -*-
import importlib.util, json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load_admin():
    spec = importlib.util.spec_from_file_location("admin_remote_jsdev_fixture", ROOT / "admin/admin.py")
    mod = importlib.util.module_from_spec(spec)
    with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, ROOT=d):
        spec.loader.exec_module(mod)
    return mod

a = load_admin()

class RemoteJsDevTests(unittest.TestCase):
    def test_js_dev_config_override_and_fallback(self):
        with patch.object(a, "load_settings", return_value={"js": {"dev_url": "http://192.168.100.5:18097/", "token": " abc "}}):
            self.assertEqual(a.js_dev_config(), ("http://192.168.100.5:18097", "abc"))
        with patch.object(a, "load_settings", return_value={}):
            self.assertEqual(a.js_dev_config(), (a.JS_DEV, a.JS_DEV_TOKEN))

    def test_node_ready_uses_configured_remote_worker(self):
        with patch.object(a, "load_settings", return_value={"js": {"dev_url": "http://192.168.100.5:18097"}}), \
             patch.object(a.runtime_checks, "ready", return_value=True) as ready:
            self.assertTrue(a.node_ready())
            ready.assert_called_once_with("http://192.168.100.5:18097", "tvbox-jsdev")

    def test_android_capabilities_can_use_remote_worker(self):
        base = {"nodeRunner": False, "jsRuntime": False, "pythonRuntime": True, "adbControl": False, "devicePlaybackTest": False}
        with patch.object(a, "load_settings", return_value={"js": {"dev_url": "http://192.168.100.5:18097"}}), \
             patch.object(a.runtime_checks, "detect", return_value=base), \
             patch.object(a.runtime_checks, "ready", return_value=True) as ready, \
             patch.object(a.runtime_checks, "service_json", return_value={"ok": True, "service": "tvbox-jsdev", "node": "v24.24.0", "active": 0, "queued": 0, "limit": 2, "rssMb": 58, "uptimeSec": 12, "jobs": {"total": 2, "failed": 1}}) as sj, \
             patch.object(a.player_clients, "scan", return_value=[]), \
             patch.object(a.device_links, "online_adb_targets", return_value=[]), \
             patch.object(a.player_clients, "load_binding", return_value={}):
            caps = a.detection_capabilities({"kind": "android"})
        self.assertTrue(caps["nodeRunner"] and caps["jsRuntime"])
        ready.assert_called_once_with("http://192.168.100.5:18097", "tvbox-jsdev")
        sj.assert_called_once_with("http://192.168.100.5:18097", "/health")
        je = caps["jsEngine"]
        self.assertEqual((je["mode"], je["online"], je["state"], je["version"]), ("remote", True, "ready", "v24.24.0"))

    def test_embedded_js_engine_status_and_failure_state(self):
        def base(): return {"nodeRunner": False, "jsRuntime": False, "pythonRuntime": True, "adbControl": False, "devicePlaybackTest": False}
        with patch.object(a, "load_settings", return_value={"js": {}}), \
             patch.object(a.runtime_checks, "detect", return_value=base()), \
             patch.object(a.runtime_checks, "ready", return_value=True), \
             patch.object(a.runtime_checks, "service_json", return_value={"ok": True, "service": "tvbox-jsdev", "node": "v24.24.0", "active": 0, "queued": 0, "limit": 2, "rssMb": 58, "uptimeSec": 12, "jobs": {"total": 2, "failed": 1}}), \
             patch.object(a.player_clients, "scan", return_value=[]), \
             patch.object(a.device_links, "online_adb_targets", return_value=[]), \
             patch.object(a.player_clients, "load_binding", return_value={}):
            caps = a.detection_capabilities({"kind": "android"})
        self.assertEqual((caps["jsEngine"]["mode"], caps["jsEngine"]["state"], caps["jsEngine"]["version"]), ("embedded", "ready", "v24.24.0"))
        self.assertEqual(caps["jsEngine"].get("limit"), 2)
        self.assertEqual(caps["jsEngine"].get("rssMb"), 58)
        self.assertEqual(caps["jsEngine"]["jobs"]["failed"], 1)
        with tempfile.TemporaryDirectory() as d:
            Path(d, "node_executor.json").write_text(json.dumps({"state": "failed", "message": "node::Start 返回 1"}), encoding="utf-8")
            with patch.object(a, "ROOT", d), patch.object(a, "load_settings", return_value={"js": {}}), \
                 patch.object(a.runtime_checks, "detect", return_value=base()), \
                 patch.object(a.runtime_checks, "ready", return_value=False), \
                 patch.object(a.player_clients, "scan", return_value=[]), \
                 patch.object(a.device_links, "online_adb_targets", return_value=[]), \
                 patch.object(a.player_clients, "load_binding", return_value={}):
                caps = a.detection_capabilities({"kind": "android"})
        self.assertFalse(caps["nodeRunner"])
        self.assertEqual(caps["jsEngine"]["state"], "failed")
        self.assertEqual(caps["jsEngine"]["error"], "node::Start 返回 1")

    def test_remote_executor_ui_and_compose_contract(self):
        ui = (ROOT / "admin/assets/pages/settings.js").read_text(encoding="utf-8")
        self.assertIn("setJsDevUrl", ui); self.assertIn("btnSaveJsDev", ui); self.assertIn("section:\"js\"", ui)
        s = (ROOT / "admin/admin.py").read_text(encoding="utf-8")
        self.assertIn("def js_dev_config():", s); self.assertIn("elif sec == \"js\":", s)
        c = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("${JSDEV_BIND_IP:-127.0.0.1}:18097:18097", c)

    def test_embedded_node_status_ui_and_proxy_contract(self):
        ui = (ROOT / "admin/assets/pages/settings.js").read_text(encoding="utf-8")
        self.assertNotIn("Android TV 未内置 Node", ui)
        self.assertIn("已内置 Node", ui)
        self.assertIn("jsDevState", ui)
        st = (ROOT / "admin/assets/pages/stage.js").read_text(encoding="utf-8")
        w = (ROOT / "tools/jsdev/worker.mjs").read_text(encoding="utf-8")
        self.assertIn("JS 引擎：", st)
        cf = (ROOT / "tools/jsdev/conflux-run.mjs").read_text(encoding="utf-8")
        self.assertIn("TVBOX_JSDEV_EMBEDDED === \"1\" && proxy", cf)  # embedded conflux ctx.http proxy
        nb = (ROOT / "apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/NodeBridge.kt").read_text(encoding="utf-8")
        for x in ("node_executor.json", "starting", "running", "exited", "failed"):
            self.assertIn(x, nb)
        host = (ROOT / "tools/jsdev/lib/catvod-host.mjs").read_text(encoding="utf-8")
        self.assertIn("_sp.proxy = ACTIVE_PROXY", host)
        sx = (ROOT / "tools/jsdev/lib/sync-http.mjs").read_text(encoding="utf-8")
        self.assertIn("proxy: String(opt.proxy", sx)
        sw = (ROOT / "tools/jsdev/lib/sync-http-worker.mjs").read_text(encoding="utf-8")
        self.assertIn("viaProxy", sw)
        self.assertIn("CONNECT", sw)
        self.assertIn("viaProxyFollow", sw)
        self.assertIn("withJobSlot", w)
        self.assertIn("resourceLimits", w)
        self.assertIn("JSDEV_MAX_CONCURRENT", w)
        self.assertIn("syncFetchResponse", w)
        self.assertIn("hasEmbeddedProxy", w)
        self.assertIn("active: JOB_ACTIVE", w)
        ma = (ROOT / "apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        self.assertIn("fun restartApp(): Boolean", ma)
        self.assertIn("ALARM_SERVICE", ma)
        self.assertIn('":server"', ma)
        self.assertIn("runningAppProcesses", ma)
        self.assertIn("Process.killProcess", ma)
        self.assertIn("btnRestartNode", ui)
        self.assertIn("JOB_STATS", w)
        self.assertIn("jobs: JOB_STATS", w)
        self.assertIn("uptimeSec", w)
        self.assertIn("rssMb", w)
        self.assertIn("btnCopyJsDiag", ui)
        self.assertIn("navigator.clipboard", ui)

if __name__ == "__main__":
    unittest.main()

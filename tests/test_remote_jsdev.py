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
    def setUp(self):
        a._JS_DEV_ACTIVE_CACHE.clear()
    def test_js_dev_config_override_and_fallback(self):
        with patch.object(a, "load_settings", return_value={"js": {"dev_url": "http://192.168.100.5:18097/", "token": " abc "}}):
            self.assertEqual(a.js_dev_config(), ("http://192.168.100.5:18097", "abc"))
        with patch.object(a, "load_settings", return_value={}):
            self.assertEqual(a.js_dev_config(), (a.JS_DEV, a.JS_DEV_TOKEN))

    def test_diagnostics_export_whitelists_remote_fields(self):
        marker = "SENSITIVE_FIXTURE"
        item = {"kind": "test", "outcome": "failed", "finishedAt": 5, "waitMs": 1,
                "runMs": 2, "sourceUrl": marker, "error": marker}
        health = {"node": "v24.24.0", "rssMb": 58, "heapUsedMb": marker, "uptimeSec": 12,
                  "jobs": {"total": 2, "lastError": marker},
                  "recentJobs": [item] * 22 + [{**item, "outcome": marker}]}
        active = {"token": marker, "base": marker, "healthy": True, "configured_remote": True, "health": health}
        with patch.object(a, "update_runtime", return_value={"kind": "android", "arch": "aarch64", "root": marker}):
            with patch.object(a, "js_dev_active", return_value=active) as resolve:
                out = a.js_diagnostics()
        resolve.assert_called_once_with(force=True)
        self.assertEqual(out["schemaVersion"], 2)
        self.assertEqual(out["runtime"]["abi"], "arm64-v8a" if a.sys.maxsize > 2**32 else "armeabi-v7a")
        self.assertEqual(out["appVersion"], a.RELEASE_VERSION)
        self.assertEqual(out["jsEngine"]["version"], "v24.24.0")
        self.assertEqual(len(out["jsEngine"]["recentJobs"]), 19)
        self.assertNotIn(marker, json.dumps(out))

    def test_node_ready_uses_configured_remote_worker(self):
        with patch.object(a, "load_settings", return_value={"js": {"dev_url": "http://192.168.100.5:18097"}}), \
             patch.object(a.runtime_checks, "service_json", return_value={"ok": True, "service": "tvbox-jsdev", "node": "v24.24.0"}) as sj:
            self.assertTrue(a.node_ready())
            sj.assert_called_once_with("http://192.168.100.5:18097", "/health")

    def test_cancelled_single_source_scan_keeps_results_unchanged(self):
        job_id = "single-source-test-01"
        executor = {"base": "http://127.0.0.1:18097", "token": ""}
        def post(st, path, payload, timeout):
            self.assertIs(st, executor)
            self.assertEqual(payload["jobId"], job_id)
            if path == "/cancel":
                return {"ok": True}
            self.assertEqual(path, "/scan")
            self.assertEqual(payload["urls"], ["http://localhost/test.js"])
            self.assertTrue(a.js_dev_cancel(job_id)["ok"])
            return {"ok": False, "code": "cancelled"}
        with patch.object(a, "node_ready", return_value=True), patch.object(a, "js_dev_active", return_value=executor), \
             patch.object(a, "js_sources", return_value=[{"key": "test", "api": "http://localhost/test.js"}]), \
             patch.object(a, "js_dev_post", side_effect=post), patch.object(a, "atomic_write") as write:
            result = a.js_scan(keys=["test"], job_id=job_id, proxy="", demote_bad=False)
        self.assertEqual(result, {"ok": False, "code": "cancelled"})
        write.assert_not_called()
        self.assertEqual(a.js_dev_cancel(job_id)["code"], "job_not_found")

    def test_remote_down_falls_back_to_embedded_worker(self):
        remote = "http://192.168.100.5:18097"
        local = "http://127.0.0.1:18097"
        health = {"ok": True, "service": "tvbox-jsdev", "node": "v24.24.0", "active": 0, "queued": 0, "limit": 2, "rssMb": 58, "uptimeSec": 12, "jobs": {"total": 2, "failed": 1}}
        base = {"nodeRunner": False, "jsRuntime": False, "pythonRuntime": True, "adbControl": False, "devicePlaybackTest": False}
        with patch.object(a, "JS_DEV", local), \
             patch.object(a, "load_settings", return_value={"js": {"dev_url": remote}}), \
             patch.object(a.runtime_checks, "service_json", side_effect=lambda b, path: health if b == local else {}) as sj, \
             patch.object(a.runtime_checks, "detect", return_value=base), \
             patch.object(a.player_clients, "scan", return_value=[]), \
             patch.object(a.device_links, "online_adb_targets", return_value=[]), \
             patch.object(a.player_clients, "load_binding", return_value={}):
            st = a.js_dev_active(force=True)
            self.assertTrue(st["fallback"] and st["healthy"])
            self.assertEqual(st["base"], local)
            self.assertTrue(a.node_ready())
            class R:
                def __enter__(self): return self
                def __exit__(self, *x): return False
                def read(self): return b'{"ok": true}'
            with patch.object(a, "urlopen", return_value=R()) as uo:
                a.js_dev_call("/test", {"ok": True})
            self.assertTrue(uo.call_args[0][0].full_url.startswith(local + "/test"))
            caps = a.detection_capabilities({"kind": "android"})
        je = caps["jsEngine"]
        self.assertEqual((je["mode"], je["state"], je["online"]), ("embedded", "ready", True))
        self.assertTrue(je["fallback"]); self.assertEqual(je["fallbackFrom"], "remote")
        self.assertIn("已回退", je["error"])
        self.assertTrue(caps["nodeRunner"])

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
        a._JS_DEV_ACTIVE_CACHE.clear()
        with tempfile.TemporaryDirectory() as d:
            Path(d, "node_executor.json").write_text(json.dumps({"state": "failed", "message": "node::Start 返回 1"}), encoding="utf-8")
            with patch.object(a, "ROOT", d), patch.object(a, "load_settings", return_value={"js": {}}), \
                 patch.object(a.runtime_checks, "detect", return_value=base()), \
                 patch.object(a.runtime_checks, "service_json", return_value={}), \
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
        self.assertIn("fallback", ui)
        self.assertIn("已回退内置/本机 Node", ui)
        self.assertIn("已自动回退", st)

if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
import importlib.util, json, os, tempfile, threading, unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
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
        attempt = patch.object(a, "_JS_DEV_EMBEDDED_ATTEMPT", None)
        attempt.start()
        self.addCleanup(attempt.stop)
    def test_js_dev_config_override_and_fallback(self):
        with patch.object(a, "load_settings", return_value={"js": {"dev_url": "http://192.168.100.5:18097/", "token": " abc "}}):
            self.assertEqual(a.js_dev_config(), ("http://192.168.100.5:18097", "abc"))
        with patch.object(a, "load_settings", return_value={}):
            self.assertEqual(a.js_dev_config(), (a.JS_DEV, a.JS_DEV_TOKEN))

    def test_android_settings_hide_and_preserve_legacy_override(self):
        legacy = {"js": {"dev_url": "https://legacy.invalid:18097", "token": "secret-fixture"}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(a, "SETTINGS_FILE", str(Path(tmp, "settings.json"))), \
             patch.dict(os.environ, TVBOX_INPROC="1"), patch.object(a, "records_list", return_value=[]), \
             patch.object(a, "audit"), patch.object(a, "JSDEV_STARTER", None):
            a.save_settings(legacy)
            view = a.settings_view()
            self.assertNotIn("js", view)
            self.assertEqual(view["node"], {"startup_mode": "eager"})
            h = object.__new__(a.Handler)
            h.path = "/api/settings"
            h.authed = lambda: True
            h.send_json = lambda body, code=200: (code, body)
            h.body_json = lambda: {"section": "js", "values": {"dev_url": "", "token": ""}}
            code, response = h.do_POST()
            self.assertEqual(code, 400)
            self.assertIn("仅使用内置 Node", response["error"])
            self.assertEqual(json.loads(Path(a.SETTINGS_FILE).read_text(encoding="utf-8")), legacy)
            h.body_json = lambda: {"section": "net", "values": {"proxy_url": ""}}
            code, response = h.do_POST()
            self.assertEqual(code, 200)
            self.assertNotIn("js", response["settings"])
            self.assertEqual(a.load_settings()["js"], legacy["js"])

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
        executor = {"base": "http://127.0.0.1:18097", "token": "", "healthy": True}
        def post(st, path, payload, timeout):
            self.assertIs(st, executor)
            self.assertEqual(payload["jobId"], job_id)
            if path == "/cancel":
                return {"ok": True}
            self.assertEqual(path, "/scan")
            self.assertEqual(payload["urls"], ["http://localhost/test.js"])
            self.assertTrue(a.js_dev_cancel(job_id)["ok"])
            return {"ok": False, "code": "cancelled"}
        with patch.object(a, "js_dev_active", return_value=executor), \
             patch.object(a, "js_sources", return_value=[{"key": "test", "api": "http://localhost/test.js"}]), \
             patch.object(a, "js_dev_post", side_effect=post), patch.object(a, "atomic_write") as write:
            result = a.js_scan(keys=["test"], job_id=job_id, proxy="", demote_bad=False)
        self.assertEqual(result, {"ok": False, "code": "cancelled"})
        write.assert_not_called()
        self.assertEqual(a.js_dev_cancel(job_id)["code"], "job_not_found")

    def test_non_android_remote_down_falls_back_to_local_worker(self):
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
            caps = a.detection_capabilities({"kind": "server-windows"})
        je = caps["jsEngine"]
        self.assertEqual((je["mode"], je["state"], je["online"]), ("local", "ready", True))
        self.assertNotIn("startupMode", je)
        self.assertTrue(je["fallback"]); self.assertEqual(je["fallbackFrom"], "remote")
        self.assertIn("已回退", je["error"])
        self.assertTrue(caps["nodeRunner"])

    def test_eager_android_pins_the_worker_and_discards_legacy_credentials(self):
        base = {"nodeRunner": False, "jsRuntime": False, "pythonRuntime": True, "adbControl": False, "devicePlaybackTest": False}
        with patch.dict(os.environ, TVBOX_INPROC="1"), patch.object(a, "JSDEV_STARTER", None), \
             patch.object(a, "JS_DEV", "https://override.invalid"), patch.object(a, "JS_DEV_TOKEN", "env-token"), \
             patch.object(a, "load_settings", return_value={"js": {"dev_url": "https://legacy.invalid", "token": "legacy-token"}}), \
             patch.object(a.runtime_checks, "detect", return_value=base), \
             patch.object(a.runtime_checks, "service_json", return_value={"ok": True, "service": "tvbox-jsdev", "node": "v24.24.0", "active": 0, "queued": 0, "limit": 2, "rssMb": 58, "uptimeSec": 12, "jobs": {"total": 2, "failed": 1}}) as sj, \
             patch.object(a.player_clients, "scan", return_value=[]), \
             patch.object(a.device_links, "online_adb_targets", return_value=[]), \
             patch.object(a.player_clients, "load_binding", return_value={}), \
             patch.object(a, "js_dev_post", return_value={"ok": True}) as post:
            self.assertEqual(a.js_dev_config(), ("http://127.0.0.1:18097", ""))
            caps = a.detection_capabilities({"kind": "android"})
            self.assertTrue(a.js_dev_call("/test", {"jobId": "android-eager-test-01"})["ok"])
            active = post.call_args.args[0]
            self.assertEqual((active["base"], active["token"]), ("http://127.0.0.1:18097", ""))
        self.assertTrue(caps["nodeRunner"] and caps["jsRuntime"])
        sj.assert_called_once_with("http://127.0.0.1:18097", "/health")
        je = caps["jsEngine"]
        self.assertEqual((je["mode"], je["online"], je["state"], je["version"]), ("embedded", True, "ready", "v24.24.0"))
        self.assertEqual(je["startupMode"], "eager")
        self.assertNotIn("fallback", je)

    def test_embedded_js_engine_status_and_failure_state(self):
        def base(): return {"nodeRunner": False, "jsRuntime": False, "pythonRuntime": True, "adbControl": False, "devicePlaybackTest": False}
        with patch.dict(os.environ, TVBOX_INPROC="1"), patch.object(a, "load_settings", return_value={"js": {}}), \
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
            with patch.dict(os.environ, TVBOX_INPROC="1"), patch.object(a, "ROOT", d), patch.object(a, "load_settings", return_value={"js": {}}), \
                 patch.object(a.runtime_checks, "detect", return_value=base()), \
                 patch.object(a.runtime_checks, "service_json", return_value={}), \
                 patch.object(a.player_clients, "scan", return_value=[]), \
                 patch.object(a.device_links, "online_adb_targets", return_value=[]), \
                 patch.object(a.player_clients, "load_binding", return_value={}):
                caps = a.detection_capabilities({"kind": "android"})
                self.assertEqual(a.js_diagnostics()["jsEngine"]["startupMode"], "eager")
        self.assertFalse(caps["nodeRunner"])
        self.assertEqual(caps["jsEngine"]["state"], "failed")
        self.assertEqual(caps["jsEngine"]["error"], "node::Start 返回 1")
        self.assertEqual(caps["jsEngine"]["startupMode"], "eager")

    @contextmanager
    def lazy_android(self, starter, health, *, remote="", local="http://127.0.0.1:18097", kind="android"):
        with patch.object(a, "JS_DEV", local), \
             patch.object(a, "JSDEV_STARTER", side_effect=starter) as start, \
             patch.object(a, "update_runtime", return_value={"kind": kind, "arch": "aarch64"}), \
             patch.object(a, "load_settings", return_value={"js": {"dev_url": remote}}), \
             patch.object(a.runtime_checks, "service_json", side_effect=health), \
             patch.object(a.runtime_checks, "detect", side_effect=lambda *args: {}), \
             patch.object(a.player_clients, "scan", return_value=[]), \
             patch.object(a.device_links, "online_adb_targets", return_value=[]), \
             patch.object(a.player_clients, "load_binding", return_value={}):
            yield start

    def test_lazy_android_ignores_remote_even_after_the_worker_starts(self):
        remote = "http://192.168.100.5:18097"
        online = False
        def launch():
            nonlocal online
            online = True
            return True
        def health(base, path):
            self.assertEqual((base, path), ("http://127.0.0.1:18097", "/health"))
            return {"service": "tvbox-jsdev"} if online else {}
        with self.lazy_android(launch, health, remote=remote) as start, \
             patch.object(a, "js_dev_post", return_value={"ok": True}) as post:
            self.assertTrue(a.js_dev_call("/test", {"jobId": "remote-test-healthy-1"})["ok"])
            self.assertEqual(post.call_args.args[0]["base"], "http://127.0.0.1:18097")
            engine = a.detection_capabilities({"kind": "android"})["jsEngine"]
            self.assertEqual((engine["mode"], engine["state"], engine["startupMode"]),
                             ("embedded", "ready", "on-demand"))
            self.assertEqual(a.js_diagnostics()["jsEngine"]["startupMode"], "on-demand")
            self.assertNotIn("canStart", engine)
            self.assertNotIn("jobCancellation", engine)
            start.assert_called_once_with()

    def test_lazy_passive_endpoints_and_empty_scan_do_not_start(self):
        with self.lazy_android(lambda: True, lambda *_: {}, remote="http://elsewhere:18097") as start, \
             patch.object(a, "_read_json", return_value={"pid": os.getpid() + 1, "state": "failed", "message": "stale"}), \
             patch.object(a, "js_sources", return_value=[]):
            caps = a.detection_capabilities({"kind": "android"})
            self.assertFalse(caps["nodeRunner"])
            self.assertEqual(caps["jsEngine"]["error"], "")
            for engine in (caps["jsEngine"], a.js_diagnostics()["jsEngine"]):
                self.assertEqual(engine["mode"], "embedded")
                self.assertEqual(engine["state"], "dormant")
                self.assertEqual(engine["startupMode"], "on-demand")
                self.assertTrue(engine["canStart"] and engine["jobCancellation"])
            self.assertFalse(a.node_ready())
            self.assertTrue(a.js_scan()["ok"])
            self.assertTrue(a.js_scan(start_embedded=False)["skipped"])
            start.assert_not_called()

    def test_only_executing_a_conflux_scan_starts_the_embedded_worker(self):
        online = False
        def launch():
            nonlocal online
            online = True
            return True
        def health(*_):
            return {"service": "tvbox-jsdev"} if online else {}
        cfg = {"sites": [{"key": "cfx", "conflux": {"url": "https://example.test/cfx.js"}}]}
        result = {"ok": True, "result": {"items": [{"title": "Fixture"}]}}
        with self.lazy_android(launch, health) as start, \
             patch.object(a, "load_cfg", return_value=cfg), \
             patch.object(a, "js_dev_post", return_value=result) as post, \
             patch.object(a, "atomic_write"), patch.object(a, "record_add"):
            self.assertTrue(a.conflux_scan(start_embedded=False)["skipped"])
            self.assertEqual(a.conflux_scan(keys=["missing"])["total"], 0)
            start.assert_not_called()
            post.assert_not_called()
            self.assertEqual(a.conflux_scan(keys=["cfx"])["okCount"], 1)
            start.assert_called_once_with()
            self.assertEqual(post.call_args.args[1], "/conflux")

    def test_lazy_hook_is_not_used_for_other_platforms(self):
        with self.lazy_android(lambda: True, lambda *_: {}, kind="server-linux") as start:
            self.assertFalse(a.js_dev_active(start_embedded=True)["healthy"])
            engine = a.detection_capabilities({"kind": "server-linux"})["jsEngine"]
            self.assertNotIn("canStart", engine)
            self.assertNotIn("startupMode", engine)
            start.assert_not_called()

    def test_non_android_remote_transport_recovery_does_not_replay_cancellable_work(self):
        remote = "http://192.168.100.5:18097"
        local = "http://127.0.0.1:18097"
        online = {remote: True, local: False}
        def health(base, _):
            return {"service": "tvbox-jsdev", "jobCancellation": True} if online[base] else {}
        def post(st, path, payload, timeout):
            if st["base"] == remote:
                online[remote] = False
                raise OSError("connection dropped after submission")
            return {"ok": True}
        with self.lazy_android(lambda: False, health, remote=remote, kind="server-linux") as start, \
             patch.object(a, "js_dev_post", side_effect=post) as send:
            self.assertTrue(a.node_ready())  # Cache a positive probe before the transport failure.
            with self.assertRaises(OSError):
                a.js_dev_call("/test", {"jobId": "remote-failed-job-01"})
            start.assert_not_called()
            self.assertEqual(send.call_count, 1)
            self.assertFalse(a.node_ready())  # This also caches a negative probe.
            online[local] = True
            a.js_dev_invalidate()
            self.assertTrue(a.js_dev_call("/test", {"jobId": "local-followup-job-01"})["ok"])
            start.assert_not_called()
            self.assertEqual([c.args[0]["base"] for c in send.call_args_list], [remote, local])
            self.assertTrue(a.node_ready())
            self.assertTrue(a.js_dev_active()["fallback"])

    def test_timed_out_starter_is_not_retried_and_late_health_recovers(self):
        online = False
        status = {"pid": os.getpid(), "state": "starting", "message": "port readiness timeout"}
        def health(*_):
            return {"service": "tvbox-jsdev"} if online else {}
        with self.lazy_android(lambda: False, health) as start, \
             patch.object(a, "_read_json", return_value=status):
            self.assertFalse(a.js_dev_active(start_embedded=True)["healthy"])
            self.assertFalse(a.js_dev_active(start_embedded=True)["healthy"])
            engine = a.detection_capabilities({"kind": "android"})["jsEngine"]
            self.assertEqual(engine["state"], "failed")
            self.assertEqual(engine["startupMode"], "on-demand")
            self.assertNotIn("canStart", engine)
            online = True
            self.assertTrue(a.js_diagnostics()["jsEngine"]["online"])
            self.assertTrue(a.node_ready())
            start.assert_called_once_with()

    def test_concurrent_first_requests_share_startup_and_can_cancel_before_dispatch(self):
        entered, release, online = threading.Event(), threading.Event(), threading.Event()
        first = "startup-cancel-job-01"
        def launch():
            entered.set()
            if not release.wait(5):
                raise TimeoutError("test did not release starter")
            online.set()
            return True
        def health(*_):
            return {"service": "tvbox-jsdev"} if online.is_set() else {}
        with self.lazy_android(launch, health) as start, \
             patch.object(a, "js_dev_post", return_value={"ok": True}) as post, \
             ThreadPoolExecutor(max_workers=5) as pool:
            cancelled = pool.submit(a.js_dev_call, "/test", {"jobId": first})
            try:
                self.assertTrue(entered.wait(5))
                others = [pool.submit(a.js_dev_call, "/test", {"jobId": "startup-other-job-%02d" % i})
                          for i in range(3)]
                engine = pool.submit(a.js_diagnostics).result(2)["jsEngine"]
                self.assertEqual(engine["state"], "starting")
                self.assertTrue(engine["canStart"] and engine["jobCancellation"])
                self.assertEqual(a.js_dev_cancel(first), {"ok": True})
                post.assert_not_called()
            finally:
                release.set()
            self.assertEqual(cancelled.result(5), {"ok": False, "code": "cancelled"})
            self.assertTrue(all(f.result(5)["ok"] for f in others))
            start.assert_called_once_with()
            self.assertEqual(post.call_count, 3)
            self.assertEqual(a.js_dev_cancel(first)["code"], "job_not_found")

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
        self.assertIn('card("内置 Node"', ui)
        for selector in ("cNode", "jsDevState", "nodeCurrentMode", "btnRefreshNode"):
            self.assertIn(selector, ui)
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
        self.assertNotIn("ALARM_SERVICE", ma)
        self.assertNotIn(".myPid()", ma)
        self.assertIn('":server"', ma)
        self.assertIn("runningAppProcesses", ma)
        self.assertIn("stopService(Intent(activity, ServerService::class.java))", ma)
        self.assertIn("startForegroundService(start)", ma)
        self.assertIn("recreate()", ma)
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

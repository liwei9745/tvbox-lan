"""No external network, production config, or source execution."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock


def load_admin():
    path = Path(__file__).resolve().parents[1] / "admin/admin.py"
    spec = importlib.util.spec_from_file_location("admin_fixture", path)
    mod = importlib.util.module_from_spec(spec)
    with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, ROOT=d):
        spec.loader.exec_module(mod)
    return mod


a = load_admin()
checks = a.runtime_checks


class PlatformTests(unittest.TestCase):
    def test_phone_and_tv(self):
        for flag, label in [("0", "Android 手机 / 平板"), ("1", "Android TV")]:
            with patch.dict(os.environ, TVBOX_INPROC="1", TVBOX_ANDROID_TV=flag):
                self.assertEqual(a.update_runtime()["label"], label)
                with patch.object(checks, "service_json", return_value={"service":"tvbox-player"}) as service:
                    caps = checks.detect("android", "player", "node", "adb", "device")
                    service.assert_called_once_with("player", "/health")
                    self.assertTrue(caps["pythonRuntime"] and caps["md5Check"])
                    self.assertFalse(caps["nodeRunner"] or caps["adbControl"] or caps["devicePlaybackTest"])

    def test_matching_service_and_online_device_required(self):
        def service(base, path):
            if path == "/devices":
                return {"devices":[{"serial":"unit:5555", "state":"device"}]}
            return {"service":base}
        with patch.object(checks,"service_json",side_effect=service):
            for kind in ("docker", "desktop-windows", "desktop-linux", "desktop-macos", "server-linux"):
                c = checks.detect(kind, "tvbox-player", "tvbox-jsdev", "tvbox-adb", "unit")
                self.assertTrue(c["nodeRunner"] and c["devicePlaybackTest"])
                c = checks.detect(kind, "offline", "other-app", "tvbox-adb", "different")
                self.assertTrue(c["adbControl"])
                self.assertFalse(c["devicePlaybackTest"] or c["pythonRuntime"] or c["jsRuntime"])

    def test_only_single_known_key_and_no_status_write(self):
        site = {"key":"one", "api":"./js/demo.js"}
        h = object.__new__(a.Handler)
        h.send_json = lambda response, code=200: (code, response)
        with patch.object(a,"load_cfg",return_value={"sites":[site]}), patch.object(a,"save_cfg") as save, patch.object(a.source_network,"check_site",return_value={"status":"ok"}) as check:
            for body in ({}, {"key":"one", "url":"ignored"}, {"key":["one"]}):
                self.assertEqual(h.api_source_network(body)[0],400)
            self.assertEqual(h.api_source_network({"key":"missing"})[0],404)
            check.assert_not_called()
            code,result = h.api_source_network({"key":"one"})
            self.assertEqual(code,200)
            self.assertIn("label",result["runtime"])
            check.assert_called_once_with(site, a.ROOT)
            save.assert_not_called()

    def test_quick_skips_missing_runners_and_executes_enabled_js(self):
        class Inline:
            def __init__(self, target, **kwargs): self.start = target
        for up in (False, True):
            caps = {"nodeRunner":up,"pythonRuntime":False,"devicePlaybackTest":False}
            with patch.multiple(a, QUICK={}, detection_capabilities=lambda *args:caps,
                                load_cfg=lambda:{"sites":[]}, load_settings=lambda:{},
                                cms_scan=Mock(return_value={}),load_engine=lambda:{},
                                js_scan=Mock(return_value={"ok":True,"total":1,"okCount":1}),
                                conflux_scan=Mock(return_value={}),health_summary=lambda:{"total":0},
                                publish=Mock(),audit=Mock(), start_tvverify=Mock(), start_deepscan=Mock()), patch.object(a.threading,"Thread", Inline):
                self.assertTrue(a.start_quick_check(js_check=True, js_deep=True, auto_promote=False, tv_check=True, tv_host="unit"))
                self.assertNotIn("error", a.QUICK["result"])
                self.assertNotIn("js_error", a.QUICK["result"])
                a.cms_scan.assert_called_once()
                a.start_tvverify.assert_not_called()
                a.start_deepscan.assert_not_called()
                self.assertEqual(a.conflux_scan.call_count, int(up))
                if up: a.js_scan.assert_called_once_with(promote=False, deep=True, demote_bad=False)
                else: a.js_scan.assert_not_called()


if __name__ == "__main__":
    unittest.main()

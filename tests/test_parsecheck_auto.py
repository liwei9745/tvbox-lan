"""Browser sniff UX: automatic source selection / batch parsecheck tests."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin  # noqa: E402

SITES = [
    {"key": "c1", "name": "可解析源一", "api": "./py/c1.py", "type": 1},
    {"key": "c2", "name": "可解析源二", "api": "./py/c2.py", "type": 1},
    {"key": "m1", "name": "优酷分享页", "api": "./py/m1.py", "type": 1},
    {"key": "d1", "name": "失效源", "api": "./py/d1.py", "type": 1},
    {"key": "cms1", "name": "CMS 远程源", "api": "http://example.com/cms", "type": 1},
    {"key": "js1", "name": "JS 本地源", "api": "./js/js1.js", "type": 1},
    {"key": "p1", "name": "夸克网盘源", "api": "http://example.com/pan", "type": 1},
]


def _summary(statuses):
    return {"ok": True, "items": [{"key": k, "name": k, "status": st} for k, st in statuses.items()],
            "counts": {st: list(statuses.values()).count(st) for st in set(statuses.values())},
            "total": len(statuses)}


class ParsecheckAutoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "root"
        self.root.mkdir()
        env_old = {}
        for k in ("TVBOX_DESKTOP", "TVBOX_INPROC", "TVBOX_DATA", "TVBOX_STANDALONE", "TVBOX_ANDROID_TV"):
            env_old[k] = os.environ.pop(k, None)
        self._env_old = env_old
        self.addCleanup(self._restore_env)
        self.env = patch.dict(os.environ, {"TVBOX_LOCATION_FILE": str(self.base / "loc.json"),
                                           "TVBOX_CONFIG_DIR": str(self.base / "cfg"),
                                           "TVBOX_NO_RELAUNCH": "1"}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.mod = load_admin(str(self.root))
        self.mod.ensure_dirs()
        for rel in ("py/c1.py", "py/c2.py", "py/m1.py", "py/d1.py", "js/js1.js"):
            fp = Path(self.mod.WWW) / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text("# test fixture\n", encoding="utf-8")
        cfg = self.mod.load_cfg()
        cfg["sites"] = [dict(s) for s in SITES]
        cfg["lives"] = []
        self.mod.save_cfg(cfg, "test")
        with self.mod.PARSECHECK_LOCK:
            self.mod.PARSECHECK.update(running=False, done=0, total=0, started=None, finished=None,
                                       results={}, scope="", selected_by="", keys=[], cancelled=False, error="", events=[])

    def _restore_env(self):
        for k, v in self._env_old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _wait(self, timeout=8.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.mod.PARSECHECK_LOCK:
                if not self.mod.PARSECHECK.get("running"):
                    return
            time.sleep(0.02)

    def _run(self, keys=None, scope="auto"):
        started = self.mod.start_parsecheck(keys or [], scope=scope)
        self._wait()
        return started

    def test_auto_selects_client_sources_and_named_candidates_excluding_pan(self):
        summary = _summary({"c1": "client", "c2": "client", "m1": "ok", "d1": "dead", "cms1": "client", "js1": "client", "p1": "pan"})
        with patch.object(self.mod, "health_summary", return_value=summary):
            keys, by = self.mod.select_parsecheck_keys("auto")
        self.assertEqual(by, "auto")
        self.assertEqual(set(keys), {"c1", "c2", "m1"})
        # client sources come before name-matched candidates
        self.assertEqual(keys[:2], ["c1", "c2"])

    def test_auto_falls_back_to_all_non_pan_when_no_candidates(self):
        summary = _summary({"c1": "ok", "c2": "dead", "m1": "ok", "d1": "untested", "cms1": "client", "js1": "client", "p1": "pan"})
        with patch.object(self.mod, "health_summary", return_value=summary), \
                patch.object(self.mod, "PARSE_AUTO_MARKS", ()):
            keys, by = self.mod.select_parsecheck_keys("auto")
        self.assertEqual(by, "auto-all")
        self.assertEqual(set(keys), {"c1", "c2", "m1", "d1"})
        self.assertNotIn("p1", keys)

    def test_all_scope_selects_every_eligible_python_source(self):
        keys, by = self.mod.select_parsecheck_keys("all")
        self.assertEqual(by, "all")
        self.assertEqual(keys, ["c1", "c2", "m1", "d1"])
        self.assertNotIn("cms1", keys)
        self.assertNotIn("js1", keys)
        self.assertNotIn("p1", keys)

    def test_explicit_keys_honored_and_unknown_ignored(self):
        with patch.object(self.mod, "_parsecheck_one", return_value={"status": "weak", "step": "play", "error": "x"}):
            started = self.mod.start_parsecheck(["c1", "nope", "d1"], scope="all")
            self.assertTrue(started)
            self._wait()
        with self.mod.PARSECHECK_LOCK:
            self.assertEqual(set(self.mod.PARSECHECK["results"]), {"c1", "d1"})
            self.assertEqual(self.mod.PARSECHECK["selected_by"], "explicit")
            self.assertEqual(self.mod.PARSECHECK["scope"], "custom")

    def test_start_parsecheck_runs_auto_pipeline_and_persists_metadata(self):
        summary = _summary({"c1": "client", "c2": "client", "m1": "ok", "d1": "dead", "cms1": "client", "js1": "client", "p1": "pan"})
        results = {
            "c1": {"status": "browser", "step": "browser", "media": "cdn.example.com/live.m3u8",
                   "browser": {"ok": True, "error_code": "OK", "elapsed_ms": 12, "media": ["cdn.example.com/live.m3u8"],
                               "best_redacted": "cdn.example.com/live.m3u8", "video": {"found": True, "ready_state": 4}}},
            "c2": {"status": "bridged", "step": "play", "media": "cdn.example.com/v.m3u8"},
            "m1": {"status": "weak", "step": "play", "error": "未发现媒体"},
        }
        with patch.object(self.mod, "health_summary", return_value=summary), \
                patch.object(self.mod, "_parsecheck_one", side_effect=lambda k: dict(results[k])):
            started = self.mod.start_parsecheck([], scope="auto")
            self.assertTrue(started)
            self._wait()
        with self.mod.PARSECHECK_LOCK:
            st = dict(self.mod.PARSECHECK)
        self.assertFalse(st["running"])
        self.assertEqual(st["done"], 3)
        self.assertEqual(st["total"], 3)
        self.assertEqual(st["scope"], "auto")
        self.assertEqual(st["selected_by"], "auto")
        self.assertEqual(set(st["results"]), {"c1", "c2", "m1"})
        self.assertEqual(st["results"]["c1"]["status"], "browser")
        self.assertFalse(st["cancelled"])
        saved = json.loads(Path(self.mod.PARSECHECK_FILE).read_text(encoding="utf-8"))
        kinds = [ev.get("kind") for ev in (saved.get("events") or [])]
        self.assertEqual(kinds[0], "start")
        self.assertEqual(kinds[-1], "done")
        self.assertEqual(kinds.count("result"), 3)
        result_names = {ev.get("name") for ev in saved["events"] if ev.get("kind") == "result"}
        self.assertEqual(result_names, {"可解析源一", "可解析源二", "优酷分享页"})
        self.assertEqual(saved["selected_by"], "auto")
        self.assertEqual(saved["scope"], "auto")
        self.assertEqual(saved["keys"], ["c1", "c2", "m1"])
        self.assertEqual(saved["done"], 3)
        # never auto-promotes/publishes
        for k in ("c1", "c2", "m1"):
            site = self.mod.load_cfg()["sites"]
            self.assertFalse(any(s.get("key") == k and s.get("stage") == "promoted" for s in site))

    def test_no_candidates_reports_error_and_does_not_hang(self):
        with patch.object(self.mod, "select_parsecheck_keys", return_value=([], "auto")):
            started = self.mod.start_parsecheck([], scope="auto")
        self.assertFalse(started)
        with self.mod.PARSECHECK_LOCK:
            self.assertFalse(self.mod.PARSECHECK["running"])
            self.assertEqual(self.mod.PARSECHECK["total"], 0)
            self.assertIn("没有可检测", self.mod.PARSECHECK["error"])

    def test_cancel_stops_scheduling_pending_sources(self):
        calls = []

        def fake_one(key):
            calls.append(key)
            with self.mod.PARSECHECK_LOCK:
                self.mod.PARSECHECK["cancelled"] = True
            return {"status": "weak", "step": "play", "error": "x"}

        with patch.object(self.mod, "PARSE_WORKERS", 1), \
                patch.object(self.mod, "_parsecheck_one", side_effect=fake_one), \
                patch.object(self.mod, "select_parsecheck_keys", return_value=(["c1", "c2", "m1", "d1"], "auto")):
            self.assertTrue(self.mod.start_parsecheck([], scope="auto"))
            self._wait()
        with self.mod.PARSECHECK_LOCK:
            st = dict(self.mod.PARSECHECK)
        self.assertTrue(st["cancelled"])
        self.assertFalse(st["running"])
        self.assertLessEqual(st["done"], 2)
        self.assertLessEqual(len(calls), 2)
        self.assertEqual(len(st["results"]), st["done"])
        self.assertEqual(st["events"][-1]["kind"], "cancelled")
        self.assertIn("已手动停止", st["events"][-1]["message"])

    def test_api_parsecheck_passes_scope_and_supports_cancel(self):
        handler = object.__new__(self.mod.Handler)
        handler.send_json = lambda body, code=200: (code, body)
        with patch.object(self.mod, "start_parsecheck", return_value=True) as start:
            with self.mod.PARSECHECK_LOCK:
                self.mod.PARSECHECK.update(scope="all", selected_by="all", total=5, running=True, error="")
            code, body = self.mod.api_parsecheck(handler, {"scope": "all"})
        self.assertEqual(code, 200)
        start.assert_called_once_with([], scope="all")
        self.assertTrue(body["started"])
        self.assertEqual(body["scope"], "all")
        self.assertEqual(body["total"], 5)
        self.assertEqual(body["selectedBy"], "all")
        self.assertEqual(body["error"], "")
        # cancel
        with self.mod.PARSECHECK_LOCK:
            self.mod.PARSECHECK.update(running=True, cancelled=False)
        code, body = self.mod.api_parsecheck(handler, {"action": "cancel"})
        self.assertEqual(code, 200)
        self.assertTrue(body["cancelled"])
        with self.mod.PARSECHECK_LOCK:
            self.assertTrue(self.mod.PARSECHECK["cancelled"])
            self.mod.PARSECHECK.update(running=False, cancelled=False)

    def test_api_parsecheck_zero_candidates_error(self):
        handler = object.__new__(self.mod.Handler)
        handler.send_json = lambda body, code=200: (code, body)
        with patch.object(self.mod, "start_parsecheck", return_value=False):
            with self.mod.PARSECHECK_LOCK:
                self.mod.PARSECHECK.update(scope="auto", selected_by="auto", total=0, running=False, error="没有可检测的源")
            code, body = self.mod.api_parsecheck(handler, {"scope": "auto"})
        self.assertEqual(code, 200)
        self.assertFalse(body["started"])
        self.assertIn("没有可检测", body["error"])

    def test_parsecheck_one_rejects_cms_and_js_with_clear_reason(self):
        cms = self.mod._parsecheck_one("cms1")
        self.assertEqual(cms["status"], "skip")
        self.assertIn("CMS 直连检测", cms["error"])
        js = self.mod._parsecheck_one("js1")
        self.assertEqual(js["status"], "skip")
        self.assertIn("JS 源本地测试", js["error"])
        missing = {"key": "x", "name": "x", "api": "./py/missing.py"}
        self.assertIn("PY 文件缺失", self.mod._parsecheck_support_reason(missing))

    def test_no_candidates_explains_supported_types_and_logs_error(self):
        with patch.object(self.mod, "select_parsecheck_keys", return_value=([], "auto")):
            self.assertFalse(self.mod.start_parsecheck([], scope="auto"))
        with self.mod.PARSECHECK_LOCK:
            st = dict(self.mod.PARSECHECK)
        self.assertIn("CMS", st["error"])
        self.assertIn("JS", st["error"])
        self.assertEqual(st["events"][-1]["kind"], "error")

    def test_browser_status_reports_platform_for_android_ui(self):
        with patch.object(self.mod, "update_runtime", return_value={"kind": "android"}), \
                patch.object(self.mod, "BROWSER_PROBE", ""):
            st = self.mod.browser_probe_status()
        self.assertEqual(st["platform"], "android")
        self.assertFalse(st["available"])

    def test_browser_route_title_is_truthful_on_android(self):
        app = (ROOT / "admin" / "app.html").read_text(encoding="utf-8")
        self.assertIn('browser:   ["浏览器嗅探", "可选外部探针、解析回退与本机能力自检", "采集与检测"]', app)
        self.assertNotIn("可选 Playwright 分享页", app)

    def test_tv_nav_and_docker_probe_fixes_static(self):
        nav = (ROOT / "admin" / "assets" / "tv-nav.js").read_text(encoding="utf-8")
        for needle in ("zoneOf", "targetZone", "listZone", "ArrowDown", "ArrowRight",
                       "a[href], button, summary", "Android TV WebView", "lastByZone"):
            self.assertIn(needle, nav)
        dash = (ROOT / "admin" / "assets" / "pages" / "dashboard.js").read_text(encoding="utf-8")
        self.assertIn("在线探针未启用", dash)
        page_js = (ROOT / "admin" / "assets" / "pages" / "browser.js").read_text(encoding="utf-8")
        self.assertIn("在线探针未启用", page_js)
        stage_js = (ROOT / "admin" / "assets" / "pages" / "stage.js").read_text(encoding="utf-8")
        self.assertIn("在线探针未启用", stage_js)
        docker = (ROOT / "server" / "Dockerfile").read_text(encoding="utf-8")
        self.assertLess(docker.index("PLAYWRIGHT_BROWSERS_PATH"), docker.index("playwright install"))
        self.assertIn("/opt/tvbox/browser-probe.py", docker)
        entry = (ROOT / "server" / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("/opt/tvbox/browser-probe.py", entry)

    def test_ui_prioritizes_auto_detection_without_manual_url_in_main_flow(self):
        page = (ROOT / "admin" / "assets" / "pages" / "browser.js").read_text(encoding="utf-8")
        for needle in ("自动检测待解析源", "检测全部本地源", "data-parse-auto", "data-parse-all",
                       "data-parse-stop", "高级：手动 URL 嗅探", "/api/parsecheck",
                       "parse-monitor", "parseState", "parseLog", 'role="progressbar"',
                       "本地 Python 源", "CMS 直连检测", "JS 源本地测试"):
            self.assertIn(needle, page)
        self.assertNotIn("parseKeys", page)
        self.assertNotIn("开始解析检查", page)
        # manual URL stays available only inside the collapsed advanced section
        self.assertLess(page.index("自动检测待解析源"), page.index("高级：手动 URL 嗅探"))
        stage = (ROOT / "admin" / "assets" / "pages" / "stage.js").read_text(encoding="utf-8")
        for needle in ('id="brAuto"', 'id="brAll"', 'id="brStop"', "/api/parsecheck", "不用填写地址",
                       'id="brParseState"', 'id="brParseLog"', 'id="brBar"', "parse-log"):
            self.assertIn(needle, stage)
        self.assertNotIn('id="brUrl"', stage)
        self.assertNotIn('id="brSniff"', stage)
        dash = (ROOT / "admin" / "assets" / "pages" / "dashboard.js").read_text(encoding="utf-8")
        self.assertNotIn("手动嗅探分享页", dash)

    def test_advanced_tools_use_grouped_tiles_and_keep_button_ids(self):
        stage = (ROOT / "admin" / "assets" / "pages" / "stage.js").read_text(encoding="utf-8")
        for needle in ('class="adv-tile"', "adv-tile-accent", 'id="btnScanAll"', 'id="btnDeepAll"',
                       'id="btnMulti"', 'id="btnBrowser"', 'id="btnLive"', 'id="btnJsScan"',
                       'id="optJsPromote"', 'id="optJsDeep"', 'class="adv-js"', 'class="adv-check"',
                       'aria-controls="advCard"', "aria-expanded"):
            self.assertIn(needle, stage)
        css = (ROOT / "admin" / "assets" / "pages.css").read_text(encoding="utf-8")
        for needle in (".adv-tile{", ".adv-tile:hover", ".adv-tile[disabled]", ".adv-tile.adv-tile-accent",
                       ".adv-grid{", ".adv-check{", "@media (max-width:640px)"):
            self.assertIn(needle, css)
        app = (ROOT / "admin" / "app.html").read_text(encoding="utf-8")
        self.assertIn("pages.css?v=20261230", app)
        # Both routes must load the same versioned media-check module: it owns the active check.
        # Page module versions may advance independently.
        version = "20261231h"
        for route in ("stage", "browser"):
            self.assertRegex(app, r'/assets/pages/' + route + r'\.js\?v=[0-9]{8}[a-z]"')
            page = (ROOT / "admin" / "assets" / "pages" / f"{route}.js").read_text(encoding="utf-8")
            self.assertIn(f'from "../media-check.js?v={version}"', page)


if __name__ == "__main__":
    unittest.main()

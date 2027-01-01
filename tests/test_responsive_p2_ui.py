# -*- coding: utf-8 -*-
"""P2 TV 10-foot browser regressions (1280×720 = 1080p @1.5 density / HK1)."""
import json
import os
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_responsive_p0_ui as base  # noqa: E402

try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
        raise
    sync_playwright = None

ADMIN = base.ADMIN
ASSETS = base.ASSETS
ORIGIN = base.ORIGIN

TV_RUNTIME = {"kind": "android", "label": "Android TV", "tvMode": True,
              "capabilities": {"nodeRunner": True, "cmsDirect": True, "pythonRuntime": True, "httpProbe": True,
                               "jsEngine": {"online": True, "jobCancellation": True, "mode": "embedded", "canStart": False, "state": "ready"}}}

STAGE_ITEMS = [{"key": "s%d" % i, "name": "TV 演示源 %02d" % (i + 1), "status": "ok" if i % 3 else "client",
                "sourceType": "cms", "stage": "promoted", "rate": 98 - i, "reason": "可直接播放（演示数据）"}
               for i in range(12)]
STAGE_COUNTS = {"ok": sum(1 for x in STAGE_ITEMS if x["status"] == "ok"),
                "client": sum(1 for x in STAGE_ITEMS if x["status"] == "client")}
LIB_ITEMS = [{"key": "lib%d" % i, "name": "TV 演示资源 %02d" % (i + 1), "status": "ok" if i % 2 == 0 else "client",
              "stage": "candidate" if i % 2 else "promoted", "rate": 90 - i, "sourceType": "cms",
              "url": "http://demo.invalid/api.php/provide/vod/?ac=list&id=%d" % i, "health": 80 - i}
             for i in range(8)]
GUIDE_ROW = {"id": "tvbox", "app": "TVBox / FongMi", "note": "通用客户端", "primary": True, "sites": 131,
             "green_sites": 131, "adult_sites": 0, "unknown_sites": 0, "adult": False, "enabled": True,
             "green_url": "http://demo.invalid/tvbox.json?view=green",
             "full_url": "http://demo.invalid/tvbox.json?view=full",
             "url": "http://demo.invalid/tvbox.json"}


@unittest.skipUnless(sync_playwright, "Playwright is required for responsive browser tests")
class ResponsiveP2UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = sync_playwright().start()
        cls.addClassCleanup(p.stop)
        if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
            cls.browser = p.chromium.launch()
            cls.addClassCleanup(cls.browser.close)
            return
        for channel in (None, "chrome", "msedge"):
            try:
                cls.browser = p.chromium.launch(channel=channel)
                break
            except Error:
                continue
        else:
            raise unittest.SkipTest("No local Chromium browser is available")
        cls.addClassCleanup(cls.browser.close)

    def _open(self, ui="classic", *, phone=False, viewport=None):
        viewport = viewport or ({"width": 320, "height": 640} if phone else {"width": 1280, "height": 720})
        context = self.browser.new_context(viewport=viewport, reduced_motion="reduce",
                                           is_mobile=phone, has_touch=phone)
        self.addCleanup(context.close)
        errors, unexpected = [], []
        responses = dict(base.RESPONSES)
        responses["/api/runtime"] = base.RESPONSES["/api/runtime"] if phone else TV_RUNTIME
        responses["/api/health/summary"] = {"items": STAGE_ITEMS, "total": len(STAGE_ITEMS), "counts": STAGE_COUNTS}
        responses["/api/library"] = {"items": LIB_ITEMS, "total": len(LIB_ITEMS), "page": 1, "pageCount": 1,
                                     "pageSize": 24, "js_counts": {}, "mn_counts": {}, "tag_counts": {}}
        responses["/api/guide"] = {"rows": [GUIDE_ROW], "adult_master_enabled": False}
        responses["/api/cfg/check"] = {"clients": []}
        responses["/api/bundles"] = {"bundles": [], "items": [], "list": []}
        responses["/api/catpaw/status"] = {}
        responses["/api/browser/status"] = {"ok": True, "platform": "android", "available": False}
        responses["/api/parsecheck"] = {"running": False, "results": {}}
        responses["/api/health/trend"] = {"ok": True, "days": []}
        responses["/api/update/backups"] = {"ok": True, "items": []}

        def handle(route):
            req = route.request
            url = urlsplit(req.url)
            path = url.path
            if url.netloc != "p0.test":
                unexpected.append(req.method + " " + req.url)
                return route.abort()
            if path in ("/", "/app"):
                return route.fulfill(path=ADMIN / "app.html", content_type="text/html; charset=utf-8")
            if path.startswith("/assets/"):
                file = (ADMIN / path[1:]).resolve()
                if ASSETS in file.parents and file.is_file():
                    mime = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                            ".svg": "image/svg+xml", ".ico": "image/x-icon", ".png": "image/png",
                            ".json": "application/json; charset=utf-8"}.get(file.suffix, "application/octet-stream")
                    return route.fulfill(path=file, content_type=mime)
            if path in responses:
                return route.fulfill(status=200, content_type="application/json; charset=utf-8",
                                     body=json.dumps(responses[path], ensure_ascii=False))
            if path.startswith("/api/"):
                unexpected.append(req.method + " " + path)
                return route.fulfill(status=200, content_type="application/json; charset=utf-8", body="{}")
            unexpected.append(req.method + " " + path)
            return route.fulfill(status=404, content_type="text/plain", body="not found")

        context.route("**/*", handle)
        page = context.new_page()
        self.addCleanup(page.close)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(ORIGIN + "/?nosse=1&ui=" + ui + "#/dashboard", wait_until="domcontentloaded", timeout=20000)
        page.wait_for_selector("#page .quick-link", timeout=15000)
        if not phone:
            page.wait_for_selector("html.tv-mode", timeout=8000)
        page.wait_for_timeout(1300)
        return page, errors, unexpected

    def _assert_clean(self, errors, unexpected):
        self.assertEqual(errors, [])
        self.assertEqual(unexpected, [])

    def test_mobile_theme_and_host_modes(self):
        page, errors, unexpected = self._open(phone=True)
        page.set_default_timeout(5000)
        for width, height in ((320, 568), (360, 800), (390, 844), (1280, 720), (1920, 1080)):
            page.set_viewport_size(dict(width=width, height=height))
            for theme, color in (("apple", "light"), ("classic", "dark")):
                selector = f"[data-ui-theme-set={theme}]"
                page.click(".theme-switch " + selector)
                self.assertEqual(page.get_attribute("html", "data-ui-theme"), theme)
                self.assertEqual(page.get_attribute("html", "data-theme"), color)
                self.assertEqual(page.get_attribute(".theme-switch " + selector, "aria-pressed"), "true")
                self.assertEqual(page.get_attribute(".help-theme " + selector, "aria-checked"), "true")
                self.assertTrue(page.evaluate("""() => {
                    const rects = [...document.querySelectorAll("#navOpen, #pageTitle, .theme-switch button, #btnSearch, #btnHelp")]
                        .filter(el => el.getClientRects().length).map(el => el.getBoundingClientRect());
                    return document.documentElement.scrollWidth <= innerWidth + 1 && rects.length >= 5 &&
                        rects.every((r,i) => r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight &&
                        rects.slice(i+1).every(b => b.left >= r.right || b.top >= r.bottom || b.bottom <= r.top)) &&
                        [...document.querySelectorAll(".theme-switch button")].every(b => b.offsetWidth >= 48 && b.offsetHeight >= 48);
                }"""), (width, theme))
                page.click("#btnHelp")
                self.assertTrue(page.is_visible("#helpMenu"))
                page.keyboard.press("Escape")
        page.click(".theme-switch [data-ui-theme-set=apple]")
        page.evaluate("location.hash = '#/stage?mode=adb'")
        page.wait_for_selector("#resBody tr")
        page.reload()
        page.wait_for_selector("#resBody tr")
        self.assertEqual(page.get_attribute("html", "data-ui-theme"), "apple")
        self.assertFalse(page.is_visible("[data-mode=adb]"))
        self.assertFalse(page.is_visible("#adbPane"))
        self.assertNotIn("ADB", page.inner_text("#page"))
        self.assertIn("扫描并绑定", page.inner_text("#optTvWrap"))
        self.assertTrue(page.is_disabled("#optTv"))
        page.route(ORIGIN + "/api/runtime", lambda r: r.fulfill(json={"kind":"desktop-local", "capabilities":{"adbControl":True}}))
        page.route(ORIGIN + "/api/tvverify", lambda r: r.fulfill(json={"items":{}}))
        page.route(ORIGIN + "/api/adb?*", lambda r: r.fulfill(json={"ok":True, "raw":"mock log"}))
        page.reload()
        page.click("[data-mode=adb]")
        self.assertTrue(page.is_visible("#adbPane"))
        self.assertTrue(page.is_visible(".theme-switch"))
        page.fill("#adbHost", "mock.invalid")
        with page.expect_request("**/api/adb?action=logcat*"):
            page.click("#adbLog")
        self._assert_clean(errors, unexpected)

    def _player_lifecycle_page(self):
        page, errors, unexpected = self._open(phone=True, viewport=dict(width=390, height=844))
        page.set_default_timeout(6000)
        runtime = dict(kind="android", capabilities=dict(cmsDirect=True, localPlaybackTest=True, localPlayerClientSaved=True))
        items = [dict(x, hasPlaybackCandidate=True) for x in STAGE_ITEMS[:2]]
        page.route(ORIGIN + "/api/runtime", lambda r: r.fulfill(json=runtime))
        page.route(ORIGIN + "/api/health/summary", lambda r: r.fulfill(json=dict(items=items, total=2)))
        page.evaluate("""() => {
            const fetchMock = window.fetch.bind(window);
            const client = {port:9978, uuid:"local", uid:12, packageName:"mock.invalid", autoWake:true};
            const state = window.playerMock = {calls:[], client, held:[], launches:0, returns:0};
            window.TVBoxHost = {
                launchPlayerClient(){ state.launches++; return true; },
                launchPlayerClientPackage(){ state.launches++; return true; },
                launchKnownPlayerClient(){ state.launches++; return true; },
                returnToApp(){ state.returns++; }
            };
            window.fetch = async (url, opts) => {
                const path = new URL(url, location.href).pathname;
                if(path === "/api/health/summary") state.calls.push("summary");
                if(!path.startsWith("/api/player-clients/")) return fetchMock(url, opts);
                const op = path.split("/").pop();
                state.calls.push(op);
                const reply = (value, status=200) => new Response(JSON.stringify(value), {status});
                if(op === "scan" && location.hash === "#/devices" && ++state.scans === 2) state.delay = "scan";
                if(op === state.delay){
                    state.delay = null;
                    return new Promise(resolve => state.held.push((...args) => resolve(reply(...args))));
                }
                if(op === "test") return reply(state.result, state.status);
                return reply({clients:[client], saved:client, url:"https://fixture.invalid/player"});
            };
        }""")
        return page, errors, unexpected

    def test_single_playback_strict_verdict_and_redacted_toast(self):
        page, errors, unexpected = self._player_lifecycle_page()
        page.evaluate("location.hash = '#/stage'")
        # 冷唤醒进度同样使用安全摘要；仍在页时后续扫描及正常播放不可中断。
        page.evaluate("Object.assign(playerMock, {delay:'scan', result:{ok:true}})")
        page.locator("[data-playback]").first.click()
        page.wait_for_function("() => playerMock.held.length === 1")
        page.evaluate("""playerMock.held.shift()({clients:[], saved:{...playerMock.client,
            packageName:"mock.invalid token=DEMO_WAKE"}})""")
        page.wait_for_selector(".toast")
        wake = page.locator(".toast").first.inner_text()
        self.assertIn("已唤醒客户端", wake)
        self.assertNotIn("DEMO_WAKE", wake)
        page.wait_for_function("playerMock.returns === 1")
        marker = " https://fixture.invalid/?token=DEMO_PRIVATE"
        for i, (status, result, expected) in enumerate((
                (200, dict(ok=True, message="有效判定" + marker), "通过：有效判定"),
                (200, dict(ok=False, message="校验失败" + marker), "未通过：校验失败"),
                (200, dict(ok=False, verdict="等待超时" + marker), "未通过：等待超时"),
                (200, dict(ok="true", message="非布尔" + marker), "未通过：非布尔"),
                (500, dict(error="服务异常" + marker), "未通过：服务异常")), 2):
            page.evaluate("args => Object.assign(playerMock, args)", dict(status=status, result=result))
            page.locator("[data-playback]").first.click()
            page.wait_for_function("n => playerMock.returns === n", arg=i)
            toast = page.locator(".toast").last
            self.assertIn("本机实播" + expected, toast.inner_text())
            self.assertEqual(toast.evaluate("el => el.classList.contains('err')"), i != 2)
            self.assertNotIn("fixture.invalid", toast.inner_text())
            self.assertNotIn("DEMO_PRIVATE", toast.inner_text())
        self._assert_clean(errors, unexpected)

    def test_single_playback_drops_stale_work(self):
        page, errors, unexpected = self._player_lifecycle_page()
        page.evaluate("location.hash = '#/stage'")
        def hold(op, index=0):
            page.evaluate("op => playerMock.delay = op", op)
            page.locator("[data-playback]").nth(index).click()
            page.wait_for_function("() => !playerMock.delay")
        def snapshot():
            return page.evaluate("[playerMock.calls, playerMock.launches, playerMock.returns, document.querySelectorAll('.toast').length]")
        for op in ("scan", "source-context", "test"):
            for status in (200, 500):
                hold(op)
                page.evaluate("location.hash = '#/dashboard'")
                page.wait_for_selector("#page .quick-link")
                page.evaluate("location.hash = '#/stage'")
                page.wait_for_selector("[data-playback]")
                before = snapshot()
                page.evaluate("""([op, status]) => playerMock.held.shift()({clients:op === "scan" ? [] : [playerMock.client],
                    saved:playerMock.client,
                    ok:true, message:"OLD", error:"OLD"}, status)""", [op, status])
                page.wait_for_timeout(120)
                self.assertEqual(snapshot(), before, (op, status))
        # 同页新的单源取代旧代次，再用真机批次取代该单源。
        hold("test")
        hold("test", 1)
        before = snapshot()
        page.evaluate("playerMock.held.shift()({ok:true, message:'OLD'})")
        page.wait_for_timeout(120)
        self.assertEqual(snapshot(), before)
        page.route(ORIGIN + "/api/settings", lambda r: r.fulfill(json={}))
        page.route(ORIGIN + "/api/check/quick", lambda r: r.fulfill(json=dict(started=True, state=dict(finished=True))))
        page.on("dialog", lambda dialog: dialog.accept())
        page.check("#optTv")
        page.evaluate("playerMock.delay = 'test'")
        page.click("#btnQuick")
        page.wait_for_function("() => playerMock.held.length === 2")
        before = snapshot()
        page.evaluate("playerMock.held.shift()({error:'OLD'}, 500)")
        page.wait_for_timeout(120)
        self.assertEqual(snapshot(), before)
        page.evaluate("playerMock.result = {ok:true}; playerMock.held.shift()({ok:true})")
        page.wait_for_selector("#btnQuick:enabled")
        self.assertIn("通过 2", page.inner_text("#deviceLog"))
        self._assert_clean(errors, unexpected)

    def test_devices_pending_auto_wake_after_cta(self):
        page, errors, unexpected = self._player_lifecycle_page()
        for clients in ([], [dict(uuid="replacement", port=9981)]):
            page.evaluate("playerMock.scans = 0")
            page.evaluate("location.hash = '#/devices'")
            page.wait_for_selector("#pcStage")
            page.click("#pcStage")
            page.wait_for_selector("#optTv:checked")
            page.evaluate("clients => playerMock.held.shift()({clients, saved:playerMock.client})", clients)
            page.wait_for_timeout(200)
            self.assertEqual(page.evaluate("playerMock.launches"), 0)
            self.assertNotIn("bind", page.evaluate("playerMock.calls"))
            self.assertEqual(page.locator(".toast").count(), 0)
        self._assert_clean(errors, unexpected)

    def test_mobile_bound_batch(self):
        page, errors, unexpected = self._open("apple", phone=True, viewport=dict(width=390, height=844))
        page.set_default_timeout(6000)
        client = dict(port=9978, uuid="fixture", uid=123, name="OK影视", autoWake=False, packageName="mock.invalid")
        quick, pending, calls = [], [], []
        saved = []
        items = [dict(x, hasPlaybackCandidate=True) for x in STAGE_ITEMS[:2]]
        items[0]["name"] = "演示源 https://fixture.invalid/?token=DEMO_SOURCE"
        client["name"] = "OK影视 token=DEMO_CLIENT"
        def respond(route):
            req = route.request
            path = urlsplit(req.url).path
            calls.append(path)
            if path == "/api/runtime":
                return route.fulfill(json=dict(kind="android", capabilities=dict(cmsDirect=True, adbControl=True, localPlayerClientSaved=bool(saved))))
            if path == "/api/player-clients/bind":
                saved.append(client)
                return route.fulfill(json=dict(saved=client))
            if path == "/api/player-clients/unbind":
                saved.clear()
                return route.fulfill(json={})
            if path == "/api/player-clients/scan":
                return route.fulfill(json=dict(clients=[client], saved=client if saved else None))
            if path == "/api/check/quick":
                if req.method == "POST":
                    quick.append(req.post_data_json)
                    return route.fulfill(json=dict(started=True))
                return route.fulfill(json=dict(state=dict(finished=True, result=dict(items=items, total=2))))
            if path == "/api/settings":
                return route.fulfill(json={})
            if path == "/api/player-clients/source-context":
                return route.fulfill(json=dict(clients=[client], url="https://fixture.invalid/player"))
            if path == "/api/player-clients/test":
                pending.append(route)
                return
            route.fallback()
        page.route(ORIGIN + "/api/**", respond)
        page.evaluate("""() => {window.launches = []; window.returns = 0; window.TVBoxHost = {
            launchPlayerClient(){ launches.push(document.querySelector("#deviceLog").innerText); return true; },
            returnToApp(){ window.returns++; }}}""")
        page.evaluate("location.hash = '#/devices'")
        page.wait_for_selector("[data-pc-bind]")
        for phrase in ("本机播放器真机实测", "桌面 ADB 控制", "不内置点播播放器"):
            self.assertIn(phrase, page.inner_text("#androidDeviceNotice"))
        self.assertFalse(page.is_visible("#pcStage"))
        page.click("[data-pc-bind]")
        page.wait_for_selector("#pcStage")
        calls.clear()
        page.click("#pcStage")
        page.wait_for_selector("#resBody tr")
        self.assertIn("/api/runtime", calls)
        self.assertNotIn("/api/check/quick", calls)
        self.assertEqual(page.evaluate("launches"), [])
        self.assertTrue(page.is_checked("#optTv"))
        self.assertFalse(page.is_visible("[data-mode=adb]"))
        page.on("dialog", lambda dialog: dialog.accept())
        # 两次在结果返回前离页；旧请求成功、HTTP 失败均不能抢回前台或影响新批次。
        for count in (1, 2):
            page.click("#btnQuick")
            page.wait_for_function("n => launches.length === n", arg=count)
            page.evaluate("location.hash = '#/devices'")
            page.wait_for_selector("#pcStage")
            page.click("#pcStage")
            page.wait_for_selector("#resBody tr")
        page.click("#btnQuick")
        page.wait_for_function("launches.length === 3")
        pending[0].fulfill(json=dict(ok=True, message="OLD_RESULT"))
        pending[1].fulfill(status=500, json=dict(error="OLD_ERROR"))
        page.wait_for_timeout(1050)
        self.assertEqual(page.evaluate("[launches.length, window.returns]"), [3, 0])
        self.assertNotIn("OLD_", page.inner_text("#deviceLog"))
        self.assertTrue(page.is_disabled("#btnQuick"))
        for i, msg in enumerate(("样例通过 Bearer DEMO_SUCCESS", "等待超时 https://fixture.invalid/?token=DEMO_ERROR")):
            page.wait_for_function("i => launches.length > i + 2", arg=i)
            self.assertNotIn("DEMO_", page.inner_text("#quickText"))
            self.assertNotIn("DEMO_", page.evaluate("launches.at(-1)"))
            self.assertIn("等待结果", page.evaluate("launches.at(-1)"))
            self.assertIn("手动返回", page.evaluate("launches.at(-1)"))
            self.assertIn(f"第 {i+1}/2 个源", page.inner_text("#quickText"))
            self.assertEqual(page.get_attribute("#quickPbar", "aria-valuenow"), str(i*50))
            page.evaluate("window.dispatchEvent(new Event('tvbox-resume'))")
            pending[i + 2].fulfill(json=dict(ok=i==0, message=msg))
        page.wait_for_selector("#btnQuick:enabled")
        page.wait_for_timeout(1600)
        self.assertEqual(page.evaluate("window.returns"), 2)
        self.assertEqual([p["tv"] for p in quick], [False] * 3)
        self.assertEqual(page.get_attribute("#quickPbar", "aria-valuenow"), "100")
        self.assertTrue(page.is_visible("#quickPbar"))
        log = page.inner_text("#deviceLog")
        for line in log.splitlines():
            self.assertRegex(line, r"^\d{2}:\d{2}:\d{2}")
        for phrase in ("批次开始", "OK影视", "通过：样例通过", "未通过：等待超时", "完成：通过 1 / 未通过 1 / 共 2"):
            self.assertIn(phrase, log)
        self.assertNotIn("后台播放成功", log)
        self.assertNotIn("DEMO_", log)
        self.assertNotIn("fixture.invalid", log)
        self.assertIn("演示源", log)
        page.uncheck("#optTv")
        page.click("#btnQuick")
        page.wait_for_selector("#quickBar", state="hidden")
        self.assertFalse(page.is_visible("#deviceLog"))
        page.evaluate("location.hash = '#/devices'")
        page.wait_for_selector("#pcStage")
        page.click("#pcForget")
        page.click("#pcForget")
        page.wait_for_selector("#pcStage", state="detached")
        self._assert_clean(errors, unexpected)

    def test_settings_diagnostics_tab_renders_only_local_report(self):
        page, errors, unexpected = self._open("classic")
        report = {
            "summary": {"status": "warn", "counts": {"ok": 2, "warn": 1, "info": 2, "error": 0}},
            "runtime": {"kind": "android", "label": "Android 手机 / 平板"}, "sources": {"total": 3},
            "generatedText": "2026-12-31 14:00:00", "appVersion": "0.5.1",
            "checks": [
                {"id": "data", "title": "数据目录", "status": "ok", "detail": "目录可写"},
                {"id": "sources", "title": "源配置", "status": "warn", "detail": "发现缺失 API 1 个"},
                {"id": "browser", "title": "浏览器探针", "status": "info", "detail": "未配置外部探针"},
            ],
            "text": "TVBox-LAN 诊断摘要\n[需关注] 源配置：发现缺失 API 1 个\n",
        }
        calls = []
        current = [report]
        defaults = {
            "/api/settings": {}, "/api/publish": {}, "/api/creds": {"items": []},
            "/api/rollout": {"config": {}},
            "/api/data-location": {"ok": True, "current": "/data", "editable": False, "reason": "test"},
            "/api/service/status": {"ok": True, "health": {"admin": True, "player": True}, "uptime_ms": 0, "restarts": 0},
        }
        def respond(route):
            path = urlsplit(route.request.url).path
            if path == "/api/diagnostics":
                calls.append(path)
                return route.fulfill(json=current[0])
            if path in base.RESPONSES:
                return route.fulfill(json=base.RESPONSES[path])
            return route.fulfill(json=defaults.get(path, {}))
        page.route("**/api/**", respond)
        page.evaluate("location.hash = '#/settings?tab=diag'")
        page.wait_for_selector("#cDiagnostics .diag-report", timeout=10000)
        text = page.inner_text("#cDiagnostics")
        self.assertIn("需关注", text)
        self.assertIn("运行端 Android 手机 / 平板", text)
        self.assertIn("源 3", text)
        self.assertIn("发现缺失 API 1 个", text)
        self.assertNotIn("SECRET", text)
        self.assertEqual(calls, ["/api/diagnostics"])
        refresh = page.locator("#btnRefreshDiag")
        refresh.focus()
        refresh.click()
        page.wait_for_function("document.activeElement && document.activeElement.id === 'btnRefreshDiag'", timeout=4000)
        self.assertGreaterEqual(len(calls), 2)
        for malformed in (None, {"checks": {}}, {"checks": [None]}, {"checks": [], "text": ""}):
            with self.subTest(malformed=malformed):
                current[0] = malformed
                refresh.click()
                page.wait_for_function("document.querySelector('#cDiagnostics').innerText.includes('诊断摘要暂不可用')")
                self.assertNotIn("读取中", page.inner_text("#cDiagnostics"))
                page.wait_for_function("document.activeElement && document.activeElement.id === 'btnRefreshDiag'", timeout=4000)
        current[0] = report
        refresh.click()
        page.wait_for_selector("#cDiagnostics .diag-report", timeout=4000)
        self._assert_clean(errors, unexpected)

    def test_stage_close_drops_late_results_and_restores_remote_focus(self):
        page, errors, unexpected = self._open("classic")
        pending = []
        page.route("**/api/parsecheck", lambda route: pending.append(route))
        page.evaluate("location.hash = '#/stage'")
        # P2-01：页面就绪信号由旧的 #btnQuick:focus 改为激活模式页签获焦。
        page.wait_for_selector("#modeSeg [data-mode].on:focus")
        if not page.locator("#btnBrowser").is_visible():
            page.locator("#btnAdv").press("Enter")
        with page.expect_request("**/api/parsecheck"):
            page.locator("#btnBrowser").press("Enter")
        page.locator("#brClose").press("Enter")
        page.locator("#btnBrowser:focus").wait_for()
        self.assertEqual(len(pending), 1)
        with page.expect_response("**/api/parsecheck"):
            pending[0].fulfill(json={"running":True, "results":{"late":{"status":"fail"}}})
        page.wait_for_timeout(100)
        self.assertEqual(page.locator("#brResult tbody tr").count(), 0)
        self.assertEqual(page.evaluate("document.activeElement.id"), "btnBrowser")
        self.assertEqual(page.locator("#brCard").get_attribute("data-open"), "0")
        self._assert_clean(errors, unexpected)

    def test_stage_and_browser_use_the_same_evidence_without_starting_scans(self):
        page, errors, unexpected = self._open("classic")
        rows = {
            "bridge": {"status":"bridged", "media":"fixture.m3u8"},
            "found": {"status":"browser", "media":"redacted", "browser":{"ok":True, "media":["redacted"]},
                      "evidence":{"level":"media_found", "reason":"browser_media", "playbackVerified":False}},
            "empty": {"status":"browser", "browser":{"ok":True, "media":[]},
                      "evidence":{"level":"inconclusive", "reason":"no_media"}},
            "no-probe": {"status":"weak", "evidence":{"level":"environment_unavailable", "reason":"probe_unavailable"}},
            "legacy": {"status":"weak"}, "skip": {"status":"skip"}, "failed": {"status":"fail"},
        }
        calls = []
        def respond(route):
            calls.append(route.request.method)
            route.fulfill(json={"results":rows, "finished":"20261230-214100", "done":7, "total":7,
                                "events":[{"kind":"result", "key":"no-probe", "status":"weak"}]})
        page.route("**/api/parsecheck", respond)
        page.evaluate("""() => {
            window.started = window.cancelled = 0;
            window.TVBoxAndroid = {
                startMediaCheck(){ started++; },
                cancelMediaCheck(){ cancelled++; },
                mediaCheckStatus(){ return JSON.stringify({run:started, status:"running"}); }
            };
            location.hash = "#/stage";
        }""")
        # P2-01：默认焦点在激活模式页签，不再自动落到一键检测。
        page.wait_for_selector("#modeSeg [data-mode].on:focus")
        if not page.locator("#btnBrowser").is_visible():
            page.locator("#btnAdv").press("Enter")
        page.locator("#btnBrowser").press("Enter")
        page.wait_for_selector("#brResult tbody tr")
        def verify(selector, summary, log):
            labels = page.locator(selector+" tbody tr td:nth-child(2) .tag").all_text_contents()
            self.assertEqual(labels, ["解析桥发现媒体", "浏览器发现媒体", "待确认", "环境不足", "待确认", "不支持此检测", "检测失败"])
            self.assertEqual(page.locator(selector).inner_text().count("未验证实际播放"), 2)
            text = page.locator(summary).inner_text()
            for needle in ("发现媒体（未实播） 2", "环境不足 1", "待确认 2", "不支持 1", "检测失败 1"):
                self.assertIn(needle, text)
            self.assertIn("环境不足", page.locator(log).inner_text())
        verify("#brResult", "#brProgress", "#brParseLog")
        btn = page.locator("#brMediaCheck button")
        btn.wait_for(state="visible")
        self.assertEqual(page.evaluate("started"), 0)
        btn.press("Enter")
        self.assertEqual(btn.inner_text(), "取消自检")
        page.locator("#brClose").press("Enter")
        self.assertEqual(page.evaluate("cancelled"), 1)
        self.assertEqual(page.evaluate("document.activeElement.id"), "btnBrowser")
        page.evaluate("location.hash = '#/browser'")
        page.wait_for_selector("#parsePanel tbody tr")
        verify("#parsePanel", "#parseProgress", "#parseLog")
        self.assertEqual(calls, ["GET", "GET"])
        self._assert_clean(errors, unexpected)

    def test_probe_health_is_not_selftest_and_results_follow_probe(self):
        page, errors, unexpected = self._open("classic")
        state = {"state":"untested"}
        checks = []
        page.route("**/api/browser/status", lambda r: r.fulfill(json={
            "ok":True, "platform":"docker", "available":True, "playwright":True,
            "canSelftest":True, "diagnostic":state, "version":"0.1.0", "active":0, "max_concurrent":2}))
        def check(route):
            checks.append(route.request.post_data_json)
            if len(checks) == 1:
                route.fulfill(status=503, json={"ok":False, "error":"探针繁忙"})
                return
            state.update(state="passed", checkedAt=1800000000, elapsedMs=562)
            route.fulfill(json={"ok":True, "passed":True, "scope":"offline_selftest", "playbackVerified":False})
        page.route("**/api/browser/selftest", check)
        page.evaluate("location.hash = '#/browser'")
        page.wait_for_selector("#probeRuntimeCheck button")
        self.assertIn("尚未验证", page.inner_text("#probeRuntimeCheck"))
        self.assertEqual(checks, [])
        button = page.locator("#probeRuntimeCheck button")
        button.press("Enter")
        page.wait_for_function("document.querySelector('#probeRuntimeCheck').innerText.includes('繁忙')", timeout=4000)
        button.press("Enter")
        page.wait_for_function("document.querySelector('#probeRuntimeCheck').innerText.includes('562 ms')", timeout=4000)
        self.assertIn("不代表源可播放", page.inner_text("#probeRuntimeCheck"))
        page.evaluate("location.hash = '#/stage?br=1'")
        page.wait_for_selector("#brProbeCheck button", timeout=5000)
        self.assertIn("上次离线自检通过", page.inner_text("#brProbeCheck"))
        self.assertEqual(checks, [{"confirm":True}]*2)
        self._assert_clean(errors, unexpected)

    def test_manifest_check_requires_complete_new_evidence_and_keeps_legacy_wav_only(self):
        page, errors, unexpected = self._open("classic")
        page.evaluate("location.hash = '#/browser'")
        page.wait_for_selector("#browserStatus")
        page.evaluate("""() => {
            window.nextReport = {};
            window.currentReport = {run:0};
            window.TVBoxAndroid = {
                startMediaCheck(){ currentReport = {...nextReport, run:currentReport.run + 1}; },
                cancelMediaCheck(){},
                mediaCheckStatus(){ return JSON.stringify(currentReport); }
            };
            window.dispatchEvent(new Event("tvbox-media-ready"));
        }""")
        holder = page.locator("#nativeMediaCheck")
        button = holder.locator("button")
        button.wait_for()

        def run(report):
            page.evaluate("value => { window.nextReport = value; }", report)
            button.press("Enter")
            page.wait_for_function("document.querySelector('#nativeMediaCheck button').innerText === '本机 WebView 自检'", timeout=3000)
            return holder.locator("[role=status]").inner_text()

        legacy = dict(status="pass", page=True, request=True, elapsedMs=321, provider="83.0.4103.106")
        complete = dict(legacy, manifestSuite=1, hls=True, dash=True, rejectedFake=True, denied=True, playbackVerified=False)
        for status, expected in (("page-load-error", "主页面加载失败 · 错误码 -2"),
                                 ("page-http-error", "主页面 HTTP 错误 403"), ("timeout", "自检超时")):
            result = run(dict(complete, status=status, errorCode=-2, httpStatus=403, provider="143.0"))
            self.assertIn(expected + " · WebView 143.0 · 321 ms", result)
            self.assertNotIn("自检通过", result)
        for stage, hint in (("page-load", " · 等待主页面加载"), ("page-title", " · 等待页面标题"),
                            ("probe-state", " · 等待媒体与清单判定"), ("unknown-marker", ""), ("constructor", ""), (None, "")):
            report = dict(complete, status="timeout", provider="143.0", elapsedMs=15004)
            if stage is not None:
                report["errorStage"] = stage
            self.assertEqual(run(report), "自检超时" + hint + " · WebView 143.0 · 15004 ms")
        self.assertNotIn("HLS", run(legacy))
        text = run(complete)
        self.assertIn("自检通过", text)
        self.assertIn("未验证实际源播放。 · WebView 83.0.4103.106 · 321 ms", text)
        self.assertIn("HLS / DASH", text)
        for key in ("manifestSuite", "hls", "dash", "rejectedFake", "denied", "playbackVerified"):
            with self.subTest(missing=key):
                self.assertNotIn("自检通过", run({k: v for k, v in complete.items() if k != key}))
        for changed in ({"manifestSuite": 2}, {"denied": 1}, {"hls": "true"}, {"dash": False},
                        {"rejectedFake": False}, {"playbackVerified": True}, {"request": False}):
            with self.subTest(changed=changed):
                self.assertNotIn("自检通过", run(dict(complete, **changed)))
        self.assertIn("清单", run(dict(complete, status="manifest-error")))
        self._assert_clean(errors, unexpected)

    def test_native_webview_check_is_explicit_and_not_playback_evidence(self):
        page, errors, unexpected = self._open("classic")
        page.evaluate("location.hash = '#/browser'")
        page.wait_for_selector("#browserStatus")
        holder = page.locator("#nativeMediaCheck")
        self.assertEqual(holder.locator("button").count(), 0)
        page.evaluate("""() => {
            window.state = {run: 1, status:"pass", page:true, request:true};
            window.started = window.cancelled = 0;
            window.TVBoxAndroid = {
                startMediaCheck(){ started++; },
                cancelMediaCheck(){ cancelled++; },
                mediaCheckStatus(){ return JSON.stringify(state); }
            };
            window.dispatchEvent(new Event("tvbox-media-ready"));
        }""")
        button = holder.locator("button")
        self.assertEqual(page.evaluate("started"), 0)
        button.press("Enter")
        page.wait_for_timeout(420)
        self.assertEqual(button.inner_text(), "取消自检", "stale success must not pass a new run")
        page.evaluate("state = {run:2, status:'pass', page:true, request:false}")
        page.wait_for_function("document.querySelector('#nativeMediaCheck').textContent.includes('未确认')")
        button.press("Enter")
        page.evaluate("state = {run:3, status:'pass', page:true, request:true, provider:'83.0.4103.106'}")
        page.wait_for_function("document.querySelector('#nativeMediaCheck').textContent.includes('自检通过')")
        self.assertIn("未验证实际源播放", holder.inner_text())
        self.assertIn("83.0.4103.106", holder.inner_text())
        # WebView 83 ignores flex gap. The focus halo must not cover the first glyph.
        page.add_style_tag(content="#nativeMediaCheck .row { gap: 0 !important; }")
        self.assertTrue(holder.evaluate("""el => {
            const button = el.querySelector("button").getBoundingClientRect();
            const note = el.querySelector("[role=status]").getBoundingClientRect();
            return note.left - button.right >= 10 || note.top - button.bottom >= 10;
        }"""))
        self.assertTrue(page.locator("#btnSniff").is_disabled())
        button.press("Enter")
        button.press("Enter")
        self.assertEqual(page.evaluate("cancelled"), 1)
        button.press("Enter")
        page.evaluate("location.hash = '#/dashboard'")
        page.wait_for_function("cancelled === 2")
        self._assert_clean(errors, unexpected)

    def test_webview_rebind_background_and_retry(self):
        page, errors, unexpected = self._open("apple")
        page.evaluate("""() => {
            window.calls = [];
            window.injectBridge = name => {
                const bridge = {
                    state: {},
                    startMediaCheck(){ calls.push(name + ":start"); },
                    cancelMediaCheck(){ calls.push(name + ":cancel"); },
                    mediaCheckStatus(){ return JSON.stringify(this.state); }
                };
                window.TVBoxAndroid = bridge;
                window.dispatchEvent(new Event("tvbox-media-ready"));
                return bridge;
            };
            window.first = injectBridge("first");
            location.hash = "#/browser";
        }""")
        button = page.locator("#nativeMediaCheck button")
        button.press("Enter")
        page.evaluate("""() => {
            window.second = injectBridge("second");
            first.state = {run:1, status:"pass", page:true, request:true};
        }""")
        page.wait_for_function("document.querySelector('#nativeMediaCheck').innerText.includes('重新')", timeout=2500)
        self.assertNotIn("自检通过", page.inner_text("#nativeMediaCheck"))
        self.assertEqual(page.evaluate("calls"), ["first:start", "first:cancel"])
        button.press("Enter")
        page.evaluate("""() => {
            Object.defineProperty(document, "hidden", {configurable:true, value:true});
            document.dispatchEvent(new Event("visibilitychange"));
            window.dispatchEvent(new Event("pagehide"));
            second.state = {run:2, status:"pass", page:true, request:true};
            delete document.hidden;
            document.dispatchEvent(new Event("visibilitychange"));
        }""")
        self.assertIn("已取消", page.inner_text("#nativeMediaCheck"))
        self.assertEqual(page.evaluate("calls"), ["first:start", "first:cancel", "second:start", "second:cancel"])
        button.press("Enter")
        page.evaluate("second.state = {run:3, status:'pass', page:true, request:true, elapsedMs:128}")
        page.wait_for_function("document.querySelector('#nativeMediaCheck').innerText.includes('自检通过')", timeout=3000)
        self.assertIn("128 ms", page.inner_text("#nativeMediaCheck"))
        self.assertIn("未验证实际源播放", page.inner_text("#nativeMediaCheck"))
        self.assertEqual(page.evaluate("calls.length"), 5)
        self.assertEqual(button.count(), 1)
        self._assert_clean(errors, unexpected)

    def test_android_bridge_and_probe_are_independent(self):
        page, errors, unexpected = self._open("classic")
        self.assertIn("只检查能否取得播放地址", page.inner_text("#healthBox"))
        state = {"ok": True, "platform": "android", "available": False,
                 "configured": False, "parseBridgeConfigured": False}
        page.route("**/api/browser/status", lambda route: route.fulfill(json=state))
        page.evaluate("location.hash = '#/stage?br=1'")
        page.wait_for_function("document.querySelector('#brProbeNote')?.innerText.includes('未配置解析桥')")
        self.assertIn("仅用于离线自检", page.inner_text("#brProbeNote"))
        state["parseBridgeConfigured"] = True
        page.evaluate("location.hash = '#/browser'")
        page.wait_for_function("document.querySelector('#browserStatus')?.innerText.includes('已配置的解析桥')")
        self.assertNotIn("只检查能否取得播放地址", page.inner_text("#browserStatus"))
        self.assertTrue(page.locator("#btnSniff").is_disabled())
        state.update(parseBridgeConfigured=False, configured=True, available=True, playwright=True)
        page.locator("[data-refresh-status]").click()
        page.wait_for_function("document.querySelector('#browserStatus').innerText.includes('探针已连接')")
        self.assertNotIn("解析桥", page.inner_text("#browserStatus"))
        self.assertTrue(page.locator("#btnSniff").is_enabled())
        self._assert_clean(errors, unexpected)

    def test_legacy_webview_browser_trends_and_update_failure(self):
        page, errors, unexpected = self._open("classic")
        page.evaluate("delete Element.prototype.replaceChildren")
        page.evaluate("location.hash = '#/browser'")
        page.wait_for_selector("#browserStatus", timeout=5000)
        text = page.inner_text("#browserStatus")
        self.assertIn("在线探针未启用", text)
        self.assertIn("未配置解析桥", text)
        self.assertIn("不验证实播", text)
        self.assertTrue(page.locator("#btnSniff").is_disabled())
        page.evaluate("location.hash = '#/trends'")
        page.wait_for_selector("[data-range]", timeout=5000)
        self.assertIn("还没有健康趋势数据", page.locator("#page").inner_text())
        # Metadata without an asset exercises the unavailable-update cleanup.
        page.evaluate("location.hash = '#/update'")
        page.wait_for_function("document.querySelector('#updInfo')?.textContent === '未能确认最新版本'", timeout=5000)
        self.assertIn("暂无安装包", page.locator("#updAsset").inner_text())
        self._assert_clean(errors, unexpected)

    def test_tv_10foot_tokens_single_nav_targets_and_help(self):
        TARGETS = ".content .btn, .content .seg-btn, .content select, .content .chip, .content .subtab, .content .switch, .content .lib-check, .topbar .icon-btn, .bottomnav .bn-item, .content .tv-action-more, .content input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=file]):not([type=range])"
        for ui in ("classic", "apple"):
            with self.subTest(theme=ui):
                page, errors, unexpected = self._open(ui)
                m = page.evaluate("""() => {
                  const v=(e)=>{const c=getComputedStyle(e),r=e.getBoundingClientRect();return c.display!=="none"&&c.visibility!=="hidden"&&r.width>0&&r.height>0&&r.right>0&&r.left<innerWidth;};
                  const c=document.querySelector(".content"), sb=document.querySelector("#sideNav"), tb=document.querySelector(".topbar");
                  const bn=document.querySelector(".bottomnav");
                  const deck=[...document.querySelectorAll(".bottomnav .bn-item")].filter(v);
                  const els=[...document.querySelectorAll(".content .btn, .content .seg-btn, .content select, .content .chip, .content .subtab, .content .switch, .content .lib-check, .topbar .icon-btn, .bottomnav .bn-item")].filter(v);
                  const bad=els.map(e=>{const r=e.getBoundingClientRect();return {tag:e.tagName.toLowerCase(),cls:(e.className||"").toString().slice(0,24),w:Math.round(r.width),h:Math.round(r.height),text:(e.textContent||"").trim().slice(0,12)};}).filter(x=>x.w<55.9||x.h<55.9);
                  return {tv:document.documentElement.classList.contains("tv-mode"), bodyFs:getComputedStyle(document.body).fontSize, bodyFw:getComputedStyle(document.body).fontWeight, pad:getComputedStyle(c).paddingLeft, padB:getComputedStyle(c).paddingBottom, sideVis:v(sb), bottom:v(bn), deckN:deck.length, deckFs:deck.length?getComputedStyle(deck[0]).fontSize:"", deckH:deck.length?Math.round(deck[0].getBoundingClientRect().height):0, topH:Math.round(tb.getBoundingClientRect().height), eyebrow:getComputedStyle(document.querySelector(".topbar .eyebrow")).display, bad, sw:document.documentElement.scrollWidth};
                }""")
                self.assertTrue(m["tv"])
                self.assertEqual(m["bodyFs"], "20px")
                self.assertEqual(m["bodyFw"], "500")
                self.assertEqual(m["pad"], "40px")
                self.assertEqual(m["padB"], "120px", "TV content must reserve space for the bottom deck")
                self.assertFalse(m["sideVis"], "TV must hide the sidebar (C design)")
                self.assertTrue(m["bottom"], "TV must show the bottom deck as sole primary nav")
                self.assertEqual(m["deckN"], 5, "bottom deck should expose 5 primary entries")
                self.assertEqual(m["deckFs"], "19px")
                self.assertGreaterEqual(m["deckH"], 56)
                self.assertEqual(m["eyebrow"], "none")
                self.assertLessEqual(m["topH"], 110)
                self.assertEqual(m["bad"], [], "TV controls below 56px")
                self.assertEqual(m["sw"], 1280)
                # help: single column, table fits, 20px body
                page.evaluate("location.hash = '#/help'")
                page.wait_for_selector(".help-grid", timeout=8000)
                page.wait_for_timeout(300)
                h = page.evaluate("""() => { const g=document.querySelector(".help-grid"), t=document.querySelector(".help-table"), sc=t&&t.closest(".scroll"); return {cols:getComputedStyle(g).gridTemplateColumns.split(" ").length, tw:Math.round(t.getBoundingClientRect().width), cw:sc?Math.round(sc.clientWidth):0, sw:document.documentElement.scrollWidth, title:getComputedStyle(document.querySelector(".help-hero h2")).fontSize, moreOn:document.querySelector("#bnMore").classList.contains("on"), moreExpanded:document.querySelector("#bnMore").getAttribute("aria-expanded")}; }""")
                self.assertEqual(h["cols"], 1)
                self.assertLessEqual(h["tw"], h["cw"] + 1)
                self.assertEqual(h["sw"], 1280)
                self.assertEqual(h["title"], "32px")
                self.assertTrue(h["moreOn"], "Help is an overflow route and should light up 更多")
                self.assertEqual(h["moreExpanded"], "false")
                self._assert_clean(errors, unexpected)

    def test_stage_and_library_tv_simplified_views(self):
        page, errors, unexpected = self._open("classic")
        # --- stage: TV pages 4 rows; 更多 reveals; page changes keep expansion state ---
        page.evaluate("location.hash = '#/stage'")
        page.wait_for_selector("#resBody tr", timeout=8000)
        page.wait_for_timeout(900)
        vis = lambda sel: page.evaluate("(sel) => [...document.querySelectorAll(sel)].filter(e=>{const c=getComputedStyle(e), r=e.getBoundingClientRect(); return c.display!=='none' && c.visibility!=='hidden' && r.width>0 && r.height>0;}).length", sel)
        self.assertFalse(page.is_visible("[data-mode=adb]"))
        self.assertFalse(page.is_visible("#adbPane"))
        self.assertEqual(vis("#resBody tr"), 4)
        self.assertEqual(vis("#resBody button"), 8)
        self.assertEqual(vis("#resBody .tv-action-more"), 4)
        self.assertTrue(page.locator("#tvRowsTools").is_visible())
        self.assertEqual(page.inner_text("#tvRowsHint"), "第 1 / 3 页 · 1–4 / 12 条")
        self.assertEqual(page.locator("#tvShowAllRows").count(), 0)
        first_more = page.locator("#resBody .tv-action-more").first
        self.assertTrue(first_more.is_visible())
        first_more.click()
        page.wait_for_timeout(200)
        self.assertEqual(first_more.get_attribute("aria-expanded"), "true")
        self.assertEqual(first_more.inner_text(), "收起")
        self.assertGreaterEqual(vis("#resBody tr:first-child .tv-secondary"), 1)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.classList.contains('tv-secondary')"), "更多 should move focus to the first revealed enabled action")
        nxt = page.locator('#tvRowsTools [data-page="1"]')
        nxt.click()
        page.wait_for_timeout(250)
        self.assertEqual(vis("#resBody tr"), 4)
        self.assertEqual(page.inner_text("#tvRowsHint"), "第 2 / 3 页 · 5–8 / 12 条")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.page"), "1")
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.check"), "s4")
        page.locator('#tvRowsTools [data-page="last"]').click()
        page.wait_for_timeout(250)
        self.assertEqual(vis("#resBody tr"), 4)
        self.assertEqual(page.inner_text("#tvRowsHint"), "第 3 / 3 页 · 9–12 / 12 条")
        self.assertEqual(page.get_attribute('#tvRowsTools [data-page="last"]', "aria-disabled"), "true")
        self.assertEqual(first_more.get_attribute("aria-expanded"), "true")
        page.locator('#tvRowsTools [data-page="-1"]').click()
        page.wait_for_timeout(250)
        self.assertEqual(page.inner_text("#tvRowsHint"), "第 2 / 3 页 · 5–8 / 12 条")
        page.locator('#tvRowsTools [data-page="first"]').click()
        page.wait_for_timeout(250)
        self.assertEqual(page.inner_text("#tvRowsHint"), "第 1 / 3 页 · 1–4 / 12 条")
        self.assertGreaterEqual(vis("#resBody tr:first-child .tv-secondary"), 1)
        first_more.click()
        page.wait_for_timeout(200)
        self.assertEqual(first_more.get_attribute("aria-expanded"), "false")
        self.assertEqual(vis("#resBody button"), 8)
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 1280)
        # --- library: 6 cards, 2 primary actions per card; 更多 reveals; 显示本页全部 toggles ---
        page.evaluate("location.hash = '#/library'")
        page.wait_for_selector("#libGrid .lib-card", timeout=8000)
        page.wait_for_timeout(900)
        self.assertEqual(vis("#libGrid .lib-card"), 6)
        self.assertEqual(vis("#libGrid button"), 12)
        self.assertTrue(page.locator("#tvShowAllLib").is_visible())
        self.assertEqual(page.locator("#tvShowAllLib").inner_text(), "显示本页全部（8）")
        card = page.locator("#libGrid .lib-card").first
        card.locator(".tv-action-more").click()
        page.wait_for_timeout(300)
        self.assertEqual(card.locator(".tv-action-more").get_attribute("aria-expanded"), "true")
        self.assertEqual(card.locator("button:visible").count(), 7)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.classList.contains('tv-secondary')"), "更多 should move focus to the first revealed enabled action")
        page.click("#tvShowAllLib")
        page.wait_for_timeout(250)
        self.assertEqual(vis("#libGrid .lib-card"), 8)
        self.assertEqual(page.locator("#tvShowAllLib").inner_text(), "收起列表")
        page.click("#tvShowAllLib")
        page.wait_for_timeout(250)
        self.assertEqual(vis("#libGrid .lib-card"), 6)
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 1280)
        self._assert_clean(errors, unexpected)

    def test_tv_dpad_initial_focus_does_not_hide_kpi_and_expands_more(self):
        page, errors, unexpected = self._open("classic")
        # focusPageStart must not scroll visible first-screen content under the sticky topbar.
        topbar_bottom = page.evaluate("document.querySelector('.topbar').getBoundingClientRect().bottom")
        kpi_top = page.evaluate("document.querySelector('#kpis .kpi').getBoundingClientRect().top")
        self.assertGreaterEqual(kpi_top, topbar_bottom - 1, "KPI row is hidden under the topbar on TV entry")
        self.assertEqual(page.evaluate("window.scrollY"), 0)
        page.evaluate("location.hash = '#/stage'")
        page.wait_for_selector("#resBody tr", timeout=8000)
        page.wait_for_timeout(1000)
        # P2-01：默认焦点是只切换视图的激活模式页签，直接确认不会发起检测。
        self.assertTrue(page.locator("#modeSeg [data-mode].on").evaluate("el => el === document.activeElement"),
                        "stage should autofocus the active detection-mode tab on TV")
        self.assertNotEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(160)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick",
                         "P2-01: one DOWN from the active mode tab must reach 一键检测")
        reached = False
        checked_summary = False
        for _ in range(12):
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(120)
            if not checked_summary and page.locator("#fltDate:focus").count():
                page.keyboard.press("ArrowUp")
                self.assertEqual(page.locator("#provFilters > summary:focus").count(), 1)
                for opened in (False, True):
                    page.keyboard.press("Enter")
                    self.assertEqual(page.locator("#provFilters").evaluate("el => el.open"), opened)
                    self.assertEqual(page.locator("#provFilters > summary:focus").count(), 1)
                page.keyboard.press("ArrowDown")
                self.assertEqual(page.locator("#fltDate:focus").count(), 1)
                checked_summary = True
            if page.evaluate("document.activeElement && document.activeElement.matches('[data-check]')"):
                reached = True
                break
        self.assertTrue(checked_summary, "Expected to reach the classification filters")
        self.assertTrue(reached, "D-pad should reach the first row 检测 button")
        self.assertTrue(page.locator("#resBody tr:first-child [data-check]").evaluate("el => el === document.activeElement"),
                        "Down from search must not skip earlier rows")
        # 检测 → Right → 更多 → Enter expands and focuses the first secondary action.
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(200)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.classList.contains('tv-action-more')"), "D-pad Right should reach 更多")
        page.keyboard.press("Enter")
        page.wait_for_timeout(250)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.classList.contains('tv-secondary')"), "OK on 更多 should focus the first revealed action")
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.closest('tr').querySelector('.tv-action-more').getAttribute('aria-expanded') === 'true'"),
                        "the focused row's 更多 must be expanded after OK")
        self._assert_clean(errors, unexpected)

    def test_snapshot_failure_remains_actionable_without_success_notice(self):
        page, errors, unexpected = self._open("classic")
        calls = []
        def fail(route):
            calls.append(route.request.method)
            route.fulfill(json={"ok":False,"error":"健康数据暂不可读，未生成今日快照。"})
        page.route("**/api/health/trend/snapshot", fail)
        page.evaluate("location.hash = '#/trends'")
        page.locator("[data-snap]").press("Enter")
        page.wait_for_selector(".toast.err", timeout=3000)
        self.assertIn("未生成今日快照", page.locator(".toast.err").inner_text())
        self.assertNotIn("已生成今日快照", page.locator(".toast-wrap").inner_text())
        self.assertEqual(page.locator("[data-snap]:focus").count(), 1)
        self.assertEqual(calls, ["POST"])
        self._assert_clean(errors, unexpected)

    def test_quality_review_and_negative_chart_without_source_writes(self):
        for theme in ("classic", "apple"):
            with self.subTest(theme=theme):
                page, errors, unexpected = self._open(theme)
                methods = []
                review = {"asOf":"2026-12-31", "total":5,
                          "counts":{"repeated_play_failure":1, "declining":1, "watch":1, "stable":1, "insufficient":1},
                          "items":[{"key":"k1","name":"星河 <测试>","reason":"repeated_play_failure",
                                    "from":20,"to":-30,"newFailures":5,"newPlayFailures":3},
                                   {"key":"k2","name":"长河","reason":"declining",
                                    "from":30,"to":10,"newFailures":2,"newPlayFailures":0}]}
                def respond(route):
                    methods.append(route.request.method)
                    if "key=" in route.request.url:
                        return route.fulfill(json={"key":"k1", "name":"星河 <测试>",
                            "points":[{"date":"2026-12-31","s":-30,"st":"bad"}]})
                    days = [{"date":f"2026-12-{day}","scored":3,"total":5,"avg":score} for day, score in ((29,0),(30,-10),(31,-30))]
                    if "days=7" in route.request.url:
                        days = [dict(days[0], date="2026-12-26"), dict(days[0], date="2026-12-28"),
                                dict(days[0], scored=0), days[1], days[2]]
                    route.fulfill(json={"days":days,"review":review})
                page.route("**/api/health/trend?*", respond)
                page.evaluate("location.hash = '#/trends'")
                page.wait_for_selector("#trendReview button")
                review_box = page.locator("#trendReview")
                for text in ("建议复核 2", "继续观察 1", "证据不足 1", "新增 3 次", "星河 <测试>"):
                    self.assertIn(text, review_box.inner_text())
                ys = page.locator('svg[aria-label="每日平均健康分趋势"] circle').evaluate_all("xs => xs.map(x => +x.getAttribute('cy'))")
                self.assertLess(ys[0], ys[1])
                self.assertLess(ys[1], ys[2])
                page.locator('[data-range="7"]').press("Enter")
                page.wait_for_selector('[data-range="7"].on:focus', timeout=4000)
                chart = page.locator('svg[aria-label="每日平均健康分趋势"]')
                self.assertEqual(chart.locator("circle").count(), 4)
                self.assertEqual(chart.locator("path").count(), 1)
                page.keyboard.press("ArrowDown")
                page.wait_for_selector("#trendReview button:focus", timeout=3000)
                page.keyboard.press("Enter")
                page.wait_for_selector(".drawer .dbody table", timeout=4000)
                self.assertIn("星河 <测试>", page.locator(".drawer").inner_text())
                page.keyboard.press("Escape")
                page.wait_for_selector("#trendReview button:focus",timeout=4000)
                self.assertEqual(methods, ["GET", "GET", "GET"])
                self._assert_clean(errors, unexpected)

    def test_tv_search_all_pages_recents_and_return(self):
        for theme in ("classic", "apple"):
            with self.subTest(theme=theme):
                page, errors, unexpected = self._open(theme)
                def press(key):
                    page.keyboard.press(key)
                def open_search():
                    page.locator("#btnSearch").press("Enter")
                    page.wait_for_selector("#gsInput:focus", timeout=3000)
                    self.assertEqual(page.locator("#gsModal[data-tv-modal=search]").count(), 1)
                open_search()
                items = page.locator("#gsList button")
                self.assertEqual(items.count(), 18)
                self.assertEqual(items.locator(".gs-label").all_text_contents(),
                                 page.locator("#sideNav .nav a span:first-of-type").all_text_contents())
                for i in range(18):
                    press("ArrowDown")
                    self.assertTrue(items.nth(i).evaluate("el => el === document.activeElement"))
                self.assertTrue(items.last.evaluate("""el => {
                    const r = el.getBoundingClientRect(), b = el.parentNode.getBoundingClientRect();
                    return r.height >= 56 && r.top >= b.top - 1 && r.bottom <= b.bottom + 1;
                }"""))
                press("ArrowLeft")
                self.assertEqual(page.evaluate("document.activeElement.id"), "gsInput")
                press("ArrowDown")
                press("ArrowDown")
                press("Enter")
                page.wait_for_selector("#page .help-grid")
                self.assertEqual(page.evaluate("location.hash"), "#/help")
                self.assertIsNone(page.evaluate("history.state?.__tvboxSearch || null"))
                open_search()
                self.assertEqual(items.count(), 18)
                self.assertEqual(items.first.locator(".gs-kind").inner_text(), "最近")
                self.assertEqual(items.first.locator(".gs-sub").inner_text(), "#/help")
                press("ArrowRight")
                self.assertEqual(page.evaluate("document.activeElement.id"), "gsForget")
                press("Enter")
                self.assertEqual(page.evaluate("document.activeElement.id"), "gsInput")
                self.assertFalse(page.is_visible("#gsForget"))
                self.assertEqual(items.first.locator(".gs-sub").inner_text(), "#/dashboard")
                page.evaluate("history.back()")
                page.wait_for_selector("#btnSearch:focus", timeout=4000)
                self.assertEqual(page.locator("[data-tv-modal]").count(), 0)
                self._assert_clean(errors, unexpected)

    def test_tv_recent_queries_are_reused_cleared_and_not_stored_on_escape(self):
        page, errors, unexpected = self._open("classic")
        page.route("**/api/library?*", lambda r: r.fulfill(json={"items":[{"name":"结果甲","key":"recent","status":"ok"}]}))
        def open_search():
            page.locator("#btnSearch").press("Enter")
            page.wait_for_selector("#gsInput:focus", timeout=3000)
        def type_query(q):
            page.keyboard.press("Enter")
            page.wait_for_function("!document.getElementById('gsInput').readOnly")
            with page.expect_response("**/api/library?*", timeout=5000):
                page.fill("#gsInput", q)
            page.wait_for_selector("#gsList button", timeout=5000)
        open_search()
        self.assertFalse(page.is_visible("#gsRecent"))
        self.assertFalse(page.is_visible("#gsForget"))
        type_query("庆余年 测试")
        self.assertFalse(page.is_visible("#gsRecent"))
        self.assertEqual(page.locator("#gsList button").count(), 1)
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.locator("#gsList button:focus .gs-label").inner_text(), "结果甲")
        page.keyboard.press("Enter")
        page.wait_for_function("location.hash.startsWith('#/library')")
        self.assertEqual(json.loads(page.evaluate("localStorage.getItem('tvbox.search.recentQueries')")), ["庆余年 测试"])
        open_search()
        self.assertTrue(page.is_visible("#gsRecent"))
        geometry = page.evaluate("""() => {
            const modal = document.getElementById("gsModal").getBoundingClientRect();
            const box = document.getElementById("gsRecent").getBoundingClientRect();
            const chip = document.querySelector("#gsRecent button").getBoundingClientRect();
            return {chipHeight: chip.height, chipTop: chip.top, chipBottom: chip.bottom,
                    boxTop: box.top, boxBottom: box.bottom, modalBottom: modal.bottom, viewport: innerHeight};
        }""")
        self.assertGreaterEqual(geometry["chipHeight"], 56)
        self.assertGreaterEqual(geometry["chipTop"], geometry["boxTop"] - 1)
        self.assertLessEqual(geometry["chipBottom"], geometry["boxBottom"] + 1)
        self.assertLessEqual(geometry["modalBottom"], geometry["viewport"] + 1)
        page.set_viewport_size({"width": 960, "height": 540})
        page.wait_for_timeout(250)
        small = page.evaluate("""() => {
            const modal = document.getElementById("gsModal").getBoundingClientRect();
            const box = document.getElementById("gsRecent").getBoundingClientRect();
            const chip = document.querySelector("#gsRecent button").getBoundingClientRect();
            return {chipHeight: chip.height, chipTop: chip.top, chipBottom: chip.bottom,
                    boxTop: box.top, boxBottom: box.bottom, modalBottom: modal.bottom, viewport: innerHeight};
        }""")
        self.assertGreaterEqual(small["chipHeight"], 56)
        self.assertGreaterEqual(small["chipTop"], small["boxTop"] - 1)
        self.assertLessEqual(small["chipBottom"], small["boxBottom"] + 1)
        self.assertLessEqual(small["modalBottom"], small["viewport"] + 1)
        page.set_viewport_size({"width": 1280, "height": 720})
        page.wait_for_timeout(250)
        chips = page.locator("#gsRecent button")
        self.assertEqual(chips.count(), 1)
        self.assertEqual(chips.first.inner_text(), "庆余年 测试")
        page.keyboard.press("ArrowDown")
        self.assertTrue(chips.first.evaluate("el => el === document.activeElement"))
        with page.expect_response("**/api/library?*", timeout=5000):
            page.keyboard.press("Enter")
        self.assertEqual(page.input_value("#gsInput"), "庆余年 测试")
        self.assertFalse(page.is_visible("#gsRecent"))
        page.wait_for_selector("#gsList button", timeout=5000)
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        page.wait_for_function("location.hash.startsWith('#/library')")
        self.assertEqual(json.loads(page.evaluate("localStorage.getItem('tvbox.search.recentQueries')")), ["庆余年 测试"])
        open_search()
        type_query("指南")
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.locator("#gsList button:focus .gs-kind").inner_text(), "页面")
        page.keyboard.press("Enter")
        page.wait_for_selector("#page .help-grid", timeout=5000)
        open_search()
        chips = page.locator("#gsRecent button")
        self.assertEqual(chips.count(), 2)
        self.assertEqual(page.locator("#gsList button").first.locator(".gs-kind").inner_text(), "最近")
        self.assertEqual(page.locator("#gsList button").first.locator(".gs-sub").inner_text(), "#/help")
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.evaluate("document.activeElement.id"), "gsForget")
        page.keyboard.press("Enter")
        self.assertFalse(page.is_visible("#gsRecent"))
        self.assertFalse(page.is_visible("#gsForget"))
        self.assertEqual(page.locator("#gsList button").first.locator(".gs-sub").inner_text(), "#/dashboard")
        self.assertEqual(json.loads(page.evaluate("localStorage.getItem('tvbox.search.recentQueries')")), [])
        type_query("未提交的查询")
        page.keyboard.press("Escape")
        page.wait_for_selector("#btnSearch:focus", timeout=3000)
        self.assertEqual(json.loads(page.evaluate("localStorage.getItem('tvbox.search.recentQueries')")), [])
        self._assert_clean(errors, unexpected)

    def test_tv_recent_queries_are_capped_escaped_and_keyboard_scrollable(self):
        page, errors, unexpected = self._open("classic")
        seed = ["<img src=x onerror=window.__recentXss=1>"] + ["很长的最近查询%02d" % i + "长" * 55 for i in range(8)]
        page.evaluate("qs => localStorage.setItem('tvbox.search.recentQueries', JSON.stringify(qs))", seed)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#page .quick-link", timeout=15000)
        page.wait_for_selector("html.tv-mode", timeout=8000)
        page.wait_for_timeout(1000)
        page.locator("#btnSearch").press("Enter")
        page.wait_for_selector("#gsInput:focus", timeout=3000)
        chips = page.locator("#gsRecent button")
        self.assertEqual(chips.count(), 6)
        self.assertEqual(chips.first.inner_text(), seed[0])
        self.assertIsNone(page.evaluate("window.__recentXss || null"))
        self.assertEqual(page.locator("#gsRecent img").count(), 0)
        long_chip = page.evaluate("""() => {
            const box = document.getElementById("gsRecent").getBoundingClientRect();
            const chip = document.querySelector("#gsRecent button:last-child");
            const label = chip.querySelector(".gs-recent-label");
            return {chipWidth: chip.getBoundingClientRect().width, boxWidth: box.width,
                    labelScroll: label.scrollWidth, labelClient: label.clientWidth};
        }""")
        self.assertLessEqual(long_chip["chipWidth"], long_chip["boxWidth"] + 1)
        self.assertGreater(long_chip["labelScroll"], long_chip["labelClient"])
        page.keyboard.press("ArrowDown")
        self.assertTrue(chips.first.evaluate("el => el === document.activeElement"))
        for _ in range(5):
            page.keyboard.press("ArrowRight")
        self.assertEqual(page.evaluate("document.activeElement.textContent"), seed[5])
        visible = page.evaluate("""() => {
            const box = document.getElementById("gsRecent");
            const r = document.activeElement.getBoundingClientRect();
            const b = box.getBoundingClientRect();
            return {left: r.left, right: r.right, boxLeft: b.left, boxRight: b.right, scrollLeft: box.scrollLeft};
        }""")
        self.assertGreater(visible["scrollLeft"], 0)
        self.assertGreaterEqual(visible["left"], visible["boxLeft"] - 1)
        self.assertLessEqual(visible["right"], visible["boxRight"] + 1)
        page.keyboard.press("Escape")
        page.wait_for_selector("#btnSearch:focus", timeout=3000)
        page.locator("#btnSearch").press("Enter")
        page.wait_for_selector("#gsInput:focus", timeout=3000)
        self.assertEqual(page.evaluate("document.getElementById('gsRecent').scrollLeft"), 0)
        first_visible = page.evaluate("""() => {
            const box = document.getElementById("gsRecent").getBoundingClientRect();
            const r = document.querySelector("#gsRecent button").getBoundingClientRect();
            return {left: r.left, right: r.right, boxLeft: box.left, boxRight: box.right};
        }""")
        self.assertGreaterEqual(first_visible["left"], first_visible["boxLeft"] - 1)
        self.assertLessEqual(first_visible["right"], first_visible["boxRight"] + 1)
        self._assert_clean(errors, unexpected)

    def test_tv_search_empty_results_recovery_and_delayed_runtime(self):
        page, errors, unexpected = self._open("classic")
        requests = []
        page.route(ORIGIN + "/api/runtime", lambda r: requests.append(r))
        page.route("**/api/library?*", lambda r: r.fulfill(json={"items":[]}))
        page.goto(ORIGIN + "/?nosse=1&gs=open#/dashboard", wait_until="domcontentloaded")
        page.wait_for_selector("#gsInput:focus", timeout=5000)
        self.assertFalse(page.is_visible("#gsClose"))
        self.assertTrue(requests)
        for req in requests:
            req.fulfill(json=TV_RUNTIME)
        page.wait_for_selector("#gsModal[data-tv-modal=search] #gsClose", timeout=5000)
        self.assertEqual(page.locator("#gsList button").count(), 18)
        page.keyboard.press("Enter")
        with page.expect_response("**/api/library?*", timeout=5000):
            page.fill("#gsInput", "no-matching-page")
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.evaluate("document.activeElement.id"), "gsClear")
        page.keyboard.press("Enter")
        self.assertEqual(page.locator("#gsList button").count(), 18)
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.evaluate("document.activeElement.id"), "gsClose")
        page.keyboard.press("Enter")
        page.wait_for_selector("#gsModal[hidden]", state="attached")
        self.assertFalse(page.evaluate("document.querySelector('.app').inert"))
        self._assert_clean(errors, unexpected)

    def test_search_late_results_cannot_replace_new_query_or_reopen_dialog(self):
        page, errors, unexpected = self._open("classic")
        pending = []
        page.route("**/api/library?*", lambda r: pending.append(r))
        page.locator("#btnSearch").press("Enter")
        page.keyboard.press("Enter")
        field = page.locator("#gsInput")
        page.wait_for_function("!document.getElementById('gsInput').readOnly")
        for query in ("first-query", "second-query"):
            with page.expect_request("**/api/library?*", timeout=4000):
                field.fill(query)
        def settle(i, name):
            # A request event can precede its route callback. Drain events until it is queued.
            for _ in range(100):
                if len(pending) > i:
                    break
                page.wait_for_timeout(20)
            self.assertGreater(len(pending), i)
            with page.expect_response("**/api/library?*", timeout=4000):
                pending[i].fulfill(json={"items":[{"name":name,"key":"test","status":"ok"}]})
            page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        settle(1,"正确结果")
        page.wait_for_selector("#gsList button")
        page.keyboard.press("ArrowDown")
        settle(0,"旧结果")
        self.assertEqual(page.locator("#gsList button:focus .gs-label").inner_text(), "正确结果")
        page.keyboard.press("ArrowLeft")
        page.keyboard.press("ArrowRight")
        page.keyboard.press("Enter")
        self.assertEqual(field.input_value(), "")
        self.assertEqual(page.locator("#gsList button").count(), 18)
        field.press("Enter")
        with page.expect_request("**/api/library?*", timeout=4000):
            field.fill("last-query")
        page.keyboard.press("Escape")
        page.wait_for_selector("#btnSearch:focus")
        settle(2,"迟到结果")
        self.assertEqual(page.locator("#gsList").text_content(), "")
        self.assertEqual(field.input_value(), "")
        self.assertNotIn("last-query", page.evaluate("JSON.stringify([localStorage,sessionStorage])"))
        self._assert_clean(errors, unexpected)

    def test_direct_toggle_route_with_delayed_tv_identification(self):
        page, errors, unexpected = self._open("classic")
        requests = []
        page.route(ORIGIN + "/api/runtime", lambda r: requests.append(r))
        sites = [{"key": f"cms_{i:03}", "name": f"频道 {i:03}"} for i in range(1,18)]
        page.route(ORIGIN + "/api/state", lambda r: r.fulfill(json={"sites":sites}))
        page.goto(ORIGIN + "/?nosse=1&ui=classic#/toggles", wait_until="domcontentloaded")
        page.wait_for_selector("#tgList [data-tg=cms_017]", state="attached", timeout=5000)
        self.assertFalse(page.is_visible("#tgPager"))
        self.assertTrue(requests)
        for request in requests:
            request.fulfill(json=TV_RUNTIME)
        page.wait_for_selector("#tgPager", timeout=5000)
        self.assertEqual(page.locator("#tgList [data-tg]").count(), 8)
        self.assertIn("第 1 / 3 页", page.inner_text("#tgRange"))
        self._assert_clean(errors, unexpected)

    def test_tv_switch_page_clamps_after_last_result_is_removed(self):
        page, errors, unexpected = self._open("classic")
        sites = [{"key": f"cms_{i:03}", "name": f"频道 {i:03}"} for i in range(1, 10)]
        disabled, writes = [], []
        def load(route):
            route.fulfill(json={"sites":sites, "disabledSites":disabled})
        def save(route):
            writes.append(route.request.post_data_json)
            disabled.append(sites.pop())
            route.fulfill(json={"ok":True})
        page.route(ORIGIN + "/api/state", load)
        page.route(ORIGIN + "/api/sites", save)
        page.evaluate("location.hash = '#/toggles'")
        page.wait_for_selector("#tgQ:focus")
        page.click("#tgSeg [data-f=enabled]")
        page.locator("#tgNext").press("Enter")
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.evaluate("document.activeElement.dataset.tg"), "cms_009")
        page.keyboard.press("Enter")
        page.wait_for_selector("[data-tg=cms_001]:focus", timeout=5000)
        self.assertEqual(writes,[{"action":"disable","key":"cms_009"}])
        self.assertEqual(page.locator("#tgList [data-tg]").count(),8)
        self.assertFalse(page.is_visible("#tgPager"))
        page.evaluate("location.hash = '#/dashboard'")
        page.wait_for_selector("#page .quick-link")
        page.evaluate("location.hash = '#/toggles'")
        page.wait_for_selector("#tgPager")
        self.assertEqual(page.locator("#tgSeg .on").inner_text(), "全部")
        self.assertIn("1–8 / 9", page.inner_text("#tgRange"))
        self._assert_clean(errors, unexpected)

    def test_tv_197_switches_by_remote(self):
        sites = [{"key": f"cms_{i:03}", "name": f"频道 {i:03}"} for i in range(1, 198)]
        for theme in ("classic", "apple"):
            with self.subTest(theme=theme):
                page, errors, unexpected = self._open(theme)
                page.route(ORIGIN + "/api/state", lambda r: r.fulfill(json={"sites":sites[:190], "disabledSites":sites[190:]}))
                page.evaluate("location.hash = '#/toggles'")
                page.wait_for_selector("#tgQ:focus")
                rows = page.locator("#tgList [data-tg]")
                self.assertEqual(rows.count(), 8)
                self.assertIn("1–8 / 197", page.inner_text("#tgRange"))
                self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 1280)
                def key(name, target):
                    page.keyboard.press(name)
                    self.assertEqual(page.locator(target + ":focus").count(), 1,
                                     (name, target, page.evaluate("document.activeElement.outerHTML.slice(0,150)")))
                key("ArrowDown", "[data-tg=cms_001]")
                key("ArrowRight", "#tgNext")
                key("ArrowRight", '[data-page="5"]')
                key("ArrowRight", "[data-page=last]")
                key("Enter", "[data-page=last]")
                key("ArrowDown", "[data-tg=cms_197]")
                self.assertEqual(rows.count(), 5)
                self.assertIn("193–197 / 197", page.inner_text("#tgRange"))
                self.assertTrue(rows.last.evaluate("el => el.getBoundingClientRect().bottom < document.querySelector('.bottomnav').getBoundingClientRect().top"))
                key("ArrowLeft", ".bottomnav .bn-item.on")
                key("ArrowUp", "[data-tg=cms_197]")
                key("PageUp", "[data-tg=cms_189]")
                key("PageDown", "[data-tg=cms_197]")
                key("Home", "[data-tg=cms_001]")
                key("End", "[data-tg=cms_197]")
                key("ArrowRight", "#tgPrev")
                key("ArrowLeft", '[data-page="-5"]')
                key("Enter", '[data-page="-5"]')
                self.assertIn("第 20 / 25 页", page.inner_text("#tgRange"))
                key("ArrowUp", "#tgQ")
                key("ArrowRight", "[data-f=all]")
                key("ArrowRight", "[data-f=enabled]")
                key("ArrowRight", "[data-f=disabled]")
                key("ArrowRight", "#tgReload")
                key("ArrowRight", "#tgEnableAll")
                key("ArrowLeft", "#tgReload")
                key("ArrowLeft", "[data-f=disabled]")
                page.click("#tgSeg [data-f=disabled]")
                self.assertEqual(rows.count(), 7)
                self.assertFalse(page.is_visible("#tgPager"))
                page.click("#tgSeg [data-f=all]")
                self.assertEqual(rows.first.get_attribute("data-tg"), "cms_001")
                page.locator("#tgQ").press("Enter")
                page.locator("#tgQ").fill("cms_194")
                page.wait_for_function("document.querySelectorAll('#tgList [data-tg]').length === 1")
                self.assertEqual(rows.first.get_attribute("data-tg"), "cms_194")
                page.click("#tgClear")
                self.assertTrue(page.locator("#tgQ:focus").count())
                self.assertEqual(rows.count(), 8)
                self.assertIn("1–8 / 197", page.inner_text("#tgRange"))
                seen = []
                key("ArrowDown", "[data-tg=cms_001]")
                for n in range(25):
                    seen.extend(rows.evaluate_all("xs => xs.map(x => x.dataset.tg)"))
                    if n < 24:
                        key("PageDown", "[data-tg=cms_%03d]" % (1 + 8 * (n+1)))
                self.assertEqual(seen, [s["key"] for s in sites])
                key("PageDown", "[data-tg=cms_193]")
                key("Home", "[data-tg=cms_001]")
                key("PageUp", "[data-tg=cms_001]")
                self._assert_clean(errors, unexpected)

    def test_tv_source_switches_are_visible_to_dpad(self):
        for theme in ("classic", "apple"):
            with self.subTest(theme=theme):
                page, errors, unexpected = self._open(theme)
                page.route(ORIGIN + "/api/sites", lambda r: r.fulfill(json={"ok": True}))
                page.evaluate("location.hash = '#/toggles'")
                page.wait_for_selector("#tgQ:focus")
                page.keyboard.press("ArrowDown")
                first = page.locator("#tgList [data-tg]").first
                self.assertTrue(first.evaluate("el => el === document.activeElement && el.offsetWidth >= 56 && el.offsetHeight >= 56"))
                self.assertNotEqual(first.evaluate("el => getComputedStyle(el.nextElementSibling).boxShadow"), "none")
                page.keyboard.press("ArrowDown")
                second = page.locator("#tgList [data-tg]").nth(1)
                self.assertTrue(second.evaluate("el => el === document.activeElement"))
                old = second.element_handle()
                with page.expect_request(ORIGIN + "/api/sites"):
                    page.keyboard.press("Enter")
                old.wait_for_element_state("hidden")
                page.wait_for_selector("#tgList [data-tg]:focus")
                self.assertTrue(second.evaluate("el => el === document.activeElement"))
                self._assert_clean(errors, unexpected)

    def test_tv_primary_focus_guides_and_clients_autofocus(self):
        page, errors, unexpected = self._open("classic")
        page.evaluate("location.hash = '#/stage'")
        page.wait_for_selector("#resBody tr", timeout=8000)
        page.wait_for_timeout(1000)
        # P2-01：默认焦点改为激活模式页签；一次 DOWN 才到一键检测（保留既有焦点引导链）。
        self.assertTrue(page.locator("#modeSeg [data-mode].on").evaluate("el => el === document.activeElement"),
                        "stage should autofocus the active detection-mode tab")
        self.assertNotEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
        self.assertTrue(page.locator("#btnQuick").is_enabled())
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('#btnQuick')).fontSize"), "21px")
        self.assertGreaterEqual(page.evaluate("Math.round(document.querySelector('#btnQuick').getBoundingClientRect().height)"), 64)
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(160)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
        # Primary action cluster: CTA ↔ 高级工具; CTA ↑/↓ ↔ mode tab.
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(160)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnAdv")
        page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(160)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
        page.keyboard.press("ArrowUp")
        page.wait_for_timeout(160)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "capRefresh")
        page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(160)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.matches('[data-mode].on')"))
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(160)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(160)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.matches('.quick-opt input:not(:disabled)')"))
        page.keyboard.press("ArrowUp")
        page.wait_for_timeout(160)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
        # Left edge of the page returns to the single bottom deck (replaces old sidebar exit); Up returns to page.
        page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(160)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.matches('[data-mode].on')"))
        page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(160)
        self.assertTrue(page.evaluate("document.activeElement && !!document.activeElement.closest('.bottomnav')"),
                        "Left at page edge should return to the bottom deck")
        page.keyboard.press("ArrowUp")
        page.wait_for_timeout(160)
        self.assertTrue(page.evaluate("document.activeElement && !!document.activeElement.closest('#page')"),
                        "Up from the deck should return to page content")
        # Clients: after async load, the first Copy action is focused (not 显示全部客户端).
        page.evaluate("location.hash = '#/clients'")
        page.wait_for_selector("#cliRows [data-copy]", timeout=8000)
        page.wait_for_timeout(1000)
        info = page.evaluate("""() => {
          const a=document.activeElement, copy=document.querySelector('#cliRows [data-copy]');
          return {isCopy:a===copy, text:(a&&a.textContent||'').trim().slice(0,8), showAll:getComputedStyle(document.querySelector('#tvShowAllClients')).display};
        }""")
        self.assertTrue(info["isCopy"], "clients should autofocus the first Copy action")
        self.assertEqual(info["text"], "复制")
        self.assertEqual(info["showAll"], "none", "a single-client guide must not show 显示全部")
        self._assert_clean(errors, unexpected)

    def test_tv_dashboard_to_native_check_by_dpad_only(self):
        for theme in ("classic", "apple"):
            with self.subTest(theme=theme):
                page, errors, unexpected = self._open(theme)
                page.evaluate("""() => {
                    window.started = 0;
                    window.TVBoxAndroid = {
                        startMediaCheck(){ started++; },
                        cancelMediaCheck(){},
                        mediaCheckStatus(){ return JSON.stringify({run:started, status:"running"}); }
                    };
                }""")
                page.wait_for_selector('.quick-link[href="#/import"]:focus', timeout=4000)
                # Never use locator.press here: it would silently focus the target first.
                # WebView 83 may not have given the dashboard initial keyboard focus yet.
                for start in ("quick", "unfocused", "help"):
                    page.evaluate("""start => {
                        if(start === "unfocused") document.activeElement.blur();
                        if(start === "help") document.querySelector("#btnHelp").focus();
                    }""", start)
                    for key in ["ArrowLeft", "ArrowDown"] + ["ArrowLeft"] * 4 + ["ArrowRight"] * 4:
                        page.keyboard.press(key)
                    page.wait_for_selector("#bnMore:focus", timeout=3000)
                page.keyboard.press("Enter")
                page.wait_for_selector('#tvMore a[href="#/dashboard"]:focus', timeout=3000)
                page.keyboard.press("ArrowRight")
                page.keyboard.press("ArrowDown")
                page.wait_for_selector('#tvMore a[href="#/browser"]:focus', timeout=3000)
                page.keyboard.press("Enter")
                page.wait_for_selector("[data-refresh-status]:focus", timeout=4000)
                page.keyboard.press("ArrowDown")
                page.wait_for_selector("#nativeMediaCheck button:focus", timeout=3000)
                self.assertEqual(page.evaluate("started"), 0)
                page.keyboard.press("Enter")
                self.assertEqual(page.evaluate("started"), 1)
                self.assertEqual(page.inner_text("#nativeMediaCheck button"), "取消自检")
                page.keyboard.press("Enter")
                self._assert_clean(errors, unexpected)

    def test_delayed_summary_keeps_remote_chip_after_filter_change(self):
        for ui in ("classic", "apple"):
            with self.subTest(ui=ui):
                page, errors, unexpected = self._open(ui)
                page.evaluate("location.hash = '#/stage'")
                # P2-01：默认焦点在激活模式页签，不再等待 #btnQuick 自动获焦。
                page.wait_for_selector("#modeSeg [data-mode].on:focus")
                page.evaluate("""() => {
                    const fallback = window.fetch;
                    window.fetch = async (path, opt) => {
                        if (path === "/api/cms/scan") return Response.json({total:1});
                        if (path === "/api/health/summary") await new Promise(r => window.resumeSummary = r);
                        return fallback(path, opt);
                    };
                }""")
                page.locator("#tvRowsTools [data-page=last]").press("Enter")
                page.keyboard.press("ArrowDown")
                self.assertTrue(page.is_visible("[data-check=s8]:focus"))
                page.keyboard.press("Enter")
                page.wait_for_function("!!window.resumeSummary", timeout=4000)
                page.locator("#healthChips [data-chip=ok]").press("Enter")
                self.assertIn("第 1 / 2 页", page.inner_text("#tvRowsHint"))
                # Focus can move away from the selected chip while the request is pending.
                page.keyboard.press("ArrowRight")
                self.assertTrue(page.is_visible("[data-chip=client]:focus"))
                page.evaluate("resumeSummary()")
                page.wait_for_selector("[data-check=s8][aria-busy=false]", state="attached", timeout=4000)
                self.assertTrue(page.is_visible("[data-chip=client]:focus"))
                self.assertTrue(page.is_visible("[data-chip=ok][aria-pressed=true]"))
                self.assertIn("第 1 / 2 页", page.inner_text("#tvRowsHint"))
                page.keyboard.press("ArrowLeft")
                self.assertTrue(page.is_visible("[data-chip=ok]:focus"))
                self._assert_clean(errors, unexpected)

    def test_text_pair_after_history_scroll_restoration(self):
        for ui in ("classic", "apple"):
            for phone in (False, True):
                with self.subTest(ui=ui, phone=phone):
                    page, errors, unexpected = self._open(ui, phone=phone)
                    page.route(ORIGIN + "/qrcode.js", lambda r: r.fulfill(
                        path=ADMIN / "qrcode.js", content_type="text/javascript; charset=utf-8"))
                    page.route("**/api/source-catalog", lambda r: r.fulfill(json={"presets": []}))
                    page.evaluate("location.hash = '#/import'")
                    page.wait_for_selector("#importPairBtn" if phone else "[data-tab=file]:focus")
                    page.evaluate("""() => {
                        window.backs = 0; window.sent = [];
                        addEventListener("popstate", e => { if (e.isTrusted) backs++; });
                        const fallback = window.fetch;
                        window.fetch = async (path, opt) => {
                            if (opt?.body) sent.push([path, JSON.parse(opt.body).action]);
                            if (path !== "/api/import-pair") return fallback(path, opt);
                            if (JSON.parse(opt.body).action === "start")
                                return Response.json({id:"fixture", kind:"text", url:location.origin + "/pair"});
                            return Response.json({status:"done", kind:"text", text:"https://example.invalid/one"});
                        };
                    }""")
                    fields = [("impUrl", "impUrlGo")]
                    if phone:
                        fields += [("jsUrls", "jsGo"), ("catUrls", "catGo"), ("catNodeUrls", "catGo")]
                    for i, (field, action) in enumerate(fields, 1):
                        if phone:
                            if field == "jsUrls":
                                page.locator("details.adv-import summary").tap()
                            page.locator(f"[data-scan-target={field}]").tap()
                        else:
                            # No click, focus(), or scroll helpers on the TV path.
                            page.keyboard.press("ArrowDown")
                            page.keyboard.press("ArrowDown")
                            self.assertTrue(page.is_visible("#importPairBtn:focus"))
                            page.keyboard.press("Enter")
                        page.wait_for_function("n => backs === n", arg=i, timeout=5000)
                        page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r())))")
                        self.assertEqual(page.locator("#" + field).input_value(), "https://example.invalid/one")
                        self.assertEqual(page.evaluate("document.activeElement.id"), action)
                        hidden = page.evaluate("""ids => {
                            const top = document.querySelector(".topbar").getBoundingClientRect().bottom;
                            const bottom = document.querySelector(".bottomnav").getBoundingClientRect().top;
                            return ids.filter(id => {
                                const el = document.getElementById(id), r = el.getBoundingClientRect();
                                const hit = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
                                return r.left < 0 || r.right > innerWidth || r.top < top || r.bottom > bottom || !el.contains(hit);
                            });
                        }""", [field, action])
                        self.assertEqual(hidden, [])
                    sessions = len(fields)
                    if phone:
                        # A new focus choice during popstate must survive the deferred frame.
                        page.evaluate("""addEventListener("popstate", () => {
                            document.querySelector("#sourceName").focus({preventScroll:true});
                        }, {once:true})""")
                        page.locator("[data-scan-target=impUrl]").tap()
                        sessions += 1
                        page.wait_for_function("n => backs === n", arg=sessions, timeout=5000)
                        page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r())))")
                        self.assertEqual(page.evaluate("document.activeElement.id"), "sourceName")
                    expected = [["/api/import-pair", "start"], ["/api/import-pair", "status"]]
                    self.assertEqual(page.evaluate("sent"), expected * sessions)
                    self._assert_clean(errors, unexpected)

    def test_tv_stage_retains_later_check_and_resets_only_for_filter(self):
        for ui in ("classic", "apple"):
            with self.subTest(ui=ui):
                page, errors, unexpected = self._open(ui)
                page.evaluate("""() => {
                    const fallback = window.fetch; window.scans = [];
                    window.fetch = (path, opt) => path !== "/api/cms/scan" ? fallback(path, opt) :
                        new Promise(resolve => { scans.push(JSON.parse(opt.body));
                            window.finish = () => resolve(Response.json({total:1})); });
                    location.hash = "#/stage";
                }""")
                # P2-01：默认焦点在激活模式页签，不再等待 #btnQuick 自动获焦。
                page.wait_for_selector("#modeSeg [data-mode].on:focus")
                last = page.locator('#tvRowsTools [data-page="last"]')
                last.focus()
                page.keyboard.down("Enter")
                self.assertTrue(last.evaluate("b => b.classList.contains('tv-pressed') && getComputedStyle(b).transform === 'none'"))
                page.keyboard.up("Enter")
                page.keyboard.press("ArrowDown")
                row = page.locator("[data-check=s8]")
                self.assertTrue(row.evaluate("b => b === document.activeElement"))
                page.keyboard.press("Enter")
                page.keyboard.press("Enter")
                self.assertEqual(page.evaluate("scans"), [{"keys": ["s8"]}])
                self.assertEqual(row.get_attribute("aria-busy"), "true")
                page.evaluate("finish()")
                page.wait_for_selector('[data-check=s8]:focus[aria-busy="false"]', timeout=4000)
                self.assertIn("第 3 / 3 页", page.inner_text("#tvRowsHint"))
                page.keyboard.press("Enter")
                page.locator("#resQ").press("Enter")
                page.keyboard.type("s")
                page.evaluate("finish()")
                page.wait_for_selector("[data-check=s8][aria-busy=false]", state="attached", timeout=4000)
                page.wait_for_selector("#resQ:focus", timeout=4000)
                self.assertIn("第 1 / 3 页", page.inner_text("#tvRowsHint"))
                page.keyboard.press("ArrowLeft")
                self.assertEqual(page.evaluate("document.activeElement.id"), "resQ")
                self._assert_clean(errors, unexpected)

    def test_tv_dedupe_last_group_removal_restores_neighbor_then_refresh(self):
        page, errors, unexpected = self._open("apple")
        groups = [{"kind":"name", "name":"演示", "items":[{"key":str(i)+s, "name":s} for s in "ab"]}
                  for i in range(4)]
        merges = []
        def merge(route):
            merges.append(route.request.post_data_json)
            groups.pop()
            route.fulfill(json={"moved":1})
        page.route("**/api/dedupe", lambda r: r.fulfill(json={"similar":groups}))
        page.route("**/api/dedupe/merge", merge)
        page.on("dialog", lambda d: d.accept())
        page.evaluate("location.hash = '#/dedupe'")
        page.wait_for_selector("#ddCheck:focus")
        page.locator("[data-sim=\"2\"]").select_option(index=1)
        page.locator("#ddPager [data-page=last]").press("Enter")
        self.assertFalse(merges)
        page.keyboard.press("ArrowDown")
        for i in reversed(range(4)):
            page.wait_for_selector(f"#ddSelect{i}:focus", timeout=4000)
            page.keyboard.press("ArrowRight")
            self.assertEqual(page.evaluate("document.activeElement.id"), f"ddMerge{i}")
            page.keyboard.press("Enter")
        page.wait_for_selector("#ddCheck:focus", timeout=4000)
        self.assertEqual(len(merges), 4)
        self.assertEqual(merges[1], {"keep":"2b", "drop":["2a"]})
        self._assert_clean(errors, unexpected)

    def test_tv_file_preview_back_and_rescan_drop_late_results(self):
        page, errors, unexpected = self._open("classic")
        page.route("**/api/source-catalog", lambda r: r.fulfill(json={"presets":[]}))
        page.evaluate("""() => {
            window.qrcode = () => ({addData(){}, make(){}, createImgTag(){return "";}});
            window.starts = 0; window.replies = [];
            const fallback = window.fetch;
            window.fetch = async (path, opt) => {
                if(path !== "/api/import-pair") return fallback(path, opt);
                const req = JSON.parse(opt.body);
                if(req.action === "start") return Response.json({id:String(++starts), kind:req.kind, url:"http://p0.test/pair"});
                return new Promise(resolve => replies.push(() => resolve(Response.json({status:"done",kind:"file",
                    files:[{name:`saved${req.id}.py`,size:20}]}))));
            };
            location.hash = "#/import";
        }""")
        upload = page.locator("#importPhoneUploadBtn")
        for n in (1, 2):
            upload.press("Enter")
            page.wait_for_function("n=>replies.length === n", arg=n, timeout=4000)
        page.evaluate("replies[1]()")
        page.wait_for_selector("#importPairConfirm", timeout=4000)
        page.evaluate("replies[0]()")
        self.assertIn("saved2.py", page.inner_text("#importPairBox"))
        self.assertNotIn("saved1.py", page.inner_text("#importPairBox"))
        self.assertGreaterEqual(page.locator("#importPairConfirm").bounding_box()["height"], 56)
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.evaluate("document.activeElement.id"), "importPairConfirm")
        page.evaluate("history.back()")
        page.wait_for_selector("#importPhoneUploadBtn:focus", timeout=4000)
        self.assertEqual(page.locator("#importPairConfirm").count(), 0)
        self.assertIn("收件箱", page.inner_text("#importPairBox"))
        self._assert_clean(errors, unexpected)

    def test_tv_import_phone_fill_targets_textarea_and_focus(self):
        page, errors, unexpected = self._open("classic")
        page.route(ORIGIN + "/qrcode.js", lambda r: r.fulfill(path=ADMIN / "qrcode.js", content_type="text/javascript; charset=utf-8"))
        page.route("**/api/source-catalog", lambda r: r.fulfill(json={"presets": []}))
        pair = {"seq": 0, "done": False, "starts": []}
        def pair_api(route):
            body = route.request.post_data_json or {}
            if body.get("action") == "start":
                pair["seq"] += 1
                pair["starts"].append(body)
                pid = "pair-%d" % pair["seq"]
                return route.fulfill(json={"ok": True, "id": pid, "kind": "text",
                                           "url": ORIGIN + "/import-pair?id=" + pid})
            if body.get("action") == "status":
                if pair["done"]:
                    return route.fulfill(json={"status": "done", "kind": "text",
                                               "text": "https://example.invalid/a.json\nhttps://example.invalid/b.js"})
                return route.fulfill(json={"status": "pending", "kind": "text"})
            return route.fulfill(status=400, json={"ok": False})
        page.route("**/api/import-pair", pair_api)
        page.evaluate("location.hash = '#/import'")
        page.wait_for_selector("#importPairBtn", timeout=5000)
        self.assertGreaterEqual(page.locator("#importPairBtn").bounding_box()["height"], 56)
        # Top-level fill goes to the unified URL textarea and focuses its import button.
        page.locator("#importPairBtn").click()
        page.wait_for_selector("#importPairBox .card img", timeout=10000)
        self.assertTrue(page.locator("#importPairBox a[href*='/import-pair?id=']").count())
        pair["done"] = True
        page.wait_for_function("document.querySelector('#impUrl').value.includes('https://example.invalid/a.json')", timeout=8000)
        page.wait_for_selector("#impUrlGo:focus", timeout=5000)
        self.assertIn("已从手机收到 2 个地址", page.inner_text("#importPairBox"))
        # Per-field scan fills only the chosen textarea and focuses its own action.
        page.locator("details.adv-import summary").click()
        self.assertTrue(page.evaluate("document.querySelector('details.adv-import').open"))
        self.assertTrue(page.locator('[data-scan-target="jsUrls"]').is_visible())
        self.assertGreaterEqual(page.locator('[data-scan-target="jsUrls"]').bounding_box()["height"], 56)
        pair["done"] = False
        page.locator('[data-scan-target="jsUrls"]').click()
        page.wait_for_selector("#importPairBox .card img", timeout=10000)
        pair["done"] = True
        page.wait_for_function("document.querySelector('#jsUrls').value.includes('https://example.invalid/a.json')", timeout=8000)
        page.wait_for_selector("#jsGo:focus", timeout=5000)
        self.assertEqual(page.locator("#impUrl").input_value(), "https://example.invalid/a.json\nhttps://example.invalid/b.js")
        self.assertIn("JS 地址", page.inner_text("#importPairBox"))
        self.assertEqual([x.get("kind") for x in pair["starts"]], ["text", "text"])
        self._assert_clean(errors, unexpected)

    def test_tv_backup_tables_paginate_without_changing_data(self):
        page, errors, unexpected = self._open("classic")
        versions = [{"id": "v%02d" % i, "tag": "t%d" % i, "ts": 1700000000 + i,
                     "counts": {"tvbox.json": i}, "size": 1024 * i} for i in range(1, 13)]
        backups = ["backup-%02d.json" % i for i in range(1, 13)]
        page.route("**/api/backup/groups", lambda r: r.fulfill(json={"groups": [{"id": "sites", "name": "源配置", "desc": "data/sites.json"}]}))
        page.route("**/api/versions", lambda r: r.fulfill(json={"items": versions}))
        page.route("**/api/settings", lambda r: r.fulfill(json={"maintenance": {"backups": backups}}))
        page.route("**/api/backup/webdav", lambda r: r.fulfill(json={"config": {}}))
        page.route("**/api/sync/backups", lambda r: r.fulfill(json={"items": []}))
        page.evaluate("location.hash = '#/backup'")
        page.wait_for_selector("#vBody tr", timeout=5000)
        self.assertEqual(page.locator("#vBody tr").count(), 5)
        self.assertEqual(page.locator("#bBody tr").count(), 5)
        self.assertTrue(page.is_visible("#vPager"))
        self.assertTrue(page.is_visible("#bPager"))
        self.assertEqual(page.inner_text("#vRange"), "第 1 / 3 页 · 1–5 / 12 条")
        self.assertGreaterEqual(page.locator("#vPager button").first.bounding_box()["height"], 56)
        nxt = page.locator('#vPager [data-page="1"]')
        nxt.press("Enter")
        page.wait_for_function("document.querySelector('#vBody [data-rb]')?.dataset.rb === 'v06'", timeout=4000)
        self.assertEqual(page.locator("#vBody tr").count(), 5)
        self.assertEqual(page.inner_text("#vRange"), "第 2 / 3 页 · 6–10 / 12 条")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.page"), "1")
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.rb"), "v06")
        page.locator('#vPager [data-page="last"]').press("Enter")
        page.wait_for_function("document.querySelector('#vBody [data-rb]')?.dataset.rb === 'v11'", timeout=4000)
        self.assertEqual(page.locator("#vBody tr").count(), 2)
        self.assertEqual(page.inner_text("#vRange"), "第 3 / 3 页 · 11–12 / 12 条")
        self.assertEqual(page.get_attribute('#vPager [data-page="last"]', "aria-disabled"), "true")
        page.locator('#bPager [data-page="1"]').press("Enter")
        page.wait_for_function("document.querySelector('#bBody [data-restore]')?.dataset.restore === 'backup-06.json'", timeout=4000)
        self.assertEqual(page.locator("#bBody tr").count(), 5)
        self.assertEqual(page.inner_text("#bRange"), "第 2 / 3 页 · 6–10 / 12 条")
        self._assert_clean(errors, unexpected)

    def test_tv_import_preset_pagination_keeps_all_boxes(self):
        page, errors, unexpected = self._open("classic")
        presets = [{"id": str(i), "name": "电视预设 %02d" % i, "format": "bundled-tvbox"} for i in range(1, 16)]
        page.route("**/api/source-catalog", lambda r: r.fulfill(json={"presets": presets}))
        page.evaluate("location.hash = '#/import'")
        page.wait_for_selector("#presetList input[data-preset]", timeout=5000)
        self.assertEqual(page.locator("#presetList input[data-preset]").count(), 15)
        self.assertEqual(page.locator(".preset-item:visible").count(), 6)
        self.assertTrue(page.is_visible("#presetPager"))
        self.assertEqual(page.inner_text("#presetRange"), "第 1 / 3 页 · 1–6 / 15 项")
        page.locator("#presetAll").press("Enter")
        self.assertEqual(page.inner_text("#presetCount"), "已选 15 / 15")
        self.assertEqual(page.locator("#presetList input[data-preset]:checked").count(), 15)
        nxt = page.locator('#presetPager [data-page="1"]')
        nxt.click()
        page.wait_for_timeout(200)
        self.assertEqual(page.locator(".preset-item:visible").count(), 6)
        self.assertEqual(page.inner_text("#presetRange"), "第 2 / 3 页 · 7–12 / 15 项")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.page"), "1")
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.preset"), "7")
        page.locator('#presetPager [data-page="last"]').click()
        page.wait_for_timeout(200)
        self.assertEqual(page.locator(".preset-item:visible").count(), 3)
        self.assertEqual(page.inner_text("#presetRange"), "第 3 / 3 页 · 13–15 / 15 项")
        self.assertEqual(page.get_attribute('#presetPager [data-page="last"]', "aria-disabled"), "true")
        self.assertEqual(page.locator("#presetList input[data-preset]:checked").count(), 15)
        self._assert_clean(errors, unexpected)

    def test_tv_dedupe_groups_paginate_and_keep_selection(self):
        page, errors, unexpected = self._open("classic")
        api_groups = [{"api": "https://a%d.invalid/api.php/provide/vod" % i,
                       "keep": {"key": "a%d" % i, "name": "接口组%d" % i, "stage": "promoted"},
                       "drop": [{"key": "b%d" % i, "name": "重复源%d" % i, "stage": "plain"}]} for i in range(1, 5)]
        sim_groups = [{"kind": "host", "host": "h%d.invalid" % i,
                       "items": [{"key": "h%da" % i, "name": "主机%d A" % i, "api": "https://h%d.invalid/a" % i, "stage": "plain"},
                                 {"key": "h%db" % i, "name": "主机%d B" % i, "api": "https://h%d.invalid/b" % i, "stage": "plain"}]} for i in range(1, 5)]
        page.route("**/api/dedupe", lambda r: r.fulfill(json={"api": api_groups, "similar": sim_groups, "content": [], "name": []}))
        page.evaluate("location.hash = '#/dedupe'")
        page.wait_for_selector("#ddOut .dd-group", timeout=5000)
        self.assertEqual(page.locator("#ddOut .dd-group").count(), 8)
        self.assertEqual(page.locator("#ddOut .dd-group:visible").count(), 3)
        self.assertTrue(page.is_visible("#ddPager"))
        self.assertEqual(page.inner_text("#ddRange"), "第 1 / 3 页 · 1–3 / 8 组")
        self.assertIn("接口相同 4 组", page.inner_text("#ddOut"))
        self.assertIn("同主机/同名候选 4 组", page.inner_text("#ddOut"))
        nxt = page.locator('#ddPager [data-page="1"]')
        nxt.click()
        page.wait_for_timeout(200)
        self.assertEqual(page.locator("#ddOut .dd-group:visible").count(), 3)
        self.assertEqual(page.inner_text("#ddRange"), "第 2 / 3 页 · 4–6 / 8 组")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.page"), "1")
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.autoMerge"), "3")
        sel = page.locator('#ddOut [data-sim="0"]')
        sel.select_option(index=1)
        chosen = sel.input_value()
        self.assertTrue(chosen)
        page.locator('#ddPager [data-page="last"]').click()
        page.wait_for_timeout(200)
        self.assertEqual(page.locator("#ddOut .dd-group:visible").count(), 2)
        self.assertEqual(page.inner_text("#ddRange"), "第 3 / 3 页 · 7–8 / 8 组")
        self.assertEqual(page.get_attribute('#ddPager [data-page="last"]', "aria-disabled"), "true")
        page.keyboard.press("ArrowDown")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.sim"), "2")
        page.locator('#ddPager [data-page="-1"]').click()
        page.wait_for_timeout(200)
        self.assertEqual(page.locator('#ddOut [data-sim="0"]').input_value(), chosen)
        self.assertEqual(page.locator('#ddOut [data-sim="0"] option').nth(1).get_attribute("value"), chosen)
        self._assert_clean(errors, unexpected)

    def test_tv_back_blur_and_search_close_help_without_stale_overlay(self):
        page, errors, unexpected = self._open("classic")
        def open_help():
            page.focus("#btnHelp")
            page.keyboard.press("Enter")
            page.wait_for_selector("#helpMenu:not([hidden])", timeout=3000)
        open_help()
        self.assertTrue(page.evaluate("document.activeElement.closest('#helpMenu')"))
        page.evaluate("history.pushState({__testBack:1}, ''); history.back()")
        page.wait_for_selector("#helpMenu[hidden]", state="attached", timeout=3000)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnHelp")
        open_help()
        page.evaluate("window.dispatchEvent(new Event('blur'))")
        page.wait_for_selector("#helpMenu[hidden]", state="attached", timeout=3000)
        open_help()
        page.evaluate("location.hash = '#/help'")
        page.wait_for_selector("#helpMenu[hidden]", state="attached", timeout=3000)
        page.wait_for_selector("#page .help-grid", timeout=5000)
        open_help()
        page.locator('#helpMenu a[href="#/help"]').click()
        page.wait_for_selector("#helpMenu[hidden]", state="attached", timeout=3000)
        self.assertEqual(page.evaluate("location.hash"), "#/help")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnHelp")
        open_help()
        page.keyboard.press("Control+k")
        page.wait_for_selector("#gsModal:not([hidden])", timeout=3000)
        self.assertFalse(page.is_visible("#helpMenu"))
        page.keyboard.press("Escape")
        page.wait_for_selector("#btnHelp:focus", timeout=3000)
        self._assert_clean(errors, unexpected)

    def test_tv_bottom_deck_more_drawer_and_dpad(self):
        page, errors, unexpected = self._open("classic")
        page.wait_for_timeout(300)
        # Dashboard is an overflow route for the 5-item deck: 更多 carries the location.
        self.assertEqual(page.evaluate("[...document.querySelectorAll('.bottomnav .bn-item.on')].map(e=>e.textContent.trim())"), ["更多"])
        # D-pad from page content reaches the bottom deck.
        reached = False
        for _ in range(30):
            if page.evaluate("document.activeElement && document.activeElement.classList.contains('bn-item')"):
                reached = True
                break
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(70)
        self.assertTrue(reached, "D-pad ArrowDown should reach the TV bottom deck")
        for _ in range(6):
            if page.evaluate("document.activeElement && document.activeElement.id === 'bnMore'"):
                break
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(90)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "bnMore")
        page.keyboard.press("Enter")
        page.wait_for_selector("#tvMore .tv-more-grid", timeout=5000)
        page.wait_for_timeout(300)
        info = page.evaluate("""() => {
          const items=[...document.querySelectorAll(".tv-more-item")];
          const bad=items.map(e=>{const r=e.getBoundingClientRect(); return {w:Math.round(r.width),h:Math.round(r.height)};}).filter(x=>x.w<55.9||x.h<55.9);
          const a=document.activeElement;
          return {n:items.length, bad, focus:a&&a.classList.contains("tv-more-item"), expanded:document.querySelector("#bnMore").getAttribute("aria-expanded"), controls:document.querySelector("#bnMore").getAttribute("aria-controls"), active:items.filter(x=>x.classList.contains("on")).map(x=>x.textContent.trim())};
        }""")
        self.assertGreaterEqual(info["n"], 15, "More drawer should list all pages")
        self.assertEqual(info["bad"], [], "More page targets below 56px")
        self.assertTrue(info["focus"], "More drawer should focus the current or first page")
        self.assertEqual(info["expanded"], "true")
        self.assertEqual(info["controls"], "tvMore")
        self.assertEqual(info["active"], ["概览"])
        page.keyboard.press("Escape")
        page.wait_for_timeout(700)
        self.assertEqual(page.locator("[data-tv-modal]").count(), 0)
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "bnMore")
        self.assertEqual(page.get_attribute("#bnMore", "aria-expanded"), "false")
        self.assertEqual(page.get_attribute("#bnMore", "aria-controls"), "sideNav")
        # Android Back closes the More drawer through its history entry and restores deck focus.
        page.keyboard.press("Enter")
        page.wait_for_selector("#tvMore .tv-more-grid", timeout=5000)
        page.wait_for_timeout(200)
        page.evaluate("history.back()")
        page.wait_for_timeout(700)
        self.assertEqual(page.locator("[data-tv-modal]").count(), 0)
        self.assertEqual(page.evaluate("location.hash"), "#/dashboard")
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "bnMore")
        self.assertEqual(page.get_attribute("#bnMore", "aria-expanded"), "false")
        # Reopen and pick 资源库: drawer closes, route changes, 更多 remains the active deck item.
        page.keyboard.press("Enter")
        page.wait_for_selector("#tvMore .tv-more-grid", timeout=5000)
        page.locator('.tv-more-item[href="#/library"]').click()
        page.wait_for_function("location.hash === '#/library'", timeout=5000)
        page.wait_for_selector("#libGrid .lib-card", timeout=8000)
        page.wait_for_timeout(700)
        self.assertEqual(page.locator("[data-tv-modal]").count(), 0)
        self.assertEqual(page.evaluate("[...document.querySelectorAll('.bottomnav .bn-item.on')].map(e=>e.textContent.trim())"), ["更多"])
        self.assertEqual(page.get_attribute("#bnMore", "aria-expanded"), "false")
        self.assertGreaterEqual(page.locator("#libGrid .lib-card").count(), 6)
        self._assert_clean(errors, unexpected)


    def _assert_tv_focus(self, page, selector):
        info = page.evaluate("""(sel) => {
            const el = document.querySelector(sel);
            if(!el) return {missing:true};
            const r = el.getBoundingClientRect();
            const hit = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
            const st = getComputedStyle(el);
            return {active: document.activeElement === el, w: r.width, h: r.height, ring: st.boxShadow !== 'none' && st.boxShadow.length > 0, focusVisible: el.matches(':focus-visible'),
                    inViewport: r.width > 1 && r.height > 1 && r.top >= -0.5 && r.left >= -0.5 && r.bottom <= innerHeight + 0.5 && r.right <= innerWidth + 0.5,
                    hit: !!(hit && (hit === el || el.contains(hit)))};
        }""", selector)
        self.assertFalse(info.get("missing"), selector + " is missing")
        self.assertTrue(info["active"], selector + " should be focused")
        self.assertTrue(info["inViewport"], selector + " focus outside the TV safe viewport")
        self.assertTrue(info["hit"], selector + " is occluded")
        self.assertTrue(info["ring"], selector + " has no visible TV focus ring: " + str(info))
        self.assertGreaterEqual(info["w"], 55.9, selector + " focus target below TV width")
        self.assertGreaterEqual(info["h"], 55.9, selector + " focus target below TV height")

    def _open_tv_backup(self, ui, count=21):
        page, errors, unexpected = self._open(ui)
        versions = [{"id": "v%02d" % i, "tag": "t%d" % i, "ts": 1700000000 + i,
                     "counts": {"tvbox.json": i}, "size": 1024 * i} for i in range(1, count + 1)]
        backups = ["backup-%02d.json" % i for i in range(1, count + 1)]
        page.route("**/api/backup/groups", lambda r: r.fulfill(json={"groups": [{"id": "sites", "name": "源配置", "desc": "data/sites.json"}]}))
        page.route("**/api/versions", lambda r: r.fulfill(json={"items": versions}))
        page.route("**/api/settings", lambda r: r.fulfill(json={"maintenance": {"backups": backups}}))
        page.route("**/api/backup/webdav", lambda r: r.fulfill(json={"config": {}}))
        page.route("**/api/sync/backups", lambda r: r.fulfill(json={"items": []}))
        page.evaluate("location.hash = '#/backup'")
        page.wait_for_selector("#vBody tr", timeout=5000)
        page.wait_for_selector("#tvBkNow:focus", timeout=5000)
        return page, errors, unexpected

    def _open_tv_import(self, ui, count=25):
        page, errors, unexpected = self._open(ui)
        presets = [{"id": str(i), "name": "电视预设 %02d" % i, "format": "bundled-tvbox"}
                   for i in range(1, count + 1)]
        page.route("**/api/source-catalog", lambda r: r.fulfill(json={"presets": presets}))
        page.evaluate("location.hash = '#/import'")
        page.wait_for_selector("#presetList input[data-preset]" if count else "#presetList .hint", timeout=5000)
        page.wait_for_selector("[data-tab=file]:focus", timeout=5000)
        return page, errors, unexpected

    def test_tv_backup_quick_entries_dual_theme_key_paths(self):
        for ui in ("classic", "apple"):
            for count in (21, 0):
                with self.subTest(theme=ui, records=count):
                    page, errors, unexpected = self._open_tv_backup(ui, count)
                    self.assertEqual(page.get_attribute("html", "data-ui-theme"), ui)
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvBkNow")
                    self._assert_tv_focus(page, "#tvBkNow")
                    for sel in ("#tvBkNow", "#tvExpZip", "#tvZipExport", "#bkNow", "#expZip", "#zipExport", "#btnExp"):
                        self.assertTrue(page.locator(sel).first.is_visible(), sel + " must remain visible on TV")
                    if count:
                        for sel in ("#vPager [data-page='first']", "#bPager [data-page='first']", "#vBody [data-rb]", "#bBody [data-restore]"):
                            self.assertTrue(page.locator(sel).first.is_visible(), sel + " old control must remain visible")
                    seen = []
                    page.on("request", lambda req: seen.append((req.method, req.url)))
                    page.keyboard.press("ArrowDown")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "bkNow")
                    self._assert_tv_focus(page, "#bkNow")
                    page.keyboard.press("ArrowLeft")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvBkNow")
                    page.keyboard.press("ArrowRight")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvExpZip")
                    self._assert_tv_focus(page, "#tvExpZip")
                    page.keyboard.press("ArrowDown")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "expZip")
                    self._assert_tv_focus(page, "#expZip")
                    page.keyboard.press("ArrowUp")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvExpZip")
                    page.keyboard.press("ArrowRight")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvZipExport")
                    self._assert_tv_focus(page, "#tvZipExport")
                    page.keyboard.press("ArrowDown")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "zipExport")
                    self._assert_tv_focus(page, "#zipExport")
                    writes = [u for m, u in seen if "/api/backup/zip" in u or "/api/export" in u or
                              (m == "POST" and u.split("?")[0].endswith("/api/backup"))]
                    self.assertEqual(writes, [], "D-pad navigation must not trigger backup or export")
                    page.keyboard.press("ArrowUp")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvZipExport")
                    page.keyboard.press("ArrowLeft")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvExpZip")
                    page.keyboard.press("ArrowLeft")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvBkNow")
                    page.keyboard.press("ArrowLeft")
                    self.assertTrue(page.evaluate("!!document.activeElement.closest('.bottomnav')"))
                    page.keyboard.press("ArrowUp")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvBkNow")
                    self.assertEqual(page.evaluate("location.hash"), "#/backup")
                    self._assert_clean(errors, unexpected)

    def test_tv_backup_quick_entries_reuse_existing_actions(self):
        page, errors, unexpected = self._open_tv_backup("classic", 21)
        self.assertEqual(page.get_attribute("#tvExpZip", "href"), "/api/export?fmt=zip")
        self.assertEqual(page.get_attribute("#expZip", "href"), page.get_attribute("#tvExpZip", "href"))
        backup_calls = []
        def backup(route):
            backup_calls.append((route.request.method, route.request.post_data))
            route.fulfill(json={"name": "quick-backup.json"})
        page.route("**/api/backup", backup)
        page.locator("#tvBkNow").focus()
        page.keyboard.press("Enter")
        page.wait_for_function("document.querySelector('.toast') && document.querySelector('.toast').textContent.includes('已备份')", timeout=3000)
        self.assertEqual(backup_calls, [("POST", "{}")])
        zip_calls = []
        def zip_handler(route):
            zip_calls.append(route.request.url)
            route.fulfill(status=200, content_type="application/json", body="{}")
        page.route("**/api/backup/zip*", zip_handler)
        page.locator("#tvZipExport").focus()
        page.keyboard.press("Enter")
        page.wait_for_timeout(400)
        self.assertEqual(len(zip_calls), 1)
        self.assertIn("/api/backup/zip?", zip_calls[0])
        self.assertIn("groups=sites", zip_calls[0])
        self._assert_clean(errors, unexpected)

    def test_tv_import_quick_entry_dual_theme_key_paths(self):
        for ui in ("classic", "apple"):
            for count in (25, 0):
                with self.subTest(theme=ui, presets=count):
                    page, errors, unexpected = self._open_tv_import(ui, count)
                    self.assertEqual(page.get_attribute("html", "data-ui-theme"), ui)
                    # Keep the existing default tab focus: the shortcut must not steal entry focus.
                    self.assertEqual(page.evaluate("document.activeElement.dataset.tab"), "file")
                    for sel in ("#tvPresetImport", "#presetImport", "#presetAll", "#presetExport"):
                        self.assertTrue(page.locator(sel).first.is_visible(), sel + " must remain visible on TV")
                    if count:
                        self.assertEqual(page.locator("#presetList input[data-preset]").count(), count)
                        self.assertEqual(page.locator(".preset-item:visible").count(), 6)
                        self.assertTrue(page.locator("#presetPager [data-page='first']").is_visible())
                    seen = []
                    page.on("request", lambda req: seen.append(req.url))
                    page.keyboard.press("ArrowDown")   # 订阅识别
                    page.keyboard.press("ArrowDown")   # importPairBtn
                    self.assertEqual(page.evaluate("document.activeElement.id"), "importPairBtn")
                    self._assert_tv_focus(page, "#importPairBtn")
                    page.keyboard.press("ArrowRight")  # 3 keys from default to the TV shortcut
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvPresetImport")
                    self._assert_tv_focus(page, "#tvPresetImport")
                    page.keyboard.press("ArrowDown")   # 4 keys: presetAll
                    self.assertEqual(page.evaluate("document.activeElement.id"), "presetAll")
                    self._assert_tv_focus(page, "#presetAll")
                    page.keyboard.press("ArrowRight")  # 5 keys: original presetImport
                    self.assertEqual(page.evaluate("document.activeElement.id"), "presetImport")
                    self._assert_tv_focus(page, "#presetImport")
                    self.assertFalse([u for u in seen if "/api/import-" in u or "/api/import?" in u or "/api/js/scan" in u],
                                     "D-pad navigation must not trigger preset import")
                    page.keyboard.press("ArrowUp")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "tvPresetImport")
                    # The import host has page-level tabs to the left; keep pressing left until the deck is reached.
                    for _ in range(6):
                        if page.evaluate("!!document.activeElement.closest('.bottomnav')"):
                            break
                        page.keyboard.press("ArrowLeft")
                    self.assertTrue(page.evaluate("!!document.activeElement.closest('.bottomnav')"),
                                    page.evaluate("({id:document.activeElement.id, cls:document.activeElement.className, tag:document.activeElement.tagName})"))
                    page.keyboard.press("ArrowUp")
                    self.assertTrue(page.evaluate("!!document.activeElement.closest('#page')"))
                    self.assertEqual(page.evaluate("location.hash"), "#/import")
                    self._assert_clean(errors, unexpected)

    # ---------- P2-01 负向回归：默认焦点安全、确认前零检测请求、一键可达 ----------
    def test_p2_01_tv_stage_default_focus_is_read_only_and_needs_down_then_confirm(self):
        for ui in ("classic", "apple"):
            with self.subTest(theme=ui):
                page, errors, unexpected = self._open(ui)
                page.evaluate("location.hash = '#/stage'")
                page.wait_for_selector("#resBody tr", timeout=8000)
                page.wait_for_selector("#modeSeg [data-mode].on:focus", timeout=5000)
                self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.mode"), "engine")
                self.assertNotEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
                # 能力刷新完成（JS click，不模拟用户方向键）后再触发 focusout 兜底：仍不得自动聚焦一键检测。
                page.evaluate("document.querySelector('#capRefresh').click()")
                page.wait_for_timeout(500)
                page.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
                page.wait_for_timeout(1000)
                self.assertEqual(page.evaluate("document.activeElement && document.activeElement.dataset.mode"), "engine",
                                 "P2-01: capability refresh / focus fallback must not move focus to #btnQuick")
                self.assertNotEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
                calls = []
                page.on("request", lambda req: calls.append((req.method, urlsplit(req.url).path)))
                # 在默认焦点直接确认：只切换/保持视图，不得发起任何检测/写请求。
                page.keyboard.press("Enter")
                page.wait_for_timeout(500)
                self.assertEqual([c for c in calls if c[0] == "POST"], [], calls)
                for endpoint in ("/api/check/quick", "/api/cms/scan", "/api/js/scan", "/api/deepscan", "/api/liveness/start"):
                    self.assertFalse([c for c in calls if c[1] == endpoint], endpoint)
                # 一次 DOWN 到达一键检测，再确认才会发出恰好一次检测请求。
                page.keyboard.press("ArrowDown")
                page.wait_for_timeout(160)
                self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btnQuick")
                self.assertTrue(page.locator("#btnQuick").is_enabled())
                self._assert_tv_focus(page, "#btnQuick")
                posts = []
                def quick(route):
                    if route.request.method == "POST":
                        posts.append(route.request.post_data_json)
                        return route.fulfill(json={"started": True, "state": {}})
                    return route.fulfill(json={"running": False})
                page.route("**/api/check/quick", quick)
                page.keyboard.press("Enter")
                page.wait_for_timeout(600)
                # 检测项默认勾选随能力加载而变（此处 deep/js 可用）；关键是一次确认只发出一次检测请求。
                self.assertEqual(len(posts), 1, posts)
                self.assertEqual(posts[0], {"deep": True, "auto_promote": True, "tv": False, "js": True})
                self._assert_clean(errors, unexpected)

    # ---------- P2-02 平台区分、文案与标点 ----------
    def _open_devices(self, runtime, ui="classic", viewport=None):
        context = self.browser.new_context(viewport=viewport or {"width": 1280, "height": 720},
                                           reduced_motion="reduce")
        self.addCleanup(context.close)
        errors, requests, unexpected = [], [], []
        responses = dict(base.RESPONSES)
        responses["/api/runtime"] = runtime
        responses["/api/device-connections"] = {"ok": True, "profiles": [
            {"id": "tv", "name": "Mock TV", "kind": "adb", "host": "192.0.2.2", "port": 5555}]}
        responses["/api/player-clients"] = {"ok": True, "clients": [], "saved": None}
        responses["/api/player-clients/scan"] = {"ok": True, "clients": [], "saved": None}
        adb = {"body": {"ok": True, "devices": []}, "status": 200}
        device_origin = "http://127.0.0.1:18090"
        def handle(route):
            req = route.request
            url = urlsplit(req.url)
            path = url.path
            requests.append((req.method, path))
            if url.netloc != "127.0.0.1:18090":
                unexpected.append(req.method + " " + req.url)
                return route.abort()
            if path in ("/", "/app"):
                return route.fulfill(path=ADMIN / "app.html", content_type="text/html; charset=utf-8")
            if path.startswith("/assets/"):
                file = (ADMIN / path[1:]).resolve()
                if ASSETS in file.parents and file.is_file():
                    mime = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                            ".svg": "image/svg+xml", ".ico": "image/x-icon", ".png": "image/png",
                            ".json": "application/json; charset=utf-8"}.get(file.suffix, "application/octet-stream")
                    return route.fulfill(path=file, content_type=mime)
            if path.startswith("/api/device-connections/adb/"):
                return route.fulfill(status=adb["status"], content_type="application/json; charset=utf-8",
                                     body=json.dumps(adb["body"], ensure_ascii=False))
            if path in responses:
                return route.fulfill(status=200, content_type="application/json; charset=utf-8",
                                     body=json.dumps(responses[path], ensure_ascii=False))
            if path.startswith("/api/"):
                return route.fulfill(status=200, content_type="application/json; charset=utf-8", body="{}")
            unexpected.append(req.method + " " + path)
            return route.fulfill(status=404, content_type="text/plain", body="not found")
        context.route("**/*", handle)
        page = context.new_page()
        self.addCleanup(page.close)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(device_origin + "/?nosse=1&ui=" + ui + "#/devices", wait_until="domcontentloaded", timeout=20000)
        return page, errors, unexpected, requests, adb

    def test_p2_02_android_devices_show_local_guidance_and_keep_player_clients(self):
        for tv_mode in (True, False):
            with self.subTest(tvMode=tv_mode):
                runtime = {"kind": "android", "tvMode": tv_mode, "label": "Android", "capabilities": {}}
                page, errors, unexpected, requests, adb = self._open_devices(runtime)
                page.wait_for_selector("#androidDeviceNotice", timeout=8000)
                page.wait_for_selector("#pcScan", timeout=8000)
                page.wait_for_timeout(300)
                text = page.inner_text("#page")
                for forbidden in ("http://127.0.0.1", "/app#/devices", "只在运行管理台", "请在本机打开",
                                  "读取设备列表失败", "未找到 ADB", "TVBOX_ADB", "Android 平台工具"):
                    self.assertNotIn(forbidden, text, forbidden)
                self.assertIn("桌面管理台（电脑）", text)
                self.assertIn("设备连接测试、ADB 画面预览与应用安装/更新需在桌面管理台（电脑）上操作", text)
                self.assertNotRegex(text, r"[。.！!？?；;，,]{2,}")
                self.assertEqual(page.locator("#playerClients .card").count(), 1)
                self.assertTrue(page.locator("#pcScan").is_visible())
                self.assertFalse(page.locator("#pcScan").is_disabled())
                self.assertEqual(page.locator("#androidDeviceNotice").count(), 1)
                self.assertEqual(page.locator("#adbDevice").count(), 0, "Android 不应挂载桌面 ADB 面板")
                self.assertEqual([r for r in requests if r[1].startswith("/api/device-connections")], [])
                self.assertEqual([r for r in requests if "/api/device-connections/adb/" in r[1]], [])
                self.assertEqual([r for r in requests if r[1].startswith("/api/player-clients") and r[1] != "/api/player-clients/scan"], [])
                self._assert_clean(errors, unexpected)

    def test_p2_02_desktop_devices_keep_adb_and_normalize_error_punctuation(self):
        runtime = {"kind": "server-windows", "tvMode": False, "label": "Windows", "capabilities": {}}
        page, errors, unexpected, requests, adb = self._open_devices(runtime)
        page.wait_for_selector("#adbDevice", timeout=8000)
        page.wait_for_function("document.querySelector('#adbListMsg').textContent.length > 0", timeout=8000)
        desktop_text = page.inner_text("#devList")
        self.assertIn("只在运行管理台的 电脑上打开", desktop_text)
        self.assertIn("http://127.0.0.1:18090/app#/devices", desktop_text)
        self.assertTrue(any(m == "POST" and p == "/api/device-connections/adb/list" for m, p in requests), requests)
        page.wait_for_selector("#adbRefresh:not([disabled])", timeout=8000)
        endings = ("未找到 ADB，请安装 Android 平台工具或设置 TVBOX_ADB。",
                   "未找到 ADB，请安装 Android 平台工具或设置 TVBOX_ADB.",
                   "未找到 ADB，请安装 Android 平台工具或设置 TVBOX_ADB！",
                   "未找到 ADB，请安装 Android 平台工具或设置 TVBOX_ADB")
        terminal = "。.！!？?；;"
        for message in endings:
            expected = ("读取设备列表失败：" + message + ("" if message[-1] in terminal else "。")
                        + "请刷新设备重试。")
            adb["body"] = {"ok": False, "error": message}
            page.click("#adbRefresh")
            page.wait_for_function("(e) => document.querySelector('#adbListMsg').textContent === e",
                                   arg=expected, timeout=8000)
            text = page.inner_text("#adbListMsg")
            self.assertNotRegex(text, r"[。.！!？?；;，,]{2,}")
            self.assertTrue(text.startswith("读取设备列表失败：未找到 ADB，请安装 Android 平台工具或设置 TVBOX_ADB"))
            self.assertTrue(text.endswith("请刷新设备重试。"))
        # 拼接函数本身覆盖「。」「.」「！」与无标点四种输入，输出无重复终止标点且不吞原因。
        results = page.evaluate("""async () => {
            const adb = await import('/assets/pages/adb-panel.js');
            const dev = await import('/assets/pages/devices.js');
            const ends = ['结束。', '结束.', '结束！', '结束'];
            return {
                join: ends.map(e => adb.withFollowup('读取失败：' + e, '请重试。')),
                term: ends.map(e => adb.terminate('读取失败：' + e)),
                dev: ends.map(e => dev.endSentence('读取失败：' + e))
            };
        }""")
        for group in ("join", "term", "dev"):
            for i, out in enumerate(results[group]):
                self.assertIn("读取失败：结束", out, (group, i, out))
                self.assertNotRegex(out, r"[。.！!？?；;，,]{2,}", (group, i, out))
                self.assertIn(out[-1], terminal, (group, i, out))
        self.assertEqual(results["join"], ["读取失败：结束。请重试。", "读取失败：结束.请重试。",
                                           "读取失败：结束！请重试。", "读取失败：结束。请重试。"])
        self._assert_clean(errors, unexpected)

    # ---------- P3-01 宽屏手机顶栏：WebView 83 无 flex gap 时的间距回退 ----------
    def test_p3_01_phone_wide_topbar_meta_spacing_dual_theme(self):
        for ui in ("classic", "apple"):
            for width, height in ((1280, 720), (1920, 1080)):
                with self.subTest(theme=ui, width=width):
                    page, errors, unexpected = self._open(ui, phone=True, viewport={"width": width, "height": height})
                    for meta_text in ("0 源", "189 源 · 可用 42"):
                        page.evaluate("(t) => { document.querySelector('#metaSites').textContent = t; }", meta_text)
                        page.wait_for_timeout(80)
                        info = page.evaluate("""() => {
                            const box = s => { const e=document.querySelector(s); const r=e.getBoundingClientRect(); const cs=getComputedStyle(e);
                              return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height,
                                visible:cs.display!=='none'&&cs.visibility!=='hidden'&&r.width>1&&r.height>1,
                                scrollWidth:e.scrollWidth,clientWidth:e.clientWidth,marginLeft:parseFloat(cs.marginLeft)||0}; };
                            const overlap=(a,b)=>Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left))*Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
                            const top=document.querySelector('.topbar'), meta=box('#metaSites'), search=box('#btnSearch'), help=box('#btnHelp'), sw=box('.theme-switch');
                            const tr=document.querySelector('#pageTitle').getBoundingClientRect(), sr=document.querySelector('#pageSub').getBoundingClientRect();
                            const controls=[meta,search,help,sw];
                            return {meta, search, help, sw, topScroll:top.scrollWidth, topClient:top.clientWidth,
                              metaVisible:meta.visible, metaGapLeft:meta.left-search.right, metaGapRight:help.left-meta.right,
                              metaNoClip:meta.scrollWidth<=meta.clientWidth+1,
                              inViewport:controls.every(c=>c.left>=-0.5&&c.right<=innerWidth+0.5&&c.top>=-0.5&&c.bottom<=innerHeight+0.5),
                              overlaps:[overlap(search,help),overlap(meta,search),overlap(meta,help),overlap(sw,search),overlap(sw,help)],
                              titleClear:controls.every(c=>overlap(c,{left:tr.left,right:tr.right,top:tr.top,bottom:tr.bottom})===0&&overlap(c,{left:sr.left,right:sr.right,top:sr.top,bottom:sr.bottom})===0)};
                        }""")
                        self.assertTrue(info["metaVisible"], (meta_text, info))
                        self.assertGreaterEqual(info["metaGapLeft"], 8, (meta_text, info))
                        self.assertGreaterEqual(info["metaGapRight"], 8, (meta_text, info))
                        self.assertGreaterEqual(info["meta"]["marginLeft"], 8,
                                                "WebView 83 ignores flex gap; margin-left fallback must provide the spacing")
                        self.assertLessEqual(info["topScroll"], info["topClient"] + 1, info)
                        self.assertTrue(info["metaNoClip"], info)
                        self.assertTrue(info["inViewport"], info)
                        self.assertEqual(info["overlaps"], [0, 0, 0, 0, 0], info)
                        self.assertTrue(info["titleClear"], info)
                    self._assert_clean(errors, unexpected)

    # ---------- P3-02 / O-1 激活页签焦点环（WebView 83 :focus 回退 + 内嵌环不被裁剪） ----------
    def _assert_subtab_focus_ring(self, page, selector):
        info = page.evaluate("""(sel) => {
            const el = document.querySelector(sel);
            if(!el) return {missing:true};
            const cs = getComputedStyle(el), after = getComputedStyle(el, '::after');
            const p = el.closest('.subtabs'), pr = p && p.getBoundingClientRect(), r = el.getBoundingClientRect();
            return {active: document.activeElement === el, shadow: cs.boxShadow,
                    insetCount: (cs.boxShadow.match(/inset/g) || []).length,
                    bg: cs.backgroundColor, afterBg: after.backgroundColor, afterH: after.height,
                    outline: cs.outlineStyle, overflowX: p ? getComputedStyle(p).overflowX : '',
                    inViewport: r.width > 1 && r.height > 1 && r.left >= -0.5 && r.right <= innerWidth + 0.5 && r.top >= -0.5 && r.bottom <= innerHeight + 0.5,
                    clipped: !!(p && (r.left < pr.left - 0.5 || r.right > pr.right + 0.5))};
        }""", selector)
        self.assertFalse(info.get("missing"), selector + " is missing")
        self.assertTrue(info["active"], selector + " should be focused")
        self.assertGreaterEqual(info["insetCount"], 2,
                                "subtab focus ring must be an inset ring (not clipped by .subtabs overflow): " + str(info))
        self.assertNotEqual(info["bg"], "rgba(0, 0, 0, 0)", "focused subtab needs a visible tint independent of the underline: " + str(info))
        self.assertEqual(info["overflowX"], "auto")
        self.assertTrue(info["inViewport"], info)
        self.assertFalse(info["clipped"], info)

    def test_p3_02_tv_settings_active_tab_focus_ring_dual_theme(self):
        for ui in ("classic", "apple"):
            with self.subTest(theme=ui):
                page, errors, unexpected = self._open(ui)
                defaults = {"/api/settings": {}, "/api/publish": {}, "/api/creds": {"items": []},
                            "/api/rollout": {"config": {}},
                            "/api/data-location": {"ok": True, "current": "/data", "editable": False, "reason": "test"},
                            "/api/service/status": {"ok": True, "health": {"admin": True, "player": True}, "uptime_ms": 0, "restarts": 0}}
                def respond(route):
                    path = urlsplit(route.request.url).path
                    if path in base.RESPONSES:
                        return route.fulfill(json=base.RESPONSES[path])
                    return route.fulfill(json=defaults.get(path, {}))
                page.route("**/api/**", respond)
                page.evaluate("location.hash = '#/settings'")
                page.wait_for_selector("#setTabs .subtab.on", timeout=8000)
                page.wait_for_selector("#setTabs .subtab.on:focus", timeout=5000)
                self.assertEqual(page.evaluate("document.activeElement.getAttribute('role')"), "tab")
                self.assertEqual(page.evaluate("document.activeElement.getAttribute('aria-selected')"), "true")
                self._assert_subtab_focus_ring(page, "#setTabs .subtab.on")
                first = page.evaluate("document.activeElement.textContent")
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(200)
                self.assertEqual(page.evaluate("document.activeElement.getAttribute('role')"), "tab")
                self.assertFalse(page.evaluate("document.activeElement.classList.contains('on')"))
                page.keyboard.press("Enter")
                page.wait_for_timeout(400)
                self.assertTrue(page.evaluate("document.activeElement.classList.contains('on')"))
                self.assertNotEqual(page.evaluate("document.activeElement.textContent"), first)
                self.assertEqual(page.evaluate("document.activeElement.getAttribute('aria-selected')"), "true")
                self._assert_subtab_focus_ring(page, "#setTabs .subtab.on")
                page.keyboard.press("ArrowLeft")
                page.wait_for_timeout(160)
                page.keyboard.press("Enter")
                page.wait_for_timeout(400)
                self.assertTrue(page.evaluate("document.activeElement.classList.contains('on')"))
                self.assertEqual(page.evaluate("document.activeElement.textContent"), first)
                self._assert_subtab_focus_ring(page, "#setTabs .subtab.on")
                self._assert_clean(errors, unexpected)

    def test_o_1_tv_import_default_tab_focus_ring_and_switch_dual_theme(self):
        for ui in ("classic", "apple"):
            with self.subTest(theme=ui):
                page, errors, unexpected = self._open_tv_import(ui, 25)
                # 地址/订阅页签会加载既有只读列表接口；隔离 mock，避免把正常页面数据请求记为意外请求。
                page.route("**/api/sub/**", lambda r: r.fulfill(json={}))
                page.route("**/api/extensions", lambda r: r.fulfill(json={}))
                page.route("**/api/crawls", lambda r: r.fulfill(json={}))
                self.assertEqual(page.evaluate("document.activeElement.dataset.tab"), "file")
                self.assertEqual(page.evaluate("document.activeElement.getAttribute('aria-selected')"), "true")
                self._assert_subtab_focus_ring(page, ".subtabs .subtab.on")
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(160)
                page.keyboard.press("Enter")
                page.wait_for_timeout(300)
                self.assertNotEqual(page.evaluate("document.activeElement.dataset.tab"), "file")
                self._assert_subtab_focus_ring(page, ".subtabs .subtab.on")
                page.keyboard.press("ArrowLeft")
                page.wait_for_timeout(160)
                page.keyboard.press("Enter")
                page.wait_for_timeout(300)
                self.assertEqual(page.evaluate("document.activeElement.dataset.tab"), "file")
                self._assert_subtab_focus_ring(page, ".subtabs .subtab.on")
                # G1 预设导入路径不变：D → D → RIGHT（3 键）到导入选中预设。
                page.keyboard.press("ArrowDown")
                page.keyboard.press("ArrowDown")
                page.keyboard.press("ArrowRight")
                self.assertEqual(page.evaluate("document.activeElement.id"), "tvPresetImport")
                self._assert_tv_focus(page, "#tvPresetImport")
                self._assert_clean(errors, unexpected)

    # ---------- P3-03 TV 跳过链接不遮挡标题且仍可聚焦 ----------
    def test_p3_03_tv_skip_link_visible_without_covering_title_dual_theme(self):
        for ui in ("classic", "apple"):
            for width, height in ((1280, 720), (1920, 1080)):
                with self.subTest(theme=ui, width=width):
                    page, errors, unexpected = self._open(ui, viewport={"width": width, "height": height})
                    page.locator(".skip-link").focus()
                    page.wait_for_timeout(120)
                    info = page.evaluate("""() => {
                        const link=document.querySelector('.skip-link'); const r=link.getBoundingClientRect(); const cs=getComputedStyle(link);
                        const overlap=(a,b)=>Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left))*Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
                        const targets=[document.querySelector('#pageTitle'),document.querySelector('#pageSub'),
                          ...[...document.querySelectorAll('.topbar button, .topbar a')].filter(e=>{const s=getComputedStyle(e),rr=e.getBoundingClientRect();return s.display!=='none'&&s.visibility!=='hidden'&&rr.width>1&&rr.height>1;})];
                        return {active:document.activeElement===link, tag:link.tagName, text:link.textContent, href:link.getAttribute('href'),
                          top:r.top,bottom:r.bottom,left:r.left,right:r.right,vw:innerWidth,vh:innerHeight,
                          visible:cs.display!=='none'&&cs.visibility!=='hidden'&&r.width>1&&r.height>1,
                          focusIndicator:cs.boxShadow!=='none'||(cs.outlineStyle!=='none'&&parseFloat(cs.outlineWidth)>0),
                          overlaps:targets.map(t=>({id:t.id||(t.textContent||'').trim().slice(0,8),area:overlap(r,t.getBoundingClientRect())}))};
                    }""")
                    self.assertTrue(info["active"], info)
                    self.assertEqual(info["tag"], "A")
                    self.assertEqual(info["text"], "跳到内容")
                    self.assertEqual(info["href"], "#page")
                    self.assertTrue(info["visible"], info)
                    self.assertGreaterEqual(info["top"], 0, info)
                    self.assertGreaterEqual(info["left"], 0, info)
                    self.assertLessEqual(info["bottom"], info["vh"] + 0.5, info)
                    self.assertLessEqual(info["right"], info["vw"] + 0.5, info)
                    self.assertTrue(info["focusIndicator"], info)
                    self.assertTrue(all(o["area"] == 0 for o in info["overlaps"]), info)
                    page.keyboard.press("ArrowDown")
                    page.wait_for_timeout(200)
                    self.assertTrue(page.evaluate("!!document.activeElement.closest('#page')"),
                                    "DOWN from the focused skip link should enter page content")
                    self.assertFalse(page.evaluate("document.activeElement.classList.contains('skip-link')"))
                    self._assert_clean(errors, unexpected)

    def test_p3_03_non_tv_skip_link_focus_does_not_cover_header(self):
        page, errors, unexpected = self._open("classic", phone=True, viewport={"width": 390, "height": 844})
        page.locator(".skip-link").focus()
        page.wait_for_timeout(120)
        info = page.evaluate("""() => {
            const link=document.querySelector('.skip-link'); const r=link.getBoundingClientRect(); const cs=getComputedStyle(link);
            const overlap=(a,b)=>Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left))*Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
            const targets=[document.querySelector('#pageTitle'),document.querySelector('#pageSub'),...document.querySelectorAll('.topbar button')]
              .filter(e=>{const s=getComputedStyle(e),rr=e.getBoundingClientRect();return s.display!=='none'&&s.visibility!=='hidden'&&rr.width>1&&rr.height>1;});
            return {active:document.activeElement===link, visible:cs.display!=='none'&&cs.visibility!=='hidden'&&r.width>1&&r.height>1,
              inViewport:r.top>=-0.5&&r.left>=-0.5&&r.bottom<=innerHeight+0.5&&r.right<=innerWidth+0.5,
              overlaps:targets.map(t=>overlap(r,t.getBoundingClientRect()))};
        }""")
        self.assertTrue(info["active"], info)
        self.assertTrue(info["visible"], info)
        self.assertTrue(info["inViewport"], info)
        self.assertTrue(all(a == 0 for a in info["overlaps"]), info)
        self._assert_clean(errors, unexpected)


if __name__ == "__main__":
    unittest.main()

"""Isolated devices page: Playwright intercepts every request, including static files."""
import base64
import os
import unittest
from pathlib import Path
from urllib.parse import urlsplit

try:
    from playwright.sync_api import Error, expect, sync_playwright
except ImportError:
    if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
        raise
    sync_playwright = None


ADMIN = Path(__file__).resolve().parents[1] / "admin"
PHONE = dict(serial="USB-A", transportId="3")
TV = dict(serial="192.0.2.2:5555", transportId="9")
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
ORIGIN = "http://127.0.0.1:54321"
STYLES = "tokens base components layout pages apple-theme touch tv adb-panel"
HTML = "".join(f'<link rel="stylesheet" href="/assets/{s}.css">' for s in STYLES.split()) + """
<main id="page"></main>
<script type="module">
  import devices from "/assets/pages/devices.js";
  await devices(document.querySelector("#page"));
</script>"""


@unittest.skipUnless(sync_playwright, "requires Playwright")
class AdbPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
            cls.browser = pw.chromium.launch()
            cls.addClassCleanup(cls.browser.close)
            return
        for channel in (None, "chrome", "msedge"):
            try:
                cls.browser = pw.chromium.launch(channel=channel)
                cls.addClassCleanup(cls.browser.close)
                return
            except Error as exc:
                if "not found" not in str(exc) and "doesn't exist" not in str(exc):
                    raise
        raise unittest.SkipTest("requires Chromium or Chrome")

    def setUp(self):
        self.calls = []
        self.action = "update"
        self.errors = []
        self.target = TV["serial"]
        self.page = p = self.browser.new_page(service_workers="block")
        self.addCleanup(p.close)
        p.set_default_timeout(4000)
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        p.route("**/*", self.respond)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def respond(self, route):
        req = route.request
        path = urlsplit(req.url).path
        if path == "/":
            return route.fulfill(body=HTML, content_type="text/html; charset=utf-8")
        if path.startswith("/assets/") and path.endswith((".js", ".css")):
            file = (ADMIN / path[1:]).resolve()
            if file.is_relative_to(ADMIN / "assets") and file.is_file():
                return route.fulfill(path=file, content_type="text/javascript" if path.endswith(".js") else "text/css")
        if path == "/api/device-connections":
            return route.fulfill(json=dict(ok=True, profiles=[dict(kind="adb", id="tv", host="192.0.2.2", port=5555)]))
        if path == "/api/device-connections/test":
            return route.fulfill(json=dict(ok=True, details=dict(target=self.target)))
        if path == "/api/player-clients":
            return route.fulfill(json=dict(ok=True, clients=[]))
        if not path.startswith("/api/device-connections/adb/"):
            return route.abort()
        self.assertEqual(req.method, "POST")
        self.assertEqual(req.headers["content-type"], "application/json")
        self.assertEqual(req.header_value("origin"), ORIGIN)
        action, body = path.rsplit("/", 1)[1], req.post_data_json
        self.calls.append((action, body))
        devices = [dict(PHONE, model="Mock phone"), dict(TV, model="Mock TV")]
        if action == "list":
            return route.fulfill(json=dict(ok=True, devices=devices))
        if action == "screen":
            return route.fulfill(content_type="image/png", body=PNG)
        tv = body["serial"] == TV["serial"]
        d = dict(devices[int(tv)], edition="tv" if tv else "mobile", android="13", sdk=33,
                 abis=["arm64-v8a"], packageName="mock.app", installed=tv, versionName="1.0" if tv else "")
        if action == "plan":
            plan = dict(d, action=self.action, asset="mock.apk", version="2.0", source="mock",
                        abi="arm64-v8a", ticket="mock-ticket")
            return route.fulfill(json=dict(ok=True, plan=plan))
        if action == "install":
            d.update(versionName="2.0", installed=True)
        return route.fulfill(json=dict(ok=True, device=d, message="更新完成"))

    def open_devices(self):
        self.page.goto(ORIGIN + "/#/devices")
        expect(self.page.locator("#adbDevice option")).to_have_count(3)
        self.assertEqual(self.calls, [("list", {})])
        return self.page

    def test_device_selector_theme(self):
        p = self.open_devices()
        expect(p.locator("#adbDevice option").nth(1)).to_have_text("Mock phone · USB-A")
        for theme in ("dark", "light"):
            p.evaluate("t => document.documentElement.dataset.theme = t", theme)
            p.locator("#adbDevice").evaluate("el => Promise.all(el.getAnimations().map(a => a.finished))")
            for selector in ("#adbDevice", "#adbDevice option:nth-child(2)"):
                ratio = p.locator(selector).evaluate("""el => {
                    const style = getComputedStyle(el);
                    const luminance = rgb => rgb.match(/[0-9]+/g).slice(0, 3).map(Number)
                        .map(n => n / 255).map(n => n <= .04045 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4)
                        .reduce((sum,n,i) => sum + n * [.2126,.7152,.0722][i], .05);
                    const fg = luminance(style.color), bg = luminance(style.backgroundColor);
                    return Math.max(fg, bg) / Math.min(fg, bg);
                }""")
                self.assertGreaterEqual(ratio, 4.5, (theme, selector))

    def test_preview_switch_png_cleanup(self):
        p = self.open_devices()
        p.select_option("#adbDevice", index=1)
        expect(p.locator("#adbInfo")).to_contain_text("未安装")
        self.assertEqual(self.calls[-1], ("info", PHONE))
        p.click("#adbToggle")
        expect(p.locator("#adbFrame img")).to_be_visible()
        p.click("#adbToggle")
        expect(p.locator("#adbState")).to_contain_text("已暂停")
        with p.expect_download() as download:
            p.click("#adbDownload")
        self.assertEqual(download.value.path().read_bytes(), PNG)
        self.assertIn("USB-A", download.value.suggested_filename)
        p.select_option("#adbDevice", index=2)
        expect(p.locator("#adbFrame img")).to_have_count(0)
        expect(p.locator("#adbDownload")).to_be_disabled()
        self.assertEqual([b for a, b in self.calls if a == "screen"], [PHONE])
        p.click("[data-dev-test]")
        expect(p.locator("#adbFrame img")).to_be_visible()
        self.assertEqual([b for a, b in self.calls if a == "screen"][-1], TV)
        p.evaluate("location.hash = '#/other'")
        expect(p.locator("#adbFrame img")).to_have_count(0)

    def test_install_update_requires_second_click(self):
        p = self.open_devices()
        p.select_option("#adbDevice", index=1)
        self.action = "install"
        p.click("#adbCheck")
        p.click("#adbApply")
        expect(p.locator("#adbYes")).to_have_text("确认安装")
        p.select_option("#adbDevice", index=2)
        expect(p.locator("#adbConfirm")).to_be_hidden()
        for self.action, text in [("current", "已是当前版本"), ("newer", "不降级")]:
            p.click("#adbCheck")
            expect(p.locator("#adbPlan")).to_contain_text(text)
            expect(p.locator("#adbPlan")).to_contain_text("可用包版本")
            expect(p.locator("#adbPlan")).not_to_contain_text("→")
            expect(p.locator("#adbApply")).to_be_hidden()
        self.action = "update"
        p.click("#adbCheck")
        p.click("#adbApply")
        expect(p.locator("#adbQuestion")).to_contain_text(TV["serial"])
        expect(p.locator("#adbQuestion")).to_contain_text("1.0 → 2.0，arm64-v8a")
        p.click("#adbCancel")
        self.assertFalse(any(a in ("install", "screen") for a, _ in self.calls))
        p.click("#adbApply")
        p.click("#adbYes")
        expect(p.locator("#adbInfo")).to_contain_text("2.0")
        expect(p.locator("#adbPlan")).to_have_text("更新完成")
        self.assertEqual(self.calls[-1], ("install", dict(TV, confirm=True, ticket="mock-ticket")))

    def test_hidden_during_install(self):
        p = self.open_devices()
        p.set_viewport_size({"width": 360, "height": 720})
        p.select_option("#adbDevice", index=2)
        p.click("#adbToggle")
        expect(p.locator("#adbFrame img")).to_be_visible()
        p.click("#adbCheck")
        p.click("#adbApply")
        self.assertTrue(p.locator("#adbPanel").evaluate("el => el.scrollWidth <= el.clientWidth"))
        p.evaluate("""() => {
            const send = window.fetch;
            window.fetch = (url, options) => {
                if(!url.endsWith("/install")) return send(url, options);
                window.pendingInstall = options.signal;
                return new Promise(() => {});
            };
        }""")
        p.click("#adbYes")
        expect(p.locator("#adbDevice")).to_be_disabled()
        p.evaluate("window.dispatchEvent(new Event('pagehide'))")
        self.assertTrue(p.evaluate("window.pendingInstall.aborted"))
        expect(p.locator("#adbFrame img")).to_have_count(0)
        p.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))")
        expect(p.locator("#adbDevice")).to_be_enabled()
        expect(p.locator("#adbNotice")).to_contain_text(TV["serial"])
        expect(p.locator("#adbBody")).to_be_hidden()
        self.assertEqual([a for a, _ in self.calls].count("screen"), 1)

    def test_unmatched_target_and_remote(self):
        p = self.open_devices()
        self.target = "not-enumerated"
        p.click("[data-dev-test]")
        expect(p.locator("#adbListMsg")).to_contain_text("无法唯一匹配")
        p.goto("http://admin.invalid/#/devices")
        expect(p.locator("#devList")).to_contain_text("只允许在本机访问")
        expect(p.locator("#pcScan")).to_be_visible()
        self.assertEqual(self.calls, [("list", {}), ("list", {})])


if __name__ == "__main__":
    unittest.main()

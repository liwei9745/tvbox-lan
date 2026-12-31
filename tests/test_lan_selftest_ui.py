"""Local UI simulation with both roles and all network requests intercepted."""
import os
from pathlib import Path
import unittest
from urllib.parse import urlsplit

try:
    from playwright.sync_api import sync_playwright, expect, Error
except ImportError:
    if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
        raise
    sync_playwright = None

ASSETS = Path(__file__).resolve().parents[1] / "admin/assets"
HTML = """<main><div id="lanCapability"></div></main><script type="module">
import { mountLanCapability } from "/assets/lan-capability.js";
mountLanCapability(document.querySelector("main"), {available:true,platform:"docker"});
</script>"""


@unittest.skipUnless(sync_playwright, "requires Playwright")
class OfflinePanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        for channel in (None, "msedge", "chrome"):
            try:
                cls.browser = pw.chromium.launch(channel=channel)
                cls.addClassCleanup(cls.browser.close)
                return
            except Error:
                if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
                    raise
        raise unittest.SkipTest("requires Chromium")

    def setUp(self):
        self.calls = []
        self.page = self.browser.new_page(service_workers="block")
        self.addCleanup(self.page.close)
        self.page.route("**/*", self.respond)
        self.page.set_default_timeout(4500)

    def respond(self, route):
        r = route.request
        path = urlsplit(r.url).path
        if path == "/":
            return route.fulfill(body=HTML,content_type="text/html; charset=utf-8")
        if path in ("/assets/lan-capability.js", "/assets/core.js"):
            return route.fulfill(path=ASSETS/path.split("/")[-1],content_type="text/javascript")
        if path not in ("/api/browser/lan-offer", "/api/browser/lan-capability"):
            return route.abort()
        body = r.post_data_json
        self.calls.append(body)
        if body["action"] == "create":
            return route.fulfill(json=dict(ok=True,code="00123456",ttl=120,scope="offline_selftest",offerId="a"*32))
        if body["action"] == "status":
            return route.fulfill(json=dict(ok=True,state="pending"))
        if body["action"] == "revoke":
            return route.fulfill(json=dict(ok=True,revoked=True))
        return route.fulfill(json=dict(ok=True,passed=True,scope="offline_selftest",peer=body["peer"],playbackVerified=False))

    def test_user_must_confirm_and_result_is_not_playback(self):
        p = self.page
        p.goto("http://127.0.0.1:18090/")
        p.get_by_text("请求协助端离线自检", exact=True).click()
        form = p.locator("#lanRequest")
        form.locator("input").first.fill("http://192.168.1.20:18080")
        pin = form.locator("input").last
        pin.fill("00123456")
        p.once("dialog", lambda d: d.dismiss())
        form.locator("button").click()
        self.assertEqual(self.calls, [])
        p.once("dialog", lambda d: d.accept())
        form.locator("button").click()
        expect(p.locator("#lanRequest + p")).to_contain_text("未验证真实源播放")
        expect(pin).to_have_value("")
        self.assertEqual(self.calls, [dict(action="selftest", confirm=True, code="00123456", peer="http://192.168.1.20:18080")])

    def _open_offer(self):
        p = self.page
        p.goto("http://192.168.1.20:18080/")
        p.locator("summary").click()
        p.once("dialog", lambda d: d.accept())
        p.locator("#lanCreate").click()
        return p

    def test_status_clears_consumed_code_and_preserves_revoke_during_run(self):
        p = self.page
        p.clock.install()
        states = iter(("running", "inactive"))
        def control(route):
            if route.request.post_data_json["action"] != "status":
                return self.respond(route)
            self.calls.append(route.request.post_data_json)
            route.fulfill(json={"ok": True, "state": next(states)})
        p.route("**/api/browser/lan-offer", control)
        self._open_offer()
        expect(p.locator("strong")).to_have_text("00123456")
        p.clock.fast_forward(3100)
        expect(p.locator("strong")).to_have_text("")
        expect(p.locator("[role=status]")).to_contain_text("进行中")
        expect(p.locator("#lanRevoke")).to_be_enabled()
        expect(p.locator("#lanCreate")).to_be_disabled()
        p.clock.fast_forward(3100)
        expect(p.locator("[role=status]")).to_contain_text("失效")
        expect(p.locator("#lanCreate")).to_be_enabled()
        p.locator("summary").click()
        p.clock.fast_forward(125000)
        self.assertEqual(self.calls[1:], [{"action":"status", "offerId":"a"*32}] * 2)

    def test_closed_while_creating_never_redisplays_the_code(self):
        p = self.page
        pending = []
        def defer(route):
            if route.request.post_data_json["action"] == "create":
                pending.append(route)
            else:
                self.respond(route)
        p.route("**/api/browser/lan-offer", defer)
        self._open_offer()
        expect(p.locator("[role=status]")).to_contain_text("正在申请")
        p.locator("summary").click()
        p.locator("summary").click()
        self.assertEqual(len(pending), 1)
        self.respond(pending[0])
        expect(p.locator("[role=status]")).to_contain_text("已撤销")
        expect(p.locator("strong")).to_have_text("")
        self.assertEqual(self.calls[-1], {"action":"revoke", "offerId":"a"*32})

    def test_revoke_failure_keeps_retry_bound_to_original_offer(self):
        p = self.page
        attempts = []
        def handler(route):
            body = route.request.post_data_json
            if body.get("action") != "revoke":
                return self.respond(route)
            attempts.append(body)
            if len(attempts) == 1:
                return route.fulfill(json={"ok": False})
            route.fulfill(json={"ok": True, "revoked": False})
        p.route("**/api/browser/lan-offer", handler)
        self._open_offer()
        expect(p.locator("strong")).to_have_text("00123456")
        p.on("dialog", lambda d: d.accept())
        p.locator("#lanRevoke").click()
        expect(p.locator("strong")).to_have_text("")
        expect(p.locator("[role=status]")).to_contain_text("撤销未确认")
        expect(p.locator("#lanCreate")).to_be_disabled()
        p.locator("#lanRevoke").click()
        expect(p.locator("[role=status]")).to_contain_text("无需撤销")
        expect(p.locator("#lanCreate")).to_be_enabled()
        self.assertEqual(attempts, [{"action":"revoke", "offerId":"a"*32}] * 2)

    def test_expiry_clears_pending_code_even_with_stalled_status(self):
        p = self.page
        p.clock.install()
        pending = []
        def defer(route):
            if route.request.post_data_json["action"] == "status":
                pending.append(route)
            else:
                self.respond(route)
        p.route("**/api/browser/lan-offer", defer)
        self._open_offer()
        expect(p.locator("strong")).to_have_text("00123456")
        with p.expect_request("**/api/browser/lan-offer"):
            p.clock.fast_forward(3100)
        p.clock.fast_forward(120000)
        expect(p.locator("[role=status]")).to_contain_text("到期")
        self.assertEqual(len(pending), 1)
        pending[0].fulfill(json={"ok": True, "state": "running"})
        p.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        expect(p.locator("strong")).to_have_text("")
        expect(p.locator("[role=status]")).to_contain_text("到期")

    def test_helper_only_and_collapse_revokes(self):
        p = self.page
        p.goto("http://192.168.1.20:18080/")
        self.assertEqual(p.locator("#lanRequest").count(), 0)
        p.locator("summary").click()
        self.assertEqual(self.calls, [])
        p.once("dialog", lambda d: d.accept())
        p.locator("#lanCreate").click()
        expect(p.locator("strong")).to_have_text("00123456")
        p.locator("summary").click()
        expect(p.locator("strong")).to_have_text("")
        expect(p.locator("[role=status]")).to_contain_text("已撤销")
        self.assertEqual(self.calls, [dict(action="create",confirm=True,scoped=True),dict(action="revoke",offerId="a"*32)])


if __name__ == "__main__":
    unittest.main()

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
            return route.fulfill(json=dict(ok=True,code="00123456",ttl=120))
        if body["action"] == "revoke":
            return route.fulfill(json=dict(ok=True))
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
        self.assertEqual(self.calls, [dict(action="create",confirm=True),dict(action="revoke")])


if __name__ == "__main__":
    unittest.main()

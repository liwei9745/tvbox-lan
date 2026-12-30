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

    def _open(self, ui="classic"):
        context = self.browser.new_context(viewport={"width": 1280, "height": 720}, reduced_motion="reduce")
        self.addCleanup(context.close)
        errors, unexpected = [], []
        responses = dict(base.RESPONSES)
        responses["/api/runtime"] = TV_RUNTIME
        responses["/api/health/summary"] = {"items": STAGE_ITEMS, "total": len(STAGE_ITEMS), "counts": STAGE_COUNTS}
        responses["/api/library"] = {"items": LIB_ITEMS, "total": len(LIB_ITEMS), "page": 1, "pageCount": 1,
                                     "pageSize": 24, "js_counts": {}, "mn_counts": {}, "tag_counts": {}}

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
        page.wait_for_selector("html.tv-mode", timeout=8000)
        page.wait_for_timeout(1300)
        return page, errors, unexpected

    def _assert_clean(self, errors, unexpected):
        self.assertEqual(errors, [])
        self.assertEqual(unexpected, [])

    def test_tv_10foot_tokens_single_nav_targets_and_help(self):
        TARGETS = ".content .btn, .content .seg-btn, .content select, .content .chip, .content .subtab, .content .switch, .content .lib-check, .topbar .icon-btn, .sidebar .nav a, .content .tv-action-more, .content input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=file]):not([type=range])"
        for ui, side in (("classic", 244), ("apple", 260)):
            with self.subTest(theme=ui):
                page, errors, unexpected = self._open(ui)
                m = page.evaluate("""() => {
                  const v=(e)=>{const c=getComputedStyle(e),r=e.getBoundingClientRect();return c.display!=="none"&&c.visibility!=="hidden"&&r.width>0&&r.height>0&&r.right>0&&r.left<innerWidth;};
                  const c=document.querySelector(".content"), sb=document.querySelector("#sideNav"), tb=document.querySelector(".topbar");
                  const els=[...document.querySelectorAll(".content .btn, .content .seg-btn, .content select, .content .chip, .content .subtab, .content .switch, .content .lib-check, .topbar .icon-btn, .sidebar .nav a")].filter(v);
                  const bad=els.map(e=>{const r=e.getBoundingClientRect();return {tag:e.tagName.toLowerCase(),cls:(e.className||"").toString().slice(0,24),w:Math.round(r.width),h:Math.round(r.height),text:(e.textContent||"").trim().slice(0,12)};}).filter(x=>x.w<55.9||x.h<55.9);
                  const bn=document.querySelector(".bottomnav");
                  return {tv:document.documentElement.classList.contains("tv-mode"), bodyFs:getComputedStyle(document.body).fontSize, bodyFw:getComputedStyle(document.body).fontWeight, pad:getComputedStyle(c).paddingLeft, sideW:Math.round(sb.getBoundingClientRect().width), topH:Math.round(tb.getBoundingClientRect().height), eyebrow:getComputedStyle(document.querySelector(".topbar .eyebrow")).display, bottom:v(bn), navLinks:[...document.querySelectorAll("#sideNav .nav a")].filter(v).length, navFs:getComputedStyle(document.querySelector("#sideNav .nav a")).fontSize, bad, sw:document.documentElement.scrollWidth};
                }""")
                self.assertTrue(m["tv"])
                self.assertEqual(m["bodyFs"], "20px")
                self.assertEqual(m["bodyFw"], "500")
                self.assertEqual(m["pad"], "40px")
                self.assertEqual(m["sideW"], side)
                self.assertFalse(m["bottom"], "TV must not show the mobile bottom nav/deck")
                self.assertGreaterEqual(m["navLinks"], 15, "sidebar is the single primary nav")
                self.assertEqual(m["navFs"], "18px")
                self.assertEqual(m["eyebrow"], "none")
                self.assertLessEqual(m["topH"], 110)
                self.assertEqual(m["bad"], [], "TV controls below 56px")
                self.assertEqual(m["sw"], 1280)
                # help: single column, table fits, 20px body
                page.evaluate("location.hash = '#/help'")
                page.wait_for_selector(".help-grid", timeout=8000)
                page.wait_for_timeout(300)
                h = page.evaluate("""() => { const g=document.querySelector(".help-grid"), t=document.querySelector(".help-table"), sc=t&&t.closest(".scroll"); return {cols:getComputedStyle(g).gridTemplateColumns.split(" ").length, tw:Math.round(t.getBoundingClientRect().width), cw:sc?Math.round(sc.clientWidth):0, sw:document.documentElement.scrollWidth, title:getComputedStyle(document.querySelector(".help-hero h2")).fontSize}; }""")
                self.assertEqual(h["cols"], 1)
                self.assertLessEqual(h["tw"], h["cw"] + 1)
                self.assertEqual(h["sw"], 1280)
                self.assertEqual(h["title"], "32px")
                self._assert_clean(errors, unexpected)

    def test_stage_and_library_tv_simplified_views(self):
        page, errors, unexpected = self._open("classic")
        # --- stage: 8 rows, 2 primary actions per row; 更多 reveals; 显示全部 toggles ---
        page.evaluate("location.hash = '#/stage'")
        page.wait_for_selector("#resBody tr", timeout=8000)
        page.wait_for_timeout(900)
        vis = lambda sel: page.evaluate("(sel) => [...document.querySelectorAll(sel)].filter(e=>{const c=getComputedStyle(e), r=e.getBoundingClientRect(); return c.display!=='none' && c.visibility!=='hidden' && r.width>0 && r.height>0;}).length", sel)
        self.assertEqual(vis("#resBody tr"), 8)
        self.assertEqual(vis("#resBody button"), 16)
        self.assertEqual(vis("#resBody .tv-action-more"), 8)
        self.assertTrue(page.locator("#tvShowAllRows").is_visible())
        self.assertEqual(page.locator("#tvShowAllRows").inner_text(), "显示全部（12）")
        first_more = page.locator("#resBody .tv-action-more").first
        self.assertTrue(first_more.is_visible())
        first_more.click()
        page.wait_for_timeout(200)
        self.assertEqual(first_more.get_attribute("aria-expanded"), "true")
        self.assertEqual(first_more.inner_text(), "收起")
        self.assertGreaterEqual(vis("#resBody tr:first-child .tv-secondary"), 1)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.classList.contains('tv-secondary')"), "更多 should move focus to the first revealed enabled action")
        page.click("#tvShowAllRows")
        page.wait_for_timeout(250)
        self.assertEqual(vis("#resBody tr"), 12)
        self.assertEqual(page.locator("#tvShowAllRows").inner_text(), "收起列表")
        self.assertEqual(page.get_attribute("#tvShowAllRows", "aria-expanded"), "true")
        page.click("#tvShowAllRows")
        page.wait_for_timeout(250)
        self.assertEqual(vis("#resBody tr"), 8)
        # The first row stays expanded across show-all; collapse it to return to the default 2 actions/row.
        self.assertEqual(vis("#resBody button"), 18)
        first_more.click()
        page.wait_for_timeout(200)
        self.assertEqual(first_more.get_attribute("aria-expanded"), "false")
        self.assertEqual(vis("#resBody button"), 16)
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
        self.assertTrue(page.locator("[data-mode=engine]").evaluate("el => el === document.activeElement"))
        reached = False
        for _ in range(10):
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(120)
            if page.evaluate("document.activeElement && document.activeElement.matches('[data-check]')"):
                reached = True
                break
        self.assertTrue(reached, "D-pad should reach the first row 检测 button")
        # 检测 → Right → 更多 → Enter expands and focuses the first secondary action.
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(200)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.classList.contains('tv-action-more')"), "D-pad Right should reach 更多")
        page.keyboard.press("Enter")
        page.wait_for_timeout(250)
        self.assertTrue(page.evaluate("document.activeElement && document.activeElement.classList.contains('tv-secondary')"), "OK on 更多 should focus the first revealed action")
        self.assertEqual(page.locator("#resBody .tv-action-more").first.get_attribute("aria-expanded"), "true")
        self._assert_clean(errors, unexpected)


if __name__ == "__main__":
    unittest.main()

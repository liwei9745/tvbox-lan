# -*- coding: utf-8 -*-
"""P1 browser regressions: three-tier navigation, rail accessibility, container-driven tablet layouts, host theme hooks.

Uses the real admin/app.html + CSS/JS with offline mocked API responses (same fixtures as the P0 browser test).
Run locally:  python -B -m unittest discover -s tests -p "test_responsive_p1_ui.py" -v
"""
import json
import os
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_responsive_p0_ui as base  # noqa: E402  (shared mock API fixtures)

try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
        raise
    sync_playwright = None

ADMIN = base.ADMIN
ASSETS = base.ASSETS
ORIGIN = base.ORIGIN
RESPONSES = base.RESPONSES

SETTINGS_FIXTURE = """<div id="p1-set-fixture"><div class="set-group on">
  <div id="cNet"><div class="card">网络卡片</div></div>
  <div id="cJsDev"><div class="card">Node 卡片</div></div>
  <div class="card set-strip">通栏信息条</div>
</div></div>"""

NAV_MEASURE = """() => {
  const v = (e) => { if(!e) return false; const c=getComputedStyle(e), r=e.getBoundingClientRect();
    return c.display!=="none" && c.visibility!=="hidden" && r.width>0 && r.height>0; };
  const s = document.querySelector("#sideNav"); const sr = s.getBoundingClientRect(); const c = document.querySelector(".content").getBoundingClientRect();
  const t = document.querySelector("#navToggle"); const a = document.querySelector("#sideNav .nav a");
  return {innerW: innerWidth, sw: document.documentElement.scrollWidth, side: {left: Math.round(sr.left), right: Math.round(sr.right), width: Math.round(sr.width)},
    rail: s.classList.contains("rail"), bottom: v(document.querySelector(".bottomnav")), navOpen: v(document.querySelector("#navOpen")),
    toggleVis: v(t), toggleLabel: t ? t.getAttribute("aria-label") : null, toggleExpanded: t ? t.getAttribute("aria-expanded") : null,
    contentW: Math.round(c.width), firstLinkTitle: a ? a.getAttribute("title") : null, auto: document.documentElement.classList.contains("nav-auto-rail")};
}"""

LAYOUT_MEASURE = """() => {
  const g = document.querySelector("#p1-set-fixture .set-group"); if(!g) return {missing: true};
  const cs = getComputedStyle(g); const cards = ["#cNet", "#cJsDev"].map(sel => { const r = document.querySelector("#p1-set-fixture " + sel).getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width)}; });
  return {tracks: cs.gridTemplateColumns.split(" ").length, cards, setW: Math.round(g.getBoundingClientRect().width), sw: document.documentElement.scrollWidth};
}"""

HELP_MEASURE = """() => {
  const g = document.querySelector(".help-grid"); const t = document.querySelector(".help-table"); const sc = t && t.closest(".scroll");
  return {grid: g ? getComputedStyle(g).gridTemplateColumns.split(" ").length : 0, tableW: t ? Math.round(t.getBoundingClientRect().width) : 0, tableClient: sc ? sc.clientWidth : 0, tableScroll: sc ? sc.scrollWidth : 0, sw: document.documentElement.scrollWidth};
}"""


@unittest.skipUnless(sync_playwright, "Playwright is required for responsive browser tests")
class ResponsiveP1UiTests(unittest.TestCase):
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

    def _open(self, width, height, touch, init_script=None):
        context = self.browser.new_context(viewport={"width": width, "height": height},
                                          is_mobile=touch, has_touch=touch, reduced_motion="reduce")
        self.addCleanup(context.close)
        errors, unexpected = [], []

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
            if path in RESPONSES:
                return route.fulfill(status=200, content_type="application/json; charset=utf-8",
                                     body=json.dumps(RESPONSES[path], ensure_ascii=False))
            if path.startswith("/api/"):
                unexpected.append(req.method + " " + path)
                return route.fulfill(status=200, content_type="application/json; charset=utf-8", body="{}")
            unexpected.append(req.method + " " + path)
            return route.fulfill(status=404, content_type="text/plain", body="not found")

        context.route("**/*", handle)
        page = context.new_page()
        self.addCleanup(page.close)
        page.on("pageerror", lambda err: errors.append(str(err)))
        if init_script:
            page.add_init_script(init_script)
        page.goto(ORIGIN + "/?nosse=1#/dashboard", wait_until="domcontentloaded", timeout=20000)
        page.wait_for_selector("#page .quick-link", timeout=15000)
        page.wait_for_timeout(300)
        return page, errors, unexpected

    def test_three_tier_navigation_and_rail_accessibility(self):
        cases = [
            (390, True, "compact"), (599, True, "compact"),
            (600, True, "medium"), (768, True, "medium"), (769, True, "medium"),
            (834, True, "medium"), (839, True, "medium"),
            (840, True, "expanded"), (1024, True, "expanded"), (1280, False, "expanded"),
        ]
        for width, touch, tier in cases:
            with self.subTest(width=width, tier=tier):
                page, errors, unexpected = self._open(width, 900, touch)
                m = page.evaluate(NAV_MEASURE)
                self.assertEqual(m["sw"], width, "page overflow at %dpx" % width)
                self.assertEqual(errors, [])
                self.assertEqual(unexpected, [])
                if tier == "compact":
                    self.assertLess(m["side"]["left"], 0, "compact sidebar must be off-canvas")
                    self.assertLessEqual(m["side"]["right"], 0)
                    self.assertFalse(m["rail"])
                    self.assertTrue(m["bottom"] and m["navOpen"], "bottom bar + menu button expected at %d" % width)
                    self.assertFalse(m["toggleVis"])
                    self.assertGreaterEqual(m["contentW"], width - 1)
                elif tier == "medium":
                    self.assertEqual(m["side"]["left"], 0)
                    self.assertEqual(m["side"]["width"], 64, "medium tier must be 64px rail at %d" % width)
                    self.assertTrue(m["rail"])
                    self.assertFalse(m["bottom"], "bottom bar must be hidden in medium tier")
                    self.assertFalse(m["navOpen"])
                    self.assertTrue(m["toggleVis"])
                    self.assertEqual(m["toggleLabel"], "展开侧栏")
                    self.assertEqual(m["toggleExpanded"], "false")
                    self.assertEqual(m["firstLinkTitle"], "概览", "rail links need title/tooltip")
                    self.assertGreaterEqual(m["contentW"], width - 65)
                    self.assertLessEqual(m["contentW"], width - 63)
                    # Visually hidden label must remain the link accessible name.
                    self.assertEqual(page.get_by_role("link", name="概览", exact=True).count(), 1)
                else:
                    self.assertEqual(m["side"]["left"], 0)
                    self.assertGreaterEqual(m["side"]["width"], 208)
                    self.assertFalse(m["rail"])
                    self.assertFalse(m["bottom"])
                    self.assertFalse(m["navOpen"])
                    self.assertTrue(m["toggleVis"])
                    self.assertEqual(m["toggleLabel"], "收起侧栏")
                    self.assertEqual(m["toggleExpanded"], "true")
                    self.assertEqual(m["contentW"], width - m["side"]["width"])
                    self.assertIsNone(m["firstLinkTitle"])
        # 768 → 769 no longer jumps from phone shell to full sidebar: both are 64px rails with +1px content.
        p768, _, _ = self._open(768, 900, True)
        m768 = p768.evaluate(NAV_MEASURE)
        p769, _, _ = self._open(769, 900, True)
        m769 = p769.evaluate(NAV_MEASURE)
        self.assertTrue(m768["rail"] and m769["rail"])
        self.assertEqual(m768["side"]["width"], 64)
        self.assertEqual(m769["side"]["width"], 64)
        self.assertEqual(m769["contentW"] - m768["contentW"], 1)

    def test_rail_expand_collapse_and_persistence(self):
        page, errors, unexpected = self._open(834, 900, True)
        self.assertEqual(page.evaluate(NAV_MEASURE)["side"]["width"], 64)
        page.click("#navToggle")
        page.wait_for_timeout(200)
        m = page.evaluate(NAV_MEASURE)
        self.assertFalse(m["rail"])
        self.assertEqual(m["side"]["width"], 208)
        self.assertEqual(m["toggleLabel"], "收起侧栏")
        self.assertEqual(m["toggleExpanded"], "true")
        self.assertTrue(page.locator('#sideNav .nav a[data-route="dashboard"] span').is_visible())
        self.assertIsNone(m["firstLinkTitle"])
        self.assertEqual(m["contentW"], 834 - 208)
        # Medium preference persists after reload (expanded), but never leaks into desktop preference.
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#page .quick-link", timeout=15000)
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate(NAV_MEASURE)["side"]["width"], 208)
        page.click("#navToggle")
        page.wait_for_timeout(200)
        m = page.evaluate(NAV_MEASURE)
        self.assertEqual(m["side"]["width"], 64)
        self.assertTrue(m["rail"])
        self.assertEqual(m["toggleLabel"], "展开侧栏")
        self.assertEqual(m["firstLinkTitle"], "概览")
        # Crossing into desktop tier uses the desktop preference (fresh context → expanded).
        page.set_viewport_size({"width": 1280, "height": 900})
        page.wait_for_timeout(350)
        m = page.evaluate(NAV_MEASURE)
        self.assertFalse(m["rail"])
        self.assertEqual(m["side"]["width"], 244)
        self.assertEqual(m["contentW"], 1280 - 244)
        # Crossing into compact closes the drawer/mask and hides rail semantics.
        page.set_viewport_size({"width": 390, "height": 900})
        page.wait_for_timeout(350)
        m = page.evaluate(NAV_MEASURE)
        self.assertEqual(m["side"]["width"], 320)
        self.assertTrue(m["bottom"])
        self.assertFalse(m["rail"])
        self.assertEqual(errors, [])
        self.assertEqual(unexpected, [])

    @staticmethod
    def _scale_text(page, selector):
        # Most controls have px sizes. Snapshot them first so nested spans scale once.
        page.evaluate("""selector => {
            const nodes = Array.from(document.querySelectorAll(selector));
            const sizes = nodes.map(el => parseFloat(getComputedStyle(el).fontSize));
            nodes.forEach((el, i) => el.style.fontSize = sizes[i] * 1.5 + "px");
        }""", selector)

    def test_short_windows_and_enlarged_navigation(self):
        for theme in ("classic", "apple"):
            for w, h in ((320, 568), (568, 320), (600, 360), (768, 360), (844, 390), (1024, 500)):
                with self.subTest(theme=theme, width=w):
                    page, errors, unexpected = self._open(w, h, True,
                        init_script=f"localStorage.setItem('tvbox.uiTheme', '{theme}')")
                    self.assertEqual(page.is_visible("#navOpen"), w < 600)
                    page.evaluate("document.querySelector('#pageTitle').textContent = '客户端订阅'")
                    self._scale_text(page, ".topbar *, .bottomnav *")
                    page.tap("#btnHelp", timeout=3000)
                    self.assertEqual(page.evaluate("innerWidth"), w)
                    self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), w)
                    if w < 600:
                        self.assertTrue(page.evaluate("""() => {
                            const deck = document.querySelector(".bottomnav");
                            const padding = parseFloat(getComputedStyle(document.querySelector("#page")).paddingBottom);
                            return padding >= deck.offsetHeight && [...deck.querySelectorAll("span")].every(el => {
                                const b = el.getBoundingClientRect(), cell = el.parentElement.getBoundingClientRect();
                                return b.left >= cell.left && b.right <= cell.right && b.bottom <= cell.bottom;
                            });
                        }"""))
                    menu = page.locator("#helpMenu")
                    self.assertTrue(menu.evaluate("""el => {
                        const b = el.getBoundingClientRect(), deck = document.querySelector(".bottomnav");
                        return b.left >= 0 && b.right <= innerWidth && el.scrollWidth <= el.clientWidth + 1
                            && b.bottom <= (deck.offsetHeight ? deck.getBoundingClientRect().top : innerHeight);
                    }"""))
                    update = menu.locator('a[href="#/update"]')
                    update.tap(trial=True, timeout=3000)  # real hit testing, no update request
                    page.keyboard.press("Escape")
                    self.assertTrue(page.is_visible("#btnHelp:focus"))
                    page.tap("#btnSearch")
                    page.wait_for_selector("#gsInput:focus", timeout=3000)
                    self._scale_text(page, ".gs-modal *")
                    if w == 568:
                        page.set_viewport_size({"width": w, "height": 210})
                    for _ in range(5):
                        page.keyboard.press("ArrowDown")
                    self.assertTrue(page.locator("#gsModal").evaluate("""el => {
                        const b = el.getBoundingClientRect(), list = el.querySelector("#gsList");
                        const row = list.lastElementChild, rect = row.getBoundingClientRect();
                        return b.top >= 0 && b.bottom <= innerHeight && list.scrollWidth <= list.clientWidth + 1
                            && row.classList.contains("on") && row.contains(document.elementFromPoint(
                                rect.left + rect.width / 2, rect.top + rect.height / 2));
                    }"""))
                    page.keyboard.press("Escape")
                    page.wait_for_selector("#btnSearch:focus", timeout=3000)
                    self.assertEqual(errors + unexpected, [])
                    page.context.close()

    def test_compact_drawer_focus_wrap_dismiss_and_resize(self):
        for theme in ("classic", "apple"):
            with self.subTest(theme=theme):
                page, errors, unexpected = self._open(390, 640, True,
                    init_script=f"localStorage.setItem('tvbox.uiTheme', '{theme}')")
                for trigger in ("#navOpen", "#bnMore"):
                    page.tap(trigger, timeout=3000)
                    page.wait_for_selector("#navClose:focus", timeout=3000)
                    self.assertEqual(page.locator(".main[inert], .bottomnav[inert]").count(), 2)
                    self.assertEqual(page.get_attribute(trigger, "aria-expanded"), "true")
                    self.assertEqual(page.evaluate("getComputedStyle(document.body).display"), "block")
                    page.keyboard.press("Control+k")
                    self.assertFalse(page.is_visible("#gsModal"))
                    for key, target in (("Shift+Tab", page.locator("#sideNav .nav a").last),
                                        ("Tab", page.locator("#navClose"))):
                        page.keyboard.press(key)
                        self.assertTrue(target.evaluate("""el => {
                            const b = el.getBoundingClientRect();
                            return el === document.activeElement && b.top >= 0 && b.bottom <= innerHeight;
                        }"""))
                    if trigger == "#bnMore":
                        page.get_by_role("button", name="关闭菜单").tap(timeout=3000)
                    else:
                        page.keyboard.press("Escape")
                    self.assertTrue(page.is_visible(trigger + ":focus"))
                    self.assertEqual(page.get_attribute(trigger, "aria-expanded"), "false")
                page.tap("#bnMore")
                page.set_viewport_size({"width": 600, "height": 360})
                page.wait_for_selector("#sideNav.rail:not(.open)", timeout=3000)
                self.assertEqual(page.locator("[inert], body.nav-open, #navMask:not([hidden])").count(), 0)
                self.assertFalse(page.is_visible("#navOpen"))
                self.assertTrue(page.is_visible("#navToggle:focus"))
                # Cover both a persistent link and the toggle that disappears at the breakpoint.
                if theme == "apple":
                    page.locator("#sideNav .nav a").first.focus()
                page.set_viewport_size({"width": 390, "height": 640})
                page.wait_for_selector("#navOpen:focus", timeout=3000)
                page.wait_for_selector("#sideNav", state="hidden", timeout=3000)
                self.assertEqual(errors + unexpected, [])

    def test_compact_drawer_back_and_link_use_history(self):
        for theme in ("classic", "apple"):
            with self.subTest(theme=theme):
                page, errors, unexpected = self._open(390, 640, True,
                    init_script=f"localStorage.setItem('tvbox.uiTheme', '{theme}')")
                page.tap("#navOpen")
                page.wait_for_selector("#navClose:focus", timeout=3000)
                self.assertIsNotNone(page.evaluate("(history.state || {}).__tvboxNav || null"))
                page.evaluate("history.back()")
                page.wait_for_selector("#sideNav:not(.open)", state="attached", timeout=3000)
                self.assertEqual(page.locator("body.nav-open").count(), 0)
                self.assertEqual(page.locator("[inert]").count(), 0)
                self.assertTrue(page.is_visible("#navOpen:focus"))
                page.tap("#navOpen")
                page.wait_for_selector("#navClose:focus", timeout=3000)
                page.locator('#sideNav .nav a[href="#/help"]').tap()
                page.wait_for_function("location.hash === '#/help'", timeout=5000)
                page.wait_for_selector("#page .help-grid", timeout=5000)
                page.wait_for_timeout(600)
                self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "page")
                self.assertEqual(page.locator("body.nav-open").count(), 0)
                self.assertEqual(page.locator("[inert]").count(), 0)
                self.assertIsNone(page.evaluate("(history.state || {}).__tvboxNav || null"))
                page.evaluate("history.back()")
                page.wait_for_function("location.hash === '#/dashboard'", timeout=5000)
                page.wait_for_selector("#page .quick-link", timeout=5000)
                self.assertEqual(errors + unexpected, [])

    def test_non_tv_import_and_stage_keep_complete_lists(self):
        page, errors, unexpected = self._open(840, 900, True)
        items = [{"id":str(i), "name":f"样例 {i}", "key":str(i), "sourceType":"cms"} for i in range(17)]
        page.route("**/api/source-catalog", lambda r: r.fulfill(json={"presets":items}))
        page.route("**/api/health/summary", lambda r: r.fulfill(json={"items":items, "total":len(items)}))
        page.evaluate("location.hash = '#/import'")
        page.wait_for_selector("#presetList [data-preset]")
        self.assertEqual(page.locator("#presetList .preset-item:visible").count(), len(items))
        self.assertFalse(page.is_visible("#presetPager"))
        page.evaluate("location.hash = '#/stage'")
        page.wait_for_selector("#resBody [data-check]")
        self.assertEqual(page.locator("#resBody tr:visible").count(), len(items))
        self.assertFalse(page.is_visible("#tvRowsTools"))
        self.assertEqual(errors + unexpected, [])

    def test_backup_tables_show_all_rows_outside_tv(self):
        page, errors, unexpected = self._open(1280, 900, False)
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
        self.assertEqual(page.locator("#vBody tr").count(), 12)
        self.assertEqual(page.locator("#bBody tr").count(), 12)
        self.assertFalse(page.is_visible("#vPager"))
        self.assertFalse(page.is_visible("#bPager"))
        self.assertEqual(errors + unexpected, [])

    def test_dedupe_groups_show_all_outside_tv(self):
        page, errors, unexpected = self._open(1280, 900, False)
        api_groups = [{"api": "https://a%d.invalid/api.php/provide/vod" % i,
                       "keep": {"key": "a%d" % i, "name": "接口组%d" % i, "stage": "promoted"},
                       "drop": [{"key": "b%d" % i, "name": "重复源%d" % i, "stage": "plain"}]} for i in range(1, 5)]
        sim_groups = [{"kind": "host", "host": "h%d.invalid" % i,
                       "items": [{"key": "h%da" % i, "name": "主机%d A" % i, "api": "https://h%d.invalid/a" % i, "stage": "plain"},
                                 {"key": "h%db" % i, "name": "主机%d B" % i, "api": "https://h%d.invalid/b" % i, "stage": "plain"}]} for i in range(1, 5)]
        page.route("**/api/dedupe", lambda r: r.fulfill(json={"api": api_groups, "similar": sim_groups, "content": [], "name": []}))
        page.evaluate("location.hash = '#/dedupe'")
        page.wait_for_selector("#ddOut [data-auto-merge]", timeout=5000)
        self.assertEqual(page.locator("#ddOut [data-auto-merge]").count(), 4)
        self.assertEqual(page.locator("#ddOut [data-man-merge]").count(), 4)
        self.assertEqual(page.locator("#ddOut .dd-group").count(), 0)
        self.assertEqual(page.locator("#ddPager").count(), 0)
        self.assertTrue(page.locator("#ddOut [data-auto-merge]").first.is_visible())
        self.assertTrue(page.locator("#ddOut [data-man-merge]").last.is_visible())
        self.assertEqual(errors + unexpected, [])

    def test_deck_padding_change_and_animated_dismiss(self):
        page, errors, unexpected = self._open(390, 640, True)
        page.emulate_media(reduced_motion="no-preference")
        page.wait_for_function("document.documentElement.style.getPropertyValue('--deck-space') !== ''")
        for padding in (36, 0):
            page.locator(".bottomnav").evaluate("(el, px) => el.style.paddingBottom = px + 'px'", padding)
            page.wait_for_function("""() => {
                const deck = document.querySelector(".bottomnav");
                const bottom = parseFloat(getComputedStyle(document.querySelector("#page")).paddingBottom);
                return bottom === deck.offsetHeight + 20;
            }""", timeout=3000)
        page.tap("#navOpen")
        page.wait_for_selector("#navClose:focus")
        page.keyboard.press("Escape")
        page.locator("#sideNav .nav a").last.evaluate("el => el.focus()")
        self.assertTrue(page.is_visible("#navOpen:focus"))
        self.assertEqual(errors + unexpected, [])

    def test_tv_identified_while_compact_drawer_open(self):
        page, errors, unexpected = self._open(390, 640, True)
        runtime = []
        page.route(ORIGIN + "/api/runtime", lambda route: runtime.append(route))
        page.goto(ORIGIN + "/?nav=open&nosse=1#/dashboard", wait_until="domcontentloaded")
        page.wait_for_selector("#navClose:focus", timeout=5000)
        self.assertTrue(runtime)
        for route in runtime:
            route.fulfill(json={"tvMode": True})
        page.wait_for_selector("html.tv-mode #bnMore:focus", timeout=5000)
        self.assertEqual(page.locator("[inert], body.nav-open, #navMask:not([hidden])").count(), 0)
        self.assertFalse(page.is_visible("#sideNav"))
        self.assertEqual(errors + unexpected, [])

    def test_compact_drawer_still_opens_and_closes(self):
        page, errors, unexpected = self._open(390, 900, True)
        page.click("#navOpen")
        page.wait_for_timeout(350)
        m = page.evaluate(NAV_MEASURE)
        self.assertEqual(m["side"]["left"], 0)
        self.assertTrue(page.locator("body.nav-open").count() == 1)
        page.mouse.click(380, 450)  # mask area to the right of the 320px drawer
        page.wait_for_timeout(350)
        m = page.evaluate(NAV_MEASURE)
        self.assertLess(m["side"]["left"], 0)
        self.assertEqual(page.locator("body.nav-open").count(), 0)
        self.assertEqual(errors, [])
        self.assertEqual(unexpected, [])

    def test_settings_and_help_layouts_are_content_driven(self):
        # content width follows nav tier (rail/sidebar), so the layout must respond to content, not just viewport.
        settings_cases = {600: 1, 768: 1, 834: 12, 840: 1, 1024: 12, 1280: 12}
        help_cases = {600: 1, 768: 1, 834: 1, 840: 1, 1024: 1, 1280: 2}
        for width, expected_tracks in settings_cases.items():
            with self.subTest(width=width, page="settings"):
                page, errors, unexpected = self._open(width, 950, width < 1024)
                page.evaluate("(html) => document.querySelector('#page').insertAdjacentHTML('beforeend', html)", SETTINGS_FIXTURE)
                page.wait_for_timeout(150)
                m = page.evaluate(LAYOUT_MEASURE)
                self.assertEqual(m["tracks"], expected_tracks, "settings tracks at %d" % width)
                self.assertEqual(m["sw"], width, "page overflow at %d" % width)
                if expected_tracks == 12:
                    self.assertEqual(m["cards"][0]["y"], m["cards"][1]["y"], "settings cards should share a row at %d" % width)
                    self.assertNotEqual(m["cards"][0]["x"], m["cards"][1]["x"])
                    self.assertGreaterEqual(m["cards"][0]["w"], 300)
                else:
                    self.assertNotEqual(m["cards"][0]["y"], m["cards"][1]["y"], "settings cards should stack at %d" % width)
                self.assertEqual(errors, [])
                self.assertEqual(unexpected, [])
        for width, expected_cols in help_cases.items():
            with self.subTest(width=width, page="help"):
                page, errors, unexpected = self._open(width, 950, width < 1024)
                page.evaluate("location.hash = '#/help'")
                page.wait_for_selector(".help-grid", timeout=8000)
                page.wait_for_timeout(300)
                h = page.evaluate(HELP_MEASURE)
                self.assertEqual(h["grid"], expected_cols, "help grid columns at %d" % width)
                self.assertEqual(h["sw"], width, "page overflow at %d" % width)
                if width in (834, 1024):
                    self.assertLessEqual(h["tableScroll"], h["tableClient"] + 1, "help table should fit its card at %d" % width)
                if width == 1280:
                    self.assertGreaterEqual(h["tableW"], 640)
                self.assertEqual(errors, [])
                self.assertEqual(unexpected, [])

    def test_theme_switch_notifies_android_host_and_updates_theme_color(self):
        init = "window.__hostThemes = []; window.TVBoxHost = { setUiTheme: function(t){ window.__hostThemes.push(t); } };"
        page, errors, unexpected = self._open(1280, 900, False, init_script=init)
        self.assertEqual(page.evaluate("window.__hostThemes"), ["classic"])
        self.assertEqual(page.get_attribute('meta[name="theme-color"]', "content"), "#0F172A")
        page.click('.theme-switch [data-ui-theme-set="apple"]')
        page.wait_for_timeout(250)
        self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-ui-theme')"), "apple")
        self.assertEqual(page.evaluate("window.__hostThemes[window.__hostThemes.length - 1]"), "apple")
        self.assertEqual(page.get_attribute('meta[name="theme-color"]', "content"), "#F2F2F7")
        page.click('.theme-switch [data-ui-theme-set="classic"]')
        page.wait_for_timeout(250)
        self.assertEqual(page.evaluate("window.__hostThemes[window.__hostThemes.length - 1]"), "classic")
        self.assertEqual(page.get_attribute('meta[name="theme-color"]', "content"), "#0F172A")
        self.assertEqual(errors, [])
        self.assertEqual(unexpected, [])


if __name__ == "__main__":
    unittest.main()

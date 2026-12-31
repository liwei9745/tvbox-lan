"""Offline D-pad regression: the compatibility table must not clip TV focus."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tv_focus_audit import Fixture, ORIGIN, chromium  # noqa: E402

try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
        raise
    sync_playwright = None


DESTINATIONS = [
    "#/dashboard", "#/stage", "#/import?tab=web", "#/library?tab=table",
    "#/ops?tab=play", "#/import", "#/dedupe", "#/live", "#/backup",
    "#/settings", "#/library", "#/clients",
]

# Measure without scrolling, calling focus(), or clicking anything. Include the
# 6px TV focus halo and both viewport bars, not just the link center.
FOCUS = """() => {
    const a = document.activeElement;
    if (!a.matches("#page tbody a")) return null;
    const r = a.getBoundingClientRect();
    const scroller = a.closest(".scroll");
    const box = scroller.getBoundingClientRect();
    const header = scroller.querySelector("th").getBoundingClientRect();
    const top = document.querySelector(".topbar").getBoundingClientRect().bottom;
    const bottom = document.querySelector(".bottomnav").getBoundingClientRect().top;
    const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    const clearance = Math.min(r.top - Math.max(top, header.bottom, box.top, 0),
        Math.min(bottom, box.bottom, innerHeight) - r.bottom,
        r.left - Math.max(box.left, 0), Math.min(box.right, innerWidth) - r.right);
    return {href:a.getAttribute("href"), height:r.height, clearance,
        focusRing:getComputedStyle(a).boxShadow !== "none", hit:hit?.tagName,
        centered:a.contains(hit), y:r.y, boxTop:box.top, scrollTop:scroller.scrollTop};
}"""


@unittest.skipUnless(sync_playwright, "Playwright is required for TV compatibility tests")
class CompatFocusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        try:
            cls.browser = chromium(pw)
        except Error:
            if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
                raise
            raise unittest.SkipTest("No local Chromium browser is available")
        cls.addClassCleanup(cls.browser.close)

    def open_compat(self, theme, tv, delayed=False):
        fixture = Fixture(0)
        fixture.responses["/api/runtime"] = {"kind": "android", "tvMode": tv}
        context = self.browser.new_context(viewport={"width": 1280, "height": 720},
                                           offline=True, service_workers="block", reduced_motion="reduce")
        self.addCleanup(self.assertEqual, fixture.events, [])
        self.addCleanup(context.close)
        fixture.attach(context)
        page = context.new_page()
        page.set_default_timeout(5000)
        if delayed:
            page.add_init_script("""
                const ready = new Promise(resolve => window.releaseRuntime = resolve);
                const request = window.fetch;
                window.fetch = async (...args) => {
                    if (args[0] === "/api/runtime") await ready;
                    return request(...args);
                };
            """)
        page.goto(f"{ORIGIN}/?nosse=1&ui={theme}#/compat", wait_until="domcontentloaded")
        page.wait_for_selector("#page tbody a")
        self.assertEqual(page.locator("html").get_attribute("data-ui-theme"), theme)
        self.assertEqual(page.locator("#page a").evaluate_all(
            "links => links.map(a => a.getAttribute('href'))"), ["/legacy", *DESTINATIONS])
        if delayed or not tv:
            self.assertFalse(page.locator("html.tv-mode").count())
            self.assertTrue(page.locator("#page .scroll").evaluate("""s =>
                getComputedStyle(s).overflowY === "auto" && s.scrollHeight > s.clientHeight &&
                Math.abs(s.clientHeight - innerHeight * 0.52) < 1"""))
        if delayed:
            page.evaluate("releaseRuntime()")
        return page

    def test_table_keeps_non_tv_scroll_and_destinations(self):
        self.open_compat("classic", tv=False)

    def test_tv_arrows_never_lose_a_mapping_under_the_header(self):
        for theme in ("classic", "apple"):
            for delayed in (False, True):
                with self.subTest(theme=theme, delayed=delayed):
                    page = self.open_compat(theme, tv=True, delayed=delayed)
                    page.wait_for_selector('html.tv-mode #page a[href="/legacy"]:focus')
                    visited = []
                    for key, count in (("ArrowDown", 9), ("ArrowUp", 12)):
                        for _ in range(count):
                            page.keyboard.press(key)
                            row = page.evaluate(FOCUS)
                            if row:
                                visited.append((key, row))
                            if key == "ArrowUp" and row and row["href"] == DESTINATIONS[0]:
                                break
                    self.assertIn(("ArrowUp", "#/import"), [(k, r["href"]) for k, r in visited])
                    # Walk from the first row to the last without relying on font-dependent
                    # geometry between /legacy and the first down-arrow landing.
                    self.assertEqual(visited[-1][1]["href"], DESTINATIONS[0])
                    for key, targets in (("ArrowDown", DESTINATIONS[1:]),
                                         ("ArrowUp", DESTINATIONS[-2::-1])):
                        for href in targets:
                            page.keyboard.press(key)
                            row = page.evaluate(FOCUS)
                            self.assertIsNotNone(row, href)
                            self.assertEqual(row["href"], href)
                            visited.append((key, row))
                    failures = [(k, r) for k, r in visited if not r["centered"] or not r["focusRing"]
                                or r["height"] < 56 or r["clearance"] < 6]
                    self.assertFalse(failures, failures)


if __name__ == "__main__":
    unittest.main()

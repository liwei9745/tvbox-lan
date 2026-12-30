# -*- coding: utf-8 -*-
"""P1 responsive navigation, tablet layout and Android theme-bar contract tests (static)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class P1StaticContractTests(unittest.TestCase):
    def test_three_nav_tiers_css(self):
        layout = read("admin/assets/layout.css")
        self.assertNotIn("@media (max-width:768px)", layout)
        self.assertIn("@media (min-width:600px) and (max-width:839px)", layout)
        self.assertIn("@media (max-width:599px)", layout)
        self.assertIn(":is(.sidebar.rail, html.nav-auto-rail .sidebar){width:64px;flex:0 0 64px", layout)
        self.assertIn(":is(.sidebar.rail, html.nav-auto-rail .sidebar) .brand{flex-direction:column", layout)
        # Rail labels remain accessible: visually hidden, not display:none.
        self.assertIn(":is(.sidebar.rail, html.nav-auto-rail .sidebar) .nav a > span:not(.ico):not(.nav-badge){position:absolute;width:1px;height:1px", layout)
        self.assertNotIn(".sidebar.rail .nav a span:not(.ico){display:none}", layout)
        # Content is a query container for settings/help.
        self.assertIn("#page{container-type:inline-size;container-name:page}", layout)

    def test_three_nav_tiers_js_and_prepaint(self):
        app = read("admin/app.html")
        for needle in (
            'const mqCompact = window.matchMedia("(max-width: 599px)");',
            'const mqMedium = window.matchMedia("(min-width: 600px) and (max-width: 839px)");',
            'const NAV_MEDIUM_KEY = "tvbox.nav.medium";',
            'function navTier(){',
            'function setRail(mode, { persist = false } = {}){',
            'function syncNavForViewport(){',
            'navToggle.setAttribute("aria-label", rail ? "展开侧栏" : "收起侧栏");',
            'a.setAttribute("title", label);',
            'pref = tier === "medium" ? (localStorage.getItem(NAV_MEDIUM_KEY) || "rail") : (localStorage.getItem(NAV_KEY) || "expanded");',
            'if(!sideNav || !mqCompact.matches) return;',
            'if(navTier() === "compact") return;',
            'mqCompact.addEventListener("change", onNavMediaChange);',
            'mqMedium.addEventListener("change", onNavMediaChange);',
            'root.classList.add("nav-auto-rail")',
            'localStorage.getItem("tvbox.nav.medium") !== "expanded"',
        ):
            self.assertIn(needle, app)
        self.assertNotIn('window.matchMedia("(max-width: 768px)")', app)
        self.assertNotIn("const mqMobile", app)

    def test_settings_and_help_are_content_driven(self):
        css = read("admin/assets/pages.css")
        self.assertIn(".set-group{display:none;grid-template-columns:minmax(0,1fr);gap:20px;align-items:stretch}", css)
        self.assertIn("@container page (min-width:720px){", css)
        self.assertIn("#cNet,#cJsDev,#cScan,#cTv,#cPublish,#cNotify,#cCreds,#cQr,#cService,#cDataDir{grid-column:span 6}", css)
        self.assertNotIn("@media (max-width:1100px){\n  .set-group", css)
        self.assertIn(".help-grid{display:grid;grid-template-columns:minmax(0,1fr);gap:20px;align-items:start}", css)
        self.assertIn("@container page (min-width:940px){", css)
        self.assertIn("grid-template-columns:minmax(0,1.45fr) minmax(0,.9fr)", css)
        self.assertIn(".scroll table.tbl.help-table{min-width:640px}", css)
        self.assertNotIn("@media (max-width:1100px){.help-grid", css)

    def test_android_system_bars_follow_theme(self):
        app = read("admin/app.html")
        self.assertIn('<meta name="theme-color" id="themeColor" content="#0F172A">', app)
        self.assertIn('meta.setAttribute("content", t === "apple" ? "#F2F2F7" : "#0F172A");', app)
        theme = read("admin/assets/theme.js")
        for needle in ("function syncHostTheme(theme)", "window.TVBoxHost.setUiTheme(theme)", 'meta[name="theme-color"]', 'apple ? "#F2F2F7" : "#0F172A"', "syncHostTheme(theme);"):
            self.assertIn(needle, theme)
        kt = read("apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt")
        for needle in (
            "import androidx.core.view.WindowInsetsControllerCompat",
            "private lateinit var safeRoot: android.widget.FrameLayout",
            "private fun applySystemBarTheme(theme: String)",
            "safeRoot.setBackgroundColor(barColor)",
            "window.statusBarColor = barColor",
            "window.navigationBarColor = barColor",
            "controller.isAppearanceLightStatusBars = apple",
            "controller.isAppearanceLightNavigationBars = apple",
            'fun setUiTheme(theme: String)',
            'runOnUiThread { applySystemBarTheme(t) }',
            'applySystemBarTheme("classic")',
            '}, "TVBoxHost")',
        ):
            self.assertIn(needle, kt)
        # Bridge is still exposed under the same host object used by tv-nav/theme JS.
        self.assertIn('window.TVBoxHost', read("admin/assets/tv-nav.js"))

    def test_assets_version_and_touch_token_preserved(self):
        app = read("admin/app.html")
        for needle in ("tokens.css?v=20261230r", "layout.css?v=20261230r", "pages.css?v=20261230r", "touch.css?v=20261230r", "theme.js?v=20261230r", "dashboard.js?v=20261230r"):
            self.assertIn(needle, app)
        self.assertIn("--tap-min:44px", read("admin/assets/tokens.css"))
        self.assertIn("html.tv-mode{--tap-min:0px}", read("admin/assets/touch.css"))


if __name__ == "__main__":
    unittest.main()

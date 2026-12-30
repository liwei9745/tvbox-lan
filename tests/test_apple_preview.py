# -*- coding: utf-8 -*-
"""Apple HIG 备用方案预览 + 设置页 12 栏重构的静态回归测试。"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "admin" / "assets" / "apple-preview"


class ApplePreviewTests(unittest.TestCase):
    def test_preview_files_and_apple_tokens_present(self):
        for name in ("index.html", "apple-style.css", "preview.css", "apple.js", "README.md"):
            self.assertTrue((PREVIEW / name).is_file(), name)
        base = (PREVIEW / "apple-style.css").read_text(encoding="utf-8")
        for needle in ("--text-body: 1.0625rem", "--accent: #007aff", "--glass-bg:",
                       ".sidebar", ".list-row", ".segmented", "--radius-lg: 22px"):
            self.assertIn(needle, base)
        css = (PREVIEW / "preview.css").read_text(encoding="utf-8")
        for needle in (".preview-sidebar", ".preview-toolbar", ".preview-tabbar",
                       ".health-ribbon", ".list-row.preview-row", ".settings-grid",
                       ".strip-card", ".pv-sheet", "@media (max-width:900px)",
                       "prefers-reduced" if "prefers-reduced" in css else "@media (max-width:640px)"):
            self.assertIn(needle, css)
        html = (PREVIEW / "index.html").read_text(encoding="utf-8")
        for needle in ('data-theme="light"', "apple-style.css", "preview.css?v=20261230c",
                       "apple.js?v=20261230c", "preview-sidebar", "preview-toolbar",
                       "preview-tabbar", 'id="i-overview"', 'id="i-folder"',
                       'data-appearance="light"', 'data-appearance="dark"'):
            self.assertIn(needle, html)
        self.assertNotIn("fonts.googleapis", html)
        self.assertNotIn("http://", html.split("preview-tabbar")[0])

    def test_preview_is_read_only_and_uses_live_host_apis(self):
        js = (PREVIEW / "apple.js").read_text(encoding="utf-8")
        for needle in ("/api/governance", "/api/state", "/api/library?", "/api/engine/scan",
                       "/api/settings", "/api/service/status", "/api/data-location",
                       "/api/runtime", "/api/publish", "/api/browser/status",
                       "postJSON('/api/data-location/browse'", "data-preview-toast",
                       "openInfoSheet", "openDirSheet", "setAppearance", "preview-tabbar"):
            self.assertIn(needle, js)
        # preview never writes settings or triggers tasks
        self.assertNotIn("postJSON('/api/settings'", js)
        self.assertNotIn("postJSON('/api/parsecheck'", js)
        self.assertNotIn("postJSON('/api/data-location'", js)
        self.assertIn("设计预览：不会", js)
        readme = (PREVIEW / "README.md").read_text(encoding="utf-8")
        for needle in ("只读预览", "不写入配置", "4.53–7.64:1", "materials.md",
                       "lists-and-tables.md", "designing-for-macos.md"):
            self.assertIn(needle, readme)

    def test_settings_redesign_and_preview_links(self):
        settings = (ROOT / "admin" / "assets" / "pages" / "settings.js").read_text(encoding="utf-8")
        for needle in ('<div id="cJsDev"></div>',
                       'data-g="scan"><div id="cScan"></div><div id="cTv"></div><div id="cL5"></div>',
                       'set-strip', 'qr-stage', "JS 执行器", "cMaint"):
            self.assertIn(needle, settings)
        self.assertNotIn("jsdev-setup", settings)
        css = (ROOT / "admin" / "assets" / "pages.css").read_text(encoding="utf-8")
        for needle in (".set-group{display:none;grid-template-columns:repeat(12,minmax(0,1fr));gap:20px;align-items:stretch}",
                       "#cNet,#cJsDev,#cScan,#cTv,#cPublish,#cNotify,#cCreds,#cQr,#cService,#cDataDir{grid-column:span 6}",
                       ".set-group>div>.card,.set-group>.card{height:100%;min-width:0;display:flex;flex-direction:column}",
                       ".set-strip{display:flex;flex-direction:row",
                       ".qr-stage{display:flex;flex-direction:column"):
            self.assertIn(needle, css)
        help_js = (ROOT / "admin" / "assets" / "pages" / "help.js").read_text(encoding="utf-8")
        self.assertIn("/assets/apple-preview/index.html", help_js)
        for doc, needle in ((ROOT / "README.md", "/assets/apple-preview/index.html"),
                            (ROOT / "部署说明.md", "/assets/apple-preview/index.html"),
                            (ROOT / "docs" / "源测试体系.md", "## 55.")):
            text = doc.read_text(encoding="utf-8")
            self.assertIn(needle, text, doc.name)
        docs = (ROOT / "docs" / "源测试体系.md").read_text(encoding="utf-8")
        self.assertIn("## 55.", docs)
        self.assertIn("Apple HIG", docs)
        self.assertIn("12 栏", docs)
        self.assertIn("apple-preview", docs)


    def test_dual_theme_switch_in_real_app(self):
        app = (ROOT / "admin" / "app.html").read_text(encoding="utf-8")
        for needle in ('data-ui-theme="classic"', 'class="theme-switch"',
                       'data-ui-theme-set="classic"', 'data-ui-theme-set="apple"',
                       'href="/assets/apple-theme.css?v=20261229h"',
                       'src="/assets/theme.js?v=20261229h"', "tvbox.uiTheme",
                       'class="help-theme"', "role=\"menuitemradio\"",
                       "apple-preview/index.html"):
            self.assertIn(needle, app)
        theme = (ROOT / "admin" / "assets" / "theme.js").read_text(encoding="utf-8")
        for needle in ("tvbox.uiTheme", "applyUiTheme", "data-ui-theme",
                       'theme === "apple" ? "light" : "dark"', "localStorage.setItem",
                       'addEventListener("storage"', "aria-checked", "ui-theme-change"):
            self.assertIn(needle, theme)
        css = (ROOT / "admin" / "assets" / "apple-theme.css").read_text(encoding="utf-8")
        for needle in ('html[data-ui-theme="apple"]', "--bg:#f2f2f7", "--sidebar:260px",
                       "backdrop-filter:blur(24px)", 'html[data-ui-theme="apple"] .theme-switch',
                       'html[data-ui-theme="apple"] .help-theme',
                       'html[data-ui-theme="apple"] .card{background:#fff',
                       'html[data-ui-theme="apple"] .btn.primary',
                       'html[data-ui-theme="apple"] .lib-card',
                       'html[data-ui-theme="apple"] .set-strip',
                       'html[data-ui-theme="apple"].tv-mode .bottomnav',
                       "@media (prefers-reduced-transparency:reduce)"):
            self.assertIn(needle, css)
        self.assertNotIn("\n.card{", css)
        self.assertIn("--accent:#0062ce", css)
        preview = (PREVIEW / "index.html").read_text(encoding="utf-8")
        for needle in ("/app?ui=apple", "/app?ui=classic", "已接入正式界面"):
            self.assertIn(needle, preview)
        docs = (ROOT / "docs" / "源测试体系.md").read_text(encoding="utf-8")
        self.assertIn("## 56.", docs)
        self.assertIn("经典 / Apple", docs)

if __name__ == "__main__":
    unittest.main()

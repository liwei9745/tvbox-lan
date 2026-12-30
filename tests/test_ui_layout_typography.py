# -*- coding: utf-8 -*-
"""UI layout/typography regression tests (wide dashboard + readable type scale)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "admin" / "assets"


class UiDesignSystemTests(unittest.TestCase):
    def test_type_scale_tokens_and_base_font(self):
        tokens = (ASSETS / "tokens.css").read_text(encoding="utf-8")
        for needle in ("--fs-xs:12px", "--fs-sm:14px", "--fs-base:16px",
                       "--fs-md:18px", "--fs-lg:22px", "--fs-xl:28px",
                       "--sidebar:244px", "Microsoft YaHei UI"):
            self.assertIn(needle, tokens)
        base = (ASSETS / "base.css").read_text(encoding="utf-8")
        self.assertIn("font:var(--fs-base)/var(--lh-body) var(--font)", base)
        self.assertIn(".hint{color:var(--muted);font-size:var(--fs-sm)", base)

    def test_content_uses_wide_viewport_and_sidebar_scrolls(self):
        layout = (ASSETS / "layout.css").read_text(encoding="utf-8")
        self.assertNotIn("max-width:1360px", layout)
        self.assertIn(".content{padding:24px 28px 44px", layout)
        self.assertIn("width:100%;min-width:0", layout)
        self.assertIn("height:100vh;padding:18px 14px 14px;overflow-y:auto", layout)
        self.assertIn(".topbar h1{margin:0;font-size:var(--fs-lg)", layout)
        self.assertIn(".nav a{display:flex;align-items:center;gap:10px;padding:9px 10px", layout)
        self.assertIn("font-size:15px;text-decoration:none}", layout)

    def test_component_typography_and_spacing_scale(self):
        comp = (ASSETS / "components.css").read_text(encoding="utf-8")
        for needle in (".card-title{display:flex;align-items:center;gap:var(--sp-2);margin:0 0 14px;font-size:var(--fs-base)",
                       ".btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;",
                       "min-height:max(38px,var(--tap-min));padding:8px 16px",
                       ".btn.sm{min-height:max(32px,var(--tap-min));padding:5px 11px;font-size:13px}",
                       ".kpi .k{font-size:var(--fs-sm)",
                       ".kpi .v{font:600 var(--fs-xl)/1.2 var(--mono)",
                       "@media (min-width:1260px) and (max-width:1400px)",
                       ".kpi-strip{grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px}",
                       "white-space:nowrap}"):
            self.assertIn(needle, comp)

    def test_dashboard_uses_responsive_grid_not_fixed_split(self):
        dash = (ASSETS / "pages" / "dashboard.js").read_text(encoding="utf-8")
        for needle in ("dash-grid", "dash-recent", "dash-system", "dash-todo",
                       "quick-links", "quick-link-title", "Array.from({ length: 7 })"):
            self.assertIn(needle, dash)
        self.assertNotIn("dash-split", dash)
        css = (ASSETS / "pages.css").read_text(encoding="utf-8")
        for needle in (".dash-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.05fr)",
                       "grid-template-areas:\"recent system\" \"todo todo\"",
                       "align-items:stretch",
                       "@media (min-width:1950px){.dash-grid{grid-template-columns:minmax(0,.85fr) minmax(0,.95fr) minmax(0,1.6fr)",
                       ".lib-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr))",
                       "#todoBox{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr))",
                       ".dash-grid .card{display:flex;flex-direction:column;flex:1;min-width:0}",
                       "#healthBox>div:last-child{border-bottom:0!important}",
                       ".scan-metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))",
                       ".scan-foot{display:flex;align-items:center;justify-content:space-between",
                       "#todoBox>.row{display:grid;grid-template-columns:minmax(0,1fr) auto"):
            self.assertIn(needle, css)
        for needle in ("scan-metrics", "scan-foot", "去检测中心"):
            self.assertIn(needle, dash)
        app = (ROOT / "admin" / "app.html").read_text(encoding="utf-8")
        for needle in ("tokens.css?v=20261230q", "base.css?v=20261230q",
                       "components.css?v=20261230q", "layout.css?v=20261230q",
                       "pages.css?v=20261230q", "dashboard.js?v=20261230q"):
            self.assertIn(needle, app)

    def test_settings_devices_help_share_full_width_system(self):
        css = (ASSETS / "pages.css").read_text(encoding="utf-8")
        for needle in (".settings-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));gap:20px;align-items:stretch}",
                       ".settings-grid>*{min-width:0}",
                       ".settings-grid>div>.card{height:100%}",
                       "#setGrid{display:block}",
                       ".set-group{display:none;grid-template-columns:minmax(0,1fr);gap:20px;align-items:stretch}",
                       "#cNet,#cJsDev,#cScan,#cTv,#cPublish,#cNotify,#cCreds,#cQr,#cService,#cDataDir{grid-column:span 6}",
                       ".set-group>div>.card,.set-group>.card{height:100%;min-width:0;display:flex;flex-direction:column}",
                       ".set-strip{display:flex;flex-direction:row;align-items:center;justify-content:space-between",
                       ".qr-stage{display:flex;flex-direction:column;align-items:center;justify-content:center",
                       ".task-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr))",
                       ".help-grid{display:grid;grid-template-columns:minmax(0,1fr);gap:20px;align-items:start}",
                       "@container page (min-width:940px)",
                       "grid-template-columns:minmax(0,1.45fr) minmax(0,.9fr)",
                       "@container page (min-width:720px)",
                       ".help-hero{display:flex;align-items:flex-start;gap:16px}",
                       "#devList>.card{display:flex;flex-direction:column}",
                       "#devList .empty{flex:1;justify-content:center}"):
            self.assertIn(needle, css)
        self.assertNotIn(".settings-grid{display:grid;grid-template-columns:repeat(auto-fill", css)
        self.assertNotIn(".set-group{display:none;grid-column:1/-1;grid-template-columns:repeat(auto-fill", css)
        help = (ASSETS / "pages" / "help.js").read_text(encoding="utf-8")
        for needle in ("help-layout", "help-hero", "help-grid", "help-steps", "help-download",
                       "help-table", "一分钟快速上手", "全平台下载"):
            self.assertIn(needle, help)
        self.assertNotIn("max-width:960px", help)
        self.assertNotIn("linear-gradient(135deg", help)
        self.assertNotIn("🚀", help)
        dev = (ASSETS / "pages" / "devices.js").read_text(encoding="utf-8")
        self.assertIn('<div class="settings-grid"><div id="devList"></div><div id="devForm"></div></div>', dev)
        settings = (ASSETS / "pages" / "settings.js").read_text(encoding="utf-8")
        for needle in ('<div id="cJsDev"></div>', 'data-g="scan"><div id="cScan"></div><div id="cTv"></div><div id="cL5"></div>',
                       'id="cJsDev"', 'set-strip', 'qr-stage', 'JS 执行器'):
            self.assertIn(needle, settings)
        self.assertNotIn('jsdev-setup', settings)


if __name__ == "__main__":
    unittest.main()

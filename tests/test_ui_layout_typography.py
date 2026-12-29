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
                       "min-height:38px;padding:8px 16px",
                       ".btn.sm{min-height:32px;padding:5px 11px;font-size:13px}",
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
                       "align-items:start",
                       "@media (min-width:1600px){.dash-grid{grid-template-columns:minmax(0,.95fr) minmax(0,1.05fr) minmax(0,1.15fr)",
                       ".lib-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr))",
                       "#todoBox{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr))"):
            self.assertIn(needle, css)
        app = (ROOT / "admin" / "app.html").read_text(encoding="utf-8")
        for needle in ("tokens.css?v=20261229d", "base.css?v=20261229d",
                       "components.css?v=20261229d", "layout.css?v=20261229d",
                       "pages.css?v=20261229d", "dashboard.js?v=20261229d"):
            self.assertIn(needle, app)


if __name__ == "__main__":
    unittest.main()

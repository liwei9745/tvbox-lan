# -*- coding: utf-8 -*-
"""P0 responsive accessibility contract tests (static, no browser required)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class P0StaticContractTests(unittest.TestCase):
    def test_tap_min_tokens_and_coarse_override(self):
        tokens = read("admin/assets/tokens.css")
        self.assertIn("--tap-min:44px", tokens)
        touch = read("admin/assets/touch.css")
        self.assertRegex(touch, r"@media\s*\(pointer:\s*coarse\)\s*\{\s*:root\{--tap-min:48px\}")

    def test_core_controls_use_touch_floor(self):
        components = read("admin/assets/components.css")
        for needle in (
            "min-height:max(38px,var(--tap-min))",
            ".btn.sm{min-height:max(32px,var(--tap-min))",
            ".theme-switch button{position:relative;min-height:max(28px,var(--tap-min))",
            ".help-theme-opts button{min-height:max(28px,var(--tap-min))",
            ".chip{display:inline-flex;align-items:center;gap:6px;padding:7px 14px",
            ".seg-btn{position:relative;border:0",
            ".field input,.field select,.field textarea{padding:9px 12px",
            ".drawer .dhead [data-close],.drawer .dfoot [data-close]{min-width:max(44px,var(--tap-min));min-height:max(40px,var(--tap-min))}",
        ):
            self.assertIn(needle, components)
        layout = read("admin/assets/layout.css")
        for needle in (
            ".nav a{display:flex;align-items:center;gap:10px;min-height:max(40px,var(--tap-min))}",
            ".nav-toggle{display:grid;place-items:center;width:max(34px,var(--tap-min));height:max(34px,var(--tap-min))",
            "min-height:max(36px,var(--tap-min))",
            "min-height:max(42px,var(--tap-min))",
        ):
            self.assertIn(needle, layout)
        pages = read("admin/assets/pages.css")
        for needle in (
            ".subtab{position:relative;flex:0 0 auto;min-height:max(44px,var(--tap-min))",
            "min-height:max(42px,var(--tap-min));padding:8px 10px",
            "#healthChips .chip{flex:none;min-width:0;min-height:max(40px,var(--tap-min))",
            "#resBody td:nth-child(4) .btn{min-width:max(44px,var(--tap-min));min-height:max(36px,var(--tap-min))",
            ".preset-actions .btn{min-height:max(44px,var(--tap-min))",
        ):
            self.assertIn(needle, pages)
        apple = read("admin/assets/apple-theme.css")
        for needle in (
            "html[data-ui-theme=\"apple\"] .btn{min-height:max(38px,var(--tap-min))",
            "html[data-ui-theme=\"apple\"] .btn.sm{min-height:max(32px,var(--tap-min))",
            "html[data-ui-theme=\"apple\"] .lib-acts .btn{min-height:max(32px,var(--tap-min))",
            "html[data-ui-theme=\"apple\"] .icon-btn{min-height:max(40px,var(--tap-min))",
            "html[data-ui-theme=\"apple\"] .topbar .icon-btn{min-height:max(40px,var(--tap-min))",
            "html[data-ui-theme=\"apple\"] .nav a{min-height:max(44px,var(--tap-min))",
        ):
            self.assertIn(needle, apple)
        touch = read("admin/assets/touch.css")
        for needle in (
            "html.tv-mode{--tap-min:0px}",
            "html:not(.tv-mode)[data-ui-theme] .switch{width:var(--tap-min);height:var(--tap-min)",
            "html:not(.tv-mode)[data-ui-theme] .switch i{inset:auto;top:50%;left:50%;width:40px;height:22px;transform:translate(-50%,-50%)}",
            "html:not(.tv-mode)[data-ui-theme=\"apple\"] .switch{width:51px;min-width:51px}",
            "html:not(.tv-mode)[data-ui-theme] .lib-check{top:0;right:0;width:var(--tap-min);height:var(--tap-min)",
            "html:not(.tv-mode)[data-ui-theme] label.row:has(input[type=\"checkbox\"]:not(.lib-cb))",
            "html:not(.tv-mode) :where(input:not([type=\"checkbox\"]):not([type=\"radio\"]):not([type=\"hidden\"]):not([type=\"file\"]):not([type=\"range\"]), select, textarea){min-height:var(--tap-min)}",
        ):
            self.assertIn(needle, touch)
        # P0 不改变 TV 10-foot 几何（留给 P2）：结构性规则必须排除 tv-mode
        self.assertNotIn("html[data-ui-theme] .switch{width", touch)
        self.assertIn("html:not(.tv-mode)[data-ui-theme] .btn,", touch)
        self.assertIn("html:not(.tv-mode)[data-ui-theme] .subtab{min-width:var(--tap-min)}", touch)

    def test_desktop_44_and_coarse_48_do_not_shrink_existing_large_controls(self):
        pages = read("admin/assets/pages.css")
        # 原有大尺寸仍保留，floor 通过 max() 只升不降
        self.assertIn("#healthChips .chip{flex:1 1 calc(16.666% - 7px);min-width:4.25em;min-height:64px", pages)
        self.assertIn(".preset-item{position:relative;display:flex;align-items:center;gap:11px;min-width:0;min-height:64px", pages)
        self.assertIn("min-height:96px", pages)
        self.assertIn("min-height:56px;border:0;background:transparent", read("admin/assets/layout.css"))

    def test_hover_lifts_guarded_by_hover_media_and_keep_focus_parity(self):
        components = read("admin/assets/components.css")
        pages = read("admin/assets/pages.css")
        apple = read("admin/assets/apple-theme.css")
        self.assertIn("@media (hover: hover) and (pointer: fine)", components)
        self.assertIn(".card-hover:focus-visible{", components)
        self.assertRegex(components, r"@media \(hover: hover\) and \(pointer: fine\)\{\s*\.card-hover:hover\{")
        self.assertIn(".lib-card:focus-within{", pages)
        self.assertIn(".adv-tile:focus-visible{", pages)
        self.assertRegex(pages, r"@media \(hover: hover\) and \(pointer: fine\)\{\s*\.lib-card:hover\{")
        self.assertRegex(pages, r"@media \(hover: hover\) and \(pointer: fine\)\{\s*\.adv-tile:hover\{")
        self.assertIn("html[data-ui-theme=\"apple\"] .card-hover:focus-visible{", apple)
        self.assertIn("html[data-ui-theme=\"apple\"] .quick-link.card:focus-visible{", apple)
        self.assertIn("html[data-ui-theme=\"apple\"] .lib-card:focus-within{", apple)
        self.assertIn("html[data-ui-theme=\"apple\"] .adv-tile:focus-visible{", apple)
        # 原先的顶层悬停位移规则必须收进 hover 媒体查询（不再裸奔）
        self.assertNotRegex(pages, r"(?m)^\.lib-card:hover\{")
        self.assertNotRegex(pages, r"(?m)^\.adv-tile:hover\{")
        self.assertNotRegex(apple, r"(?m)^html\[data-ui-theme=\"apple\"\] \.lib-card:hover\{")
        self.assertNotRegex(apple, r"(?m)^html\[data-ui-theme=\"apple\"\] \.quick-link\.card:hover\{")

    def test_focus_trap_module_is_shared_and_modal_safe(self):
        ft = read("admin/assets/focus-trap.js")
        for needle in (
            "export function trapFocus",
            "export function focusables",
            "const stack = []",
            "document.addEventListener(\"keydown\", onKeydown, true)",
            "e.key !== \"Tab\"",
            "document.addEventListener(\"focusin\", onFocusIn, true)",
            "el.setAttribute(\"inert\", \"\")",
            "item.el.setAttribute(\"aria-hidden\", \"true\")",
            "release({ restore = true } = {})",
            "previous && previous.isConnected",
        ):
            self.assertIn(needle, ft)
        ui = read("admin/assets/ui.js")
        for needle in ("import { trapFocus } from \"./focus-trap.js\";", "trap = trapFocus(el, { mask, opener, initial: fb });", "trap.release();", "history.pushState", "addEventListener(\"popstate\"", "history.back()", "data-tv-modal"):
            self.assertIn(needle, ui)
        gs = read("admin/assets/global-search.js")
        for needle in (
            "import { trapFocus } from \"./focus-trap.js\";",
            "trap = trapFocus(modal, { mask, opener, initial: input });",
            "trap.release({ restore: restoreFocus })",
            "window.addEventListener(\"popstate\", onPop)",
            "history.pushState(Object.assign({}, old, { __tvboxSearch: searchToken }), \"\")",
            "history.back()",
            "history.replaceState(clean, \"\", href)",
            "restoreFocus = true",
        ):
            self.assertIn(needle, gs)

    def test_assets_load_touch_last_and_bump_cache_version(self):
        app = read("admin/app.html")
        order = [
            "tokens.css?v=20261230u", "base.css?v=20261230u", "components.css?v=20261230u",
            "layout.css?v=20261231c", "pages.css?v=20261230u", "update.css?v=20261230u",
            "apple-theme.css?v=20261230u", "touch.css?v=20261231c2",
        ]
        positions = [app.index(x) for x in order]
        self.assertEqual(positions, sorted(positions), "touch.css must load after apple-theme.css")
        self.assertIn("theme.js?v=20261230u", app)
        self.assertIn("dashboard.js?v=20261231g", app)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class TvDeckImportLayoutTests(unittest.TestCase):
    def test_tv_uses_bottom_deck_as_single_navigation(self):
        app = (ROOT / 'admin/app.html').read_text(encoding='utf-8')
        # C 方案：TV 隐藏侧栏，底部 5 项 deck 是唯一主导航；“更多”列出全部页面。
        for route in ('import', 'stage', 'clients', 'devices'):
            self.assertIn('data-route="' + route + '" class="bn-item"', app)
        for label in ('导入源', '检测中心', '客户端订阅', '设备连接', '更多'):
            self.assertIn(label, app)
        self.assertIn('openTvMore', app)
        self.assertIn('tv-more-grid', app)
        self.assertIn('bnMore.setAttribute("aria-expanded", "true")', app)
        self.assertIn('bnMore.classList.toggle("on", !onDeck)', app)
        tv = (ROOT / 'admin/assets/tv.css').read_text(encoding='utf-8')
        self.assertIn('html.tv-mode .sidebar{display:none!important}', tv)
        self.assertIn('html.tv-mode .bottomnav{display:grid;grid-template-columns:repeat(5,minmax(0,1fr))', tv)
        self.assertIn('min-height:64px', tv)
        self.assertIn('.tv-more-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))', tv)
        self.assertIn('.tv-more-item{display:flex;align-items:center;gap:12px;min-height:64px', tv)
        layout = (ROOT / 'admin/assets/layout.css').read_text(encoding='utf-8')
        self.assertNotIn('html.tv-mode .bottomnav{display:grid', layout)
        self.assertNotIn('html.tv-mode .content{padding-bottom:112px}', layout)
        self.assertNotIn('.tv-more-grid{display:grid', layout)

    def test_tv_10foot_layer_has_single_nav_and_large_targets(self):
        tv = (ROOT / 'admin/assets/tv.css').read_text(encoding='utf-8')
        for needle in ('--tap-min:56px', '--tv-fs-body:20px', '--tv-pad:40px',
                       'html.tv-mode .content{padding:24px var(--tv-pad) calc(120px + env(safe-area-inset-bottom))',
                       'html.tv-mode .sidebar{display:none!important}',
                       'html.tv-mode .bottomnav{display:grid',
                       'html.tv-mode .bottomnav .bn-item{position:relative;display:flex;flex-direction:row',
                       '.tv-more-item.on{',
                       'html.tv-mode .tv-action-more{display:inline-flex}',
                       'html.tv-mode .tv-secondary{display:none}',
                       'html.tv-mode #resBody>tr:not(.tv-page-current){display:none}',
                       'html.tv-mode #libGrid .lib-card:nth-child(n+7){display:none}',
                       'html.tv-mode .help-grid{grid-template-columns:minmax(0,1fr)'):
            self.assertIn(needle, tv)
        app = (ROOT / 'admin/app.html').read_text(encoding='utf-8')
        self.assertIn('tv.css?v=20261231d', app)
        self.assertIn('[data-tv-more]', app)

    def test_import_primary_actions_are_left_and_presets_are_uniform_grid(self):
        s = (ROOT / 'admin/assets/pages/import.js').read_text(encoding='utf-8')
        self.assertLess(s.index('id="impGo"'), s.index('id="impReplace"'))
        self.assertLess(s.index('class="preset-actions"'), s.index('id="presetList"'))
        self.assertIn('class="preset-grid"', s)
        self.assertIn('class="preset-item"', s)
        self.assertIn('id="presetCount"', s)
        self.assertIn('const hint = $("#inboxHint"); if(!hint) return;', s)
        css = (ROOT / 'admin/assets/pages.css').read_text(encoding='utf-8')
        self.assertIn('.preset-grid{display:grid', css)
        self.assertIn('.tv-mode .preset-grid{grid-template-columns:repeat(auto-fill,minmax(300px,1fr))', css)

    def test_tv_enter_toggles_preset_checkbox(self):
        s = (ROOT / 'admin/assets/tv-nav.js').read_text(encoding='utf-8')
        self.assertIn('input[type=\"checkbox\"], input[type=\"radio\"]', s)
        self.assertIn('e.preventDefault(); e.stopPropagation(); ae.click();', s)
        self.assertIn('const transparentChoice = el.matches && el.matches(\'input[type="checkbox"],input[type="radio"]\')', s)
        self.assertIn('return Number(st.opacity) !== 0 || transparentChoice;', s)

if __name__ == '__main__':
    unittest.main()

# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class TvDeckImportLayoutTests(unittest.TestCase):
    def test_tv_bottom_deck_has_five_common_entries(self):
        s = (ROOT / 'admin/app.html').read_text(encoding='utf-8')
        for label in ('导入源', '检测中心', '客户端订阅', '设备连接', '更多'):
            self.assertIn(label, s)
        for route in ('import', 'stage', 'clients', 'devices'):
            self.assertIn('data-route="' + route + '" class="bn-item"', s)
        self.assertIn('aria-current', s)
        self.assertIn('openTvMore', s)
        self.assertIn('tv-more-grid', s)

    def test_tv_bottom_deck_css_has_padding_and_large_targets(self):
        s = (ROOT / 'admin/assets/layout.css').read_text(encoding='utf-8')
        self.assertIn('html.tv-mode .bottomnav{display:grid', s)
        self.assertIn('repeat(5,minmax(0,1fr))', s)
        self.assertIn('html.tv-mode .content{padding-bottom:112px}', s)
        self.assertIn('html.tv-mode .sidebar{padding-bottom:104px}', s)
        self.assertIn('.tv-more-grid{display:grid', s)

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

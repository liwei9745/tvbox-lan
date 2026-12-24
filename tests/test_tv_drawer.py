# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class TvDrawerCloseTests(unittest.TestCase):
    def test_drawer_is_remote_closable_and_modal_scoped(self):
        s = (ROOT / 'admin/assets/ui.js').read_text(encoding='utf-8')
        for needle in ('data-tv-modal', 'aria-modal', 'history.pushState', 'popstate', 'history.back()', 'data-close', 'aria-label', 'aria-label="关闭"'):
            self.assertIn(needle, s)
        self.assertIn('el.querySelectorAll("[data-close]")', s)
        self.assertIn('opener', s)

    def test_tv_nav_scopes_focus_to_open_drawer(self):
        s = (ROOT / 'admin/assets/tv-nav.js').read_text(encoding='utf-8')
        self.assertIn('document.querySelectorAll("[data-tv-modal]")', s)
        self.assertIn('const all = focusables(root)', s)
        self.assertIn('if(document.querySelector("[data-tv-modal]")) return;', s)

if __name__ == '__main__':
    unittest.main()

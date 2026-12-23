# -*- coding: utf-8 -*-
import importlib.util, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load_admin(tmp):
    spec = importlib.util.spec_from_file_location('clients_merge_admin_fixture', ROOT / 'admin' / 'admin.py')
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=tmp):
        spec.loader.exec_module(mod)
    return mod

class ClientsSubscriptionMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)

    def test_nav_and_legacy_route_merged_into_clients(self):
        html = (ROOT / 'admin/app.html').read_text(encoding='utf-8')
        self.assertNotIn('data-route="shell"', html)
        self.assertNotIn('import shellPage', html)
        self.assertNotIn('#/shell', html)
        self.assertIn('data-route="clients"', html)
        self.assertIn('<span>客户端订阅</span>', html)
        self.assertIn('route("shell", () => { location.replace("#/clients"); });', html)
        self.assertIn('clients:   ["客户端订阅"', html)
        self.assertNotIn('shell:     ["接口地址"', html)
        gs = (ROOT / 'admin/assets/global-search.js').read_text(encoding='utf-8')
        self.assertIn('["客户端订阅", "clients"]', gs)
        for p in ('admin/assets/pages/dashboard.js', 'admin/assets/pages/help.js', 'admin/assets/pages/compat.js'):
            self.assertNotIn('#/shell', (ROOT / p).read_text(encoding='utf-8'), p)

    def test_clients_page_absorbed_preview_and_explanation(self):
        js = (ROOT / 'admin/assets/pages/clients.js').read_text(encoding='utf-8')
        self.assertIn('card("订阅地址"', js)
        self.assertIn('data-prev=', js)
        self.assertIn('async function previewUrl(url){', js)
        self.assertIn('previewUrl(b.dataset.prev)', js)
        self.assertIn('深度扫描版', js)
        self.assertIn('未验证/失效源不会出现在正式接口里', js)
        self.assertIn('fetchUrl = u.pathname + u.search', js)
        self.assertIn('await fetch(fetchUrl)', js)

    def test_shareable_pages_use_lan_origin_not_location_origin(self):
        for name in ('clients.js', 'library.js', 'live.js', 'play.js', 'sites.js', 'tools.js', 'dashboard.js'):
            js = (ROOT / 'admin/assets/pages' / name).read_text(encoding='utf-8')
            self.assertIn('lanOrigin', js, name)
            if name == 'clients.js':
                self.assertEqual(js.count('location.origin'), 1)
                self.assertIn('u.origin !== location.origin', js)
            else:
                self.assertNotIn('location.origin', js, name)
        core = (ROOT / 'admin/assets/core.js').read_text(encoding='utf-8')
        self.assertIn('export function lanOrigin()', core)
        admin = (ROOT / 'admin/admin.py').read_text(encoding='utf-8')
        self.assertIn('window.__TVBOX_PUBLIC_ORIGIN=', admin)

    def test_app_html_injects_lan_origin(self):
        self.mod.ADMIN_DIR = str(ROOT / 'admin')
        fake = object.__new__(self.mod.Handler)
        fake.headers = {'Host': '127.0.0.1:18090'}
        with patch.object(self.mod, 'preferred_lan_host', return_value='192.168.100.108'):
            html = self.mod.Handler.app_html(fake)
        self.assertIn('window.__TVBOX_PUBLIC_ORIGIN="http://192.168.100.108:18090"', html)

if __name__ == '__main__':
    unittest.main()
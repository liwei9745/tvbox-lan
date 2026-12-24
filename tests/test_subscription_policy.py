# -*- coding: utf-8 -*-
import importlib.util, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load_admin(tmp):
    spec = importlib.util.spec_from_file_location('subscription_policy_admin_fixture', ROOT / 'admin' / 'admin.py')
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=tmp):
        spec.loader.exec_module(mod)
    return mod


class SubscriptionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.sites = [
            {'key': 'green1', 'name': '🌕️┆片单┆精选'},
            {'key': 'adult1', 'name': '🔞155资源⭐'},
            {'key': 'adult2', 'name': '某站 · 18禁专区'},
            {'key': 'unknown1', 'name': ''},
        ]

    def test_rating_summary_filter_and_override(self):
        sp = self.mod.subscription_policy
        self.assertEqual(sp.summarize(self.sites), {'green': 1, 'adult': 2, 'unknown': 1, 'total': 4})
        self.assertEqual([x['key'] for x in sp.filter_sites(self.sites, 'green')], ['green1'])
        self.assertEqual(len(sp.filter_sites(self.sites, 'full')), 4)
        self.assertEqual(len(sp.filter_sites(self.sites, 'green', {'adult1': 'green'})), 2)
        self.assertEqual(sp.rating(self.sites[1], {'adult1': 'unknown'}), 'unknown')

    def test_policy_defaults_save_and_reload(self):
        p = self.mod.load_subscription_policy()
        self.assertTrue(p['adult_master_enabled'])
        self.assertEqual(p['links'], {})
        p['adult_master_enabled'] = False
        p['links']['ok'] = False
        p['ratings']['adult1'] = 'green'
        self.mod.save_subscription_policy(p)
        q = self.mod.load_subscription_policy()
        self.assertFalse(q['adult_master_enabled'])
        self.assertEqual(q['links'], {'ok': False})
        self.assertEqual(q['ratings'], {'adult1': 'green'})

    def test_policy_post_handler_and_validation(self):
        class Fake:
            def send_json(self, obj, code=200):
                self.out = (obj, code)
                return obj
        fake = Fake()
        self.mod.api_subscription_policy(fake, {'action': 'adult_master', 'enabled': False})
        self.assertEqual(fake.out[1], 200)
        self.assertFalse(self.mod.load_subscription_policy()['adult_master_enabled'])
        self.mod.api_subscription_policy(fake, {'action': 'link', 'id': 'ok', 'enabled': False})
        self.assertEqual(self.mod.load_subscription_policy()['links'], {'ok': False})
        self.mod.api_subscription_policy(fake, {'action': 'link', 'id': 'nope', 'enabled': False})
        self.assertEqual(fake.out[1], 400)
        self.mod.api_subscription_policy(fake, {'action': 'adult_master', 'enabled': 'false'})
        self.assertEqual(fake.out[1], 400)

    def test_block_reason_link_and_master_gating(self):
        p = {'adult_master_enabled': True, 'links': {}, 'ratings': {}}
        adult = [self.sites[1]]
        green = [self.sites[0]]
        self.assertEqual(self.mod.subscription_block_reason(p, 'ok', 'full', adult), '')
        p['links']['ok'] = False
        self.assertEqual(self.mod.subscription_block_reason(p, 'ok', 'full', adult), 'link_disabled')
        self.assertEqual(self.mod.subscription_block_reason(p, 'ok', 'green', adult), '')
        p['links']['ok'] = True
        p['adult_master_enabled'] = False
        self.assertEqual(self.mod.subscription_block_reason(p, 'ok', 'full', adult), 'adult_master_off')
        self.assertEqual(self.mod.subscription_block_reason(p, 'ok', 'full', green), '')
        self.assertEqual(self.mod.subscription_block_reason(p, 'not-a-guide-link', 'full', adult), '')

    def test_apply_view_doc_does_not_mutate_input(self):
        doc = {'name': 'x', 'sites': self.sites}
        out = self.mod.apply_subscription_view_doc(doc, 'green', {'ratings': {}})
        self.assertEqual([x['key'] for x in out['sites']], ['green1'])
        self.assertEqual(len(doc['sites']), 4)
        self.assertEqual(self.mod.subscription_view_from_path('/tvbox.json?view=green'), 'green')
        self.assertEqual(self.mod.subscription_view_from_path('/tvbox.json'), 'full')
        self.assertEqual(self.mod.subscription_view_from_path('/tvbox.json?view=bogus'), 'full')

    def test_guide_and_client_ui_contract(self):
        admin = (ROOT / 'admin' / 'admin.py').read_text(encoding='utf-8')
        js = (ROOT / 'admin' / 'assets' / 'pages' / 'clients.js').read_text(encoding='utf-8')
        self.assertIn('return api_subscription_policy(self, body)', admin)
        self.assertIn('"green_url": url + sep + "view=green"', admin)
        self.assertIn('"adult_master_enabled": bool(policy.get("adult_master_enabled", True))', admin)
        self.assertIn('adultMasterChk', js)
        self.assertIn('data-link-toggle', js)
        self.assertIn('api("/api/subscription-policy"', js)
        self.assertIn('/api/cfg/', admin)

    def test_nginx_routes_subscription_configs_through_admin(self):
        admin = (ROOT / 'admin' / 'admin.py').read_text(encoding='utf-8')
        self.assertIn('path.lstrip("/") not in PUB_FILES', admin)
        root_nginx = (ROOT / 'nginx.conf').read_text(encoding='utf-8')
        server_nginx = (ROOT / 'server' / 'nginx.conf').read_text(encoding='utf-8')
        self.assertIn('tvbox-admin:8000', root_nginx)
        self.assertIn('127.0.0.1:8000', server_nginx)
        for name in ('tvbox', 'ok', 'ok-safe', 'tgyy', 'catvod'):
            self.assertNotIn('location = /' + name + '.json {', root_nginx)
            self.assertNotIn('location = /' + name + '.json {', server_nginx)
        self.assertIn('Access-Control-Allow-Origin "*" always', root_nginx)
        self.assertIn('Access-Control-Allow-Origin "*" always', server_nginx)


if __name__ == '__main__':
    unittest.main()

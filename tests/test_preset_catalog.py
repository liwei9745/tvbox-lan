# -*- coding: utf-8 -*-
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('source_catalog_presets', ROOT / 'admin' / 'source_catalog.py')
source_catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(source_catalog)

class PresetCatalogTests(unittest.TestCase):
    def test_historical_presets_remain_and_bundled_4kav_is_added(self):
        rows = source_catalog.PRESETS
        ids = {x['id'] for x in rows}
        # Keep the historical 13-preset catalog available for retry; do not prune from one network probe.
        self.assertEqual(len(rows), 15)
        self.assertIn('catpaw', ids)
        self.assertTrue({'4k-av-xbpq', '4k-av-py'} <= ids)
        self.assertTrue({'xiaosag', 'smdl', 'nitan', 'luyett', 'catbox'} <= ids)

    def test_preset_ids_unique_and_formats_known(self):
        rows = source_catalog.PRESETS
        self.assertEqual(len({x['id'] for x in rows}), len(rows))
        self.assertTrue(all(x['format'] in ('tvbox-json', 'index-js-md5', 'bundled-tvbox') for x in rows))
        remote = [x for x in rows if x['format'] != 'bundled-tvbox']
        self.assertEqual(len({x['url'] for x in remote}), len(remote))
        self.assertTrue(all(x.get('url', '').startswith(('http://', 'https://')) for x in remote))
        bundled = [x for x in rows if x['format'] == 'bundled-tvbox']
        self.assertTrue(all(x.get('file') and x.get('siteKeys') for x in bundled))

    def test_catalog_has_no_known_dead_endpoints_and_restores_douer_auth(self):
        rows = source_catalog.PRESETS
        blob = "\n".join(x.get("url", "") for x in rows)
        for dead in ("ghfast.top", "rihou.cc", "aooooowuuuuu/FreeSpider", "/xuenai/", "/douer/"):
            self.assertNotIn(dead, blob)
        by_id = {x["id"]: x for x in rows}
        self.assertTrue(by_id["catpaw"]["url"].startswith("https://"))
        self.assertTrue(by_id["catpaw"]["url"].endswith("@catpaw.douer.me/index.js.md5"))
        self.assertIn("gh-proxy.org/", by_id["lmentor-mirror"]["url"])

    def test_bundled_4kav_rows_keep_both_site_configurations(self):
        row_x, xbpq = source_catalog.load_bundled_preset('4k-av-xbpq', ROOT / 'admin')
        row_p, py = source_catalog.load_bundled_preset('4k-av-py', ROOT / 'admin')
        self.assertEqual([x['id'] for x in (row_x, row_p)], ['4k-av-xbpq', '4k-av-py'])
        self.assertEqual((len(xbpq), len(py)), (1, 1))
        x = xbpq[0]
        self.assertEqual((x['key'], x['api'], x['type']), ('4KAV', 'csp_XBPQ', 3))
        self.assertEqual(x['jar'], 'https://gh-proxy.org/https://raw.githubusercontent.com/jinzhe333/huashijie-share/main/XYQ.jar')
        self.assertEqual(x['ext']['作者'], '金哲')
        self.assertEqual(x['ext']['站名'], '4KAV')
        self.assertEqual(x['ext']['主页url'], 'https://4k-av.com/')
        self.assertEqual(x['ext']['搜索url'], 'https://4k-av.com/s?u={wd}')
        self.assertIn('2026', x['ext']['分类值'])
        self.assertGreaterEqual(len(x['ext']), 30)
        p = py[0]
        self.assertEqual(p['key'], '4KAV-PY')
        self.assertEqual(p['api'], 'https://gh-proxy.org/https://raw.githubusercontent.com/jinzhe333/huashijie-share/main/4kav-jz.py')
        self.assertEqual((p['type'], p['searchable'], p['quickSearch'], p['filterable']), (3, 1, 1, 0))

    def test_4kav_py_snapshot_is_bundled_and_hash_matches(self):
        preset = json.loads((ROOT / 'admin' / 'assets' / 'presets' / '4k-av-jz.json').read_text(encoding='utf-8'))
        meta = preset['snapshots']['4KAV-PY']
        self.assertEqual(meta['file'], '4kav-jz.py')
        snapshot = source_catalog.load_bundled_snapshot('4KAV-PY', ROOT / 'admin')
        self.assertEqual(snapshot[0], '4kav-jz.py')
        self.assertEqual(hashlib.sha256(snapshot[1]).hexdigest(), meta['sha256'])
        self.assertEqual(snapshot[1], (ROOT / 'admin' / 'assets' / 'presets' / '4kav-jz.py').read_bytes())
        self.assertIn(b'class Spider', snapshot[1])
        self.assertIsNone(source_catalog.load_bundled_snapshot('4KAV', ROOT / 'admin'))

    def test_unknown_bundled_preset_is_rejected(self):
        with self.assertRaisesRegex(ValueError, '未知的内置预设'):
            source_catalog.load_bundled_preset('does-not-exist', ROOT / 'admin')

if __name__ == '__main__':
    unittest.main()

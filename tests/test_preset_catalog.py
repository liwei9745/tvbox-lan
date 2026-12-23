# -*- coding: utf-8 -*-
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('source_catalog_presets', ROOT / 'admin' / 'source_catalog.py')
source_catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(source_catalog)

class PresetCatalogTests(unittest.TestCase):
    def test_only_verified_presets_remain(self):
        rows = source_catalog.PRESETS
        self.assertGreater(len(rows), 0)
        self.assertEqual({x['id'] for x in rows}, {'sikroo-4k', 'fish', 'niuer-1', 'niuer-2', 'muchen'})
        self.assertFalse([x for x in rows if 'ghfast.top' in x.get('url', '') or 'catpaw.douer.me' in x.get('url', '')])

    def test_preset_ids_and_urls_unique_and_formats_known(self):
        rows = source_catalog.PRESETS
        self.assertEqual(len({x['id'] for x in rows}), len(rows))
        self.assertEqual(len({x['url'] for x in rows}), len(rows))
        self.assertTrue(all(x['format'] in ('tvbox-json', 'index-js-md5') for x in rows))
        self.assertTrue(all(x.get('url', '').startswith(('http://', 'https://')) for x in rows))

if __name__ == '__main__':
    unittest.main()

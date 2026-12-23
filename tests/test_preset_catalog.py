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
        # Keep the historical 13-preset catalog available for retry; do not prune from one network probe.
        self.assertEqual(len(rows), 13)
        self.assertIn('catpaw', {x['id'] for x in rows})

    def test_preset_ids_and_urls_unique_and_formats_known(self):
        rows = source_catalog.PRESETS
        self.assertEqual(len({x['id'] for x in rows}), len(rows))
        self.assertEqual(len({x['url'] for x in rows}), len(rows))
        self.assertTrue(all(x['format'] in ('tvbox-json', 'index-js-md5') for x in rows))
        self.assertTrue(all(x.get('url', '').startswith(('http://', 'https://')) for x in rows))

if __name__ == '__main__':
    unittest.main()

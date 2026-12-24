# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class BundledJsdevTests(unittest.TestCase):
    def test_spec_includes_jsdev_data(self):
        spec = (ROOT / 'server' / 'pyinstaller.spec').read_text(encoding='utf-8')
        self.assertIn('(os.path.join(TOOLS, "jsdev"), "tools/jsdev")', spec)

    def test_standalone_autostarts_worker(self):
        s = (ROOT / 'server' / 'standalone.py').read_text(encoding='utf-8')
        self.assertIn('def start_jsdev_worker(res_dir):', s)
        self.assertIn('start_jsdev_worker(res_dir)', s)
        self.assertIn('worker.mjs', s)
        self.assertIn('ALLOW_PRIVATE', s)

    def test_workflows_bundle_node_runtime(self):
        for name in ('release-all.yml', 'integrated-desktop.yml', 'server-standalone.yml'):
            text = (ROOT / '.github' / 'workflows' / name).read_text(encoding='utf-8')
            self.assertIn('Bundle Node runtime for JS precheck', text, name)
            self.assertIn('process.execPath', text, name)
            self.assertIn('tools/jsdev/node', text, name)
        self.assertEqual((ROOT / '.github' / 'workflows' / 'release-all.yml').read_text(encoding='utf-8').count('Bundle Node runtime for JS precheck'), 2)

    def test_worker_windows_paths(self):
        w = (ROOT / 'tools' / 'jsdev' / 'worker.mjs').read_text(encoding='utf-8')
        self.assertIn('fileURLToPath(import.meta.url)', w)
        self.assertIn('path.join(path.dirname(SELF), "conflux-run.mjs")', w)
        self.assertIn('os.tmpdir()', w)
        self.assertNotIn('new URL(import.meta.url).pathname', w)
        self.assertNotIn('const runner = "/app/conflux-run.mjs"', w)

if __name__ == '__main__':
    unittest.main()

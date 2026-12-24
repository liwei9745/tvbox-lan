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

class CatpawCommonJsCompatTests(unittest.TestCase):
    FAKE = r'''
const http = require("node:http");
let srv = null;
const doc = `
export const validate = 1;
`;
exports.start = async (cfg) => {
  if (!cfg || !cfg.sites || !Array.isArray(cfg.sites.list)) throw new Error("missing config.sites.list");
  srv = globalThis.catServerFactory((req, res) => {
    if (req.url === "/check") { res.writeHead(200, {"content-type": "application/json"}); res.end(JSON.stringify({run: true})); return; }
    if (req.url === "/config") { res.writeHead(200, {"content-type": "application/json"}); res.end(JSON.stringify({video: {sites: [{name: "猫爪测试A"}, {name: "猫爪测试B"}]}})); return; }
    res.writeHead(404); res.end();
  });
  await new Promise((resolve, reject) => { srv.once("error", reject); srv.listen(Number(process.env.DEV_HTTP_PORT), "127.0.0.1", resolve); });
};
exports.stop = async () => { if (srv) await new Promise((r) => srv.close(r)); };
'''

    def test_worker_catpaw_commonjs_end_to_end(self):
        import json, shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        worker = str(ROOT / "tools" / "jsdev" / "worker.mjs")
        p = subprocess.run([node, worker, "--single"], input=json.dumps({"script": self.FAKE, "action": "home"}).encode("utf-8"),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace")[-600:])
        lines = p.stdout.decode("utf-8", "replace").splitlines()
        hit = next((x for x in lines if x.startswith("__JSDEV_RESULT__")), None)
        self.assertTrue(hit, p.stdout.decode("utf-8", "replace")[-800:])
        r = json.loads(hit[len("__JSDEV_RESULT__"):])
        self.assertTrue(r.get("ok"), r)
        self.assertTrue(r.get("catpaw"), r)
        self.assertEqual(r.get("classes"), 2)
        self.assertEqual(r.get("sites"), ["猫爪测试A", "猫爪测试B"])

    def test_admin_and_ui_catpaw_verdict(self):
        admin = (ROOT / "admin" / "admin.py").read_text(encoding="utf-8")
        stage = (ROOT / "admin" / "assets" / "pages" / "stage.js").read_text(encoding="utf-8")
        library = (ROOT / "admin" / "assets" / "pages" / "library.js").read_text(encoding="utf-8")
        self.assertIn('x["verdict"] = "catpaw_ok"', admin)
        self.assertIn('not in ("ok_full", "catpaw_ok")', admin)
        self.assertIn('catpaw_ok', stage)
        self.assertIn('猫爪服务可用', stage)
        self.assertIn('catpaw_ok', library)

    def test_worker_catpaw_support_static(self):
        w = (ROOT / "tools" / "jsdev" / "worker.mjs").read_text(encoding="utf-8")
        self.assertIn("async function runCatpawCompat", w)
        self.assertIn("catServerFactory", w)
        self.assertIn("const MAX_SCRIPT = 16 * 1024 * 1024;", w)
        self.assertIn("const RESULT_PREFIX", w)
        self.assertLess(w.index("CatPaw / 猫爪源 CommonJS"), w.index("const isEsm ="))


if __name__ == '__main__':
    unittest.main()

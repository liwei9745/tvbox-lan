# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class JsdevSecurityTests(unittest.TestCase):
    def test_worker_defaults_to_loopback_and_supports_token(self):
        s = (ROOT / 'tools/jsdev/worker.mjs').read_text(encoding='utf-8')
        self.assertIn('process.env.JSDEV_HOST || "127.0.0.1"', s)
        self.assertIn('server.listen(PORT, JSDEV_HOST', s)
        self.assertNotIn('server.listen(PORT, "0.0.0.0"', s)
        self.assertIn('timingSafeEqual', s)
        self.assertIn('x-jsdev-token', s)

    def test_admin_sends_shared_token(self):
        s = (ROOT / 'admin/admin.py').read_text(encoding='utf-8')
        self.assertIn('JS_DEV_TOKEN = os.environ.get("JSDEV_TOKEN", "")', s)
        self.assertIn('X-JSDev-Token', s)

    def test_standalone_and_container_generate_token(self):
        s = (ROOT / 'server/standalone.py').read_text(encoding='utf-8')
        self.assertIn('secrets.token_hex(24)', s)
        ep = (ROOT / 'server/entrypoint.sh').read_text(encoding='utf-8')
        self.assertIn('JSDEV_TOKEN', ep); self.assertIn('token_hex(24)', ep)

    def test_compose_jsdev_host_override_and_token(self):
        s = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertIn('JSDEV_HOST: "0.0.0.0"', s)
        self.assertIn('JS_DEV_TOKEN: "${JSDEV_TOKEN:-}"', s)
        self.assertIn('JSDEV_TOKEN: "${JSDEV_TOKEN:-}"', s)

if __name__ == '__main__':
    unittest.main()

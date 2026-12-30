"""Release-only runtime proof must not be confused with lightweight health."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin
from verify_bundled_probe import verify_runtime_proof

spec = importlib.util.spec_from_file_location("gate_probe", ROOT / "tools/browser-probe.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)


class ManagedProofTests(unittest.TestCase):
    def test_healthy_files_are_not_runtime_proof(self):
        with self.assertRaisesRegex(RuntimeError, "offline proof"):
            verify_runtime_proof({"available": True, "playwright": True})

    def test_failed_child_launch_prevents_listening(self):
        with patch.dict(os.environ, TVBOX_VERIFY_MANAGED_PROBE="1"), patch.object(bp, "make_server") as start, \
                patch.object(bp, "_verify_managed_runtime", side_effect=RuntimeError("launch failed")):
            with self.assertRaisesRegex(RuntimeError, "launch failed"):
                bp.main(["--host", "127.0.0.1", "--token", "fixture"])
            start.assert_not_called()

    def test_managed_launch_uses_proxy_and_never_falls_back_to_system_browser(self):
        api = MagicMock()
        launch = api.sync_playwright.return_value.__enter__.return_value.chromium.launch
        launch.side_effect = RuntimeError("bundled shell missing")
        with patch.dict(sys.modules, {"playwright.sync_api": api}), patch.object(bp, "_ProxyHandle") as proxy:
            proxy.return_value.port = 12345
            with self.assertRaisesRegex(RuntimeError, "shell missing"):
                bp._verify_managed_runtime()
            launch.assert_called_once_with(headless=True, args=bp.LAUNCH_ARGS, proxy={"server": "http://127.0.0.1:12345"})
            proxy.return_value.close.assert_called_once()

    def test_only_authenticated_managed_health_returns_runtime_proof(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bp, "_browser_state", return_value=(True, True, "")), \
                patch.dict(os.environ, TVBOX_VERIFY_MANAGED_PROBE="1"):
            server = bp.make_server("127.0.0.1", 0, {"token": "fixture", "verified_runtime": True})
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                app = load_admin(tmp)
                app._BUNDLED_PROBE = True
                app.BROWSER_PROBE = "http://127.0.0.1:%d" % server.server_port
                app.BROWSER_PROBE_TOKEN = ""
                state = app.browser_probe_status()
                self.assertTrue(state["available"])
                self.assertFalse(state["verifiedRuntime"])
                app.BROWSER_PROBE_TOKEN = "fixture"
                state = app.browser_probe_status()
                self.assertEqual(verify_runtime_proof(state), server.server_port)
                os.environ.pop("TVBOX_VERIFY_MANAGED_PROBE")
                self.assertNotIn("verifiedRuntime", app.browser_probe_status())
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()

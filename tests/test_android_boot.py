"""Android boot lifecycle tests use temporary resources and loopback ports."""
import importlib.util
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = "127.0.0.1"


class BootTests(unittest.TestCase):
    def test_stop_then_boot_reopens_both_listeners_with_passive_js_hook(self):
        with (tempfile.TemporaryDirectory() as data_dir,
              patch.dict(os.environ, HOST=LOOPBACK, ADMIN_PASSWORD=""),
              patch.object(sys, "path", list(sys.path))):
            res_dir = Path(data_dir) / "res"
            for name in ("admin", "player"):
                shutil.copytree(ROOT / name, res_dir / name,
                                ignore=shutil.ignore_patterns("__pycache__", "node_modules"))

            boot_path = ROOT / "apps/tvbox-lan-android/app/src/main/python/tvbox_boot.py"
            spec = importlib.util.spec_from_file_location("boot_fixture", boot_path)
            boot_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(boot_module)

            with socket.socket() as admin_socket, socket.socket() as player_socket:
                admin_socket.bind((LOOPBACK, 0))
                player_socket.bind((LOOPBACK, 0))
                admin_port = admin_socket.getsockname()[1]
                player_port = player_socket.getsockname()[1]

            listeners = ((admin_port, "/api/state"), (player_port, "/health"))
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            names = {"admin-monitor", "admin-engine", "admin-crawl", "admin-jscheck"}
            existing_workers = set(threading.enumerate())
            def current_workers():
                return {t for t in threading.enumerate() if t.name in names and t not in existing_workers}

            first_starter, reopen_starter = Mock(), Mock()
            try:
                # Reuse the loaded boot module, data directory and exact ports.
                for phase, starter in (("initial boot", first_starter), ("reopen", reopen_starter)):
                    with self.subTest(phase=phase):
                        boot_module.boot(str(res_dir), data_dir, admin_port, player_port, False, starter)
                        admin = sys.modules["tvbox_admin"]
                        workers = current_workers()
                        self.assertEqual(len(workers), 4)
                        self.assertEqual({t.name for t in workers}, names)
                        self.assertIs(admin.JSDEV_STARTER, starter.call)
                        self.assertEqual(admin.js_embedded_startup_mode(), "on-demand")
                        starter.call.assert_not_called()

                        health = boot_module.listener_health()
                        for key in ("running", "admin", "player"):
                            self.assertIs(health[key], True, key)
                        for port, route in listeners:
                            with opener.open(f"http://{LOOPBACK}:{port}{route}", timeout=2) as response:
                                self.assertEqual(response.status, 200, route)
                                response.read()
                        first_starter.call.assert_not_called()
                        reopen_starter.call.assert_not_called()

                        boot_module.stop()
                        self.assertEqual(current_workers(), set())
                        health = boot_module.listener_health()
                        for key in ("running", "admin", "player"):
                            self.assertIs(health[key], False, key)
                        for port, _ in listeners:
                            # Windows can time out before reporting a closed port as refused.
                            with self.assertRaises((ConnectionRefusedError, TimeoutError),
                                                   msg=f"port {port}"):
                                with socket.create_connection((LOOPBACK, port), timeout=0.3):
                                    pass
                        starter.call.assert_not_called()
            finally:
                boot_module.stop()


if __name__ == "__main__":
    unittest.main()

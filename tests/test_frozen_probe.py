"""Standalone browser entry contracts, independent of a local Playwright install."""
import contextlib
import importlib.util
import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("frozen_fixture", ROOT / "server" / "standalone.py")
server = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(server)


class FrozenProbeTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.app = ROOT / "测试 package"
        self.resources = self.app / "_internal"
        stack.enter_context(patch.dict(os.environ, {}, clear=True))
        stack.enter_context(patch.object(sys, "frozen", True, create=True))
        stack.enter_context(patch.object(sys, "_MEIPASS", str(self.resources), create=True))
        stack.enter_context(patch.object(sys, "executable", str(self.app / "tvbox-lan-server")))
        self.worker = stack.enter_context(patch.object(server, "start_jsdev_worker"))
        self.data = stack.enter_context(patch.object(server, "_data_root", side_effect=AssertionError))

    def test_probe_uses_resources_but_cache_next_to_executable(self):
        args = ["--host", "127.0.0.1", "--port", "18093"]
        entry = MagicMock(return_value=7)
        with patch.object(sys, "argv", [sys.executable, "--browser-probe", *args]), \
                patch("runpy.run_path", return_value={"main": entry}) as load, \
                patch("threading.Thread") as thread, self.assertRaises(SystemExit) as result:
            server.main()
        self.assertEqual(result.exception.code, 7)
        load.assert_called_once_with(str(self.resources / "tools" / "browser-probe.py"))
        entry.assert_called_once_with(args)
        self.assertEqual(os.environ["PLAYWRIGHT_BROWSERS_PATH"], str(self.app / "ms-playwright"))
        self.worker.assert_not_called()
        thread.assert_not_called()

    def test_explicit_cache_is_not_overridden(self):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "0"
        with patch.object(sys, "argv", [sys.executable, "--tvbox-runner"]), \
                patch.object(server, "run_runner") as runner:
            server.main()
        runner.assert_called_once_with()
        self.assertEqual(os.environ["PLAYWRIGHT_BROWSERS_PATH"], "0")

    def test_source_dispatch_uses_real_probe_parser(self):
        with patch.object(sys, "frozen", False), patch.object(sys, "_MEIPASS", None), \
                patch.object(sys, "argv", ["standalone.py", "--browser-probe", "--help"]), \
                contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as result:
            server.main()
        self.assertEqual(result.exception.code, 0)
        self.assertIn("--print-health", out.getvalue())
        self.assertNotIn("PLAYWRIGHT_BROWSERS_PATH", os.environ)

    def test_parent_pipe_opt_in(self):
        os.environ["TVBOX_PROBE_WATCH_STDIN"] = "1"
        with patch("runpy.run_path", return_value={"main": MagicMock()}), patch("threading.Thread") as thread:
            server.run_browser_probe([])
        thread.assert_called_once_with(target=server._watch_probe_parent, daemon=True)
        thread.return_value.start.assert_called_once_with()
        with patch("os.read", side_effect=[b"data", b""]) as read, patch("os._exit") as exit_process:
            server._watch_probe_parent()
        self.assertEqual(read.call_count, 2)
        exit_process.assert_called_once_with(0)

    def test_offline_selftest_requires_dom_result(self):
        api = MagicMock()
        launch = api.sync_playwright.return_value.__enter__.return_value.chromium.launch
        browser = launch.return_value
        page = browser.new_context.return_value.new_page.return_value
        page.text_content.side_effect = ["42", ""]
        with patch.dict(sys.modules, {"playwright.sync_api": api}), \
                patch.object(sys, "argv", [sys.executable, "--browser-selftest"]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            server.main()
            launch.assert_called_once_with(headless=True)
            browser.new_context.assert_called_once_with(offline=True)
            page.set_content.assert_called_once()
            with self.assertRaises(RuntimeError):
                server.main()
        self.assertEqual(browser.close.call_count, 2)
        self.assertEqual(out.getvalue().splitlines(), ["TVBOX_BROWSER_SELFTEST_OK"])


if __name__ == "__main__":
    unittest.main()

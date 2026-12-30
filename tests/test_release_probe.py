"""Release gates must not accidentally fall back to the CI machine."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))
from test_cms_search_gate import load_admin
from verify_bundled_probe import verify


class ManagedProbeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.mod = load_admin(tmp.name)
        self.mod._BUNDLED_PROBE = True
        self.mod.BROWSER_PROBE_AUTOSTART = True

    def test_owner_starts_once_and_reaps_its_own_child(self):
        m = self.mod
        with patch.dict(os.environ, {}, clear=True):
            m._configure_bundled_probe()
        self.assertTrue(m.BROWSER_PROBE.startswith("http://127.0.0.1:"))
        self.assertTrue(m.BROWSER_PROBE_TOKEN)
        proc = MagicMock()
        proc.poll.return_value = None
        with patch.object(m, "urlopen", side_effect=OSError), patch.object(m.subprocess, "Popen", return_value=proc) as spawn:
            m._browser_probe_ensure_running()
            m._browser_probe_ensure_running()
            spawn.assert_called_once()
            args, kwargs = spawn.call_args
            self.assertEqual(args[0][:2], [sys.executable, "--browser-probe"])
            self.assertNotIn(m.BROWSER_PROBE_TOKEN, args[0])
            self.assertEqual(kwargs["env"]["BROWSER_PROBE_TOKEN"], m.BROWSER_PROBE_TOKEN)
            self.assertEqual(kwargs["stdin"], subprocess.PIPE)
            self.assertEqual(kwargs["env"]["TVBOX_PROBE_WATCH_STDIN"], "1")
            m._shutdown_bundled_probe()
            proc.stdin.close.assert_called_once()
            proc.wait.assert_called_once()
            self.assertIsNone(m._BROWSER_PROBE_PROC["proc"])

    def test_external_or_disabled_configuration_is_preserved(self):
        m = self.mod
        for endpoint in ("", "https://fixture.invalid"):
            with patch.dict(os.environ, BROWSER_PROBE=endpoint), patch.object(m.subprocess, "Popen") as spawn:
                m.BROWSER_PROBE = endpoint
                m._configure_bundled_probe()
                m._browser_probe_ensure_running()
                spawn.assert_not_called()
                self.assertEqual(m.BROWSER_PROBE, endpoint)

    def test_child_crash_is_throttled_then_restarted(self):
        m = self.mod
        m.BROWSER_PROBE = "http://127.0.0.1:18093"
        proc = MagicMock()
        proc.poll.return_value = 2
        m._BROWSER_PROBE_PROC.update(proc=proc, ts=100)
        with patch.object(m, "urlopen", side_effect=OSError), patch.object(m.subprocess, "Popen") as spawn, patch.object(m.time, "time", return_value=101) as now:
            m._browser_probe_ensure_running()
            proc.stdin.close.assert_called_once()
            spawn.assert_not_called()
            now.return_value = 131
            m._browser_probe_ensure_running()
            spawn.assert_called_once()


class BrowserReleaseTests(unittest.TestCase):
    def test_release_requires_staging_and_execution(self):
        workflow = (ROOT / ".github/workflows/release-all.yml").read_text(encoding="utf-8")
        for job in ("desktop", "standalone"):
            text = workflow.split(f"\n  {job}:\n")[1].split("      - name: Upload", 1)[0]
            install = text.index("playwright install --only-shell chromium")
            self.assertLess(text.index("PLAYWRIGHT_BROWSERS_PATH:"), install)
            self.assertGreater(text.index("verify_bundled_probe.py dist/tvbox-lan-server --stage"), install)
            self.assertNotIn("no bundled browser runtime", text)
        self.assertIn("python -m zipfile -e dist/tvbox-lan-server-*.zip", workflow)
        self.assertNotIn("tar -xf dist/tvbox-lan-server-*.zip", workflow)
        for rel in ("server/start-linux.sh", "server/start-macos.command", "server/start-windows.bat", "apps/tvbox-lan-desktop/main.js"):
            self.assertNotIn("browser-probe.py", (ROOT / rel).read_text(encoding="utf-8"))

    def test_absent_shell_fails_even_when_host_has_browser(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / ("tvbox-lan-server.exe" if os.name == "nt" else "tvbox-lan-server")).touch()
            with self.assertRaisesRegex(RuntimeError, "no Chromium"):
                verify(folder)


if __name__ == "__main__":
    unittest.main()

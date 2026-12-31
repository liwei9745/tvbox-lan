"""Test the evidence boundary without running any local build artifacts."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_bundled_probe as gate
import verify_standalone_zip as archive


class ArchiveGateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "tvbox-lan-server-windows-x64.zip"
        self.report = Path(tmp.name) / "report.md"
        self.enterContext(patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(self.report)))
        self.enterContext(patch.object(archive.platform, "machine", return_value="AMD64"))
        self.enterContext(patch.object(archive.platform, "system", return_value="Windows"))
        self.verify = self.enterContext(patch.object(archive, "verify"))

    def _zip(self, launcher=True):
        with zipfile.ZipFile(self.path, "w") as z:
            z.writestr("tvbox-lan-server/fixture", "isolated")
            if launcher:
                z.writestr("tvbox-lan-server/Start-TVBox-LAN.bat", "fixture")

    def test_extract_before_verification_and_report_digest_after_success(self):
        self._zip()
        def inspect_extracted(folder):
            self.assertEqual((folder / "fixture").read_bytes(), b"isolated")
            self.assertFalse(self.report.exists())
        self.verify.side_effect = inspect_extracted
        expected = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.assertEqual(archive.verify_archive(self.path, "windows-x64"), expected)
        self.verify.assert_called_once()
        self.assertFalse(self.verify.call_args.args[0].exists())
        self.assertIn(expected, self.report.read_text(encoding="utf-8"))

    def test_wrong_runner_wrong_filename_and_missing_launcher_fail_closed(self):
        self._zip(launcher=False)
        with self.assertRaisesRegex(RuntimeError, "Runner"):
            archive.verify_archive(self.path, "macos-arm64")
        with self.assertRaisesRegex(RuntimeError, "name"):
            archive.verify_archive(self.path.with_name("other.zip"), "windows-x64")
        with self.assertRaisesRegex(RuntimeError, "launcher"):
            archive.verify_archive(self.path, "windows-x64")
        self.verify.assert_not_called()
        self.assertFalse(self.report.exists())

    def test_runtime_failure_cannot_emit_success_receipt(self):
        self._zip()
        self.verify.side_effect = RuntimeError("no proof")
        with self.assertRaisesRegex(RuntimeError, "no proof"):
            archive.verify_archive(self.path, "windows-x64")
        self.assertFalse(self.report.exists())


class ConsoleReadbackTests(unittest.TestCase):
    def check(self, status=None, report=None, verdict=None):
        initial = {"base": "http://127.0.0.1:9876", "canSelftest": True, "diagnostic": {"state": "untested"}}
        after = dict(initial, available=True, verifiedRuntime=True,
                     diagnostic={"state": "passed", "elapsedMs": 12, "checkedAt": 100})
        after.update(status or {})
        after["diagnostic"].update(report or {})
        result = {"scope": "offline_selftest", "ok": True, "passed": True, "playbackVerified": False}
        result.update(verdict or {})
        replies = [io.BytesIO(json.dumps(r).encode()) for r in (result, after)]
        with patch.object(gate.time, "time", return_value=100), patch.object(gate, "urlopen", side_effect=replies):
            gate.verify_console_check(4321, initial)

    def test_fresh_same_probe_passes(self):
        self.check()

    def test_stale_or_incomplete_readback_is_not_evidence(self):
        for delta in ({"checkedAt": 99}, {"checkedAt": 101}, {"checkedAt": True},
                      {"elapsedMs": -1}, {"elapsedMs": None}, {"state": "failed"}):
            with self.subTest(delta=delta), self.assertRaisesRegex(RuntimeError, "fresh"):
                self.check(report=delta)
        for delta in ({"available": False}, {"verifiedRuntime": False}, {"canSelftest": False},
                      {"base": "http://127.0.0.1:8765"}):
            with self.subTest(delta=delta), self.assertRaisesRegex(RuntimeError, "fresh"):
                self.check(status=delta)
        with self.assertRaisesRegex(RuntimeError, "verdict"):
            self.check(verdict={"playbackVerified": True})


if __name__ == "__main__":
    unittest.main()

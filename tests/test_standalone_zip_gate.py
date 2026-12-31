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
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import standalone


class ArchiveGateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "tvbox-lan-server-windows-x64.zip"
        self.report = Path(tmp.name) / "report.md"
        self.enterContext(patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(self.report)))
        self.enterContext(patch.object(archive.platform, "machine", return_value="AMD64"))
        self.enterContext(patch.object(archive.platform, "system", return_value="Windows"))
        self.launch = self.enterContext(patch.object(archive, "verify_launcher"))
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
        self.launch.assert_called_once()
        self.assertEqual(self.path.with_suffix(".zip.sha256").read_bytes(),
                         f"{expected}  {self.path.name}\n".encode("ascii"))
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

    def test_launcher_failure_blocks_receipt_and_runtime_check(self):
        self._zip()
        self.launch.side_effect = RuntimeError("no launcher proof")
        with self.assertRaisesRegex(RuntimeError, "no launcher proof"):
            archive.verify_archive(self.path, "windows-x64")
        self.verify.assert_not_called()
        self.assertFalse(self.path.with_suffix(".zip.sha256").exists())

    def test_runtime_failure_cannot_emit_success_receipt(self):
        self._zip()
        self.verify.side_effect = RuntimeError("no proof")
        with self.assertRaisesRegex(RuntimeError, "no proof"):
            archive.verify_archive(self.path, "windows-x64")
        self.assertFalse(self.report.exists())


class LauncherProofTests(unittest.TestCase):
    def test_reject_empty_or_duplicate_proof(self):
        marker = b"TVBOX_JSDEV_SELFTEST_OK\n"
        with patch.object(archive.subprocess, "run") as run:
            for data in (b"", b"not TVBOX_JSDEV_SELFTEST_OK", marker * 2):
                run.return_value.stdout = data
                with self.assertRaisesRegex(RuntimeError, "Node fixture"):
                    archive.verify_launcher(Path("/test/entry"), "linux", "/tmp")
            run.return_value.stdout = marker
            archive.verify_launcher(Path("/test/entry"), "linux", "/tmp")
            self.assertEqual(run.call_args.args[0], [str(Path("/test/entry")), "--jsdev-selftest"])

    def test_frozen_worker_never_uses_system_node(self):
        with tempfile.TemporaryDirectory() as work, patch.object(standalone, "_res_dir", return_value=work), \
                patch.object(sys, "frozen", True, create=True), patch.object(standalone.shutil, "which") as system:
            with self.assertRaisesRegex(RuntimeError, "Node runtime"):
                standalone.jsdev_selftest()
            system.assert_not_called()

    def test_fixed_fixture_requires_deep_results(self):
        with patch.object(standalone, "_jsdev_node", return_value="fixed-node"), \
                patch.object(standalone.subprocess, "run") as run:
            run.return_value.stdout = '__JSDEV_RESULT__{"ok":true,"passed":true,"sites":["电影","电视剧","动漫"]}'
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                standalone.jsdev_selftest()
            self.assertEqual(run.call_args.args[0][-1], "--single")
            self.assertEqual(set(json.loads(run.call_args.kwargs["input"])), {"script", "action", "deep"})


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
                      {"elapsedMs": -1}, {"elapsedMs": None}, {"elapsedMs": 999999}, {"state": "failed"}):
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

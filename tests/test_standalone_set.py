"""Use only synthetic bytes; downloaded artifacts must never be extracted or run."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_standalone_set as gate


class StandaloneSetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dist = Path(tmp.name) / "downloaded artifacts"
        self.dist.mkdir()

    def artifact(self, platform="linux-x64", data=b"synthetic bytes"):
        folder = self.dist / f"tvbox-lan-server-{platform}"
        folder.mkdir()
        archive = folder / f"{folder.name}.zip"
        archive.write_bytes(data)
        receipt = folder / f"{archive.name}.sha256"
        digest = hashlib.sha256(data).hexdigest()
        receipt.write_bytes(f"{digest}  {archive.name}\n".encode("ascii"))
        return archive, receipt

    def cli(self, target):
        return subprocess.run(
            [sys.executable, gate.__file__, str(self.dist), "--target", target],
            capture_output=True, text=True, timeout=15,
        )

    def test_all_and_each_platform(self):
        expected = []
        for platform in ("windows-x64", "linux-x64", "macos-arm64"):
            archive, _ = self.artifact(platform, platform.encode() * 100000)
            result = self.cli(platform.split("-")[0])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(archive.name, result.stdout)
            self.assertIn(hashlib.sha256(archive.read_bytes()).hexdigest(), result.stdout)
            expected.append(result.stdout.strip())
            archive.parent.rename(self.dist.parent / archive.parent.name)
        for folder in self.dist.parent.glob("tvbox-lan-server-*"):
            folder.rename(self.dist / folder.name)
        result = self.cli("all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertCountEqual(result.stdout.splitlines(), expected)

    def test_unknown_target_and_incomplete_set(self):
        self.artifact()
        self.assertEqual(self.cli("android").returncode, 2)
        for target in ("all", "macos", "windows"):
            with self.subTest(target=target):
                result = self.cli(target)
                self.assertEqual(result.returncode, 1)
                self.assertIn("missing", result.stderr)

    def test_extra_artifact_or_hidden_file(self):
        archive, _ = self.artifact()
        for folder in (self.dist, archive.parent):
            with self.subTest(folder=folder):
                extra = folder / ".hidden"
                extra.touch()
                with self.assertRaisesRegex(ValueError, "extra"):
                    gate.verify_set(self.dist, "linux")
                extra.unlink()
        self.artifact("windows-x64")
        with self.assertRaisesRegex(ValueError, "extra"):
            gate.verify_set(self.dist, "linux")

    def test_missing_empty_and_non_regular_files(self):
        for path in self.artifact():
            with self.subTest(path=path):
                data = path.read_bytes()
                path.unlink()
                with self.assertRaisesRegex(ValueError, "missing"):
                    gate.verify_set(self.dist, "linux")
                path.mkdir()
                with self.assertRaisesRegex(ValueError, "regular file"):
                    gate.verify_set(self.dist, "linux")
                path.rmdir()
                path.touch()
                with self.assertRaisesRegex(ValueError, "nonempty"):
                    gate.verify_set(self.dist, "linux")
                path.write_bytes(data)

    def test_bad_receipt_or_changed_archive(self):
        archive, receipt = self.artifact()
        valid = receipt.read_bytes()
        for invalid in (
            valid[:64].upper() + valid[64:], b"0" * 64 + valid[64:],
            valid.replace(b"  ", b" "), valid.replace(b"  ", b"  ./"),
            valid.replace(b"linux", b"other"), valid.rstrip(), valid[:-1] + b"\r\n",
            valid + b"\n", valid * 2, valid + b"\xff",
        ):
            with self.subTest(invalid=invalid):
                receipt.write_bytes(invalid)
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    gate.verify_set(self.dist, "linux")
        receipt.write_bytes(valid)
        archive.write_bytes(b"changed")
        result = self.cli("linux")
        self.assertEqual(result.returncode, 1)
        self.assertIn("SHA-256", result.stderr)
        self.assertNotIn("Verified", result.stdout)

    def test_symlinks_at_every_level(self):
        archive, receipt = self.artifact()
        for path in (archive, receipt, archive.parent, self.dist):
            with self.subTest(path=path):
                original = self.dist.parent / "original"
                path.rename(original)
                try:
                    path.symlink_to(original, target_is_directory=original.is_dir())
                except OSError as error:
                    original.rename(path)
                    self.skipTest(f"Cannot create symlink: {error}")
                with self.assertRaisesRegex(ValueError, "link"):
                    gate.verify_set(self.dist, "linux")
                path.unlink()
                original.rename(path)


if __name__ == "__main__":
    unittest.main()

import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("adb_packages_fixture", ROOT / "admin/adb_packages.py")
adb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adb)


def apk(path, package=adb.PACKAGE, version="0.5.1", code=60, abis=("arm64-v8a",)):
    manifest = (
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
        'package="%s" android:versionName="%s" android:versionCode="%s" />'
        % (package, version, code)
    ).encode()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AndroidManifest.xml", manifest)
        for abi in abis:
            archive.writestr("lib/%s/libdummy.so" % abi, b"so")


class AdbPackageTests(unittest.TestCase):
    def device(self, edition="tv", abis=("arm64-v8a", "armeabi-v7a")):
        return {"edition": edition, "abis": list(abis)}

    def test_local_build_is_selected_in_device_abi_order_and_materialized(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "tv/release"
            directory.mkdir(parents=True)
            path = directory / "app-tv-arm64-v8a-release.apk"
            apk(path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            (Path(root) / "SHA256SUMS").write_text("%s  tv/release/%s\n" % (digest, path.name), encoding="ascii")
            with patch.dict(os.environ, {"TVBOX_ADB_APK_DIR": root}):
                package = adb.choose_package(self.device(), lambda: self.fail("local build should win"))
                self.assertEqual(package["abi"], "arm64-v8a")
                self.assertEqual(package["source"], "本地已校验构建")
                with adb.materialize(package) as temporary:
                    self.assertTrue(Path(temporary).is_file())
                    self.assertEqual(Path(temporary).read_bytes(), path.read_bytes())
                self.assertFalse(Path(temporary).exists())

    def test_local_universal_is_fallback_and_bad_sum_fails(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "mobile/release"
            directory.mkdir(parents=True)
            path = directory / "app-mobile-universal-release.apk"
            apk(path, package=adb.PACKAGE + ".mobile", abis=("arm64-v8a", "armeabi-v7a"))
            (Path(root) / "SHA256SUMS").write_text("0" * 64 + "  mobile/release/%s\n" % path.name, encoding="ascii")
            with patch.dict(os.environ, {"TVBOX_ADB_APK_DIR": root}):
                with self.assertRaisesRegex(ValueError, "摘要"):
                    adb.choose_package(self.device(edition="mobile", abis=("x86_64",)), lambda: None)

    def test_official_requires_direct_and_exact_asset_metadata(self):
        asset = "TVBox-LAN-0.5.1-android-tv-arm64-v8a.apk"
        latest = lambda: {
            "ok": True, "source_id": "direct", "version": "0.5.1", "tag": "v0.5.1",
            "assets": [asset], "meta": {asset: {"size": 12, "sha256": "a" * 64}},
        }
        with patch.dict(os.environ, {}, clear=True):
            package = adb.choose_package(self.device(abis=("arm64-v8a",)), latest)
        self.assertEqual(package["asset"], asset)
        self.assertEqual(package["source"], "官方 GitHub 正式包")
        self.assertEqual(package["sha256"], "a" * 64)
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "元数据"):
                adb.choose_package(self.device(), lambda: {"source_id": "ghproxy"})

    def test_official_metadata_must_have_positive_size_and_sha256(self):
        asset = "TVBox-LAN-0.5.1-android-mobile-x86_64.apk"
        def latest():
            return {"source_id": "direct", "version": "0.5.1", "assets": [asset],
                    "meta": {asset: {"size": 0, "sha256": "bad"}}}
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "大小"):
                adb.choose_package(self.device(edition="mobile", abis=("x86_64",)), latest)


if __name__ == "__main__":
    unittest.main()

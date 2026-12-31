import contextlib
import hashlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import verify_android_apks as verifier


COMMIT = "a" * 40
SIGNER = "1" * 64


def manifest(app_id, debuggable, mode, commit):
    return f'''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{app_id}">
      <application {'android:debuggable="true"' if debuggable else ''}>
        <meta-data android:name="{verifier.PACKAGE}.JSDEV_MODE" android:value="{mode}" />
        <meta-data android:name="{verifier.PACKAGE}.SOURCE_COMMIT" android:value="git:{commit}" />
      </application>
    </manifest>'''


class AndroidApkVerifierTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.sums = self.root / "SHA256SUMS"
        self.apk_manifests = {}
        self.signer_output = f"Signer #1 certificate SHA-256 digest: {SIGNER}\n"
        self.signature_exit = 0
        mock = patch.object(verifier.subprocess, "run", side_effect=self.sdk_tool)
        self.addCleanup(mock.stop)
        mock.start()

    def sdk_tool(self, args, **kwargs):
        if args[0] == "sdk-apksigner":
            self.assertEqual(args[1:4], ("verify", "--verbose", "--print-certs"))
            return subprocess.CompletedProcess(args, self.signature_exit, self.signer_output, "")
        self.assertEqual(args[0:3], ("sdk-apkanalyzer", "manifest", "print"))
        return subprocess.CompletedProcess(args, 0, self.apk_manifests[Path(args[-1])], "")

    def make_matrix(self, build_type="debug", mode="on-demand", stale=None):
        for edition, app_id in (("tv", "com.liwei9745.tvboxlan"),
                                ("mobile", "com.liwei9745.tvboxlan.mobile")):
            abis = ("armeabi-v7a", "arm64-v8a", "x86_64")
            for split in (*abis, "universal"):
                apk = self.root / edition / build_type / f"app-{edition}-{split}-{build_type}.apk"
                apk.parent.mkdir(parents=True, exist_ok=True)
                self.apk_manifests[apk] = manifest(app_id, build_type == "debug", mode, COMMIT)
                with zipfile.ZipFile(apk, "w") as archive:
                    for entry in sorted(verifier.ASSETS | {"AndroidManifest.xml"}):
                        source = verifier.WEBVIEW_ASSETS.get(entry)
                        data = source.read_bytes() if source else entry.encode()
                        if stale == entry and edition == "tv" and split == "x86_64":
                            data = bytes([data[0] ^ 1]) + data[1:]
                        archive.writestr(entry, data)
                    for abi in abis if split == "universal" else (split,):
                        for lib in ("libnode.so", "libpython3.11.so"):
                            archive.writestr(f"lib/{abi}/{lib}", abi)

    def verify(self, build_type="debug", mode="on-demand"):
        with contextlib.redirect_stdout(io.StringIO()):
            verifier.verify_apks(self.root, build_type, mode, COMMIT, SIGNER,
                                 "sdk-apksigner", "sdk-apkanalyzer")

    def assert_rejected(self, message):
        self.sums.write_text("stale")
        with self.assertRaisesRegex(ValueError, message):
            self.verify()
        self.assertFalse(self.sums.exists())

    def test_checksum_manifest_matches_all_original_artifact_paths_and_bytes(self):
        self.make_matrix()
        self.verify()
        expected = [f"{hashlib.sha256(apk.read_bytes()).hexdigest()}  {apk.relative_to(self.root).as_posix()}"
                    for apk in sorted(self.apk_manifests)]
        self.assertEqual(len(expected), 8)
        self.assertEqual(self.sums.read_bytes(), ("\n".join(expected) + "\n").encode("ascii"))

    def test_missing_offline_webview_assets_fail_both_editions(self):
        for edition, entry in (("tv", "assets/diagnostics/probe.html"),
                               ("mobile", "assets/tvbox/admin/assets/pages/browser.js")):
            with self.subTest(edition=edition):
                with patch.object(verifier, "ASSETS", verifier.ASSETS - {entry}):
                    self.make_matrix()
                self.assertIn(entry, verifier.ASSETS)
                # Only one variant lacks the asset, so verify every APK, not a sample.
                missing = f"app-{edition}-arm64-v8a-debug.apk"
                for apk in self.apk_manifests:
                    if apk.name != missing:
                        with zipfile.ZipFile(apk, "a") as archive:
                            archive.writestr(entry, verifier.WEBVIEW_ASSETS[entry].read_bytes())
                self.assert_rejected("missing assets: .*" + entry)

    def test_same_size_stale_webview_asset_blocks_checksums(self):
        for entry in ("assets/diagnostics/probe.html", "assets/tvbox/admin/assets/media-check.js",
                      "assets/tvbox/admin/assets/pages/stage.js"):
            with self.subTest(entry=entry):
                self.make_matrix(stale=entry)
                self.assert_rejected("stale WebView asset: " + entry)

    def test_verifies_eager_release_without_debuggable(self):
        self.make_matrix("release", "eager")
        self.verify("release", "eager")
        self.assertEqual(len(self.sums.read_text().splitlines()), 8)

    def test_bad_manifest_provenance_package_or_build_type_is_rejected(self):
        self.make_matrix()
        apk = self.root / "tv/debug/app-tv-arm64-v8a-debug.apk"
        for app, debug, mode, commit, message in (
            (verifier.PACKAGE, True, "eager", COMMIT, "JSDEV_MODE"),
            (verifier.PACKAGE, True, "on-demand", "b" * 40, "SOURCE_COMMIT"),
            (verifier.PACKAGE + ".mobile", True, "on-demand", COMMIT, "application ID"),
            (verifier.PACKAGE, False, "on-demand", COMMIT, "android:debuggable"),
        ):
            with self.subTest(message=message):
                self.apk_manifests[apk] = manifest(app, debug, mode, commit)
                self.assert_rejected(message)

    def test_wrong_or_invalid_signature_is_rejected(self):
        self.make_matrix()
        self.signer_output = f"Signer #1 certificate SHA-256 digest: {'2' * 64}\n"
        self.assert_rejected("unexpected signer SHA-256")
        self.signature_exit = 1
        self.assert_rejected("sdk-apksigner failed")

    def test_extra_abi_detected_even_when_it_does_not_contain_libnode(self):
        self.make_matrix()
        apk = self.root / "tv/debug/app-tv-universal-debug.apk"
        with zipfile.ZipFile(apk, "a") as archive:
            archive.writestr("lib/x86/libother.so", "x86")
        self.assert_rejected("unexpected ABI set")

    def test_missing_split_replaced_with_an_extra_apk_still_fails_matrix_check(self):
        self.make_matrix()
        apk = self.root / "tv/debug/app-tv-x86_64-debug.apk"
        apk.rename(apk.with_name("app-tv-x86-debug.apk"))
        self.assert_rejected("missing: .*x86_64.*unexpected: .*x86-debug")


if __name__ == "__main__":
    unittest.main()

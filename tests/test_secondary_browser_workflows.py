"""Secondary release workflows must ship and exercise their browser runtime."""
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SecondaryBrowserWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.server = (ROOT / ".github/workflows/server-standalone.yml").read_text(encoding="utf-8")
        self.desktop = (ROOT / ".github/workflows/integrated-desktop.yml").read_text(encoding="utf-8")
        self.client = (ROOT / ".github/workflows/desktop.yml").read_text(encoding="utf-8")

    def test_desktop_workflow_remains_client_only(self):
        for marker in (
            "setup-python",
            "pyinstaller",
            "requirements-browser.txt",
            "playwright install",
            "verify_bundled_probe.py",
        ):
            self.assertNotIn(marker, self.client)

    def test_standalone_stages_and_verifies_every_zip(self):
        self.assertIn("PLAYWRIGHT_BROWSERS_PATH: ${{ github.workspace }}/ms-playwright", self.server)
        install = self.server.index("python -m playwright install --only-shell chromium")
        stage = self.server.index("verify_bundled_probe.py dist/tvbox-lan-server --stage")
        zip_step = self.server.index("- name: Verify extracted standalone ZIP")
        self.assertLess(install, stage)
        self.assertLess(stage, zip_step)
        self.assertIn('python scripts/verify_standalone_zip.py "dist/tvbox-lan-server-$TARGET.zip" "$TARGET"', self.server)
        self.assertIn("dist/tvbox-lan-server-${{ env.TARGET }}.zip\n", self.server)
        self.assertIn("dist/tvbox-lan-server-${{ env.TARGET }}.zip.sha256", self.server)
        self.assertNotIn("tvbox-lan-server-*.zip", self.server)
        self.assertLess(zip_step, self.server.index("- name: Upload artifact"))
        self.assertIn("options: [all, windows, linux, macos]", self.server)
        self.assertIn("default: all", self.server)
        self.assertIn('["windows","linux","macos"]', self.server)
        for name in ("windows", "linux", "macos"):
            self.assertIn(f"inputs.target == '{name}' && '[\"{name}\"]'", self.server)
        self.assertIn("matrix.platform == 'macos' && 'arm64' || 'x64'", self.server)

    def test_integrated_stages_and_checks_installed_products(self):
        self.assertIn("PLAYWRIGHT_BROWSERS_PATH: ${{ github.workspace }}/ms-playwright", self.desktop)
        install = self.desktop.index("python -m playwright install --only-shell chromium")
        stage = self.desktop.index("verify_bundled_probe.py dist/tvbox-lan-server --stage")
        self.assertLess(install, stage)
        win = self.desktop.index('python scripts/verify_bundled_probe.py "$srvDir"')
        self.assertLess(stage, win)
        unix = self.desktop.index("- name: Verify browser in packaged Unix desktop binaries")
        self.assertGreater(unix, self.desktop.index("- name: Verify package contents (macOS/Linux)"))
        for marker in ("hdiutil attach", "dpkg-deb -x", "--appimage-extract", "Contents/Resources/server", "resources/server"):
            self.assertIn(marker, self.desktop)

    @unittest.skipUnless(shutil.which("bash") and os.name != "nt", "POSIX shell syntax gate")
    def test_each_browser_verification_script_parses(self):
        scripts = re.findall(r"^        run: [|]\n((?:          [^\n]*\n)+)", self.desktop, re.M)
        checks = [s for s in scripts if "verify_bundled_probe.py" in s and "if [[" in s]
        self.assertTrue(checks)
        checks.append(self.server.split("- name: Verify extracted standalone ZIP")[1].split("run: ")[1].splitlines()[0])
        for script in checks:
            subprocess.run(["bash", "-n"], input=script, text=True, check=True)

    def test_release_boundaries_and_permissions_exclude_manual_server_releases(self):
        self.assertRegex(self.server, re.compile(r'tags:\n\s+- "server-standalone-v\*"'))
        self.assertRegex(self.desktop, re.compile(r'tags:\n\s+- "app-v\*"'))
        self.assertIn("if: github.event_name == 'push' && startsWith(github.ref, 'refs/tags/server-standalone-v')", self.server)
        self.assertIn("if: startsWith(github.ref, 'refs/tags/app-v')", self.desktop)
        build, release = self.server.split("\n  release:\n")
        self.assertIn("contents: read", build)
        self.assertNotIn("contents: write", build)
        self.assertIn("contents: write", release)
        self.assertIn("verify-download:\n    needs: package", build)
        self.assertIn("needs: verify-download", release)
        self.assertNotIn("merge-multiple", self.server)
        self.assertIn('verify_standalone_set.py verified-products --target "$REQUESTED"', build)
        self.assertLess(release.index("verify_standalone_set.py verified-products --target all"),
                        release.index("softprops/action-gh-release"))
        self.assertIn("fail_on_unmatched_files: true", release)
        self.assertEqual(release.split("files: |\n")[1].split(), [
            f"verified-products/tvbox-lan-server-{target}/tvbox-lan-server-{target}.zip"
            for target in ("windows-x64", "linux-x64", "macos-arm64")])
        self.assertEqual(self.desktop.count("permissions:\n  contents: write"), 1)


if __name__ == "__main__":
    unittest.main()

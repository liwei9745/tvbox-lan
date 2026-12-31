"""Contracts for the disposable API 30 instrumented test; never use local adb."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "apps/tvbox-lan-android/app/src/androidTest/standalone"
SCRIPT = ROOT / "scripts/check_android_webview.sh"
A = "{http://schemas.android.com/apk/res/android}"


class OfflineWebViewContracts(unittest.TestCase):
    def test_fixture_targets_itself_and_has_no_permissions(self):
        manifest = ET.parse(SRC / "AndroidManifest.xml").getroot()
        self.assertEqual(manifest.attrib["package"], "org.example.offlineprobe")
        self.assertEqual(manifest.find("instrumentation").attrib[A+"targetPackage"], manifest.attrib["package"])
        self.assertFalse(any(e.tag.startswith("uses-permission") for e in manifest.iter()))
        self.assertEqual(manifest.find("application").attrib[A+"usesCleartextTraffic"], "false")
        main = SRC.parents[1] / "main"
        src = (main / "java/com/liwei9745/tvboxlan/OfflineMediaCheck.java").read_text(encoding="utf8")
        self.assertIn("new OfflineMediaCheck(", (SRC / "OfflineProbe.java").read_text(encoding="utf8"))
        self.assertIn("OfflineMediaCheck.java", SCRIPT.read_text(encoding="utf8"))
        self.assertTrue((main / "assets/diagnostics/probe.html").is_file())
        for item in ("setBlockNetworkLoads(true)", "setAllowFileAccess(false)", "setAllowContentAccess(false)",
                     "MEDIA.equals(r.getUrl().toString())", "view.destroy()", "a.readyState>=1"):
            self.assertIn(item, src)
        for item in ("addJavascriptInterface(", "startActivity(", "setWebContentsDebuggingEnabled("):
            self.assertNotIn(item, src)

    def test_native_check_is_local_foreground_and_limited_to_two_routes(self):
        path = SRC.parents[1] / "main/java/com/liwei9745/tvboxlan/UpdateBridge.kt"
        src = path.read_text(encoding="utf8")
        self.assertIn("foreground && token.isNotEmpty() && key == token && local(web.url)", src)
        self.assertIn("fun startMediaCheck(key: String?) = command(key)", src)
        self.assertIn('route != "/browser" && route != "/stage"', src)
        self.assertIn("if (mediaCheck != null ||", src)
        for marker in ("override fun onPageStarted(", "override fun onPageFinished(", "fun onPause()", "fun close()"):
            self.assertIn("stopMediaCheck()", src.split(marker, 1)[1].split("\n    }", 1)[0])

    def test_workflow_is_manual_and_not_a_release_job(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf8")
        job = workflow.split("  android-webview-offline:", 1)[1].split("  python-tests:", 1)[0]
        self.assertIn("github.event_name == 'workflow_dispatch'", job)
        self.assertIn("bash scripts/check_android_webview.sh", job)
        self.assertNotIn("secrets.", job)
        self.assertNotIn("continue-on-error", job)

    def test_runner_guards_and_required_evidence(self):
        script = SCRIPT.read_text(encoding="utf8")
        self.assertLess(script.index("== github-hosted"), script.index("sdkmanager"))
        self.assertIn('"$adb" -s "$serial"', script)
        self.assertLess(script.index("ro.kernel.qemu"), script.index("device install"))
        self.assertLess(script.index("airplane_mode_on"), script.index("device install"))
        for field in ("firstStatus=cancelled", "firstCallbacks=1", "page=true", "request=true", "status=pass", "elapsedMs=", "INSTRUMENTATION_CODE: -1"):
            self.assertIn(field, script)
        self.assertIn("trap cleanup EXIT", script)
        probe = (SRC / "OfflineProbe.java").read_text(encoding="utf8")
        self.assertEqual(probe.count("first.cancel();"), 2)
        self.assertLess(probe.index("first.start();"), probe.index("first.cancel();"))
        self.assertLess(probe.rindex("first.cancel();"), probe.rindex("new OfflineMediaCheck("))
        self.assertIn("calls[0] == 1", probe)

    def test_packaged_app_smoke_is_manual_read_only_and_rejects_local_devices(self):
        workflow = (ROOT / ".github/workflows/android.yml").read_text(encoding="utf8")
        job = workflow.split("\n  app-smoke:\n", 1)[1].split("\n  release:\n", 1)[0]
        self.assertIn("github.event_name == 'workflow_dispatch'", job)
        self.assertIn("contents: read", job)
        self.assertIn("needs: build", job)
        self.assertNotIn("secrets.", job)
        self.assertNotIn("secrets.", workflow.split("jobs:", 1)[0])
        self.assertIn("name: tvbox-lan-android", job)
        self.assertIn("bash scripts/check_android_webview.sh --apps", job)
        script = SCRIPT.read_text(encoding="utf8")
        self.assertLess(script.index("airplane_mode_on"), script.index("check_android_app.py"))
        result = subprocess.run([sys.executable, str(ROOT / "scripts/check_android_app.py")],
                                env={}, capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("disposable", result.stderr)

    @unittest.skipIf(os.name == "nt", "No POSIX command requirement for the Windows test suite")
    def test_script_fails_closed_outside_the_hosted_runner(self):
        result = subprocess.run(["bash", str(SCRIPT)], env={"PATH": "/usr/bin:/bin"},
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertIn("disposable", result.stderr)


if __name__ == "__main__":
    unittest.main()

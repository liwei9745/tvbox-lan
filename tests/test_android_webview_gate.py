"""Contracts for the disposable API 30 instrumented test; never use local adb."""
import base64
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_android_app import BASE, control_point, orient_tv, products, tv_media_keys, verify_screen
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

    def test_fixture_script_hash_and_restricted_destinations(self):
        html = (SRC.parents[1] / "main/assets/diagnostics/probe.html").read_text(encoding="utf8")
        self.assertEqual(html.count("<script"), 1)
        script = html.split("<script>", 1)[1].split("</script>", 1)[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}';", html)
        self.assertIn("default-src 'none'; media-src https://fixture.invalid/silence.wav;", html)
        targets = html.split("connect-src ", 1)[1].split(";", 1)[0].split()
        self.assertCountEqual(targets, ["https://fixture.invalid/" + path for path in
                                        ("index.m3u8", "manifest.mpd", "fake.m3u8", "denied.m3u8")])
        self.assertIn('credentials: "omit"', script)
        self.assertIn('redirect: "error"', script)

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK needed for JVM routing check")
    def test_manifest_allowlist_and_per_run_request_evidence(self):
        java = SRC.parents[1] / "main/java/com/liwei9745/tvboxlan/OfflineManifestProbe.java"
        with tempfile.TemporaryDirectory() as out:
            subprocess.run(["javac", "--release", "8", "-encoding", "UTF-8", "-d", out, str(java),
                            str(ROOT / "tests/java/OfflineManifestContract.java")], check=True, timeout=30)
            subprocess.run(["java", "-ea", "-cp", out, "com.liwei9745.tvboxlan.OfflineManifestContract"],
                           check=True, timeout=15)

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
        for field in ("manifestSuite=1", "hls=true", "dash=true", "rejectedFake=true", "denied=true",
                      "playbackVerified=false"):
            self.assertIn("INSTRUMENTATION_RESULT: " + field, script)
        self.assertIn("OfflineManifestProbe.java", script)
        self.assertIn("trap cleanup EXIT", script)
        probe = (SRC / "OfflineProbe.java").read_text(encoding="utf8")
        self.assertEqual(probe.count("first.cancel();"), 2)
        self.assertLess(probe.index("first.start();"), probe.index("first.cancel();"))
        self.assertLess(probe.rindex("first.cancel();"), probe.rindex("new OfflineMediaCheck("))
        self.assertIn("calls[0] == 1", probe)

    def test_missing_tv_focus_never_sends_center_or_taps(self):
        keys = []
        def device(*args):
            if args[0] == "exec-out":
                return (f'<hierarchy><node class="android.webkit.WebView" package="{BASE}">'
                        f'<node package="{BASE}" enabled="true" clickable="true" focused="false" '
                        'text="更多页面" bounds="[1520,885][1860,985]"/></node></hierarchy>')
            self.assertEqual(args[:3], ("shell", "input", "keyevent"))
            keys.append(args[-1])
        with self.assertRaisesRegex(ValueError, "focused TV control"):
            tv_media_keys(device, None)
        self.assertEqual(keys, ["KEYCODE_DPAD_LEFT", "KEYCODE_DPAD_DOWN"]
                         + ["KEYCODE_DPAD_LEFT"] * 4 + ["KEYCODE_DPAD_RIGHT"] * 4)

    def test_media_action_is_limited_to_a_visible_control_in_our_webview(self):
        def tree(*items):
            return f'<hierarchy><node package="{BASE}" class="android.webkit.WebView">{"".join(items)}</node></hierarchy>'
        btn = (f'<node package="{BASE}" enabled="true" clickable="true" bounds="[100,250][400,345]">'
               '<node text="本机 WebView 自检"/></node>')
        self.assertEqual(control_point(tree(btn), "tv", "check"), (250, 297))
        for invalid in (btn.replace("本机 WebView 自检", "自动检测待解析源"),
                        btn.replace("本机 WebView 自检", "本机 WebView 自检说明"),
                        btn.replace(BASE, "another.app"), btn.replace("true", "false"),
                        btn.replace("250", "120").replace("345", "140"),
                        btn.replace("400", "2400"), btn.replace("250", "345")):
            with self.subTest(node=invalid), self.assertRaises(ValueError):
                control_point(tree(invalid), "tv", "check")
        with self.assertRaises(ValueError):
            control_point(tree(btn, btn.replace("400", "450")), "tv", "check")

    def test_rotation_uses_actual_capture_not_help_or_settings(self):
        calls = []
        def simulated(*args, **kwargs):
            calls.append(args)
            if args == ("shell", "wm", "set-user-rotation", "lock", "1"):
                raise subprocess.CalledProcessError(255, "wm")
            if args == ("exec-out", "screencap", "-p"):
                self.assertTrue(kwargs["binary"])
                return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", 1920, 1080)
            return ""
        orient_tv(simulated)
        self.assertEqual(calls, [("shell", "wm", "set-user-rotation", "lock", "1"),
                                 ("shell", "wm", "user-rotation", "lock", "1"),
                                 ("exec-out", "screencap", "-p")])

    def test_tv_mode_alone_is_not_landscape_evidence(self):
        def header(width, height):
            return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", width, height)
        self.assertEqual(verify_screen(header(1920, 1080), "tv"), "1920x1080")
        self.assertEqual(verify_screen(header(1080, 1920), "mobile"), "1080x1920")
        for bad in (header(1080, 1920), header(0, 0), b"not an image"):
            with self.assertRaises(ValueError):
                verify_screen(bad, "tv")

    def test_app_smoke_requires_matching_verified_x86_splits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipts = []
            def add(edition, variant):
                name = f"{edition}/{variant}/app-{edition}-x86_64-{variant}.apk"
                apk = root / name
                apk.parent.mkdir(parents=True, exist_ok=True)
                apk.write_bytes(name.encode())
                receipts.append(f"{hashlib.sha256(apk.read_bytes()).hexdigest()}  {name}")
                (root / "SHA256SUMS").write_text("\n".join(receipts) + "\n", encoding="ascii")
                return apk
            phone = add("mobile", "release")
            with self.assertRaisesRegex(ValueError, "matching"):
                products(root)
            tv = add("tv", "release")
            self.assertEqual(products(root), {"mobile": phone, "tv": tv})
            phone.write_bytes(b"changed after build")
            with self.assertRaisesRegex(ValueError, "unverified"):
                products(root)
            phone.unlink()
            add("mobile", "debug")
            with self.assertRaisesRegex(ValueError, "matching"):
                products(root)
            add("tv", "debug")
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                products(root)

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

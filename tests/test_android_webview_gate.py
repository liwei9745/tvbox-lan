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

    def test_only_exact_bundled_main_page_is_served(self):
        main = SRC.parents[1] / "main"
        manifest = ET.parse(main / "AndroidManifest.xml")
        self.assertCountEqual([e.attrib[A+"name"] for e in manifest.iter() if e.tag.startswith("uses-permission")],
                              ["android.permission." + p for p in (
                                  "INTERNET", "ACCESS_NETWORK_STATE", "FOREGROUND_SERVICE",
                                  "FOREGROUND_SERVICE_DATA_SYNC", "RECEIVE_BOOT_COMPLETED",
                                  "POST_NOTIFICATIONS", "REQUEST_INSTALL_PACKAGES", "REORDER_TASKS")])
        src = (main / "java/com/liwei9745/tvboxlan/OfflineMediaCheck.java").read_text(encoding="utf8")
        self.assertIn('PAGE = "https://fixture.invalid/probe.html";', src)
        self.assertIn('getAssets().open("diagnostics/probe.html")', src)
        self.assertIn("open(bytes.toByteArray())", src)
        self.assertIn("WebSettings.LOAD_NO_CACHE", src)
        self.assertIn("view.loadDataWithBaseURL(PAGE, html,", src)
        self.assertNotIn(".loadUrl(", src)
        self.assertRegex(src, r"shouldOverrideUrlLoading\([^)]*\) \{\s*return true;")
        route = " ".join(src.split("shouldInterceptRequest(", 1)[1].split("onReceivedError(", 1)[0].split())
        self.assertIn('if (r.isForMainFrame() && "GET".equals(r.getMethod()) && PAGE.equals(r.getUrl().toString())) { '
                      'return new WebResourceResponse("text/html", "UTF-8", 200, "OK", null, '
                      'new ByteArrayInputStream(pageBytes));', route)
        self.assertIn('!r.isForMainFrame() && "GET".equals(r.getMethod()) && MEDIA.equals(r.getUrl().toString())', route)
        self.assertIn("manifests.intercept( r.isForMainFrame(), r.getMethod(), r.getUrl().toString())", route)
        self.assertIn('403, "Denied", null, new ByteArrayInputStream(new byte[0])', route)
        self.assertEqual(route.count("return "), 4)

    def test_main_frame_diagnostics_and_strict_success(self):
        java = SRC.parents[1] / "main/java/com/liwei9745/tvboxlan"
        src = (java / "OfflineMediaCheck.java").read_text(encoding="utf8")
        bridge = (java / "UpdateBridge.kt").read_text(encoding="utf8")
        for callback, status, code in (("onReceivedError", "page-load-error", "getErrorCode()"),
                                       ("onReceivedHttpError", "page-http-error", "getStatusCode()")):
            body = src.split(callback + "(", 1)[1].split("@Override", 1)[0]
            self.assertRegex(body, r"\{\s*if \(r == null \|\| !r.isForMainFrame\(\)\) return;")
            self.assertIn(code, body)
            self.assertIn(f'end("{status}");', body)
        for field in ("errorKind", "errorCode", "httpStatus", "errorDescription", "errorUrl", "errorStage"):
            kind = "Int" if field in ("errorCode", "httpStatus") else "String"
            self.assertIn(f'report.put{kind}("{field}", {field})', src)
            self.assertIn(f'.put("{field}", report.get{kind}("{field}",', bridge)
        for marker in ('main.postDelayed(() -> end("timeout"), 15000)', "main.removeCallbacksAndMessages(null)",
                       'requested.get() && manifests.complete() ? "pass" : "missing-request"',
                       'boolean verified = "pass".equals(status)', 'report.putBoolean("playbackVerified", false)'):
            self.assertIn(marker, src)
        self.assertEqual(src.count("view.destroy()"), 1)
        for key in ("hls", "dash", "rejectedFake", "denied"):
            self.assertIn(f'report.putBoolean("{key}", verified)', src)

    def test_player_return_is_native_scoped_and_replaceable(self):
        src = (SRC.parents[1] / "main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf8")
        for name in ("launchPlayerClient", "launchKnownPlayerClient", "launchPlayerClientPackage"):
            body = src.split("fun " + name + "(", 1)[1].split("@android.webkit.JavascriptInterface", 1)[0]
            self.assertIn("if (!adminPageActive) return false", body)
            self.assertIn("Intent.FLAG_ACTIVITY_NEW_TASK.inv()", body)
            self.assertIn("launchPlayerAndReturnToAdmin(launch,", body)
        block = src.split("private fun launchPlayerAndReturnToAdmin", 1)[1].split("private fun applySystemBarTheme", 1)[0]
        self.assertIn("Lifecycle.State.RESUMED", block)
        self.assertIn("!hasWindowFocus()", block)
        self.assertIn("adminPageActive && !isFinishing && !isDestroyed && ::web.isInitialized && isAdminUrl(web.url)", src)
        self.assertIn("returnHandler = Handler(Looper.getMainLooper())", src)
        self.assertIn("PLAYER_RETURN_DELAY_MS = 2000L", src)
        self.assertLess(block.index("cancelPendingReturnToFront()"), block.index("startActivity(launch)"))
        self.assertIn("returnHandler.removeCallbacks(it)", block)
        self.assertIn("pendingReturnToFront = null", block)
        self.assertNotIn("evaluateJavascript", block)
        self.assertEqual(src.count("startActivity(launch)"), 1)
        self.assertNotIn("force-stop", src)
        for name in ("onDestroy", "onPageStarted", "onPageFinished", "onResume", "doUpdateVisitedHistory"):
            body = src.split("override fun " + name + "(", 1)[1].split("override fun ", 1)[0]
            self.assertIn("cancelPendingReturnToFront()", body)

    def test_home_other_app_lock_or_unknown_task_never_force_return(self):
        src = (SRC.parents[1] / "main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf8")
        for capture in ("val route = web.url ?: return", "val player = launch.component?.packageName ?: return",
                        "val ownerTask = taskId", "val pending = PlayerHandoff(route, player, ownerTask)"):
            self.assertLess(src.index(capture), src.index("startActivity(launch)"))
        self.assertIn("if (pendingReturnToFront?.route != url) cancelPendingReturnToFront()", src)
        handoff = src.split("private inner class PlayerHandoff", 1)[1].split("private fun isAdminUrl", 1)[0]
        self.assertIn("if (!canUseAdminPage() || web.url != route || taskId != ownerTask) return", handoff)
        self.assertRegex(handoff, r"if \(!playerStillInFront\(\)\) return\s+startActivity\(Intent\(this@MainActivity,")
        self.assertIn("Intent.FLAG_ACTIVITY_REORDER_TO_FRONT or Intent.FLAG_ACTIVITY_SINGLE_TOP", handoff)
        self.assertIn("SDK_INT < 33 || isInMultiWindowMode || isInPictureInPictureMode) return false", handoff)
        self.assertIn("?.isInteractive != true) return false", handoff)
        self.assertIn("?.isKeyguardLocked != false) return false", handoff)
        self.assertRegex(handoff, r"getRunningTasks\(1\)\?\.singleOrNull\(\)\s+\?: return false")
        self.assertIn("return top.taskId == ownerTask && top.isRunning && top.isVisible() && "
                      "top.topActivity?.packageName == player", " ".join(handoff.split()))
        self.assertNotIn("moveTaskToFront", src)

    def test_old_early_and_repeated_js_cannot_consume_new_handoff(self):
        src = (SRC.parents[1] / "main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf8")
        # Manual return cancels A. Neither a stale callback A nor any old JS may consume B.
        self.assertRegex(src, r"super\.onResume\(\)\s+(?://[^\n]*\s+)?cancelPendingReturnToFront\(\)")
        self.assertIn("fun returnToApp() = Unit\n", src)
        self.assertNotIn("playerLaunchActive", src)
        self.assertRegex(src, r"if \(pendingReturnToFront !== this\) return\s+cancelPendingReturnToFront\(\)\s+try")
        self.assertEqual(src.count("pendingReturnToFront = pending"), 1)
        # Publish only after launch; posting or launch failure must clear the slot as well.
        self.assertIn("startActivity(launch) pendingReturnToFront = pending "
                      "if (!returnHandler.postDelayed(pending, PLAYER_RETURN_DELAY_MS)) cancelPendingReturnToFront() "
                      "} catch (e: RuntimeException) { cancelPendingReturnToFront()", " ".join(src.split()))

    def test_title_retry_has_one_deadline_and_stops_on_cancel(self):
        src = (SRC.parents[1] / "main/java/com/liwei9745/tvboxlan/OfflineMediaCheck.java").read_text(encoding="utf8")
        self.assertEqual(src.count('main.postDelayed(() -> end("timeout"), 15000)'), 1)
        self.assertIn("if (!done && !pageFinished && PAGE.equals(url)) { pageFinished = true; checkTitle();",
                      " ".join(src.split()))
        retry = src.split("private void checkTitle()", 1)[1].split("private void checkState()", 1)[0]
        self.assertIn('if (done) return; try { if (!"offline-fixture".equals(view.getTitle())) { '
                      "main.postDelayed(this::checkTitle, 150); return; } loaded = true; checkState();",
                      " ".join(retry.split()))
        self.assertIn("if(document.title!=='offline-fixture'||!a)return -1;", src)
        self.assertIn('if ("timeout".equals(status)) { errorStage = !pageFinished ? "page-load" : '
                      '!loaded ? "page-title" : "probe-state"; }', " ".join(src.split()))
        self.assertIn('public void cancel() { end("cancelled"); }', src)
        end = src.split("private void end(String status)", 1)[1]
        self.assertRegex(end, r"if \(done\) return;\s+done = true;")
        self.assertLess(end.index("main.removeCallbacksAndMessages(null)"), end.index("view.destroy()"))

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

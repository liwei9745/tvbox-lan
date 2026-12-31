"""Static contracts for the manual GeckoView experiment; does not treat it as shipping support."""
import base64
import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPIKE = ROOT / ".planning" / "spikes" / "002-geckoview-probe"


class GeckoViewSpikeContractTests(unittest.TestCase):
    def test_experiment_is_separate_from_the_shipping_android_app(self):
        workflow = (ROOT / ".github/workflows/android-gecko-spike.yml").read_text(encoding="utf8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("workflow_call:", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertNotIn("push:", workflow)
        self.assertIn("contents: read", workflow)
        self.assertNotIn("secrets.", workflow)
        self.assertIn("bash .planning/spikes/002-geckoview-probe/check.sh", workflow)
        caller = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf8")
        self.assertIn("inputs.gecko_spike == true", caller)
        self.assertIn("uses: ./.github/workflows/android-gecko-spike.yml", caller)
        self.assertNotIn("gecko_spike: true", caller)
        self.assertIn("system-images;android-30;google_apis;x86_64", workflow)
        shipping = (ROOT / "apps/tvbox-lan-android/app/build.gradle").read_text(encoding="utf8")
        self.assertNotIn("geckoview", shipping)
        config = (SPIKE / "app/build.gradle").read_text(encoding="utf8")
        self.assertIn("applicationId \"org.example.geckoprobe\"", config)
        self.assertIn("minSdk 24", config)
        self.assertIn("compileSdk 35", config)
        self.assertIn("org.mozilla.geckoview:geckoview-x86_64:128.0.20240725162350", config)
        self.assertNotIn("com.liwei9745.tvboxlan", config)
        self.assertIn("https://maven.mozilla.org/maven2/", (SPIKE / "settings.gradle").read_text(encoding="utf8"))
        manifest = (SPIKE / "app/src/main/AndroidManifest.xml").read_text(encoding="utf8")
        self.assertIn("org.example.geckoprobe", config)
        self.assertNotIn("com.liwei9745.tvboxlan", manifest)
        self.assertIn("android.permission.INTERNET", manifest)

    def test_fixture_script_is_hash_pinned_and_same_origin(self):
        html = (SPIKE / "app/src/main/assets/probe.html").read_text(encoding="utf8")
        self.assertEqual(html.count("<script"), 1)
        script = html.split("<script>", 1)[1].split("</script>", 1)[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "';", html)
        self.assertIn("connect-src 'self' ws://127.0.0.1:46761;", html)
        self.assertIn("style-src 'unsafe-inline';", html)
        self.assertIn('id="result"', html)
        self.assertIn('document.getElementById("result")', script)
        self.assertIn('state.manifestState.toUpperCase()', script)
        self.assertIn("redirect: \"error\"", script)
        self.assertIn("credentials: \"omit\"", script)
        self.assertIn("redirect: \"follow\"", script)
        self.assertIn("redirectBlocked && wsBlocked &&", script)
        self.assertIn("ws://127.0.0.1:46761/blocked.ws", script)
        self.assertIn("connect-src 'self' ws://127.0.0.1:46761;", html)
        self.assertIn("document.title = \"gecko-\" + state.manifestState", script)
        self.assertIn("setTimeout(resolve, 1500)", script)
        for target in ("/index.m3u8", "/manifest.mpd", "/fake.m3u8", "/denied.m3u8", "/redirect.m3u8", "/blocked.m3u8", "/blocked.ws"):
            self.assertIn(target, script)

    def test_builtin_extension_pins_exact_loopback_paths(self):
        root = SPIKE / "app/src/main/assets/probe-extension"
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))
        background = (root / "background.js").read_text(encoding="utf8")
        self.assertEqual(manifest["manifest_version"], 2)
        self.assertEqual(manifest["browser_specific_settings"]["gecko"]["id"], "probe-policy@example.com")
        for permission in ("webRequest", "webRequestBlocking", "<all_urls>", "nativeMessaging", "geckoViewAddons"):
            self.assertIn(permission, manifest["permissions"])
        self.assertEqual(manifest["background"]["scripts"], ["background.js"])
        self.assertIn("const ORIGIN = \"http://127.0.0.1:46761\";", background)
        self.assertIn("if (ALLOWED.has(details.url)) return {};", background)
        self.assertIn("return {cancel: true};", background)
        self.assertIn('send({type: "blocked"', background)
        self.assertIn('send({type: "ready"})', background)
        self.assertIn("/blocked.m3u8", (SPIKE / "app/src/main/assets/probe.html").read_text(encoding="utf8"))
        self.assertIn('ORIGIN + "/redirect.m3u8"', background)
        self.assertNotIn('ORIGIN + "/blocked.m3u8"', background)
        self.assertNotIn('ORIGIN + "/blocked-redirect.m3u8"', background)
        self.assertNotIn("blocked.ws", background)
        native = (SPIKE / "app/src/main/java/org/example/geckoprobe/MainActivity.java").read_text(encoding="utf8")
        self.assertIn("ensureBuiltIn(EXTENSION_LOCATION, EXTENSION_ID)", native)
        self.assertIn("BLOCKED_DIRECT.equals(path)", native)
        self.assertIn("BLOCKED_REDIRECT.equals(path)", native)
        self.assertIn("blockedPaths.contains(BLOCKED_DIRECT)", native)
        self.assertIn("BLOCKED_WEBSOCKET.equals(path)", native)
        self.assertIn("blockedPaths.contains(BLOCKED_REDIRECT)", native)
        self.assertIn("blockedPaths.contains(BLOCKED_WEBSOCKET)", native)
        self.assertIn("requestsOk && policyOk", native)

    def test_native_experiment_uses_a_private_gecko_session_and_fixed_resources(self):
        java = (SPIKE / "app/src/main/java/org/example/geckoprobe/MainActivity.java").read_text(encoding="utf8")
        fixture = (SPIKE / "app/src/main/java/org/example/geckoprobe/FixtureServer.java").read_text(encoding="utf8")
        self.assertIn("usePrivateMode(true)", java)
        self.assertIn("GeckoRuntime.create(", java)
        self.assertIn("session.loadUri(server.origin() + \"/probe.html\")", java)
        self.assertIn("InetAddress.getByName(\"127.0.0.1\")", fixture)
        self.assertIn("new ServerSocket(PORT, 16,", fixture)
        self.assertIn("private static final int PORT = 46761;", fixture)
        self.assertIn('"redirect.m3u8"', fixture)
        self.assertIn('/blocked-redirect.m3u8', fixture)
        self.assertIn("blocked.ws", fixture)
        for forbidden in ("addJavascriptInterface(", "setWebContentsDebuggingEnabled(", "loadUrl(",
                           "WebView", "getIntent().getData"):
            self.assertNotIn(forbidden, java.split("public final class MainActivity", 1)[1])
            self.assertNotIn(forbidden, fixture)
        for marker in ("unexpected=0", "manifestSuite", "engine=geckoview"):
            self.assertNotIn(marker, fixture)
        self.assertIn("status=\" + outcome", java)
        self.assertIn("showStatus(", java)
        self.assertIn("main.post(() ->", java)
        self.assertIn("elapsedMs=\" + elapsed", java)
        self.assertIn("requestsOk = server != null && server.complete();", java)

    def test_extension_faults_fail_before_page_load(self):
        java = (SPIKE / "app/src/main/java/org/example/geckoprobe/MainActivity.java").read_text(encoding="utf8")
        self.assertIn('getIntent().getStringExtra("fault")', java)
        self.assertIn('"missing".equals(requestedFault)', java)
        self.assertIn('"disabled-after-ready".equals(requestedFault)', java)
        self.assertIn('"disabled-after-start".equals(requestedFault)', java)
        self.assertIn("WebExtensionController.EnableSource.APP", java)
        self.assertIn("private void startPolicyWatch()", java)
        self.assertIn("extensionActive(extensions)", java)
        self.assertIn("policy-disabled-midrun", java)
        self.assertIn("session.close()", java)
        self.assertIn("private void verifyExtensionAndStart()", java)
        self.assertIn("item.metaData.enabled", java)
        self.assertIn('finishProbe(policyReady ? "policy-disabled" : "policy-unavailable", "")', java)
        self.assertIn("pageStarted=\" + pageStarted", java)
        self.assertIn("faultMode=\" + faultMode", java)
        for unsupported in ('getStringExtra("url")', 'getStringExtra("script")', "getIntent().getData"):
            self.assertNotIn(unsupported, java)
        script = (SPIKE / "check.sh").read_text(encoding="utf8")
        self.assertIn("--es fault missing", script)
        self.assertIn("--es fault disabled-after-ready", script)
        self.assertIn("--es fault disabled-after-start", script)
        self.assertIn("status=policy-disabled-midrun", script)
        self.assertIn("requested=probe.html", script)
        for field in ("status=policy-unavailable", "status=policy-disabled", "pageStarted=false", "policyBlocked=false", "policyBlockedPaths=0", "requested=", "unexpected=0"):
            self.assertIn(field, script)

    def test_runner_guards_and_no_production_package_claim(self):
        script = (SPIKE / "check.sh").read_text(encoding="utf8")
        self.assertLess(script.index("== github-hosted"), script.index("aapt2"))
        self.assertIn("existing Android devices", script)
        self.assertLess(script.index("ro.kernel.qemu"), script.index("device install"))
        self.assertLess(script.index("airplane_mode_on"), script.index("device install"))
        self.assertIn("trap cleanup EXIT", script)
        self.assertIn("org.example.geckoprobe", script)
        self.assertIn("package: name='org.example.geckoprobe'", script)
        self.assertIn("policyReady=true", script)
        self.assertIn("policyBlocked=true", script)
        self.assertIn("policyBlockedPaths=3", script)
        self.assertIn("policy blocked path=/blocked.ws via webRequest", script)
        self.assertIn("pageStarted=true", script)
        self.assertIn("faultMode=normal", script)
        self.assertIn("faultMode=missing", script)
        self.assertIn("faultMode=disabled-after-ready", script)
        self.assertIn("policy blocked path=/blocked-redirect.m3u8 via webRequest", script)
        self.assertIn("policy=blocked-unlisted", script)
        self.assertIn("uiautomator dump", script)
        self.assertIn("sleep 3", script)
        self.assertIn("dumpsys meminfo -s", script)
        self.assertIn("status=pass", script)
        self.assertIn("(Chrome|AppleWebKit)", script)
        self.assertIn("version=128.0.3", script)
        self.assertIn("status=pass", script)
        self.assertIn("manifest=pass", script)
        self.assertIn("requestsOk=true", script)
        self.assertNotIn("tvboxlan", script.replace("com.liwei9745.tvboxlan", ""))


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""在线更新：多 APK 自动匹配、镜像回退与 Android 运行时信息。"""
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from test_runtime_checks import a

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "apps" / "tvbox-lan-android"


class FakeReply(io.BytesIO):
    def __init__(self, data, url=""):
        super().__init__(data)
        self._url = url
        self.status = 200
        self.headers = {}

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class UpdatePlatformTests(unittest.TestCase):
    def test_guess_assets_matches_release_names(self):
        assets = a._up_guess_assets("9.9.9")
        for edition in ("mobile", "tv"):
            for abi in ("arm64-v8a", "armeabi-v7a", "x86_64", "universal"):
                self.assertIn("TVBox-LAN-9.9.9-android-%s-%s.apk" % (edition, abi), assets)
        for suffix in ("win-x64.exe", "mac-arm64.dmg", "linux-x86_64.AppImage", "linux-amd64.deb",
                       "server-windows-x64.zip", "server-macos-arm64.zip", "server-linux-x64.zip", "android.apk"):
            self.assertIn("TVBox-LAN-9.9.9-" + suffix, assets)

    def test_android_runtime_auto_picks_edition_and_abi(self):
        for flag, edition, label in (("0", "mobile", "Android 手机 / 平板"), ("1", "tv", "Android TV")):
            with patch.dict("os.environ", {"TVBOX_INPROC": "1", "TVBOX_ANDROID_TV": flag,
                                           "TVBOX_ANDROID_ABI": "arm64-v8a"}):
                rt = a.update_runtime()
                self.assertEqual(rt["kind"], "android")
                self.assertEqual(rt["label"], label)
                self.assertEqual(rt["androidEdition"], edition)
                self.assertEqual(rt["androidAbi"], "arm64-v8a")
                self.assertEqual(rt["assetSuffix"], "-android-%s-arm64-v8a.apk" % edition)
                self.assertEqual(rt["assetUniversal"], "-android-%s-universal.apk" % edition)
                self.assertEqual(a._up_default_asset(a._up_guess_assets("9.9.9")),
                                 "TVBox-LAN-9.9.9-android-%s-arm64-v8a.apk" % edition)

    def test_android_abi_aliases_and_unknown_fallback(self):
        for raw, want in (("aarch64", "arm64-v8a"), ("armv7l", "armeabi-v7a"),
                          ("x86_64", "x86_64"), ("riscv64", "universal")):
            with patch.dict("os.environ", {"TVBOX_INPROC": "1", "TVBOX_ANDROID_TV": "0",
                                           "TVBOX_ANDROID_ABI": raw}):
                self.assertEqual(a.update_runtime()["androidAbi"], want, raw)

    def test_android_falls_back_to_universal_then_legacy(self):
        with patch.dict("os.environ", {"TVBOX_INPROC": "1", "TVBOX_ANDROID_TV": "0",
                                       "TVBOX_ANDROID_ABI": "arm64-v8a"}):
            universal = "TVBox-LAN-9.9.9-android-mobile-universal.apk"
            self.assertEqual(a._up_default_asset([universal, "TVBox-LAN-9.9.9-android-mobile-armeabi-v7a.apk"]), universal)
            self.assertEqual(a._up_default_asset(["TVBox-LAN-9.9.9-android.apk"]), "TVBox-LAN-9.9.9-android.apk")

    def test_mirror_list_uses_tested_lines(self):
        names = [x[1] for x in a.UPDATE_MIRRORS]
        self.assertEqual(names, ["GitHub 直连", "ghproxy.net", "gh-proxy.org", "gh-proxy.com"])
        for dead in ("ghfast.top", "github.moeyy.xyz"):
            self.assertNotIn(dead, names)
        for mid, _name, prefix in a.UPDATE_MIRRORS:
            self.assertRegex(mid, r"^[A-Za-z0-9_-]{1,40}$")
            if mid != "direct":
                self.assertTrue(prefix.startswith("https://") and prefix.endswith("/"))

    def test_mirror_api_metadata_and_atom_failover(self):
        asset = "TVBox-LAN-9.9.9-android-mobile-arm64-v8a.apk"
        doc = {"tag_name": "v9.9.9", "prerelease": False, "draft": False,
               "html_url": "https://github.com/liwei9745/tvbox-lan/releases/tag/v9.9.9",
               "assets": [{"name": asset, "size": 123, "digest": "sha256:" + "a" * 64}]}
        calls = []

        def api(req, timeout=0):
            calls.append(req.full_url)
            return FakeReply(json.dumps(doc).encode())

        with patch.object(a, "urlopen", side_effect=api):
            got = a._up_try_latest(("ghproxyorg", "gh-proxy.org", "https://gh-proxy.org/"))
        self.assertEqual(calls[0], "https://gh-proxy.org/" + a.UPDATE_API_URL)
        self.assertEqual(got["version"], "9.9.9")
        self.assertEqual(got["source"], "镜像 API gh-proxy.org")
        self.assertEqual(got["assets"], [asset])
        self.assertEqual(got["meta"][asset]["sha256"], "a" * 64)

        atom = b'<feed><entry><link href="https://github.com/liwei9745/tvbox-lan/releases/tag/v9.9.9"/></entry></feed>'

        def atom_only(req, timeout=0):
            calls.append(req.full_url)
            if "api.github.com" in req.full_url or req.full_url.endswith("/releases/latest"):
                raise OSError("blocked")
            return FakeReply(atom)

        calls.clear()
        with patch.object(a, "urlopen", side_effect=atom_only):
            got2 = a._up_try_latest(("ghproxyorg", "gh-proxy.org", "https://gh-proxy.org/"))
        self.assertEqual(got2["version"], "9.9.9")
        self.assertEqual(got2["source"], "镜像 Atom gh-proxy.org")
        self.assertIn(asset, got2["assets"])
        self.assertTrue(any(u.endswith("/releases.atom") for u in calls))

    def test_release_version_metadata_is_consistent(self):
        desktop = json.loads((ROOT / "apps/tvbox-lan-desktop/package.json").read_text(encoding="utf-8"))
        gradle = (ANDROID / "app/build.gradle").read_text(encoding="utf-8")
        self.assertEqual(a.RELEASE_VERSION, desktop["version"])
        self.assertIn('versionName "%s"' % a.RELEASE_VERSION, gradle)
        self.assertRegex(gradle, r"versionCode\s+62\b")
        self.assertEqual(gradle.count("versionCode"), 1)

    def test_android_update_bridge_is_forwarded_by_main_webview_client(self):
        activity = (ANDROID / "app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        bridge = (ANDROID / "app/src/main/java/com/liwei9745/tvboxlan/UpdateBridge.kt").read_text(encoding="utf-8")
        local_client = activity.split("web.webViewClient = object : WebViewClient()", 1)[1].split("if (getSharedPreferences", 1)[0]
        self.assertIn("view?.let { updates?.onPageStarted(it, url, favicon) }", local_client)
        self.assertIn("view?.let { updates?.onPageFinished(it, url) }", local_client)
        # UpdateBridge 不能再次覆盖 MainActivity 设置的 WebViewClient，否则注入会失效。
        self.assertNotIn("web.webViewClient = this", bridge)

    def test_android_native_sources_accept_new_asset_names(self):
        apk = (ANDROID / "app/src/main/java/com/liwei9745/tvboxlan/ApkDownload.kt").read_text(encoding="utf-8")
        self.assertIn("-android(?:-(?:mobile|tv)-(?:arm64-v8a|armeabi-v7a|x86_64|universal))?[.]apk", apk)
        self.assertIn("Regex.escape(vn)", apk)
        boot = (ANDROID / "app/src/main/python/tvbox_boot.py").read_text(encoding="utf-8")
        self.assertIn("TVBOX_ANDROID_ABI=abi or", boot)
        svc = (ANDROID / "app/src/main/java/com/liwei9745/tvboxlan/ServerService.kt").read_text(encoding="utf-8")
        self.assertIn("Build.SUPPORTED_ABIS.firstOrNull()", svc)


if __name__ == "__main__":
    unittest.main()

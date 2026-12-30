# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "apps/tvbox-lan-android/app"


class MobileEditionTests(unittest.TestCase):
    def test_tv_and_mobile_are_separate_android_flavors(self):
        gradle = (APP / "build.gradle").read_text(encoding="utf-8")
        self.assertIn('flavorDimensions "edition"', gradle)
        self.assertIn('applicationIdSuffix ".mobile"', gradle)
        self.assertIn('TVBox-LAN 电视版', gradle)
        self.assertIn('TVBox-LAN 手机版', gradle)
        self.assertIn('BuildConfig.IS_TV_EDITION', (APP / "src/main/java/com/liwei9745/tvboxlan/ServerService.kt").read_text(encoding="utf-8"))

    def test_leanback_launcher_only_in_tv_flavor(self):
        main = (APP / "src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        tv = (APP / "src/tv/AndroidManifest.xml").read_text(encoding="utf-8")
        mobile = (APP / "src/mobile/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertNotIn("LEANBACK_LAUNCHER", main)
        self.assertIn("LEANBACK_LAUNCHER", tv)
        self.assertNotIn("LEANBACK_LAUNCHER", mobile)

    def test_mobile_only_battery_optimization_permission(self):
        main = (APP / "src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        mobile = (APP / "src/mobile/AndroidManifest.xml").read_text(encoding="utf-8")
        tv = (APP / "src/tv/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn("android.permission.INTERNET", main)
        perm = 'python:uses-permission android:name="android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS"'.replace("python:", "\x3c")
        self.assertNotIn(perm, main)
        self.assertIn(perm, mobile)
        self.assertNotIn(perm, tv)

    def test_phone_permission_bridge_and_banner_wired(self):
        activity = (APP / "src/main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        shell = (ROOT / "admin/app.html").read_text(encoding="utf-8")
        banner = (ROOT / "admin/assets/phone-perm.js").read_text(encoding="utf-8")
        self.assertIn("fun permissionState()", activity)
        self.assertIn("fun requestIgnoreBatteryOptimization()", activity)
        self.assertIn("fun requestNotificationPermission()", activity)
        self.assertIn("ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS", activity)
        self.assertIn('packageName == "com.android.settings"', activity)
        self.assertIn('id="phonePerm"', shell)
        self.assertIn("initPhonePerm()", shell)
        self.assertIn("phonePerm", banner)
        self.assertIn("tvbox-resume", banner)
        self.assertIn("data-perm", banner)

    def test_android_serves_published_client_configs(self):
        admin = (ROOT / 'admin/admin.py').read_text(encoding='utf-8')
        self.assertIn('if path.lstrip("/") in PUB_FILES:', admin)
        self.assertIn('txt.replace(\'"./py/\',', admin)
        self.assertIn('PUB_FILES = ("tvbox.json", "ok.json", "ok-safe.json", "tgyy.json", "catvod.json")', admin)

    def test_android_assets_refresh_on_same_version_reinstall(self):
        svc = (APP / 'src/main/java/com/liwei9745/tvboxlan/ServerService.kt').read_text(encoding='utf-8')
        self.assertIn('pi.lastUpdateTime', svc)
        self.assertIn('pi.versionCode', svc)

    def test_phone_status_chips_are_compact_not_circles(self):
        css = (ROOT / 'admin/assets/pages.css').read_text(encoding='utf-8')
        self.assertIn('#healthChips .chips{display:grid', css)
        self.assertIn('#libChips .chips{display:grid', css)
        self.assertIn('#libChips .chip{justify-content:center;min-height:max(40px,var(--tap-min));', css)
        self.assertIn('minmax(78px,1fr)', css)

    def test_player_client_handoff_falls_back_when_uid_is_blocked(self):
        activity = (APP / "src/main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        self.assertIn("fun launchKnownPlayerClient()", activity)
        self.assertIn('com.fongmi.android.tv', activity)
        helper = (ROOT / "admin/assets/player-clients.js").read_text(encoding="utf-8")
        self.assertIn("launchKnownPlayerClient", helper)
        for name in ("devices.js", "stage.js"):
            js = (ROOT / "admin/assets/pages" / name).read_text(encoding="utf-8")
            self.assertIn("ensurePlayerClient", js)
        pc = (ROOT / "admin/player_clients.py").read_text(encoding="utf-8")
        self.assertIn('_LOOPBACK_HOSTS = ("127.0.0.1", "[::1]")', pc)

if __name__ == "__main__":
    unittest.main()

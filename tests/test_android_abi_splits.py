# -*- coding: utf-8 -*-
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
class AndroidAbiSplitTests(unittest.TestCase):
    def test_gradle_abi_splits_with_universal_fallback(self):
        g = (ROOT / "apps/tvbox-lan-android/app/build.gradle").read_text(encoding="utf-8")
        self.assertIn("splits {", g); self.assertIn("enable true", g); self.assertIn("universalApk true", g)
        for a in ("arm64-v8a", "armeabi-v7a", "x86_64"): self.assertIn(a, g)
    def test_workflows_verify_and_publish_split_apks(self):
        a = (ROOT / ".github/workflows/android.yml").read_text(encoding="utf-8")
        r = (ROOT / ".github/workflows/release-all.yml").read_text(encoding="utf-8")
        self.assertIn("tools/verify_android_apks.py", a)
        self.assertIn("app/build/outputs/apk/**/*.apk", a)
        self.assertIn("app/build/outputs/apk/SHA256SUMS", a)
        self.assertIn("expected 8 flavored ABI APKs", r)
        self.assertIn("universal APK missing ABIs", r)
        self.assertIn("split APK must have exactly one ABI", r)
        self.assertIn('test "${#APKS[@]}" -eq 8', r)
        self.assertIn("find dist -type f -name 'app-*-release.apk'", r)
        self.assertIn('TVBox-LAN-${VERSION}-android-${suffix}.apk', r)
        self.assertIn("-android-mobile-arm64-v8a.apk", r); self.assertIn("-android-tv-arm64-v8a.apk", r)
        self.assertNotIn("app-mobile-release.apk", r); self.assertNotIn("app-tv-release.apk", r)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("android-mobile-arm64-v8a.apk", readme)
        self.assertNotIn("Android APK 不内置 Node", readme)
        plan = (ROOT / "docs/js-runtime-plan.md").read_text(encoding="utf-8")
        for h in ("v0.3.47", "P2-1", "js_dev_active", "nodejs-mobile-lite", "189"): self.assertIn(h, plan)
        self.assertNotIn("Android 不启动 Node", plan)
if __name__ == "__main__":
    unittest.main()

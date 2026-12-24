# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class PlayerClientAutoWakeStaticTests(unittest.TestCase):
    def test_devices_has_no_manual_url_input(self):
        s = (ROOT / 'admin/assets/pages/devices.js').read_text(encoding='utf-8')
        self.assertNotIn('id="pcUrl"', s)
        self.assertNotIn('先填最终播放 URL', s)
        self.assertIn('扫描并唤醒本机客户端', s)
        self.assertIn('ensurePlayerClient', s)
        self.assertIn('pcAutoWake', s)
        self.assertIn('解除绑定', s)

    def test_stage_wakes_before_true_device_tests_and_uses_source_url(self):
        s = (ROOT / 'admin/assets/pages/stage.js').read_text(encoding='utf-8')
        self.assertIn('player-clients.js', s)
        self.assertGreaterEqual(s.count('ensurePlayerClient('), 3)
        self.assertIn('source-context', s)
        self.assertIn('localPlayerClientSaved', s)

    def test_shared_helper_has_android_cold_wake_and_bind(self):
        s = (ROOT / 'admin/assets/player-clients.js').read_text(encoding='utf-8')
        for needle in ('launchPlayerClientPackage', 'playerClientCandidates', 'playerClientPackageForUid',
                       '/api/player-clients/bind', 'autoWake', 'maxWaitMs'):
            self.assertIn(needle, s)

    def test_android_bridge_has_candidate_enumeration(self):
        s = (ROOT / 'apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt').read_text(encoding='utf-8')
        for needle in ('fun playerClientCandidates', 'fun launchPlayerClientPackage', 'fun playerClientPackageForUid',
                       'queryIntentActivities'):
            self.assertIn(needle, s)

if __name__ == '__main__':
    unittest.main()

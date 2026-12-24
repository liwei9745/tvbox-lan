# -*- coding: utf-8 -*-
import importlib.util, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load_admin(tmp):
    spec = importlib.util.spec_from_file_location('true_device_batch_admin_fixture', ROOT / 'admin' / 'admin.py')
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=tmp):
        spec.loader.exec_module(mod)
    return mod


class TrueDeviceBatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)

    def test_online_adb_targets_filters_online_only(self):
        with patch.object(self.mod.device_links, '_adb_path', return_value='adb'), \
             patch.object(self.mod.device_links, '_run', return_value=(0, 'List of devices attached\n192.168.1.5:5555\tdevice\nemulator-5554\toffline\n')):
            self.assertEqual(self.mod.device_links.online_adb_targets(), ['192.168.1.5:5555'])

    def test_capabilities_local_client_enables_true_device_test(self):
        with patch.object(self.mod.runtime_checks, 'detect', return_value={'httpProbe': True}), \
             patch.object(self.mod.player_clients, 'scan', return_value=[{'port': 9991}]), \
             patch.object(self.mod.device_links, 'online_adb_targets', return_value=[]):
            c = self.mod.detection_capabilities({'kind': 'server-windows'})
        self.assertTrue(c['devicePlaybackTest'])
        self.assertEqual(c['localPlayerClients'], 1)
        self.assertFalse(c['adbConnected'])
        self.assertEqual(c['devicePlaybackSources'], ['local'])

    def test_capabilities_adb_online_enables_true_device_test(self):
        with patch.object(self.mod.runtime_checks, 'detect', return_value={'httpProbe': True}), \
             patch.object(self.mod.player_clients, 'scan', return_value=[]), \
             patch.object(self.mod.device_links, 'online_adb_targets', return_value=['192.168.1.5:5555']):
            c = self.mod.detection_capabilities({'kind': 'server-windows'})
        self.assertTrue(c['devicePlaybackTest'])
        self.assertTrue(c['adbConnected'])
        self.assertEqual(c['localPlayerClients'], 0)
        self.assertEqual(c['devicePlaybackSources'], ['adb'])

    def test_capabilities_no_device_keeps_true_device_test_disabled(self):
        with patch.object(self.mod.runtime_checks, 'detect', return_value={'httpProbe': True}), \
             patch.object(self.mod.player_clients, 'scan', return_value=[]), \
             patch.object(self.mod.device_links, 'online_adb_targets', return_value=[]):
            c = self.mod.detection_capabilities({'kind': 'server-windows'})
        self.assertFalse(c['devicePlaybackTest'])
        self.assertFalse(c['adbConnected'])
        self.assertEqual(c['devicePlaybackSources'], [])

    def test_stage_true_device_batch_contract(self):
        js = (ROOT / 'admin' / 'assets' / 'pages' / 'stage.js').read_text(encoding='utf-8')
        self.assertIn('async function runTrueDeviceBatch()', js)
        self.assertIn('localPlayerClients', js)
        self.assertIn('真机测试', js); self.assertIn('真机实测', js)
        self.assertNotIn('电视真机', js); self.assertNotIn('电视实测', js)
        self.assertIn('allowInterrupt: true', js)
        self.assertIn("window.TVBoxHost.returnToApp()", js)
        self.assertIn('QUICK_DEVICE_PENDING', js)
        self.assertIn('devicePlaybackTest', js)
        settings = (ROOT / 'admin' / 'assets' / 'pages' / 'settings.js').read_text(encoding='utf-8')
        self.assertNotIn('电视实测', settings)

    def test_docker_bundles_jsdev_worker(self):
        df = (ROOT / 'server' / 'Dockerfile').read_text(encoding='utf-8')
        ep = (ROOT / 'server' / 'entrypoint.sh').read_text(encoding='utf-8')
        comp = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertIn('node:22-bookworm-slim', df)
        self.assertIn('COPY tools/jsdev /srv/tools/jsdev', df)
        self.assertIn('/usr/local/bin/node', df)
        self.assertIn('JS_DEV=http://127.0.0.1:18097', df)
        self.assertIn('node /srv/tools/jsdev/worker.mjs', ep)
        self.assertIn('JS_DEV: "http://tvbox-jsdev:18097"', comp)
        self.assertIn('node:22-alpine', comp)
        self.assertIn('tvbox-jsdev:', comp)




    def test_capabilities_saved_binding_enables_auto_wake(self):
        self.mod.player_clients.save_binding(self.mod.PLAYER_CLIENT_FILE,
            {"uuid":"u-saved","port":9981,"name":"FongMi","autoWake":True,"packageName":"com.fongmi.android.tv"})
        with patch.object(self.mod.runtime_checks, 'detect', return_value={'httpProbe': True}), \
             patch.object(self.mod.player_clients, 'scan', return_value=[]), \
             patch.object(self.mod.device_links, 'online_adb_targets', return_value=[]):
            c = self.mod.detection_capabilities({'kind': 'server-windows'})
        self.assertTrue(c['devicePlaybackTest'])
        self.assertTrue(c['localPlayerClientSaved'])
        self.assertTrue(c['localPlayerAutoWake'])
        self.assertEqual(c['localPlayerClients'], 0)
        self.assertIn('saved', c['devicePlaybackSources'])

if __name__ == '__main__':
    unittest.main()

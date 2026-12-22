"""Local-only SSHD/ADB connection tests: storage redaction, validation and fixed ADB commands."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
import device_links

def load_server(d):
    path = ROOT / "admin" / "admin.py"
    spec = importlib.util.spec_from_file_location("device_links_api_fixture", path)
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=d):
        spec.loader.exec_module(mod)
    return mod

class DeviceLinksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def test_credentials_stored_private_but_never_returned(self):
        saved = device_links.save_profile(self.root, {"kind":"ssh","name":"飞牛OS","host":"192.168.1.20","port":22,"username":"root","password":"secret-pw"})
        self.assertTrue(saved["hasPassword"])
        self.assertNotIn("secret-pw", json.dumps(saved, ensure_ascii=False))
        raw_file = Path(self.root, ".private", "device-connections.json")
        self.assertTrue(raw_file.is_file())
        self.assertIn("secret-pw", raw_file.read_text(encoding="utf-8"))
        self.assertNotIn("secret-pw", json.dumps(device_links.list_public(self.root), ensure_ascii=False))

    def test_invalid_host_port_kind_and_ssh_credentials_rejected(self):
        base = {"kind":"ssh","host":"192.168.1.20","port":22,"username":"root","password":"pw"}
        for change in ({"host":"192.168.1.2:22"}, {"host":"-oProxyCommand=calc"}, {"host":"bad host"}, {"port":70000}, {"kind":"powershell"}, {"password":"","keyPath":""}):
            payload = dict(base); payload.update(change)
            with self.assertRaises(ValueError):
                device_links.save_profile(self.root, payload)
        with self.assertRaises(ValueError):
            device_links.save_profile(self.root, {"kind":"adb","host":"192.168.1.3","pairPort":37000,"pairCode":"abc"})

    def test_adb_diagnostic_uses_only_fixed_commands_and_clears_pair_code(self):
        saved = device_links.save_profile(self.root, {"kind":"adb","name":"Android 15 手机","host":"192.168.1.50","port":5555,"pairPort":37000,"pairCode":"123456"})
        calls = []
        def fake_run(cmd, timeout):
            calls.append(cmd)
            if cmd[1] == "pair": return 0, "Successfully paired to 192.168.1.50:37000"
            if cmd[1] == "connect": return 0, "connected to 192.168.1.50:5555"
            if cmd[1] == "devices": return 0, "List of devices attached\n192.168.1.50:5555\tdevice\n"
            if "-s" in cmd: return 0, {"ro.product.model":"Pixel 9","ro.build.version.release":"15","ro.build.version.sdk":"35"}.get(cmd[-1], "")
            return 1, "unexpected"
        with patch.object(device_links, "_adb_path", return_value="adb"), patch.object(device_links, "_run", side_effect=fake_run):
            result = device_links.run_test(self.root, saved["id"])
        self.assertTrue(result["ok"], result); self.assertEqual(result["details"]["sdk"], "35")
        self.assertTrue(any(c[:2] == ["adb", "pair"] for c in calls))
        self.assertTrue(any(c[:2] == ["adb", "connect"] for c in calls))
        self.assertTrue(all(c[0] == "adb" for c in calls))
        raw = json.loads(Path(self.root, ".private", "device-connections.json").read_text(encoding="utf-8"))
        self.assertNotIn("pairCode", raw["profiles"][0])
        self.assertTrue(raw["profiles"][0]["lastTest"]["ok"])

    def test_loopback_only_api_and_no_secret_in_response(self):
        mod = load_server(self.root); mod.ensure_dirs()
        h = object.__new__(mod.Handler); h.send_json = lambda body, code=200: (code, body)
        h.client_address = ("192.168.1.9", 40000)
        code, err = h.api_device_connections("list", {}); self.assertEqual(code, 403)
        h.client_address = ("127.0.0.1", 40000)
        code, data = h.api_device_connections("save", {"kind":"ssh","name":"VPS","host":"10.0.0.8","username":"root","password":"top-secret"})
        self.assertEqual(code, 200); self.assertTrue(data["ok"])
        self.assertNotIn("top-secret", json.dumps(data, ensure_ascii=False))
        code, listed = h.api_device_connections("list", {})
        self.assertEqual(code, 200); self.assertEqual(len(listed["profiles"]), 1)
        self.assertNotIn("top-secret", json.dumps(listed, ensure_ascii=False))
        h.client_address = ("::1", 40000)
        code, again = h.api_device_connections("list", {}); self.assertEqual(code, 200)
        code, bad = h.api_device_connections("save", {"kind":"ssh","host":"bad host","username":"root","password":"x"})
        self.assertEqual(code, 400); self.assertFalse(bad["ok"])

    def test_selected_private_key_is_imported_into_private_keys(self):
        key = "-----BEGIN OPENSSH PRIVATE KEY-----\ntest-key-content\n-----END OPENSSH PRIVATE KEY-----\n"
        saved = device_links.save_profile(self.root, {"kind":"ssh","name":"VPS","host":"10.0.0.8","username":"root","keyData":key})
        self.assertTrue(saved["keyPath"]); self.assertNotIn("keyData", saved)
        raw = json.loads(Path(self.root, ".private", "device-connections.json").read_text(encoding="utf-8"))
        path = Path(raw["profiles"][0]["keyPath"])
        self.assertEqual(path.parent, Path(self.root, ".private", "keys"))
        self.assertEqual(path.read_text(encoding="utf-8"), key)
        self.assertNotIn("BEGIN OPENSSH", json.dumps(saved))
        with self.assertRaises(ValueError):
            device_links.save_profile(self.root, {"kind":"ssh","host":"10.0.0.9","username":"root","keyData":"x" * 70000})
        self.assertTrue(device_links.delete_profile(self.root, saved["id"]))
        self.assertFalse(path.exists())

    def test_host_key_mismatch_and_trust_flag_are_surfaced(self):
        mod = load_server(self.root); mod.ensure_dirs()
        h = object.__new__(mod.Handler); h.send_json = lambda body, code=200: (code, body)
        h.client_address = ("127.0.0.1", 40000)
        saved = device_links.save_profile(self.root, {"kind":"ssh","host":"10.0.0.8","username":"root","password":"pw"})
        result = {"ok": False, "hostKeyMismatch": True, "message": "mismatch", "details": {"hostKeySha256":"aa", "expectedHostKeySha256":"bb"}, "testedAt": 1}
        with patch.object(device_links, "run_test", return_value=result) as run:
            code, data = h.api_device_connections("test", {"id": saved["id"]})
        self.assertEqual(code, 200); self.assertTrue(data["hostKeyMismatch"])
        run.assert_called_once_with(mod.ROOT, saved["id"], trust_host_key=False)
        with patch.object(device_links, "test_ssh", return_value=result):
            got = device_links.run_test(self.root, saved["id"])
        self.assertTrue(got["hostKeyMismatch"])
        raw = json.loads(Path(self.root, ".private", "device-connections.json").read_text(encoding="utf-8"))
        self.assertTrue(raw["profiles"][0]["lastTest"]["hostKeyMismatch"])
        with patch.object(device_links, "run_test", return_value={"ok":True,"message":"ok","details":{},"testedAt":1}) as run:
            code, data = h.api_device_connections("test", {"id": saved["id"], "trustHostKey": True})
        run.assert_called_once_with(mod.ROOT, saved["id"], trust_host_key=True)
        self.assertFalse(data["hostKeyMismatch"])

if __name__ == "__main__": unittest.main()
"""Offline contracts for transport-bound ADB preview and managed installation."""
import contextlib
from email.message import Message
import io
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
import adb_console as console
from test_device_links import load_server

TV = {"serial": "192.168.1.12:5555", "transportId": "17"}
PHONE = {"serial": "usb-phone", "transportId": "29"}
ONLINE = ("List of devices attached\n"
          "192.168.1.12:5555 device product:ah212 model:Box transport_id:17\n"
          "old offline transport_id:18\nnew unauthorized transport_id:19\n"
          "usb-phone device product:p model:Phone transport_id:29\n")
APK = {"asset": "release.apk", "version": "1.2.3", "versionCode": 100, "abi": "armeabi-v7a",
       "size": 42, "source": "官方", "sha256": "a"*64, "_local_path": "hidden-path"}


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.online = ONLINE
        self.calls = []
        self.versions = {"17": ("1.0.0", 60)}
        self.result = (0, "Performing Streamed Install\nSuccess\n")
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(console.device_links, "_adb_path", return_value="adb"))
        self.stack.enter_context(patch.object(console.device_links, "_run", self.run_adb))
        self.stack.enter_context(patch.object(console, "_tickets", {}))
        self.packages = MagicMock()
        self.packages.choose_package.return_value = APK
        self.packages.materialize.side_effect = lambda apk: contextlib.nullcontext("managed.apk")
        self.stack.enter_context(patch.dict(sys.modules, adb_packages=self.packages))

    def run_adb(self, cmd, timeout):
        if cmd == ["adb", "devices", "-l"]:
            return 0, self.online
        self.calls.append(cmd)
        self.assertEqual(cmd[:2], ["adb", "-t"])
        tid, args = cmd[2], cmd[3:]
        self.assertIn(tid, ("17", "29"))
        package = console.PACKAGES["tv" if tid == "17" else "mobile"]
        if args[:2] == ["shell", "getprop"]:
            return 0, {"ro.build.characteristics": "tv,nosdcard" if tid == "17" else "tablet",
                       "ro.product.cpu.abilist": "armeabi-v7a,armeabi", "ro.build.version.sdk": "30",
                       "ro.product.model": "Box" if tid == "17" else "Phone", "ro.build.version.release": "11"}[args[2]]
        if args == ["shell", "pm", "list", "features"]:
            return 0, "feature:android.hardware.touchscreen\n"
        if args == ["shell", "pm", "list", "packages", package]:
            # Android filters by substring. A suffix match alone is not installed.
            return 0, "package:" + package + ".other\n" + ("package:" + package if tid in self.versions else "")
        if args == ["shell", "dumpsys", "package", package]:
            name, code = self.versions[tid]
            return 0, f"  versionCode={code} minSdk=24\n  versionName={name}\n"
        if args[0] == "install":
            if self.result[0] == 0:
                self.versions[tid] = ("1.2.3", 100)
            return self.result
        self.fail(str(cmd))

    def test_online_only_exact_package_and_tv_priority(self):
        self.assertEqual([d["serial"] for d in console.devices()], [TV["serial"], PHONE["serial"]])
        self.assertEqual(console.info(TV)["versionName"], "1.0.0")
        self.assertEqual(console.info(PHONE)["packageName"], "com.liwei9745.tvboxlan.mobile")
        self.assertFalse(console.info(PHONE)["installed"])
        self.assertEqual(console._edition("default", {"android.software.leanback", "android.hardware.touchscreen"}), "tv")
        self.assertEqual(console._edition("watch", {"android.hardware.touchscreen"}), "unknown")

    def test_only_selected_transport_can_return_a_frame(self):
        png = (b"\x89PNG\r\n\x1a\n" + b"\0"*4 + b"IHDR" + struct.pack(">II", 1920, 1080)
               + b"\0"*24 + b"IEND\xaeB`\x82")
        with patch.object(console.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, png)
            self.assertEqual(console.screen(PHONE), png)
            self.assertEqual(run.call_args.args[0], ["adb", "-t", "29", "exec-out", "screencap", "-p"])
            for target in ({}, dict(TV, transportId="29"), dict(TV, serial="old"), dict(TV, transportId="-d")):
                with self.assertRaises(console.DeviceError):
                    console.screen(target)
            self.assertEqual(run.call_count, 1)
            run.return_value = subprocess.CompletedProcess([], 0, png[:-5])
            with self.assertRaises(console.DeviceError):
                console.screen(TV)
            run.side_effect = subprocess.TimeoutExpired("adb", 12)
            with self.assertRaisesRegex(console.DeviceError, "超时"):
                console.screen(PHONE)

    def test_new_install_and_update_are_single_use_and_postverified(self):
        for target, action, flags in [(PHONE, "install", []), (TV, "update", ["-r"])]:
            with self.subTest(action=action):
                plan = console.plan(target, None)
                self.assertEqual(plan["action"], action)
                self.assertNotIn("_local_path", plan)
                body = dict(target, ticket=plan["ticket"], confirm=True, path="untrusted.apk")
                self.assertEqual(console.install(body)["device"]["versionCode"], 100)
                cmds = [c for c in self.calls if "install" in c and c[2] == target["transportId"]]
                self.assertEqual(cmds, [["adb", "-t", target["transportId"], "install", *flags, "managed.apk"]])
                with self.assertRaises(console.DeviceError):
                    console.install(body)

    def test_reconnect_expiry_and_device_change_require_new_confirmation(self):
        plan = console.plan(TV, None)
        payload = dict(TV, ticket=plan["ticket"], confirm=True)
        for body in (dict(payload, confirm=False), dict(payload, **PHONE)):
            with self.assertRaises(console.DeviceError):
                console.install(body)
        self.packages.materialize.assert_not_called()
        self.online = ONLINE.replace("transport_id:17", "transport_id:41")
        with self.assertRaises(console.DeviceError):
            console.install(payload)
        self.online = ONLINE
        payload["ticket"] = console.plan(TV, None)["ticket"]
        with patch.object(console.time, "monotonic", return_value=console.time.monotonic()+301):
            with self.assertRaises(console.DeviceError):
                console.install(payload)
        payload["ticket"] = console.plan(TV, None)["ticket"]
        self.versions["17"] = ("1.1.0", 65)
        with self.assertRaises(console.DeviceError):
            console.install(payload)
        self.assertFalse(any("install" in c for c in self.calls))

    def test_current_and_newer_are_not_deployable(self):
        for version, code, action in [("1.2.3", 100, "current"), ("1.3.0", 101, "newer"), ("1.1.0", 105, "newer")]:
            self.versions["17"] = (version, code)
            plan = console.plan(TV, None)
            self.assertEqual((plan["action"], plan["ticket"]), (action, ""))

    def test_update_signature_failure_does_not_uninstall(self):
        self.result = (1, "INSTALL_FAILED_UPDATE_INCOMPATIBLE")
        ticket = console.plan(TV, None)["ticket"]
        with self.assertRaisesRegex(console.DeviceError, "签名"):
            console.install(dict(TV, confirm=True, ticket=ticket))
        self.assertFalse(any("uninstall" in c for c in self.calls))
        self.assertNotIn(TV["serial"], console._installing)


class LocalApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.mod = load_server(cls.tmp.name)

    def handler(self, hostname="127.0.0.1:18090", origin="http://127.0.0.1:18090", peer="127.0.0.1"):
        h = object.__new__(self.mod.Handler)
        h.client_address = (peer, 5555)
        h.headers = Message()
        h.headers["Host"] = hostname
        h.headers["Origin"] = origin
        h.headers["Content-Type"] = "application/json"
        h.send_json = lambda obj, code=200: (code, obj)
        return h

    def test_local_origin_required_for_every_action(self):
        proxied = self.handler()
        proxied.headers["X-Forwarded-For"] = "192.168.1.10"
        with patch.object(console, "devices") as devices:
            for h in [self.handler(peer="10.0.0.3"), self.handler(origin="null"), self.handler(origin="http://localhost:4444"),
                      self.handler("fixture.invalid", "http://fixture.invalid"), proxied]:
                for action in ["list", "screen", "plan", "info", "install"]:
                    self.assertEqual(h.api_adb_console(action, {})[0], 403)
            devices.assert_not_called()

    def test_preview_is_uncached_png(self):
        h = self.handler()
        headers = {}
        h.send_response = MagicMock()
        h.send_header = headers.__setitem__
        h.end_headers = MagicMock()
        h.wfile = io.BytesIO()
        with patch.object(console, "screen", return_value=b"preview"):
            h.api_adb_console("screen", TV)
        self.assertEqual(h.wfile.getvalue(), b"preview")
        self.assertEqual(headers["Content-Type"], "image/png")
        self.assertIn("no-store", headers["Cache-Control"])


if __name__ == "__main__":
    unittest.main()

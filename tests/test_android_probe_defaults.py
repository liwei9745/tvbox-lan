"""Offline regression tests for optional parse services on Android."""
import json
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parent), *sys.path]):
    from test_cms_search_gate import load_admin


PAGE = "https://player.invalid/private-path/watch?fixture_token=private-query#private-fragment"


@contextmanager
def isolated_admin(**env):
    with tempfile.TemporaryDirectory() as tmp, \
            patch.dict(os.environ, {"ROOT": tmp, **env}, clear=True), \
            patch.object(sys, "path", sys.path.copy()), \
            patch("platform.machine", return_value="arm64"), \
            patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("unexpected network")) as http, \
            patch("subprocess.Popen", side_effect=AssertionError("unexpected process")) as spawn:
        admin = load_admin(tmp)
        with patch.object(admin, "urlopen", side_effect=AssertionError("unexpected request")) as request:
            yield admin
            # The admin catches service errors, so also check for swallowed attempts.
            request.assert_not_called()
        http.assert_not_called()
        spawn.assert_not_called()


class AndroidProbeDefaultsTests(unittest.TestCase):
    def check_offline_page(self, admin):
        source = Path(admin.PYDIR) / "fixture.py"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.touch()
        cfg = {"sites": [{"key": "fixture", "api": "./py/fixture.py"}]}
        line = {"name": "fixture", "episodes": [{"url": "episode"}]}
        replies = [
            {"ok": True, "list": [{"vod_id": "1"}]},
            {"ok": True, "vod": {"lines": [line]}},
            {"ok": True, "url": PAGE},
        ]
        with patch.object(admin, "load_cfg", return_value=cfg), \
                patch.object(admin, "_pj", side_effect=replies) as player, \
                patch.object(admin, "Request", wraps=admin.Request) as build_request:
            row = admin._parsecheck_one("fixture")
            build_request.assert_not_called()
        self.assertEqual([c.args[0].rsplit("/", 1)[-1] for c in player.call_args_list],
                         ["home", "detail", "play"])
        self.assertEqual(row["status"], "weak")
        evidence = admin._parsecheck_evidence(row)
        self.assertEqual(evidence["level"], "environment_unavailable")
        self.assertIs(evidence["playbackVerified"], False)
        text = json.dumps(row, ensure_ascii=False).lower()
        for marker in (PAGE, "private-path", "fixture_token", "private-query", "private-fragment",
                       "unknown url type", "invalid url", "invalid_url"):
            self.assertNotIn(marker, text)

    def test_phone_and_tv_default_to_no_optional_services(self):
        for tv, edition in (("0", "mobile"), ("1", "tv")):
            with self.subTest(edition=edition), isolated_admin(TVBOX_INPROC="1", TVBOX_ANDROID_TV=tv) as admin:
                self.assertEqual(admin.update_runtime()["androidEdition"], edition)
                self.assertEqual(admin.PARSE_BRIDGE, "")
                self.assertEqual(admin.BROWSER_PROBE, "")
                status = admin.browser_probe_status()
                self.assertIs(status["parseBridgeConfigured"], False)
                self.assertIs(status["configured"], False)
                self.assertIs(status["available"], False)
                self.check_offline_page(admin)

    def test_android_runtime_without_boot_environment(self):
        with patch.object(sys, "getandroidapilevel", create=True, return_value=31), isolated_admin() as admin:
            self.assertEqual(admin.PARSE_BRIDGE, "")
            self.assertEqual(admin.BROWSER_PROBE, "")

    def test_explicit_empty_services_skip_request_construction(self):
        for value in ("", "  "):
            with self.subTest(value=value), isolated_admin(
                    TVBOX_INPROC="1", PARSE_BRIDGE=value, BROWSER_PROBE=value) as admin:
                self.check_offline_page(admin)

    def test_android_respects_independent_overrides(self):
        bridge, probe = "https://bridge.invalid", "https://probe.invalid"
        for env in ({"PARSE_BRIDGE": bridge}, {"BROWSER_PROBE": probe},
                    {"PARSE_BRIDGE": bridge, "BROWSER_PROBE": probe}):
            with self.subTest(env=env), isolated_admin(TVBOX_INPROC="1", **env) as admin:
                self.assertEqual(admin.PARSE_BRIDGE, env.get("PARSE_BRIDGE", ""))
                self.assertEqual(admin.BROWSER_PROBE, env.get("BROWSER_PROBE", ""))
                if not admin.BROWSER_PROBE:
                    self.assertIs(admin.browser_probe_status()["parseBridgeConfigured"], True)

    def test_desktop_and_docker_keep_default_endpoints(self):
        for env, kind in (({"TVBOX_DESKTOP": "1"}, "desktop-"), ({}, "docker")):
            with self.subTest(kind=kind), isolated_admin(**env) as admin, \
                    patch.object(admin, "_is_docker_env", return_value=kind == "docker"):
                self.assertTrue(admin.update_runtime()["kind"].startswith(kind))
                self.assertEqual(admin.PARSE_BRIDGE, "http://172.17.0.1:18092")
                self.assertEqual(admin.BROWSER_PROBE, "http://172.17.0.1:18093")


if __name__ == "__main__":
    unittest.main()

"""Offline tests for the GET /api/parsecheck evidence projection."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cms_search_gate import load_admin  # noqa: E402


class ParsecheckEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.mod = load_admin(tmp.name)
        self.history = Path(tmp.name) / "parsecheck.json"
        self.mod.PARSECHECK_FILE = str(self.history)

    def check(self, row, level, reason):
        self.assertEqual(self.mod._parsecheck_evidence(row), {
            "level": level, "reason": reason, "playbackVerified": False,
        })

    def test_media_is_not_playback(self):
        media = "https://cdn.example/video.m3u8?token=SECRET"
        browser = {"ok": True, "media": [media], "video": {"found": True, "current_time": 3}}
        rows = {"bridge": {"status": "bridged", "media": media},
                "browser": {"status": "browser", "media": media, "browser": browser}}
        self.mod.PARSECHECK["results"] = rows
        results = self.mod.load_parsecheck()["results"]
        for key, original in rows.items():
            evidence = results[key].pop("evidence")
            self.assertEqual(evidence, {"level": "media_found", "reason": key + "_media",
                                        "playbackVerified": False})
            self.assertEqual(results[key], original)
            self.assertNotIn("evidence", original)

    def test_status_or_video_alone_is_not_media(self):
        for row in ({"status": "bridged", "media": "  "},
                    {"status": "browser", "media": "x", "browser": {"ok": False, "media": ["x"]}},
                    {"status": "browser", "media": "x", "browser": {"ok": True, "media": []}},
                    {"status": "weak", "play_url": "page", "browser": {"video": {"found": True}}}):
            with self.subTest(row=row):
                self.check(row, "inconclusive", "no_media")

    def test_probe_absence_is_recorded_only_for_current_run(self):
        row = {"status": "weak"}
        with patch.object(self.mod, "browser_probe_status", return_value={"available": False}), \
                patch.object(self.mod, "_browser_sniff") as sniff:
            self.mod._parsecheck_browser_fallback(row, "https://example.org/play")
            sniff.assert_not_called()
        self.assertEqual(row, {"status": "weak", "probe_error_code": "PROBE_UNAVAILABLE"})
        before = json.dumps({"results": {"current": row, "legacy": {"status": "weak"}}})
        self.history.write_text(before, encoding="utf-8")
        with patch.object(self.mod, "browser_probe_status") as health:
            results = self.mod.load_parsecheck()["results"]
            health.assert_not_called()
        self.assertEqual(results["current"]["evidence"]["level"], "environment_unavailable")
        self.assertEqual(results["legacy"]["evidence"]["level"], "inconclusive")
        self.assertEqual(self.history.read_text(encoding="utf-8"), before)

    def test_errors_override_stale_candidates_and_unverified_selftests(self):
        media = "https://media.invalid/file.mp4"
        for code, level, reason in (("NAVIGATION_TIMEOUT", "inconclusive", "timeout"),
                                    ("PROBE_UNAVAILABLE", "environment_unavailable", "probe_unavailable")):
            self.check({"status": "browser", "media": media, "browser": {"ok": True, "error_code": code,
                        "media": [media]}}, level, reason)
        for value in ("[url]", "not media", "offlineCheck", "javascript:void(0)"):
            self.check({"status": "bridged", "media": value}, "inconclusive", "no_media")
        self.check({"status": "weak", "diagnostic": {"state": "passed"}, "playbackVerified": True,
                    "video": {"found": True, "current_time": 4}}, "inconclusive", "no_media")

    def test_only_confirmed_client_playback_contributes_to_health(self):
        m = self.mod
        handler = object.__new__(m.Handler)
        handler.client_address = ("127.0.0.1", 40000)
        handler.send_json = lambda data, code=200: data
        body = {"sourceKey": "fixture", "url": "https://local.invalid/test.mp4?token=SECRET", "port": 9981}
        passed = {"verdict": "passed", "ok": True, "seenStates": [6, 3], "media": {"state": 3, "position": 50}}
        with patch.object(m, "load_cfg", return_value={"sites": [{"key": "fixture"}]}), \
                patch.object(m.player_clients, "probe", return_value=True), patch.object(m, "save_cfg") as save, \
                patch.object(m.player_clients, "test_playback") as play, patch.object(m, "health_record") as record:
            for row in (dict(passed, ok="true"), dict(passed, media={"state": 3, "position": 0}),
                        dict(passed, playbackVerified=False), {"verdict": "media_found", "ok": True},
                        {"verdict": "unavailable", "ok": False}, {"verdict": "error", "ok": False},
                        {"verdict": "timeout", "ok": False, "message": "SECRET"}):
                play.return_value = row
                answer = handler.api_player_clients("test", body)
                self.assertFalse(answer.get("evidence", {}).get("ok"))
                record.assert_not_called()
            stored = m.validation_evidence.load(m.ROOT)["items"]["fixture"]
            self.assertEqual(stored["verdict"], "timeout")
            self.assertNotIn("SECRET", json.dumps(stored))
            play.return_value = passed
            self.assertIs(handler.api_player_clients("test", body)["evidence"]["ok"], True)
            record.assert_called_once()
            self.assertEqual(record.call_args.args, ("fixture", "play", True))
            save.assert_not_called()

    def test_legacy_success_flag_alone_never_becomes_confirmed_playback(self):
        for patch_data in ({"ok": "true"}, {"stateSeq": [6]}, {"positionMs": True},
                           {"verdict": "timeout"}, {"playbackVerified": False}):
            legacy = dict({"verdict": "passed", "ok": True, "stateSeq": [3], "positionMs": 10}, **patch_data)
            visible = self.mod.validation_evidence.public_for(legacy)
            self.assertIs(visible["ok"], False)
            self.assertNotEqual(visible["verdict"], "passed")

    def test_fixed_reason_codes(self):
        for code in ("PROBE_UNAVAILABLE", "BROWSER_UNAVAILABLE"):
            self.check({"status": "weak", "browser": {"error_code": code}},
                       "environment_unavailable", code.lower())
        for code, reason in (("BUSY", "busy"), ("URL_BLOCKED", "url_blocked"),
                             ("NAVIGATION_TIMEOUT", "timeout"), ("NO_MEDIA", "no_media"),
                             ("INVALID_URL", "invalid_url"), ("BROWSER_ERROR", "browser_error"),
                             ("https://example.org/?token=SECRET", "no_media")):
            self.check({"status": "weak", "browser": {"error_code": code}}, "inconclusive", reason)
        self.check({"status": "skip"}, "unsupported", "unsupported_source")
        self.check({"status": "fail"}, "failed", "check_failed")

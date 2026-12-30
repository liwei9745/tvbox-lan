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

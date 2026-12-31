"""Synthetic parse-check snapshots only; no Android device or network required."""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from test_cms_search_gate import load_admin


SECRET = "https://fixture.invalid/private/SECRET?token=SECRET"


class AndroidParsePrivacyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.dict(os.environ, TVBOX_INPROC="1", TVBOX_ANDROID_TV="1"):
            self.m = load_admin(tmp.name)
        self.file = Path(tmp.name) / "history.json"
        self.m.PARSECHECK_FILE = str(self.file)
        self.rows = {
            "source": {"status": "browser", "step": "browser", "play_url": SECRET,
                       "media": SECRET, "parse": {"headers": {"Cookie": "SECRET"}},
                       "browser": {"media": [SECRET], "best_redacted": SECRET, "ok": True,
                                   "video": {"error": SECRET}, "elapsed_ms": 127, "error_code": "OK"}},
            "bridge": {"status": "bridged", "step": "play", "media": SECRET},
            "missing": {"status": "weak", "probe_error_code": "PROBE_UNAVAILABLE", "error": SECRET},
            "timeout": {"status": "weak", "error": SECRET, "browser": {"error_code": "NAVIGATION_TIMEOUT"}},
            "empty": {"status": "browser", "browser": {"ok": True, "media": []},
                      "media": SECRET, "evidence": {"level": "media_found", "playbackVerified": True}},
            "unknown": {"status": SECRET, "step": SECRET, "probe_error_code": SECRET},
            SECRET: {"status": "fail", "error": "Cookie: SECRET"},
        }
        self.m.PARSECHECK.update(results=self.rows, keys=list(self.rows), error=SECRET,
                                 events=[{"kind": "result", "key": "source", "name": SECRET,
                                          "ts": 123, "status": "browser", "step": "browser",
                                          "error": SECRET, "headers": {"Cookie": "SECRET"}},
                                         {"kind": "done", "message": SECRET, "ts": 456}])

    def assert_private(self, value):
        if "SECRET" in json.dumps(value) or "fixture.invalid" in json.dumps(value):
            self.fail("Unredacted URL, token or arbitrary text in Android result")
        self.assertNotIn("play_url", value["results"]["source"])
        self.assertNotIn("parse", value["results"]["source"])
        self.assertEqual(value["events"][0]["key"], "source")
        self.assertEqual(value["events"][0]["kind"], "result")
        self.assertEqual(set(value["keys"]), set(value["results"]))

    def assert_evidence(self, value):
        self.assert_private(value)
        for key, reason in (("source", "browser_media"), ("bridge", "bridge_media"),
                            ("missing", "probe_unavailable"), ("timeout", "timeout"), ("empty", "no_media")):
            evidence = value["results"][key]["evidence"]
            self.assertEqual(evidence["reason"], reason)
            self.assertIs(evidence["playbackVerified"], False)

    def test_current_memory_then_new_disk_snapshot(self):
        self.assert_evidence(self.m.load_parsecheck())
        self.m.save_parsecheck()
        disk = json.loads(self.file.read_text(encoding="utf-8"))
        self.assert_private(disk)
        self.assertNotIn("evidence", disk["results"]["source"])
        self.assert_evidence(self.m.load_parsecheck())
        self.assertEqual(self.rows["source"]["play_url"], SECRET)

    def test_legacy_read_does_not_rewrite_history(self):
        original = json.dumps(dict(self.m.PARSECHECK, extra=SECRET, events=self.m.PARSECHECK["events"] + [None]))
        self.file.write_text(original, encoding="utf-8")
        self.assert_evidence(self.m.load_parsecheck())
        self.assertEqual(self.file.read_text(encoding="utf-8"), original)

    def test_worker_exception_text_is_not_retained(self):
        with patch.object(self.m, "load_cfg", side_effect=ValueError(SECRET)):
            result = self.m._parsecheck_one("local")
        self.assertEqual(result["status"], "fail")
        self.assertNotIn("SECRET", json.dumps(result))

    def test_configured_service_paths_keep_evidence_but_not_urls(self):
        m = self.m
        replies = [{"ok": True, "list": [{"vod_id": "one"}]},
                   {"ok": True, "vod": {"lines": [{"episodes": [{"url": "one"}]}]}},
                   {"url": SECRET}]
        bridge, probe = "https://bridge.invalid", "https://probe.invalid"
        for use_bridge, use_probe, hit, reason, paths in (
            (True, False, True, "bridge_media", ["bridge.invalid/parse"]),
            (False, True, False, "browser_media", ["probe.invalid/health", "probe.invalid/sniff"]),
            (True, True, True, "bridge_media", ["bridge.invalid/parse"]),
            (True, True, False, "browser_media", ["bridge.invalid/parse", "probe.invalid/health", "probe.invalid/sniff"]),
        ):
            requests = []

            def respond(req, **kwargs):
                u = urlsplit(req.full_url)
                requests.append(u.netloc + u.path)
                payload = {
                    "/parse": {"media": SECRET if hit else "", "headers": {"Cookie": "SECRET"}},
                    "/health": {"service": "tvbox-browser-probe", "ok": True, "playwright": True},
                    "/sniff": {"ok": True, "media": [{"url": SECRET}], "title": SECRET},
                }[u.path]
                return io.BytesIO(json.dumps(payload).encode())

            with self.subTest(paths=paths), patch.object(m, "PARSE_BRIDGE", bridge if use_bridge else ""), \
                    patch.object(m, "BROWSER_PROBE", probe if use_probe else ""), \
                    patch.object(m, "load_cfg", return_value={"sites": [{"key": "one"}]}), \
                    patch.object(m, "_parsecheck_support_reason", return_value=""), \
                    patch.object(m, "_pj", side_effect=replies), patch.object(m, "urlopen", side_effect=respond):
                row = m._parsecheck_one("one")
                self.assertEqual(requests, paths)
                self.assertNotIn("SECRET", json.dumps(row))
                self.assertEqual(m._parsecheck_evidence(row),
                                 {"level": "media_found", "reason": reason, "playbackVerified": False})

    def test_timeout_or_unavailable_player_is_not_a_failed_source(self):
        m = self.m
        for exc, reason in ((TimeoutError(SECRET), "timeout"), (ConnectionRefusedError(SECRET), "probe_unavailable")):
            with patch.object(m, "load_cfg", return_value={"sites": [{"key": "one"}]}), \
                    patch.object(m, "_parsecheck_support_reason", return_value=""), \
                    patch.object(m, "_pj", side_effect=exc), patch.object(m, "health_record") as record, \
                    patch.object(m, "save_cfg") as save:
                row = m._parsecheck_one("one")
                self.assertEqual(row["status"], "weak")
                self.assertEqual(m._parsecheck_evidence(row)["reason"], reason)
                self.assertNotIn("SECRET", json.dumps(row))
                record.assert_not_called()
                save.assert_not_called()

    def test_probe_cannot_turn_failure_into_discovery_with_truthy_or_conflicting_fields(self):
        m = self.m
        for ok, code in (("true", "OK"), (True, "NAVIGATION_TIMEOUT"), (True, "BROWSER_UNAVAILABLE")):
            payload = {"ok": ok, "error_code": code, "media": [{"url": SECRET}]}
            with patch.object(m, "BROWSER_PROBE", "https://probe.invalid"), \
                    patch.object(m, "browser_probe_status", return_value={"available": True}), \
                    patch.object(m, "urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
                row = m._parsecheck_browser_fallback({"status": "weak"}, SECRET)
                self.assertEqual(row["status"], "weak")
                safe = m._android_parse_row(row)
                self.assertNotIn("SECRET", json.dumps(safe))
                self.assertNotEqual(m._parsecheck_evidence(safe)["level"], "media_found")

    def test_about_skips_unconfigured_bridge(self):
        with patch.object(self.m, "PARSE_BRIDGE", ""), patch.object(self.m, "Request") as request, \
                patch.object(self.m, "urlopen") as send, patch.object(self.m, "load_cfg", return_value={"sites": []}), \
                patch.object(self.m, "published_cfg", return_value={}):
            handler = Mock()
            handler.client_base.return_value = handler.admin_base.return_value = "https://fixture.invalid"
            info = self.m.about_info(handler)
        request.assert_not_called()
        send.assert_not_called()
        self.assertEqual(info["services"]["parse_bridge"], "disabled")


if __name__ == "__main__":
    unittest.main()

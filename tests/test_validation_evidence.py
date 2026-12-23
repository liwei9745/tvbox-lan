"""Tests for persistent source playback evidence."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
import validation_evidence


class ValidationEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def test_record_playback_stores_only_hashed_url_and_evidence(self):
        url = "https://example.com/video.m3u8?token=secret"
        res = {"ok": True, "verdict": "passed", "elapsedMs": 4832, "seenStates": [1, 6, 3],
               "media": {"state": 3, "position": 141752, "duration": 600000}, "message": "ok"}
        it = validation_evidence.record_playback(self.root, "cms_x", res, url, 9981, now=123456)
        self.assertEqual(it["verdict"], "passed"); self.assertEqual(it["checkedAt"], 123456)
        self.assertEqual(it["positionMs"], 141752); self.assertEqual(it["stateSeq"], [1, 6, 3])
        saved = validation_evidence.load(self.root)["items"]["cms_x"]
        self.assertNotIn("https://example.com", str(saved)); self.assertNotIn("secret", str(saved))
        self.assertTrue(saved["urlHash"]); self.assertEqual(saved["host"], "example.com")
        self.assertTrue(validation_evidence.public_for(saved)["ok"])

    def test_busy_invalid_attempt_not_recorded_and_failed_recorded(self):
        busy = {"ok": False, "verdict": "busy", "message": "client is playing"}
        self.assertIsNone(validation_evidence.record_playback(self.root, "k1", busy, "https://x/y", 1))
        self.assertEqual(validation_evidence.load(self.root)["items"], {})
        bad = {"ok": False, "verdict": "timeout", "elapsedMs": 15000, "seenStates": [1], "media": {}}
        it = validation_evidence.record_playback(self.root, "k1", bad, "https://x/y", 1)
        self.assertFalse(it["ok"]); self.assertEqual(it["verdict"], "timeout")
        self.assertEqual(validation_evidence.load(self.root)["items"]["k1"]["verdict"], "timeout")

    def test_corrupt_store_is_ignored(self):
        import os
        os.makedirs(os.path.join(self.root, "data"), exist_ok=True)
        with open(os.path.join(self.root, "data", "validation_evidence.json"), "w") as f: f.write("not json")
        self.assertEqual(validation_evidence.load(self.root)["items"], {})

if __name__ == "__main__": unittest.main()

"""P0 integration: source candidate -> local FongMi test -> persisted evidence -> health summary."""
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


def load_admin(tmp):
    spec = importlib.util.spec_from_file_location("source_evidence_api_fixture", ROOT / "admin" / "admin.py")
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=tmp):
        spec.loader.exec_module(mod)
    return mod


class SourceEvidenceApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.mod.ensure_dirs()
        cfg = self.mod.load_cfg()
        cfg["sites"] = [{"key":"cms_a","name":"A","api":"http://example.com/api.php","type":1}]
        self.mod.save_cfg(cfg, "test")
        os.makedirs(os.path.dirname(self.mod.ENGINE_FILE), exist_ok=True)
        with open(self.mod.ENGINE_FILE, "w", encoding="utf-8") as f:
            json.dump({"ts":1,"results":[{"key":"cms_a","engine_ok":True,"media_ok":True,"direct":"https://example.com/v.mp4","plays":2}]}, f)
        self.h = object.__new__(self.mod.Handler)
        self.h.send_json = lambda body, code=200: (code, body)
        self.h.client_address = ("127.0.0.1", 40000)

    def test_source_context_returns_existing_candidate_and_uid(self):
        with patch.object(self.mod.player_clients, "scan", return_value=[{"port":9981,"uid":10114,"modeName":"TV"}]) :
            code, data = self.h.api_player_clients("source_context", {"key":"cms_a"})
        self.assertEqual(code, 200); self.assertTrue(data["ok"])
        self.assertEqual(data["url"], "https://example.com/v.mp4")
        self.assertEqual(data["clients"][0]["uid"], 10114)
        code, data = self.h.api_player_clients("source_context", {"key":"missing"})
        self.assertEqual(code, 404)

    def test_test_source_key_persists_evidence_into_health(self):
        got = {"ok":True,"verdict":"passed","elapsedMs":1234,"seenStates":[1,6,3],
               "media":{"state":3,"position":4200,"duration":60000},"message":"ok"}
        with patch.object(self.mod.player_clients, "probe", return_value={"port":9981}), \
             patch.object(self.mod.player_clients, "test_playback", return_value=got) as tp:
            code, data = self.h.api_player_clients("test", {"port":9981,"url":"https://example.com/v.mp4",
                "sourceKey":"cms_a","timeout":15,"handoffDelayMs":1500})
        self.assertEqual(code, 200); self.assertEqual(data["sourceKey"], "cms_a")
        self.assertEqual(data["evidence"]["verdict"], "passed")
        self.assertEqual(tp.call_args.kwargs["start_delay"], 1.5)
        hs = self.mod.health_summary()
        item = next(x for x in hs["items"] if x["key"] == "cms_a")
        self.assertTrue(item["playbackOk"]); self.assertEqual(item["playback"]["positionMs"], 4200)
        self.assertEqual(item["playback"]["stateSeq"], [1,6,3]); self.assertIn("stateSeq", item["playback"])
        self.assertGreaterEqual(hs["playback_ok_count"], 1)

    def test_busy_attempt_not_persisted(self):
        got = {"ok":False,"verdict":"busy","message":"client busy"}
        with patch.object(self.mod.player_clients, "probe", return_value={"port":9981}), \
             patch.object(self.mod.player_clients, "test_playback", return_value=got):
            code, data = self.h.api_player_clients("test", {"port":9981,"url":"https://example.com/v.mp4",
                "sourceKey":"cms_a"})
        self.assertEqual(code, 200); self.assertFalse(data["ok"])
        self.assertNotIn("cms_a", self.mod.validation_evidence.load(self.mod.ROOT)["items"])

    def test_local_playback_capability_on_android_only(self):
        with patch.object(self.mod.runtime_checks, "detect", return_value={"httpProbe":True}):
            self.assertTrue(self.mod.detection_capabilities({"kind":"android"})["localPlaybackTest"])
            self.assertFalse(self.mod.detection_capabilities({"kind":"server-windows"})["localPlaybackTest"])

if __name__ == "__main__": unittest.main()
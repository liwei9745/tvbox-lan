"""P0-1 health metrics: recording, CMS/L5 wiring, API exposure and library sort."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import CmsMock, load_admin  # noqa: E402


class HealthMetricsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.mod.ensure_dirs()

    def _write_health(self, items):
        os.makedirs(os.path.dirname(self.mod.HEALTH_FILE), exist_ok=True)
        with open(self.mod.HEALTH_FILE, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f)

    def _health(self):
        return self.mod.load_health().get("items") or {}

    def _cfg(self, keys):
        cfg = self.mod.load_cfg()
        cfg["sites"] = [{"key": k, "name": k.upper(), "api": "http://example.com/api.php", "type": 1} for k in keys]
        self.mod.save_cfg(cfg, "test")

    def test_health_update_backfills_legacy_into_play_dimension(self):
        self._write_health({"k": {"ok": 3, "fail": 1, "last_ok": 100, "last_fail": 50}})
        self.mod.health_update("k", False)
        it = self._health()["k"]
        self.assertEqual(it["ok"], 3)
        self.assertEqual(it["fail"], 2)
        self.assertEqual(it["dims"]["play"]["ok"], 3)
        self.assertEqual(it["dims"]["play"]["fail"], 2)
        self.assertEqual(it["dims"]["play"]["last_ok"], 100)
        self.assertGreater(it["dims"]["play"]["last_fail"], 50)

    def test_health_record_many_writes_search_and_detail(self):
        self.mod.health_record_many("k", [
            {"dim": "search", "ok": True, "latency_ms": 123, "count": 7, "ts": 1000},
            {"dim": "detail", "ok": False, "latency_ms": 456, "ts": 1001},
        ])
        it = self._health()["k"]
        self.assertEqual(it["dims"]["search"]["ok"], 1)
        self.assertEqual(it["dims"]["search"]["last_ms"], 123)
        self.assertEqual(it["dims"]["search"]["last_count"], 7)
        self.assertEqual(it["dims"]["detail"]["fail"], 1)
        self.assertEqual(it["dims"]["detail"]["last_ms"], 456)
        self.assertEqual(it["ok"], 0)
        self.assertEqual(it["fail"], 0)

    def test_record_cms_health_mapping(self):
        self.mod._record_cms_health("k", {
            "search_checked": True, "search_state": "ok", "search_ms": 321, "search_items": 5,
            "detail_checked": True, "detail_ok": True, "detail_ms": 222, "detail_transient": False,
        })
        it = self._health()["k"]
        self.assertEqual(it["dims"]["search"]["ok"], 1)
        self.assertEqual(it["dims"]["search"]["last_ms"], 321)
        self.assertEqual(it["dims"]["search"]["last_count"], 5)
        self.assertEqual(it["dims"]["detail"]["ok"], 1)
        self.mod._record_cms_health("k", {
            "search_checked": True, "search_state": "polluting", "search_ms": 10, "search_items": 1,
            "detail_checked": True, "detail_ok": False, "detail_ms": 20, "detail_transient": False,
        })
        it = self._health()["k"]
        self.assertEqual(it["dims"]["search"]["fail"], 1)
        self.assertEqual(it["dims"]["detail"]["fail"], 1)
        self.mod._record_cms_health("k", {
            "search_checked": True, "search_state": "unknown", "search_ms": 30,
            "detail_checked": True, "detail_ok": False, "detail_ms": 40, "detail_transient": True,
        })
        it = self._health()["k"]
        self.assertEqual(it["dims"]["search"]["ok"], 1)
        self.assertEqual(it["dims"]["search"]["fail"], 1)
        self.assertEqual(it["dims"]["detail"]["fail"], 1)
        self.mod._record_cms_health("k", {
            "detail_checked": True, "detail_ok": True, "detail_ms": 50, "detail_transient": True,
        })
        it = self._health()["k"]
        self.assertEqual(it["dims"]["detail"]["ok"], 2)

    def test_cms_probe_emits_timing_and_detail_fields(self):
        m = CmsMock("good"); self.addCleanup(m.close)
        r = self.mod.cms_probe(m.api, timeout=1.0)
        self.assertEqual(r["search_state"], "ok")
        self.assertTrue(r["search_checked"])
        self.assertGreaterEqual(r["search_ms"], 0)
        self.assertTrue(r["detail_checked"])
        self.assertTrue(r["detail_ok"])
        self.assertGreaterEqual(r["detail_ms"], 0)
        self.assertIn("detail_transient", r)

    def test_cms_scan_wires_dimensions(self):
        self._cfg(["cms_a"])
        res = {"engine_ok": True, "media_ok": True, "error": "", "net": False,
               "transient": False, "search_state": "ok", "search_checked": True,
               "search_items": 3, "pollution_items": 0, "search_ms": 11,
               "detail_checked": True, "detail_ok": True, "detail_ms": 22,
               "detail_transient": False, "plays": 2, "direct": "http://example.com/v.mp4"}
        with patch.object(self.mod, "cms_probe", return_value=dict(res)):
            self.assertTrue(self.mod.start_cms_scan())
            for _ in range(200):
                if not self.mod.ENGSCAN.get("running"):
                    break
                time.sleep(0.02)
        it = self._health()["cms_a"]
        self.assertEqual(it["dims"]["search"]["ok"], 1)
        self.assertEqual(it["dims"]["detail"]["ok"], 1)
        self.assertEqual(it["dims"]["play"]["ok"], 1)

    def test_sync_cms_scan_records_health_and_evidence(self):
        self._cfg(["cms_a"])
        res = {"engine_ok": True, "media_ok": True, "error": "", "net": False,
               "transient": False, "search_state": "ok", "search_checked": True,
               "search_items": 3, "pollution_items": 0, "search_ms": 11,
               "detail_checked": True, "detail_ok": True, "detail_ms": 22,
               "detail_transient": False, "plays": 2, "direct": "http://example.com/v.mp4",
               "media_error": "", "via_doh": True,
               "doh": {"ok": True, "reason": "list-network-failure", "ip": "203.0.113.10", "hops": 0}}
        with patch.object(self.mod, "cms_probe", return_value=dict(res)):
            r = self.mod.cms_scan()
        self.assertTrue(r["ok"])
        for k in ("search_ms", "detail_ok", "detail_checked", "detail_ms", "media_error", "via_doh", "doh"):
            self.assertIn(k, r["items"][0])
        self.assertTrue(r["items"][0]["via_doh"])
        it = self._health()["cms_a"]
        self.assertEqual(it["dims"]["search"]["ok"], 1)
        self.assertEqual(it["dims"]["detail"]["ok"], 1)
        self.assertEqual(it["dims"]["play"]["ok"], 1)
        self.assertEqual(it["ok"], 1)

    def test_load_engine_preserves_evidence_fields_for_summary(self):
        self._cfg(["cms_a"])
        os.makedirs(os.path.dirname(self.mod.ENGINE_FILE), exist_ok=True)
        rec = {"key": "cms_a", "engine_ok": True, "media_ok": False, "media_error": "HTTP_FORBIDDEN",
               "via_doh": True, "doh": {"ok": True, "reason": "list-network-failure", "ip": "203.0.113.10"},
               "search_ms": 12, "detail_ok": True, "detail_checked": True, "detail_ms": 34,
               "detail_transient": False, "via_proxy": False, "net": False}
        with open(self.mod.ENGINE_FILE, "w", encoding="utf-8") as f:
            json.dump({"ts": 1, "results": [rec]}, f)
        e = self.mod.load_engine()["items"]["cms_a"]
        self.assertEqual(e["media_error"], "HTTP_FORBIDDEN")
        self.assertTrue(e["via_doh"])
        self.assertEqual(e["doh"]["ip"], "203.0.113.10")
        self.assertEqual(e["search_ms"], 12)
        self.assertTrue(e["detail_ok"])
        self.assertEqual(e["detail_ms"], 34)
        self.assertFalse(e["net"])
        hs = self.mod.health_summary()
        item = next(x for x in hs["items"] if x["key"] == "cms_a")
        self.assertEqual(item["mediaError"], "HTTP_FORBIDDEN")
        self.assertTrue(item["viaDoh"])

    def test_health_summary_and_health_api_expose_score(self):
        self._cfg(["k1"])
        self._write_health({"k1": {"ok": 9, "fail": 1, "last_ok": 200, "last_fail": 100}})
        hs = self.mod.health_summary()
        item = next(x for x in hs["items"] if x["key"] == "k1")
        self.assertEqual(item["healthScore"], 62.4)
        self.assertEqual(item["healthStatus"], "good")
        self.assertIn("weighted_success", item["healthBreakdown"])
        self.assertGreaterEqual(hs["health_counts"]["good"], 1)
        self.assertEqual(item["status"], "untested")
        self.assertTrue(item["healthBreakdown"]["legacy_mapped"])

    def test_api_library_sort_health_puts_unknown_last(self):
        self._cfg(["a", "b", "c"])
        self._write_health({
            "a": {"ok": 10, "fail": 0, "last_ok": 200},
            "b": {"ok": 0, "fail": 2, "last_fail": 200},
        })
        r = self.mod.api_library({"sort": "health", "page": "1", "size": "24"})
        self.assertEqual([x["key"] for x in r["items"]], ["a", "b", "c"])
        by_key = {x["key"]: x for x in r["items"]}
        self.assertGreater(by_key["a"]["healthScore"], by_key["b"]["healthScore"])
        self.assertEqual(by_key["c"]["healthStatus"], "unknown")
        self.assertIn("healthBreakdown", by_key["a"])
        self.assertTrue(by_key["a"]["healthBreakdown"]["legacy_mapped"])

    def test_l5_playback_evidence_writes_play_dimension(self):
        self._cfg(["cms_a"])
        got = {"ok": True, "verdict": "passed", "elapsedMs": 1234, "seenStates": [1, 6, 3],
               "media": {"state": 3, "position": 4200, "duration": 60000}, "message": "ok"}
        h = object.__new__(self.mod.Handler)
        h.send_json = lambda body, code=200: (code, body)
        h.client_address = ("127.0.0.1", 40000)
        with patch.object(self.mod.player_clients, "probe", return_value={"port": 9981}), \
             patch.object(self.mod.player_clients, "test_playback", return_value=got):
            code, data = h.api_player_clients("test", {"port": 9981, "url": "https://example.com/v.mp4",
                                                      "sourceKey": "cms_a", "timeout": 15})
        self.assertEqual(code, 200)
        self.assertTrue(data["ok"])
        it = self._health()["cms_a"]
        self.assertEqual(it["dims"]["play"]["ok"], 1)
        self.assertEqual(it["dims"]["play"]["fail"], 0)
        self.assertEqual(it["ok"], 0)
        self.assertEqual(it["fail"], 0)
        self.assertGreater(it["dims"]["play"]["last_ok"], 0)

    def test_library_js_has_health_sort_and_display(self):
        js = (ROOT / "admin" / "assets" / "pages" / "library.js").read_text(encoding="utf-8")
        self.assertIn('id:"health"', js)
        self.assertIn("按健康分", js)
        self.assertIn("healthTag(it)", js)
        self.assertIn("healthDetail(it)", js)


if __name__ == "__main__":
    unittest.main()

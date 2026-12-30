"""P1-1 admin health history storage, triggers and trend API tests."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin  # noqa: E402


class HealthTrendApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.mod.ensure_dirs()
        cfg = self.mod.load_cfg()
        cfg["sites"] = [{"key": k, "name": k.upper(), "api": "http://example.com/api.php", "type": 1}
                        for k in ("k1", "k2", "k3")]
        self.mod.save_cfg(cfg, "test")
        self._write_health({"k1": {"ok": 10, "fail": 0, "last_ok": 200},
                            "k2": {"ok": 0, "fail": 3, "last_fail": 200}})

    def _write_health(self, items):
        os.makedirs(os.path.dirname(self.mod.HEALTH_FILE), exist_ok=True)
        with open(self.mod.HEALTH_FILE, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f)

    def _write_history(self, days):
        os.makedirs(os.path.dirname(self.mod.HEALTH_HISTORY_FILE), exist_ok=True)
        with open(self.mod.HEALTH_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "updated": 123, "days": days}, f)

    def test_snapshot_creates_file_privacy_and_does_not_touch_health(self):
        before = Path(self.mod.HEALTH_FILE).read_text(encoding="utf-8")
        snap = self.mod.health_history_snapshot()
        self.assertEqual(snap["date"], self.mod.health_history.today_str())
        self.assertTrue(os.path.isfile(self.mod.HEALTH_HISTORY_FILE))
        text = Path(self.mod.HEALTH_HISTORY_FILE).read_text(encoding="utf-8")
        self.assertNotIn("http", text)
        self.assertNotIn("url", text.lower())
        self.assertNotIn("'name'", text.lower())
        self.assertEqual(Path(self.mod.HEALTH_FILE).read_text(encoding="utf-8"), before)
        loaded = self.mod.load_health_history()
        day = loaded["days"][snap["date"]]
        self.assertEqual(day["summary"]["counts"], {"good": 1, "warn": 0, "bad": 1, "unknown": 1})
        self.assertEqual(day["summary"]["avg"], 4.1)
        self.assertEqual(day["total"], 3)
        self.assertEqual(set(day["items"]), {"k1", "k2", "k3"})

    def test_api_overall_and_key_from_today(self):
        r = self.mod.api_health_trend({"days": "7"})
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["days"]), 1)
        self.assertEqual(r["days"][0]["counts"]["good"], 1)
        self.assertEqual(r["days"][0]["counts"]["bad"], 1)
        self.assertEqual(r["meta"]["window_days"], 7)
        self.assertEqual(r["movers"], {"up": [], "down": []})
        k = self.mod.api_health_trend({"key": "k1", "days": "30"})
        self.assertTrue(k["ok"])
        self.assertEqual(k["key"], "k1")
        self.assertEqual(k["name"], "K1")
        self.assertEqual(k["points"][-1]["s"], 73.6)
        self.assertEqual(k["current"]["st"], "good")
        missing = self.mod.api_health_trend({"key": "nope"})
        self.assertEqual(missing["points"], [])
        self.assertIsNone(missing["current"])

    def test_review_only_projects_current_sources_and_preserves_files(self):
        end = date.fromisoformat(self.mod.health_history.today_str())
        history = {}
        for i in range(3):
            stamp = (end - timedelta(days=2-i)).isoformat()
            item = dict(s=20-10*i, st="warn", ms=1+i, so=1, sf=0, do=0, df=0, po=0, pf=i)
            history[stamp] = {"date":stamp, "items":{"k1":item, "removed":item}}
        self._write_history(history)
        paths = [Path(p) for p in (self.mod.HEALTH_HISTORY_FILE, self.mod.HEALTH_FILE, self.mod.CFG)]
        before = [p.read_bytes() for p in paths]
        with patch.object(self.mod, "save_cfg", side_effect=AssertionError("must not write sources")), \
                patch.object(self.mod, "regen_configs", side_effect=AssertionError("must not publish")):
            reviews = [self.mod.api_health_trend({"days":str(n)})["review"] for n in (7, 30, 90)]
        self.assertEqual(reviews[0], reviews[1])
        self.assertEqual(reviews[0], reviews[2])
        self.assertEqual(reviews[0]["total"], 3)
        self.assertEqual(reviews[0]["counts"]["insufficient"], 2)
        self.assertEqual([i["name"] for i in reviews[0]["items"]], ["K1"])
        self.assertEqual(reviews[0]["items"][0]["newPlayFailures"], 2)
        self.assertNotIn("http",json.dumps(reviews))
        self.assertEqual(before, [p.read_bytes() for p in paths])

    def test_unreadable_health_preserves_last_good_snapshot(self):
        self.mod.health_history_snapshot()
        saved = Path(self.mod.HEALTH_HISTORY_FILE).read_bytes()
        for broken in ("not json", '{"items":[]}', '{"items":null}', "{}"):
            with self.subTest(broken=broken):
                Path(self.mod.HEALTH_FILE).write_text(broken, encoding="utf8")
                result = self.mod.api_health_trend_snapshot()
                self.assertFalse(result["ok"])
                self.assertEqual(Path(self.mod.HEALTH_HISTORY_FILE).read_bytes(), saved)

    def test_failed_snapshot_does_not_claim_success(self):
        with patch.object(self.mod, "health_history_snapshot", return_value=None):
            result = self.mod.api_health_trend_snapshot()
        self.assertFalse(result["ok"])
        self.assertIn("未生成", result["error"])

    def test_api_clamps_days(self):
        self.assertEqual(self.mod.api_health_trend({"days": "999"})["meta"]["window_days"], 90)
        self.assertEqual(self.mod.api_health_trend({"days": "0"})["meta"]["window_days"], 7)
        self.assertEqual(self.mod.api_health_trend({"days": "abc"})["meta"]["window_days"], 30)

    def test_history_accumulates_movers_and_uses_names(self):
        today = date.fromisoformat(self.mod.health_history.today_str())
        d1, d2 = (today - timedelta(days=2)).isoformat(), (today - timedelta(days=1)).isoformat()
        self._write_history({
            d1: {"date": d1, "total": 3, "items": {
                "k1": {"s": 10, "st": "good"}, "k2": {"s": 50, "st": "good"}, "k3": {"s": 0, "st": "unknown"}}},
            d2: {"date": d2, "total": 3, "items": {
                "k1": {"s": 20, "st": "good"}, "k2": {"s": 30, "st": "warn"}, "k3": {"s": 0, "st": "unknown"}}},
        })
        r = self.mod.api_health_trend({"days": "7"})
        self.assertEqual([x["date"] for x in r["days"]], [d1, d2, today.isoformat()])
        self.assertEqual(r["movers"]["up"][0]["key"], "k1")
        self.assertEqual(r["movers"]["up"][0]["name"], "K1")
        self.assertGreater(r["movers"]["up"][0]["delta"], 50)
        self.assertEqual(r["movers"]["down"][0]["key"], "k2")
        self.assertLess(r["movers"]["down"][0]["delta"], 0)
        k = self.mod.api_health_trend({"key": "k2"})
        self.assertEqual([p["s"] for p in k["points"]], [50, 30, -65.4])
        self.assertLess(k["delta"], 0)

    def test_corrupt_history_recovers_via_today_snapshot(self):
        os.makedirs(os.path.dirname(self.mod.HEALTH_HISTORY_FILE), exist_ok=True)
        with open(self.mod.HEALTH_HISTORY_FILE, "w", encoding="utf-8") as f:
            f.write("not json")
        self.assertEqual(self.mod.load_health_history()["days"], {})
        r = self.mod.api_health_trend({"days": "7"})
        self.assertEqual(len(r["days"]), 1)
        self.assertEqual(r["days"][0]["date"], self.mod.health_history.today_str())

    def test_snapshot_post_payload(self):
        r = self.mod.api_health_trend_snapshot()
        self.assertTrue(r["ok"])
        self.assertEqual(r["total"], 3)
        self.assertEqual(r["summary"]["scored"], 2)
        self.assertEqual(r["summary"]["counts"]["unknown"], 1)
        self.assertIn("date", r)

    def test_sync_cms_scan_triggers_snapshot(self):
        res = {"engine_ok": True, "media_ok": True, "error": "", "net": False, "transient": False,
               "search_state": "ok", "search_checked": True, "search_items": 3, "pollution_items": 0,
               "detail_checked": True, "detail_ok": True, "detail_transient": False, "plays": 2,
               "direct": "http://example.com/v.mp4"}
        with patch.object(self.mod, "cms_probe", return_value=dict(res)):
            out = self.mod.cms_scan()
        self.assertTrue(out["ok"])
        hist = self.mod.load_health_history()
        today = self.mod.health_history.today_str()
        self.assertIn(today, hist["days"])
        day = hist["days"][today]
        self.assertEqual(set(day["items"]), {"k1", "k2", "k3"})
        self.assertEqual(day["items"]["k1"]["pf"], 0)

    def test_trend_route_and_frontend_files_exist(self):
        src = (ROOT / "admin" / "admin.py").read_text(encoding="utf-8")
        self.assertIn('"/api/health/trend"', src)
        self.assertIn('"/api/health/trend/snapshot"', src)
        html = (ROOT / "admin" / "app.html").read_text(encoding="utf-8")
        self.assertIn('route("trends"', html)
        self.assertIn('href="#/trends"', html)
        self.assertTrue((ROOT / "admin" / "assets" / "pages" / "trends.js").is_file())
        self.assertTrue((ROOT / "admin" / "assets" / "sparkline.js").is_file())
        lib = (ROOT / "admin" / "assets" / "pages" / "library.js").read_text(encoding="utf-8")
        self.assertIn("/api/health/trend?key=", lib)
        self.assertIn("sparkline", lib)


if __name__ == "__main__":
    unittest.main()

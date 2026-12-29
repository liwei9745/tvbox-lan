"""P1-1 health history pure function tests."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
import health_history  # noqa: E402


def legacy(ok=0, fail=0, last_ok=0, last_fail=0):
    return {"ok": ok, "fail": fail, "last_ok": last_ok, "last_fail": last_fail}


def dims_item():
    return {"dims": {
        "search": {"ok": 4, "fail": 1, "last_ok": 100, "last_fail": 90, "last_ms": 1200, "last_count": 12},
        "detail": {"ok": 3, "fail": 0, "last_ok": 101, "last_fail": 0, "last_ms": 900},
        "play": {"ok": 2, "fail": 1, "last_ok": 1000, "last_fail": 900},
    }}


class HealthHistoryTests(unittest.TestCase):
    def test_compact_item_matches_score_and_has_no_url(self):
        c = health_history.compact_item(dims_item())
        self.assertEqual(c["s"], 58.6)
        self.assertEqual(c["st"], "good")
        self.assertEqual(c["so"], 4); self.assertEqual(c["sf"], 1)
        self.assertEqual(c["do"], 3); self.assertEqual(c["df"], 0)
        self.assertEqual(c["po"], 2); self.assertEqual(c["pf"], 1)
        self.assertEqual(c["ms"], 11)
        self.assertNotIn("url", json.dumps(c))

    def test_snapshot_counts_avg_and_privacy(self):
        snap = health_history.snapshot_from_health(
            {"k1": legacy(10, 0, last_ok=200), "k2": legacy(0, 3, last_fail=200)},
            ["k1", "k2", "k3", "k3", ""], date_str="2026-12-29", now=1000)
        self.assertEqual(snap["date"], "2026-12-29")
        self.assertEqual(snap["total"], 3)
        self.assertEqual(snap["ts"], 1000)
        s = snap["summary"]
        self.assertEqual(s["counts"], {"good": 1, "warn": 0, "bad": 1, "unknown": 1})
        self.assertEqual(s["scored"], 2)
        self.assertEqual(s["avg"], 4.1)
        self.assertEqual(s["total"], 3)
        text = json.dumps(snap, ensure_ascii=False)
        self.assertNotIn("http", text)
        self.assertNotIn("url", text.lower())
        self.assertEqual(snap["items"]["k3"]["st"], "unknown")

    def test_snapshot_search_play_rates(self):
        snap = health_history.snapshot_from_health({"k": dims_item()}, ["k"], date_str="2026-12-29", now=1)
        s = snap["summary"]
        self.assertEqual(s["search_ok"], 4); self.assertEqual(s["search_fail"], 1)
        self.assertEqual(s["search_rate"], 80.0)
        self.assertEqual(s["play_ok"], 2); self.assertEqual(s["play_fail"], 1)
        self.assertEqual(s["play_rate"], 66.7)
        self.assertEqual(s["avg"], 58.6)

    def test_upsert_retention_overwrite_and_no_mutation(self):
        base = {"version": 1, "updated": 1, "days": {
            "2026-11-29": {"date": "2026-11-29", "items": {}, "summary": {}},
            "2026-12-01": {"date": "2026-12-01", "items": {}, "summary": {}},
        }}
        snap = health_history.snapshot_from_health({}, ["k"], date_str="2026-12-29", now=2000)
        new = health_history.upsert_day(base, snap, retention_days=30)
        self.assertNotIn("2026-11-29", new["days"])
        self.assertIn("2026-12-01", new["days"])
        self.assertIn("2026-12-29", new["days"])
        self.assertIn("2026-12-01", base["days"])  # original untouched
        snap2 = health_history.snapshot_from_health({"k": legacy(2, 0, last_ok=10)}, ["k"], date_str="2026-12-29", now=3000)
        newer = health_history.upsert_day(new, snap2, retention_days=30)
        self.assertEqual(newer["updated"], 3000)
        self.assertEqual(newer["days"]["2026-12-29"]["summary"]["scored"], 1)
        self.assertEqual(newer["days"]["2026-12-29"]["summary"]["counts"]["unknown"], 0)
        self.assertEqual(health_history.upsert_day(base, {"date": "bad"}, 90), health_history.upsert_day(base, None, 90))

    def _history(self):
        return {"version": 1, "updated": 999, "days": {
            "2026-12-27": {"date": "2026-12-27", "total": 3, "items": {
                "k1": {"s": 10, "st": "good"}, "k2": {"s": 50, "st": "good"}, "k3": {"s": 0, "st": "unknown"}}},
            "2026-12-28": {"date": "2026-12-28", "total": 3, "items": {
                "k1": {"s": 20, "st": "good"}, "k2": {"s": 30, "st": "warn"}, "k3": {"s": 0, "st": "unknown"}}},
            "2026-12-29": {"date": "2026-12-29", "total": 3, "items": {
                "k1": {"s": 25, "st": "good"}, "k2": {"s": 20, "st": "warn"}, "k3": {"s": 5, "st": "bad"}}},
        }}

    def test_overall_window_summary_and_movers(self):
        hist = self._history()
        r = health_history.overall(hist, days=2, names={"k1": "A", "k2": "B"})
        self.assertEqual([d["date"] for d in r["days"]], ["2026-12-28", "2026-12-29"])
        last = r["days"][-1]
        self.assertEqual(last["counts"], {"good": 1, "warn": 1, "bad": 1, "unknown": 0})
        self.assertEqual(last["scored"], 3)
        self.assertEqual(last["avg"], 16.7)
        self.assertEqual(r["meta"]["first"], "2026-12-28")
        self.assertEqual(r["meta"]["last"], "2026-12-29")
        self.assertEqual(r["movers"]["up"][0]["key"], "k1")
        self.assertEqual(r["movers"]["up"][0]["name"], "A")
        self.assertEqual(r["movers"]["up"][0]["delta"], 5.0)
        self.assertEqual(r["movers"]["down"][0]["key"], "k2")
        self.assertEqual(r["movers"]["down"][0]["name"], "B")
        self.assertEqual(r["movers"]["down"][0]["delta"], -10.0)
        self.assertFalse(any(m["key"] == "k3" for m in r["movers"]["up"] + r["movers"]["down"]))
        r3 = health_history.overall(hist, days=3)
        self.assertEqual(r3["movers"]["up"][0]["delta"], 15.0)
        self.assertEqual(r3["movers"]["down"][0]["delta"], -30.0)
        self.assertEqual(r3["days"][0]["scored"], 2)
        self.assertEqual(r3["days"][0]["counts"]["unknown"], 1)
        r1 = health_history.overall(hist, days=1)
        self.assertEqual(len(r1["days"]), 1)
        self.assertEqual(r1["movers"], {"up": [], "down": []})

    def test_overall_empty_and_bad_input(self):
        for bad in (None, {}, {"days": []}, {"days": {"bad": {}}}, "x"):
            r = health_history.overall(bad, days=30)
            self.assertEqual(r["days"], [])
            self.assertEqual(r["movers"], {"up": [], "down": []})
            self.assertEqual(r["meta"]["available"], 0)

    def test_for_key_points_delta_and_unknown(self):
        hist = self._history()
        r = health_history.for_key(hist, "k1", days=90, name="A")
        self.assertEqual([p["s"] for p in r["points"]], [10, 20, 25])
        self.assertEqual(r["delta"], 15.0)
        self.assertEqual(r["current"]["s"], 25)
        self.assertEqual(r["name"], "A")
        r2 = health_history.for_key(hist, "k2", days=2)
        self.assertEqual([p["s"] for p in r2["points"]], [30, 20])
        self.assertEqual(r2["delta"], -10.0)
        r3 = health_history.for_key(hist, "k3", days=90)
        self.assertEqual([p["st"] for p in r3["points"]], ["unknown", "unknown", "bad"])
        self.assertEqual(r3["delta"], 0.0)
        empty = health_history.for_key(hist, "missing")
        self.assertEqual(empty["points"], [])
        self.assertIsNone(empty["current"])

    def test_days_clamped(self):
        r = health_history.overall(self._history(), days=999)
        self.assertEqual(len(r["days"]), 3)
        self.assertEqual(r["meta"]["window_days"], 90)
        self.assertEqual(len(health_history.overall(self._history(), days=0)["days"]), 1)
        self.assertEqual(len(health_history.for_key(self._history(), "k1", days=999)["points"]), 3)

    def test_today_str(self):
        self.assertRegex(health_history.today_str(1735400000), r"^\d{4}-\d{2}-\d{2}$")
        self.assertRegex(health_history.today_str(), r"^\d{4}-\d{2}-\d{2}$")


if __name__ == "__main__":
    unittest.main()

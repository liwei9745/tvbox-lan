"""P0-1 health score formula and compatibility tests."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
import health_score


def dims(search=None, detail=None, play=None):
    return {"search": search or {}, "detail": detail or {}, "play": play or {}}


class HealthScoreTests(unittest.TestCase):
    def test_unknown_without_samples(self):
        for item in ({}, None, "bad", {"dims": {"search": {"last_ms": 5000, "last_count": 12}}}):
            r = health_score.evaluate(item)
            self.assertEqual(r["status"], "unknown")
            self.assertEqual(r["score"], 0.0)
            self.assertEqual(r["breakdown"]["samples"], 0)

    def test_weighted_formula_and_breakdown(self):
        item = {"dims": dims(
            {"ok": 4, "fail": 1, "last_ok": 100, "last_fail": 90, "last_ms": 1200, "last_count": 12},
            {"ok": 3, "fail": 0, "last_ok": 101, "last_fail": 0, "last_ms": 900},
            {"ok": 2, "fail": 1, "last_ok": 1000, "last_fail": 900},
        )}
        r = health_score.evaluate(item)
        self.assertEqual(r["breakdown"]["weighted_success"], 20)
        self.assertEqual(r["breakdown"]["weighted_fail"], 6)
        self.assertEqual(r["breakdown"]["base"], 28.0)
        self.assertEqual(r["breakdown"]["search_count_bonus"], 14.4)
        self.assertEqual(r["breakdown"]["search_latency_penalty"], 1.2)
        self.assertEqual(r["breakdown"]["detail_latency_penalty"], 0.6)
        self.assertEqual(r["breakdown"]["play_recency"], 18.0)
        self.assertEqual(r["score"], 58.6)
        self.assertEqual(r["status"], "good")
        self.assertEqual(r["breakdown"]["samples"], 11)
        self.assertFalse(r["breakdown"]["legacy_mapped"])

    def test_recent_play_failure_can_downgrade(self):
        warn = health_score.evaluate({"dims": dims(play={"ok": 2, "fail": 1, "last_ok": 100, "last_fail": 200})})
        self.assertEqual(warn["breakdown"]["play_recency"], -18.0)
        self.assertEqual(warn["score"], -2.2)
        self.assertEqual(warn["status"], "warn")
        bad = health_score.evaluate({"dims": dims(play={"ok": 2, "fail": 3, "last_ok": 100, "last_fail": 200})})
        self.assertEqual(bad["status"], "bad")
        self.assertLess(bad["score"], 0)

    def test_legacy_ok_fail_maps_to_play(self):
        good = health_score.evaluate({"ok": 9, "fail": 1, "last_ok": 200, "last_fail": 100})
        self.assertEqual(good["score"], 62.4)
        self.assertEqual(good["status"], "good")
        self.assertTrue(good["breakdown"]["legacy_mapped"])
        self.assertEqual(good["breakdown"]["dims"]["play"]["ok"], 9)
        self.assertEqual(good["breakdown"]["weighted_success"], 45)
        bad = health_score.evaluate({"ok": 0, "fail": 2, "last_fail": 200})
        self.assertEqual(bad["score"], -60.9)
        self.assertEqual(bad["status"], "bad")

    def test_dims_win_over_legacy_top_level(self):
        item = {"ok": 99, "fail": 99, "dims": dims(play={"ok": 1, "fail": 0, "last_ok": 10})}
        r = health_score.evaluate(item)
        self.assertFalse(r["breakdown"]["legacy_mapped"])
        self.assertEqual(r["breakdown"]["weighted_success"], 5)
        self.assertEqual(r["breakdown"]["weighted_fail"], 0)

    def test_search_count_and_latency_caps(self):
        r = health_score.evaluate({"dims": dims(
            {"ok": 1, "fail": 0, "last_ok": 1, "last_ms": 99999, "last_count": 50},
            {"ok": 0, "fail": 0, "last_ms": 99999},
            {},
        )})
        self.assertEqual(r["breakdown"]["search_count_bonus"], 24.0)
        self.assertEqual(r["breakdown"]["search_latency_penalty"], 8.0)
        self.assertEqual(r["breakdown"]["detail_latency_penalty"], 0.0)
        self.assertEqual(r["score"], 28.0)
        self.assertEqual(r["status"], "good")

    def test_small_negative_score_is_warn_not_bad(self):
        r = health_score.evaluate({"dims": dims(search={"ok": 0, "fail": 1, "last_fail": 1})})
        self.assertEqual(r["score"], -12.0)
        self.assertEqual(r["status"], "warn")

    def test_score_only_sorts_unknown_last(self):
        self.assertIsNone(health_score.score_only({}))
        self.assertEqual(health_score.score_only({"ok": 1, "fail": 0, "last_ok": 1}), 51.3)

    def test_malformed_values_are_tolerated(self):
        item = {"ok": "x", "fail": None, "dims": {"search": {"ok": "3", "fail": "1", "last_ms": None, "last_count": "2"}}}
        r = health_score.evaluate(item)
        self.assertEqual(r["breakdown"]["weighted_success"], 3)
        self.assertEqual(r["breakdown"]["weighted_fail"], 1)
        self.assertEqual(r["breakdown"]["search_count_bonus"], 2.4)


if __name__ == "__main__":
    unittest.main()

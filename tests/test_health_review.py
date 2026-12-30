"""Three-day, read-only health review over synthetic cumulative snapshots."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
import health_history  # noqa: E402

DATES = ("2024-02-28", "2024-02-29", "2024-03-01")
AS_OF = DATES[-1]
COUNTERS = ("so", "sf", "do", "df", "po", "pf")


def series(first, second, scores=(30, 20, 10)):
    # Past successes and failures are not new evidence in either interval.
    counters = dict.fromkeys(COUNTERS, 1)
    points = []
    for score, additions in zip(scores, ({}, first, second)):
        for field, increment in additions.items():
            counters[field] += increment
        points.append({**counters, "ms": sum(counters.values()), "s": score,
                       "st": "good" if score >= 20 else "warn"})
    return points


def history(**sites):
    return {"version": 1, "days": {
        day: {"date": day, "items": {key: points[i] for key, points in sites.items()}}
        for i, day in enumerate(DATES)
    }}


class HealthReviewTests(unittest.TestCase):
    def assert_unlisted(self, hist, reason):
        result = health_history.review(hist, {"k": "K"}, as_of=AS_OF)
        self.assertEqual(result["counts"][reason], 1)
        self.assertEqual(sum(result["counts"].values()), 1)
        self.assertEqual(result["items"], [])

    def test_exact_report_uses_current_config_and_only_new_evidence(self):
        hist = history(
            play=series({"pf": 2, "sf": 1}, {"pf": 3, "df": 2}),
            drop=series({"sf": 2}, {"df": 3}, (5.5, 0, -9.5)),
            latest=series({"so": 1}, {"pf": 4}),
            quiet=series({"pf": 1}, {"do": 1}),
            removed=series({"pf": 1}, {"pf": 1}),
        )
        names = {"drop": "D", "play": "P", "latest": "L", "quiet": "Q", "new": "N"}
        before = deepcopy((hist, names))
        with patch("builtins.open", side_effect=AssertionError("unexpected file access")), \
                patch("io.open", side_effect=AssertionError("unexpected path access")):
            result = health_history.review(hist, names, as_of=AS_OF)
        self.assertEqual((hist, names), before)
        self.assertEqual(result, {
            "asOf": AS_OF, "total": 5,
            "counts": {"repeated_play_failure": 1, "declining": 1, "watch": 1,
                       "stable": 1, "insufficient": 1},
            "items": [
                {"key": "play", "name": "P", "reason": "repeated_play_failure",
                 "from": 30, "to": 10, "delta": -20, "newFailures": 8, "newPlayFailures": 5},
                {"key": "drop", "name": "D", "reason": "declining",
                 "from": 5.5, "to": -9.5, "delta": -15, "newFailures": 5, "newPlayFailures": 0},
            ],
        })

    def test_zero_counters_are_valid_but_empty_config_has_no_candidates(self):
        points = series({"pf": 1}, {"pf": 1}, (0, 0, 0))
        for point in points:
            for field in COUNTERS:
                if field != "so":
                    point[field] -= 1
            point["ms"] -= 5
        hist = history(k=points)
        result = health_history.review(hist, {"k": "K"}, as_of=AS_OF)
        self.assertEqual(result["counts"]["repeated_play_failure"], 1)
        empty = health_history.review(hist, {}, as_of=AS_OF)
        self.assertEqual(empty["total"], 0)
        self.assertEqual(sum(empty["counts"].values()), 0)
        self.assertEqual(empty["items"], [])

    def test_play_success_in_either_interval_disqualifies_repeated_failure_only(self):
        for interval in (0, 1):
            with self.subTest(interval=interval):
                additions = [{"pf": 1}, {"pf": 2}]
                additions[interval]["po"] = 1
                hist = history(k=series(*additions))
                result = health_history.review(hist, {"k": "K"}, as_of=AS_OF)
                self.assertEqual(result["items"][0]["reason"], "declining")
                self.assertEqual(result["items"][0]["newPlayFailures"], 3)
                self.assert_unlisted(history(k=series(*additions, scores=(10, 10, 10))), "watch")

    def test_decline_requires_two_strict_drops_and_two_fresh_failures(self):
        for scores in ((30, 20, 15.1), (30, 30, 10), (30, 10, 10), (30, 5, 10), (30, 35, 10)):
            with self.subTest(scores=scores):
                self.assert_unlisted(history(k=series({"sf": 1}, {"df": 1}, scores)), "watch")
        self.assert_unlisted(history(k=series({"so": 1}, {"sf": 4})), "watch")
        self.assert_unlisted(history(k=series({"df": 4}, {"po": 1})), "stable")
        self.assert_unlisted(history(k=series({"so": 1}, {"do": 1})), "stable")

    def test_calendar_window_never_bridges_missing_days_or_uses_future_evidence(self):
        hist = history(k=series({"pf": 1}, {"pf": 1}))
        days = hist["days"]
        days["2024-03-02"] = {"date": "2024-03-02", "items": {}}
        with patch.object(health_history, "today_str", return_value=AS_OF):
            result = health_history.review(hist, {"k": "K"})
        self.assertEqual(result["asOf"], AS_OF)
        self.assertEqual(result["counts"]["repeated_play_failure"], 1)
        for missing in DATES:
            with self.subTest(missing=missing):
                sparse = deepcopy(hist)
                point = sparse["days"].pop(missing)
                point["date"] = "2024-02-27"
                sparse["days"][point["date"]] = point
                self.assert_unlisted(sparse, "insufficient")
        del days[DATES[1]]["items"]["k"]
        self.assert_unlisted(hist, "insufficient")

    def test_incomplete_or_malformed_points_are_not_evidence(self):
        for index in range(3):
            for field in ("s", "st", "ms", *COUNTERS):
                with self.subTest(index=index, missing=field):
                    points = series({"pf": 1}, {"pf": 1})
                    del points[index][field]
                    self.assert_unlisted(history(k=points), "insufficient")
            for field, value in (("st", "unknown"), ("s", None), ("s", float("nan")),
                                 ("s", float("inf")), ("s", True), ("ms", 99), ("ms", 6.0 + index),
                                 ("so", True), ("df", 1.0), ("po", "1")):
                with self.subTest(index=index, field=field, value=value):
                    points = series({"pf": 1}, {"pf": 1})
                    points[index][field] = value
                    self.assert_unlisted(history(k=points), "insufficient")
        points = series({"pf": 1}, {"pf": 1})
        points[0].update(so=-1, ms=4)  # Consistent sum and increasing, yet negative.
        self.assert_unlisted(history(k=points), "insufficient")

    def test_each_interval_needs_more_samples_and_no_counter_reset(self):
        for interval in (0, 1):
            additions = [{"pf": 2}, {"pf": 2}]
            additions[interval] = {}
            self.assert_unlisted(history(k=series(*additions)), "insufficient")
            for field in COUNTERS:
                with self.subTest(interval=interval, field=field):
                    # A larger total must not mask a single counter reset.
                    additions[interval] = {"sf" if field == "pf" else "pf": 3, field: -1}
                    self.assert_unlisted(history(k=series(*additions)), "insufficient")

    def test_sort_before_limit_and_count_all_sites(self):
        sites = {f"d{i}": series({"sf": 1}, {"df": 1}, (40, 30, 20))
                 for i in reversed(range(9))}
        sites["d9"] = series({"sf": 1}, {"df": 1}, (40, 30, 0))
        for key, end in (("pz", 32), ("pb", 30), ("pa", 30)):
            sites[key] = series({"pf": 1}, {"pf": 1}, (30, 31, end))
        names = {key: str(i) for i, key in enumerate(sites)}
        result = health_history.review(history(**sites), names, as_of=AS_OF)
        self.assertEqual(result["total"], 13)
        self.assertEqual(result["counts"]["repeated_play_failure"], 3)
        self.assertEqual(result["counts"]["declining"], 10)
        self.assertEqual([row["key"] for row in result["items"]],
                         ["pa", "pb", "pz", "d9", "d0", "d1", "d2", "d3", "d4", "d5"])


if __name__ == "__main__":
    unittest.main()

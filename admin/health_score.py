"""Explainable site health score (P0-1).

Pure functions only: no I/O, no globals to mutate.  The formula is adapted from
`SiteHealthStore.Health.score()` in motao123/webtv (MIT), which weights real
playback evidence above detail and search evidence.  We keep it explainable so
the UI and the diagnostic agent can show *why* a source has a given score.

Storage shape (see admin.health_record):
  item["dims"]["search"] = {ok, fail, last_ok, last_fail, last_ms, last_count}
  item["dims"]["detail"] = {ok, fail, last_ok, last_fail, last_ms}
  item["dims"]["play"]   = {ok, fail, last_ok, last_fail}

Legacy data only has top-level ok/fail/last_ok/last_fail.  Those counters came
from availability/playback checks (engine, tvverify, cms media), so they are
mapped to the play dimension when dims.play is absent.  This makes existing
production health.json files useful without a migration.
"""

from __future__ import annotations

WEIGHTS = {"search": 1, "detail": 2, "play": 5}
SMOOTHING = 4.0
SEARCH_COUNT_BONUS_CAP = 20
SEARCH_COUNT_BONUS_PER_ITEM = 1.2
LATENCY_CAP_MS = 8000
SEARCH_LATENCY_DIVISOR = 1000.0
DETAIL_LATENCY_DIVISOR = 1500.0
PLAY_RECENCY_BONUS = 18.0
GOOD_SCORE_THRESHOLD = 20.0
BAD_SCORE_THRESHOLD = -20.0
MIN_PLAY_FAILS_FOR_BAD = 3
DIMENSIONS = ("search", "detail", "play")


def _int(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _float(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _empty_dim():
    return {"ok": 0, "fail": 0, "last_ok": 0, "last_fail": 0, "last_ms": 0, "last_count": 0}


def _read_dim(source, name):
    raw = source.get(name) if isinstance(source, dict) else None
    if not isinstance(raw, dict):
        return None
    dim = _empty_dim()
    for key in ("ok", "fail", "last_ok", "last_fail", "last_ms", "last_count"):
        if key in raw:
            dim[key] = _int(raw.get(key))
    return dim


def _dim_has_samples(dim):
    return bool(dim and ((dim.get("ok") or 0) + (dim.get("fail") or 0) > 0))


def normalize(item):
    """Return normalized dimensions plus metadata for legacy fallback."""
    item = item if isinstance(item, dict) else {}
    raw_dims = item.get("dims") if isinstance(item.get("dims"), dict) else {}
    dims = {}
    for name in DIMENSIONS:
        dims[name] = _read_dim(raw_dims, name) or _empty_dim()
    legacy = False
    if not _dim_has_samples(dims["play"]):
        ok = _int(item.get("ok"))
        fail = _int(item.get("fail"))
        if ok or fail:
            legacy = True
            dims["play"]["ok"] = max(0, ok)
            dims["play"]["fail"] = max(0, fail)
            dims["play"]["last_ok"] = _int(item.get("last_ok"))
            dims["play"]["last_fail"] = _int(item.get("last_fail"))
    return {"dims": dims, "legacy": legacy}


def _status(dims, score):
    total = sum((dims[name]["ok"] + dims[name]["fail"]) for name in DIMENSIONS)
    if total == 0:
        return "unknown"
    play = dims["play"]
    if (play["last_fail"] > play["last_ok"] and play["fail"] >= MIN_PLAY_FAILS_FOR_BAD
            and score < 0):
        return "bad"
    if score >= GOOD_SCORE_THRESHOLD or (play["last_ok"] >= play["last_fail"] and play["ok"] > 0):
        return "good"
    if score <= BAD_SCORE_THRESHOLD:
        return "bad"
    return "warn"


def evaluate(item):
    """Compute score, status and an explainable breakdown for one site.

    Returns {"score": float, "status": "good|warn|bad|unknown", "breakdown": dict}.
    """
    norm = normalize(item)
    dims = norm["dims"]
    search, detail, play = dims["search"], dims["detail"], dims["play"]
    success = sum(dims[name]["ok"] * WEIGHTS[name] for name in DIMENSIONS)
    fail = sum(dims[name]["fail"] * WEIGHTS[name] for name in DIMENSIONS)
    samples = sum(dims[name]["ok"] + dims[name]["fail"] for name in DIMENSIONS)
    if samples == 0:
        return {
            "score": 0.0,
            "status": "unknown",
            "breakdown": {
                "weighted_success": 0, "weighted_fail": 0, "base": 0.0,
                "search_count_bonus": 0.0, "search_latency_penalty": 0.0,
                "detail_latency_penalty": 0.0, "play_recency": 0.0,
                "samples": 0, "legacy_mapped": bool(norm["legacy"]),
                "dims": {name: dict(dims[name]) for name in DIMENSIONS},
            },
        }
    base = 60.0 * (success - fail) / (success + fail + SMOOTHING)
    # Latency/count signals only apply once the corresponding dimension has at
    # least one recorded outcome; otherwise a stray last_ms would penalise a site
    # that was never searched/detailed.
    search_seen = _dim_has_samples(search)
    detail_seen = _dim_has_samples(detail)
    count_bonus = (min(max(0, search["last_count"]), SEARCH_COUNT_BONUS_CAP) * SEARCH_COUNT_BONUS_PER_ITEM
                   if search_seen else 0.0)
    search_penalty = (min(max(0, search["last_ms"]), LATENCY_CAP_MS) / SEARCH_LATENCY_DIVISOR
                      if search_seen else 0.0)
    detail_penalty = (min(max(0, detail["last_ms"]), LATENCY_CAP_MS) / DETAIL_LATENCY_DIVISOR
                      if detail_seen else 0.0)
    recency = 0.0
    if play["last_ok"] > play["last_fail"]:
        recency = PLAY_RECENCY_BONUS
    elif play["last_fail"] > play["last_ok"]:
        recency = -PLAY_RECENCY_BONUS
    score = base + count_bonus - search_penalty - detail_penalty + recency
    breakdown = {
        "weighted_success": success,
        "weighted_fail": fail,
        "base": round(base, 2),
        "search_count_bonus": round(count_bonus, 2),
        "search_latency_penalty": round(search_penalty, 2),
        "detail_latency_penalty": round(detail_penalty, 2),
        "play_recency": round(recency, 2),
        "samples": samples,
        "legacy_mapped": bool(norm["legacy"]),
        "dims": {name: dict(dims[name]) for name in DIMENSIONS},
    }
    return {"score": round(score, 1), "status": _status(dims, score), "breakdown": breakdown}


def score_only(item):
    """Convenience for sorting: unknown sites sort after scored sites."""
    result = evaluate(item)
    return result["score"] if result["status"] != "unknown" else None

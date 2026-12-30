"""Daily health snapshots and trend aggregation (P1-1).

Pure functions: no file I/O.  admin.health_history_snapshot() owns persistence.
Snapshots are compact: score/status/dimension counters only — never URLs,
names, cookies or raw error text.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

import health_score

MIN_DAYS = 1
MAX_DAYS = 90
DEFAULT_RETENTION = 90
STATUSES = ("good", "warn", "bad", "unknown")


def today_str(now=None):
    if now is None:
        return datetime.now().strftime("%Y-%m-%d")
    try:
        return datetime.fromtimestamp(float(now)).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return datetime.now().strftime("%Y-%m-%d")


def _clamp_days(days):
    try:
        n = 30 if days is None or days == "" else int(days)
    except (TypeError, ValueError):
        n = 30
    return max(MIN_DAYS, min(n, MAX_DAYS))


def _int(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _rate(ok, fail):
    total = _int(ok) + _int(fail)
    return round(100.0 * _int(ok) / total, 1) if total else 0.0


def compact_item(item):
    """One site -> compact history point (no URLs/names/errors)."""
    res = health_score.evaluate(item if isinstance(item, dict) else {})
    dims = (res.get("breakdown") or {}).get("dims") or {}
    search = dims.get("search") or {}
    detail = dims.get("detail") or {}
    play = dims.get("play") or {}
    return {"s": res.get("score", 0.0), "st": res.get("status", "unknown"),
            "so": _int(search.get("ok")), "sf": _int(search.get("fail")),
            "do": _int(detail.get("ok")), "df": _int(detail.get("fail")),
            "po": _int(play.get("ok")), "pf": _int(play.get("fail")),
            "ms": _int((res.get("breakdown") or {}).get("samples"))}


def _keys(site_keys):
    out, seen = [], set()
    for k in site_keys or []:
        key = str(k or "")
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out


def snapshot_from_health(health_items, site_keys, date_str=None, now=None):
    """Build one day's compact snapshot from current health.json items."""
    health_items = health_items if isinstance(health_items, dict) else {}
    keys = _keys(site_keys)
    items = {}
    counts = {s: 0 for s in STATUSES}
    sums = {k: 0 for k in ("so", "sf", "do", "df", "po", "pf")}
    known_scores = []
    for key in keys:
        c = compact_item(health_items.get(key) or {})
        items[key] = c
        st = c.get("st") if c.get("st") in counts else "unknown"
        c["st"] = st
        counts[st] += 1
        for f in sums:
            sums[f] += c.get(f, 0)
        if st != "unknown":
            known_scores.append(float(c.get("s") or 0))
    scored = len(known_scores)
    summary = {"total": len(keys), "scored": scored,
               "avg": round(sum(known_scores) / scored, 1) if scored else 0.0,
               "counts": counts, "search_ok": sums["so"], "search_fail": sums["sf"],
               "detail_ok": sums["do"], "detail_fail": sums["df"],
               "play_ok": sums["po"], "play_fail": sums["pf"],
               "search_rate": _rate(sums["so"], sums["sf"]),
               "play_rate": _rate(sums["po"], sums["pf"])}
    return {"date": str(date_str or today_str(now)),
            "ts": int(now if now is not None else time.time()),
            "total": len(keys), "items": items, "summary": summary}


def _normalize_history(history):
    if not isinstance(history, dict):
        return {"version": 1, "updated": 0, "days": {}}
    days = history.get("days")
    if not isinstance(days, dict):
        days = {}
    days = {str(k): v for k, v in days.items() if isinstance(v, dict) and startswith_date(k)}
    return {"version": 1, "updated": _int(history.get("updated")), "days": days}


def upsert_day(history, snapshot, retention_days=DEFAULT_RETENTION):
    """Return a new history with snapshot upserted and old days pruned."""
    hist = _normalize_history(history)
    if not isinstance(snapshot, dict):
        return hist
    d = str(snapshot.get("date") or "")
    try:
        anchor = date.fromisoformat(d)
    except (TypeError, ValueError):
        return hist
    days = dict(hist["days"])
    days[d] = snapshot
    try:
        keep = max(1, int(retention_days or DEFAULT_RETENTION))
    except (TypeError, ValueError):
        keep = DEFAULT_RETENTION
    cutoff = (anchor - timedelta(days=keep - 1)).isoformat()
    days = {k: v for k, v in days.items() if startswith_date(k) and k >= cutoff}
    return {"version": 1, "updated": _int(snapshot.get("ts")) or int(time.time()),
            "days": dict(sorted(days.items()))}


def startswith_date(value):
    try:
        date.fromisoformat(str(value or ""))
        return True
    except (TypeError, ValueError):
        return False


def _summary(day):
    """Read a day's summary, tolerating old/hand-written snapshots."""
    day = day if isinstance(day, dict) else {}
    summary = day.get("summary") if isinstance(day.get("summary"), dict) else {}
    items = day.get("items") if isinstance(day.get("items"), dict) else {}
    if summary:
        counts_raw = summary.get("counts") if isinstance(summary.get("counts"), dict) else {}
        counts = {s: _int(counts_raw.get(s)) for s in STATUSES}
        total = _int(summary.get("total", day.get("total", len(items))))
        scored = _int(summary.get("scored", sum(counts.values()) - counts["unknown"]))
        try:
            avg = float(summary.get("avg") or 0)
        except (TypeError, ValueError):
            avg = 0.0
        fields = {f: _int(summary.get(f)) for f in
                  ("search_ok", "search_fail", "detail_ok", "detail_fail", "play_ok", "play_fail")}
    else:
        # Hand-written/old snapshot without summary: derive from compact items.
        counts = {s: 0 for s in STATUSES}
        fields = {f: 0 for f in ("search_ok", "search_fail", "detail_ok", "detail_fail", "play_ok", "play_fail")}
        known = []
        for c in items.values():
            if not isinstance(c, dict):
                continue
            st = c.get("st") if c.get("st") in counts else "unknown"
            counts[st] += 1
            if st != "unknown":
                try:
                    known.append(float(c.get("s") or 0))
                except (TypeError, ValueError):
                    pass
            fields["search_ok"] += _int(c.get("so"))
            fields["search_fail"] += _int(c.get("sf"))
            fields["detail_ok"] += _int(c.get("do"))
            fields["detail_fail"] += _int(c.get("df"))
            fields["play_ok"] += _int(c.get("po"))
            fields["play_fail"] += _int(c.get("pf"))
        total = _int(day.get("total", len(items)))
        scored = len(known)
        avg = round(sum(known) / scored, 1) if scored else 0.0
    out = {"total": total, "counts": counts, "scored": scored, "avg": avg}
    out.update(fields)
    out["search_rate"] = _rate(out["search_ok"], out["search_fail"])
    out["play_rate"] = _rate(out["play_ok"], out["play_fail"])
    return out


def _selected_dates(days, n):
    dates = sorted(d for d in days if startswith_date(d))
    return dates[-_clamp_days(n):]


def _movers(days, dates, names=None):
    names = names if isinstance(names, dict) else {}
    rows = []
    if len(dates) < 2:
        return {"up": [], "down": []}
    for key in sorted({k for d in dates for k in ((days[d].get("items") or {}) if isinstance(days[d].get("items"), dict) else {})}):
        first = last = None
        for d in dates:
            c = ((days[d].get("items") or {}) if isinstance(days[d].get("items"), dict) else {}).get(key)
            if not isinstance(c, dict) or c.get("st") == "unknown":
                continue
            try:
                score = float(c.get("s") or 0)
            except (TypeError, ValueError):
                continue
            point = {"date": d, "s": score, "st": c.get("st") or ""}
            if first is None:
                first = point
            last = point
        if not first or not last or first["date"] == last["date"]:
            continue
        delta = round(last["s"] - first["s"], 1)
        if delta == 0:
            continue
        rows.append({"key": key, "name": str(names.get(key) or key),
                     "from": first["s"], "to": last["s"], "delta": delta,
                     "first_date": first["date"], "last_date": last["date"],
                     "status": last["st"]})
    up = sorted([r for r in rows if r["delta"] > 0], key=lambda r: (-r["delta"], r["name"]))[:5]
    down = sorted([r for r in rows if r["delta"] < 0], key=lambda r: (r["delta"], r["name"]))[:5]
    return {"up": up, "down": down}


_COUNTERS = ("so", "sf", "do", "df", "po", "pf")
_REVIEW_LIMIT = 10


def _observation(item):
    """Missing counters and unknown scores cannot serve as a baseline."""
    if not isinstance(item, dict) or item.get("st") not in ("good", "warn", "bad"):
        return None
    score = item.get("s")
    if type(score) not in (int, float) or not -200 <= score <= 200:
        return None
    counts = [item.get(field) for field in _COUNTERS]
    if any(type(n) is not int or n < 0 for n in counts):
        return None
    if type(item.get("ms")) is not int or item["ms"] <= 0 or item["ms"] != sum(counts):
        return None
    return item


def _review_change(points):
    if any(p is None for p in points):
        return "insufficient", None
    changes = []
    for a, b in zip(points, points[1:]):
        if b["ms"] <= a["ms"] or any(b[k] < a[k] for k in _COUNTERS):
            return "insufficient", None
        changes.append({k: b[k] - a[k] for k in _COUNTERS})
    failures = [c["sf"] + c["df"] + c["pf"] for c in changes]
    first, middle, last = (p["s"] for p in points)
    delta = round(last - first, 1)
    if all(c["pf"] > 0 and c["po"] == 0 for c in changes):
        reason = "repeated_play_failure"
    elif all(failures) and first > middle > last and delta <= -15:
        reason = "declining"
    else:
        return ("watch" if failures[-1] else "stable"), None
    return reason, {"from": first, "to": last, "delta": delta, "newFailures": sum(failures),
                    "newPlayFailures": sum(c["pf"] for c in changes)}


def review(history, names, *, as_of=None):
    """Read-only triage over two calendar-day intervals, independent of chart range."""
    end = date.fromisoformat(as_of or today_str())
    days = _normalize_history(history)["days"]
    tables = []
    for offset in (2, 1, 0):
        stamp = (end - timedelta(days=offset)).isoformat()
        day = days.get(stamp, {})
        items = day.get("items") if day.get("date", stamp) == stamp else None
        tables.append(items if isinstance(items, dict) else {})
    counts = dict(repeated_play_failure=0, declining=0, watch=0, stable=0, insufficient=0)
    rows = []
    for key, name in names.items():
        reason, evidence = _review_change([_observation(items.get(key)) for items in tables])
        counts[reason] += 1
        if evidence:
            rows.append(dict(evidence, key=key, name=str(name or key), reason=reason))
    rows.sort(key=lambda r: (r["reason"] != "repeated_play_failure", r["delta"], r["key"]))
    return {"asOf": end.isoformat(), "total": len(names), "counts": counts, "items": rows[:_REVIEW_LIMIT]}


def overall(history, days=30, names=None):
    """Aggregate window: daily rows + status/score/success rates + movers."""
    hist = _normalize_history(history)
    all_days = hist["days"]
    dates = _selected_dates(all_days, days)
    rows = []
    for d in dates:
        s = _summary(all_days[d])
        rows.append({"date": d, "total": s["total"], "scored": s["scored"],
                     "avg": round(s["avg"], 1), "counts": s["counts"],
                     "search_ok": s["search_ok"], "search_fail": s["search_fail"],
                     "play_ok": s["play_ok"], "play_fail": s["play_fail"],
                     "search_rate": s["search_rate"], "play_rate": s["play_rate"]})
    return {"days": rows, "movers": _movers(all_days, dates, names),
            "meta": {"first": dates[0] if dates else "", "last": dates[-1] if dates else "",
                     "available": len(all_days), "updated": hist["updated"],
                     "window_days": _clamp_days(days)}}


def for_key(history, key, days=90, name=None):
    """Per-source timeline points (sorted ascending) for sparkline/detail."""
    hist = _normalize_history(history)
    dates = _selected_dates(hist["days"], days)
    points = []
    key = str(key or "")
    for d in dates:
        day = hist["days"][d]
        items = day.get("items") if isinstance(day.get("items"), dict) else {}
        c = items.get(key)
        if not isinstance(c, dict):
            continue
        try:
            score = round(float(c.get("s") or 0), 1)
        except (TypeError, ValueError):
            score = 0.0  # malformed item must not 500 the trend API
        points.append({"date": d, "s": score,
                       "st": c.get("st") if c.get("st") in STATUSES else "unknown",
                       "so": _int(c.get("so")), "sf": _int(c.get("sf")),
                       "do": _int(c.get("do")), "df": _int(c.get("df")),
                       "po": _int(c.get("po")), "pf": _int(c.get("pf")),
                       "ms": _int(c.get("ms"))})
    known = [p for p in points if p["st"] != "unknown"]
    delta = round(known[-1]["s"] - known[0]["s"], 1) if len(known) >= 2 else 0.0
    return {"key": key, "name": str(name or key), "points": points,
            "current": points[-1] if points else None, "delta": delta,
            "meta": {"first": dates[0] if dates else "", "last": dates[-1] if dates else "",
                     "available": len(hist["days"]), "updated": hist["updated"],
                     "window_days": _clamp_days(days)}}

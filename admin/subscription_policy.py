# -*- coding: utf-8 -*-
"""Content rating helpers for subscription views (green-only vs full)."""
import re

ADULT_NAME_RE = re.compile(
    r"🔞|18\s*[+＋]|18\s*禁|十八禁|成人|色情|無碼|无码|毛片|黃片|黄片|A片|AV片|AV资源|av资源|porn|nsfw|hentai|xxx",
    re.I,
)
VALID_RATINGS = ("green", "adult", "unknown")

def classify_name(name):
    s = str(name or "").strip()
    if not s:
        return "unknown"
    return "adult" if ADULT_NAME_RE.search(s) else "green"

def rating(site, overrides=None):
    key = str((site or {}).get("key") or "")
    ov = str((overrides or {}).get(key) or "").lower()
    if ov in VALID_RATINGS:
        return ov
    return classify_name((site or {}).get("name") or "")

def filter_sites(sites, view="full", overrides=None):
    if view != "green":
        return list(sites or [])
    return [s for s in (sites or []) if rating(s, overrides) == "green"]

def summarize(sites, overrides=None):
    out = {"green": 0, "adult": 0, "unknown": 0, "total": 0}
    for s in (sites or []):
        r = rating(s, overrides)
        out[r if r in VALID_RATINGS else "unknown"] += 1
        out["total"] += 1
    return out

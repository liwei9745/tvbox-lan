"""Persistent source-level validation evidence (phase P0).

Only path-derived metadata is stored (URL hash + host), never the full signed URL.
"""
import hashlib
import json
import os
import tempfile
import time
from urllib.parse import urlsplit

FILE_NAME = "validation_evidence.json"


def _path(root):
    return os.path.join(root, "data", FILE_NAME)


def load(root):
    try:
        with open(_path(root), "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("items"), dict):
            return d
    except Exception:
        pass
    return {"ts": 0, "items": {}}


def save(root, d):
    path = _path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".validation_evidence_", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        try: os.unlink(tmp)
        except OSError: pass


def _int(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and value.isdecimal() and len(value) <= 18:
        return int(value)
    return 0


def _states(values):
    return [s for s in values if type(s) is int and 0 <= s <= 11] if isinstance(values, list) else []


def record_playback(root, key, result, url, port, now=None):
    """Record client playback or an inconclusive timeout, never discovery or self-tests."""
    if not key or not isinstance(result, dict) or result.get("playbackVerified", True) is not True:
        return None
    verdict = result.get("verdict")
    states = _states(result.get("seenStates"))
    media = result.get("media") if isinstance(result.get("media"), dict) else {}
    position = _int(media.get("position"))
    # Mirror the device client contract: playing and a positive position.
    if verdict == "passed":
        if result.get("ok") is not True or 3 not in states or _int(media.get("state")) != 3 or position <= 0:
            return None
    elif verdict != "timeout" or result.get("ok") is not False:
        return None
    try:
        parsed = urlsplit(str(url or ""))
        host = (parsed.hostname or "")[:200]
    except ValueError:
        return None
    if not host or parsed.scheme not in ("http", "https"):
        return None
    item = {"verdict": verdict, "ok": verdict == "passed",
            "checkedAt": int(now if now is not None else time.time()),
            "elapsedMs": _int(result.get("elapsedMs")),
            "stateSeq": states, "positionMs": position,
            "durationMs": _int(media.get("duration")),
            "urlHash": hashlib.sha256(str(url).encode("utf-8")).hexdigest()[:24],
            "host": host, "port": _int(port),
            "message": "客户端已确认播放" if verdict == "passed" else "超时未确认播放"}
    d = load(root)
    d.setdefault("items", {})[str(key)] = item
    d["ts"] = int(time.time() * 1000)
    save(root, d)
    return item


def public_for(item):
    """Small stable subset for /api/health/summary, including legacy snapshots."""
    if not isinstance(item, dict):
        return None
    states = _states(item.get("stateSeq"))
    position = _int(item.get("positionMs"))
    verdict = item.get("verdict")
    passed = (verdict == "passed" and item.get("ok") is True and 3 in states and position > 0
              and item.get("playbackVerified", True) is True)
    if not passed and verdict not in ("timeout", "error"):
        verdict = "unknown"
    return {"verdict": verdict, "ok": passed, "checkedAt": _int(item.get("checkedAt")),
            "elapsedMs": _int(item.get("elapsedMs")), "stateSeq": states, "positionMs": position,
            "urlHash": item.get("urlHash") or "", "host": item.get("host") or ""}

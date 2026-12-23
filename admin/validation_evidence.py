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


def record_playback(root, key, result, url, port, now=None):
    """Persist one device-playback verdict. Busy/invalid attempts are not evidence."""
    result = result if isinstance(result, dict) else {}
    verdict = str(result.get("verdict") or "unknown")
    if not key or verdict in ("invalid", "busy", "unavailable"):
        return None
    try:
        parsed = urlsplit(str(url or ""))
        host = (parsed.hostname or "")[:200]
    except Exception:
        host = ""
    media = result.get("media") if isinstance(result.get("media"), dict) else {}
    def _int(v):
        try: return int(v or 0)
        except Exception: return 0
    item = {"verdict": verdict, "ok": bool(result.get("ok")),
            "checkedAt": int(now if now is not None else time.time()),
            "elapsedMs": _int(result.get("elapsedMs")),
            "stateSeq": result.get("seenStates") or [],
            "positionMs": _int(media.get("position")),
            "durationMs": _int(media.get("duration")),
            "urlHash": hashlib.sha256(str(url or "").encode("utf-8")).hexdigest()[:24],
            "host": host, "port": _int(port),
            "message": str(result.get("message") or "")[:300]}
    d = load(root)
    d.setdefault("items", {})[str(key)] = item
    d["ts"] = int(time.time() * 1000)
    save(root, d)
    return item


def public_for(item):
    """Small stable subset for /api/health/summary."""
    if not isinstance(item, dict): return None
    return {"verdict": item.get("verdict") or "unknown", "ok": bool(item.get("ok")),
            "checkedAt": int(item.get("checkedAt") or 0), "elapsedMs": int(item.get("elapsedMs") or 0),
            "stateSeq": item.get("stateSeq") or [], "positionMs": int(item.get("positionMs") or 0),
            "urlHash": item.get("urlHash") or "", "host": item.get("host") or ""}

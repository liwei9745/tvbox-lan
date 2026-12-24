"""On-device optional FongMi/OK-family local HTTP API playback probe (IPv4+IPv6 loopback only)."""
import json
import os
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PORT_FIRST = 9978
PORT_LAST = 9998
_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

class ProbeError(Exception):
    pass


_LOOPBACK_HOSTS = ("127.0.0.1", "[::1]")

_BINDING_PKG_RE = re.compile(r"^[A-Za-z0-9_.]{1,200}$")


def normalize_binding(raw):
    """Validate a persisted local player-client binding (port must be in the probe range)."""
    if not isinstance(raw, dict):
        return None
    uuid = str(raw.get("uuid") or "").strip()[:100]
    try:
        port = int(raw.get("port") or 0)
    except Exception:
        port = 0
    if not uuid or not (PORT_FIRST <= port <= PORT_LAST):
        return None
    out = {"uuid": uuid, "port": port,
           "name": str(raw.get("name") or "")[:100],
           "ip": str(raw.get("ip") or "")[:200],
           "modeName": str(raw.get("modeName") or "")[:30],
           "packageName": "", "autoWake": raw.get("autoWake", True) is not False,
           "boundAt": int(raw.get("boundAt") or 0), "lastSeenAt": int(raw.get("lastSeenAt") or 0)}
    try:
        typ = int(raw.get("type"))
        if typ in (0, 1):
            out["type"] = typ
    except Exception:
        pass
    pkg = str(raw.get("packageName") or "").strip()
    if pkg and _BINDING_PKG_RE.fullmatch(pkg):
        out["packageName"] = pkg
    try:
        uid = int(raw.get("uid"))
        if uid > 0:
            out["uid"] = uid
    except Exception:
        pass
    return out


def load_binding(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return normalize_binding(json.load(f))
    except Exception:
        return None


def save_binding(path, binding):
    b = normalize_binding(binding)
    if not b:
        raise ValueError("invalid player client binding")
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(b, ensure_ascii=False, indent=2) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return b


def clear_binding(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except Exception:
        pass


def _request_host(host, port, path, data=None, timeout=1.5, limit=65536):
    body = None
    headers = {"Accept": "application/json, text/plain, */*"}
    if data is not None:
        body = urllib.parse.urlencode(data).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request("http://%s:%d%s" % (host, port, path), data=body, headers=headers)
    with _NO_PROXY.open(req, timeout=timeout) as r:
        raw = r.read(limit)
    return raw.decode("utf-8", "replace").strip()


def _request(port, path, data=None, timeout=1.5, limit=65536):
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError("端口无效")
    last = None
    for host in _LOOPBACK_HOSTS:
        try:
            return _request_host(host, port, path, data=data, timeout=timeout, limit=limit)
        except Exception as e:
            last = e
    raise last


def _json(text):
    try:
        obj = json.loads(text)
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def _proc_listener_uids(text):
    """Parse /proc/net/tcp LISTEN rows -> {port: uid}. Only for Android/Linux owners."""
    out = {}
    for line in (text or "").splitlines()[1:]:
        parts = line.split()
        if len(parts) < 8 or parts[3] != "0A":
            continue
        try:
            port = int(parts[1].rsplit(":", 1)[1], 16)
            uid = int(parts[7])
        except Exception:
            continue
        out[port] = uid
    return out


def listening_owner(port):
    """Return Android UID of a localhost LISTEN socket, or None when unavailable (e.g. Windows)."""
    try:
        for path in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                with open(path, "r", encoding="ascii", errors="replace") as f:
                    uid = _proc_listener_uids(f.read()).get(int(port))
                if uid is not None:
                    return uid
            except OSError:
                continue
    except Exception:
        pass
    return None


def probe(port, timeout=0.5):
    """Return a verified, normalized FongMi-family device or None (HTML/non-FongMi is ignored)."""
    try:
        dev = _json(_request(port, "/device", timeout=timeout))
    except Exception:
        return None
    if not dev or not str(dev.get("uuid") or "") or not str(dev.get("ip") or ""):
        return None
    try:
        mode = int(dev.get("type"))
    except Exception:
        return None
    if mode not in (0, 1):
        return None
    result = {"port": port, "url": "http://127.0.0.1:%d" % port,
            "name": str(dev.get("name") or "")[:100], "type": mode,
            "modeName": "TV" if mode == 0 else "手机", "ip": str(dev.get("ip") or "")[:200],
            "uuid": str(dev.get("uuid") or "")[:100]}
    uid = listening_owner(port)
    if uid is not None: result["uid"] = uid
    return result


def scan(ports=None, timeout=0.4):
    """Scan localhost (default 9978..9998) for verified FongMi-family APIs, concurrently."""
    if ports is None:
        ports = list(range(PORT_FIRST, PORT_LAST + 1))
    ports = [int(p) for p in ports]
    if not ports:
        return []
    result = []
    with ThreadPoolExecutor(max_workers=min(8, len(ports))) as ex:
        for item in ex.map(lambda p: probe(p, timeout=timeout), ports):
            if item:
                result.append(item)
    result.sort(key=lambda x: x["port"])
    return result


def get_media(port, timeout=1.5):
    """Read /media. Docs: returns {} when there is no playback service/player. """
    text = _request(port, "/media", timeout=timeout)
    obj = _json(text)
    if obj is None:
        raise ProbeError("客户端 /media 响应不是 JSON")
    return obj


def get_last_playback_error(port, timeout=1.5):
    try:
        obj = _json(_request(port, "/log/info", timeout=timeout))
        err = (obj or {}).get("lastPlaybackError")
        if err is None:
            return ""
        if isinstance(err, str):
            return err[:500]
        return json.dumps(err, ensure_ascii=False)[:500]
    except Exception:
        return ""


def _active(media):
    try:
        state = int(media.get("state") or 0)
    except Exception:
        state = 0
    # FongMi: 1=ended (it may keep the old URL), 2=ready/paused, 3=playing, 6=buffering.
    return state in (2, 3, 6)


def _send_action(port, data, timeout=3):
    text = _request(port, "/action", data=data, timeout=timeout)
    return text[:200]


def test_playback(port, url, timeout=15.0, poll=0.5, allow_interrupt=False, start_delay=0.0):
    """Push a final media URL into the local client, poll /media for real playback, then stop.

    Returns a verdict dict. Only http(s) URLs are accepted. If the client is already
    playing something, returns a busy result unless allow_interrupt=True.
    """
    url = str(url or "").strip()
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.netloc:
        return {"ok": False, "verdict": "invalid", "message": "只支持 http/https 播放地址"}
    try:
        before = get_media(port, timeout=1.0)
    except Exception as e:
        return {"ok": False, "verdict": "unavailable", "message": "读取客户端播放状态失败：%s" % str(e)[:160]}
    if _active(before) and not allow_interrupt:
        return {"ok": False, "verdict": "busy", "message": "客户端正在播放/占用了播放器。请先停止，或允许中断当前播放后重试。", "media": before}
    if _active(before) and allow_interrupt:
        try: _send_action(port, {"do": "control", "type": "stop"}, timeout=1.0); time.sleep(min(0.2, poll))
        except Exception: pass
    if start_delay and start_delay > 0:
        time.sleep(min(float(start_delay), 3.0))
    try:
        _send_action(port, {"do": "push", "url": url})
    except Exception as e:
        return {"ok": False, "verdict": "error", "message": "推送播放失败：%s" % str(e)[:160]}
    started = time.time(); deadline = started + max(0.1, float(timeout)); last = {}; peak = 0; seen_state = []
    verdict = "timeout"; message = "已推送，但超时前未确认开始播放"
    try:
        while time.time() < deadline:
            time.sleep(max(0.01, float(poll)))
            try:
                last = get_media(port)
            except Exception:
                continue
            try:
                st = int(last.get("state") or 0)
            except Exception:
                st = 0
            if st not in seen_state: seen_state.append(st)
            peak = max(peak, st)
            pos = 0
            try: pos = int(last.get("position") or 0)
            except Exception: pass
            if st == 3 and pos > 0:
                verdict = "passed"; message = "客户端已确认播放（state=3，position=%dms）" % pos
                break
        else:
            if last:
                message = "超时未确认播放（最后 state=%s, position=%s）" % (last.get("state"), last.get("position"))
    finally:
        try: _send_action(port, {"do": "control", "type": "stop"}, timeout=1.5)
        except Exception: pass
    if verdict != "passed":
        err = get_last_playback_error(port)
        if err: message += "；lastPlaybackError: " + err
    return {"ok": verdict == "passed", "verdict": verdict, "message": message,
            "elapsedMs": int((time.time() - started) * 1000), "peakState": peak,
            "seenStates": seen_state, "media": last}

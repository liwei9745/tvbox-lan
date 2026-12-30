#!/usr/bin/env python3
"""TVBox-LAN optional browser probe (P1-2).

A small, dependency-optional HTTP sidecar that loads JS-heavy share/play pages
in headless Chromium (Playwright) and reports media requests + video state.
It is NOT part of the main Docker image: install Playwright/Chromium separately
and point the admin service at it with BROWSER_PROBE (default
http://172.17.0.1:18093, or http://127.0.0.1:18093 when run on the host).

Endpoints:
  GET  /health  -> capability summary (no auth)
  GET  /sniff?url=...&timeout=20&wait=8
  POST /sniff   -> {"url": "...", "timeout": 20, "wait": 8}
  Both /sniff forms require X-Browser-Probe-Token (or ?token=) when
  BROWSER_PROBE_TOKEN is configured.

Security: only http/https; private/loopback/link-local/metadata hosts are
blocked unless BROWSER_PROBE_ALLOW_PRIVATE=1 (for local tests).  Responses
never include HTML, cookies or request headers; media URLs are returned with
a separate redacted form (scheme+host+path, no query/fragment/userinfo).
"""
from __future__ import annotations

import argparse
import hmac
import importlib.util
import ipaddress
import json
import math
import os
import select
import shutil
import socket
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

VERSION = "0.1.0"
SERVICE = "tvbox-browser-probe"
MEDIA_EXTS = (".m3u8", ".mp4", ".flv", ".mpd")
PLAY_SELECTORS = (
    ".play-btn", ".play-button", ".vjs-big-play-button", ".plyr__control--overlaid",
    ".dplayer-play-icon", ".xgplayer-start", ".jw-display-icon-container",
    ".artplayer-plugin-gesture", '[aria-label="播放"]', '[title="播放"]',
)
LAUNCH_ARGS = ["--no-sandbox", "--disable-dev-shm-usage", "--mute-audio",
               "--autoplay-policy=no-user-gesture-required", "--disable-gpu",
               "--proxy-bypass-list=<-loopback>"]
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

_HEALTH_CACHE = {"ts": 0.0, "value": None}
_HEALTH_LOCK = threading.Lock()


def env_bool(name, default=False):
    v = os.environ.get(name)
    if v is None:
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _env_int(name, default):
    try:
        raw = str(os.environ.get(name, "") or "").strip()
        return int(raw) if raw else int(default)
    except (TypeError, ValueError):
        return int(default)


def load_config(argv=None):
    ap = argparse.ArgumentParser(description="TVBox-LAN optional Playwright browser probe")
    ap.add_argument("--host", default=os.environ.get("BROWSER_PROBE_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=_env_int("BROWSER_PROBE_PORT", 18093))
    ap.add_argument("--token", default=os.environ.get("BROWSER_PROBE_TOKEN", ""))
    ap.add_argument("--allow-private", action="store_true", default=env_bool("BROWSER_PROBE_ALLOW_PRIVATE", False))
    ap.add_argument("--max-concurrent", type=int, default=_env_int("BROWSER_PROBE_MAX_CONCURRENT", 2))
    ap.add_argument("--channel", default=os.environ.get("BROWSER_PROBE_CHANNEL", ""))
    ap.add_argument("--print-health", action="store_true", help="检查 Playwright/浏览器后退出（不启动服务）")
    args = ap.parse_args(argv if argv is not None else sys.argv[1:])
    try:
        mc = max(1, min(8, int(args.max_concurrent)))
    except (TypeError, ValueError):
        mc = 2
    try:
        port = max(0, min(65535, int(args.port)))
    except (TypeError, ValueError):
        port = 18093
    return {"host": str(args.host or "127.0.0.1"), "port": port,
            "token": str(args.token or "").strip(), "allow_private": bool(args.allow_private),
            "max_concurrent": mc, "channel": str(args.channel or "").strip(),
            "print_health": bool(args.print_health)}


def redact_url(url):
    """Scheme + host only, with an ellipsis path (no userinfo/query/fragment/
    path tokens ever exposed).  Example: https://cdn.example.com/…"""
    try:
        u = urlparse(str(url or ""))
        host = u.hostname or ""
        if not host:
            return "[url]"
        if ":" in host and not host.startswith("["):
            host = "[" + host + "]"
        if u.port:
            host += ":%d" % u.port
        return ("%s://%s/…" % (u.scheme or "http", host))[:200]
    except Exception:
        return "[url]"


def _clean_error(text):
    """Strip embedded URLs/tokens from an error string before exposing it."""
    msg = str(text or "")
    for scheme in ("http://", "https://"):
        while scheme in msg:
            i = msg.index(scheme)
            j = i
            while j < len(msg) and (not msg[j].isspace()) and msg[j] not in "\"'<>":
                j += 1
            msg = msg[:i] + "[url]" + msg[j:]
    msg = " ".join(msg.split())
    return msg[:240]


# Clash/mihomo fake-IP DNS maps public domains into 198.18.0.0/15 (RFC 2544 benchmark
# range).  Blocking it would reject every public URL on such hosts, so allow it by
# default; set BROWSER_PROBE_BLOCK_BENCHMARK=1 to block that range as well.
_ALLOW_BENCHMARK = not env_bool("BROWSER_PROBE_BLOCK_BENCHMARK", False)
_BENCHMARK_NET = ipaddress.ip_network("198.18.0.0/15")
_METADATA_HOSTS = frozenset({
    "metadata.google.internal", "metadata.google", "metadata", "instance-data",
    "metadata.azure.com", "metadata.azure", "metadata.tencentyun.com",
})
_METADATA_IPS = frozenset({"169.254.169.254", "fd00:ec2::254"})


def _ip_is_metadata(ip):
    try:
        mapped = getattr(ip, "ipv4_mapped", None)
        if mapped is not None:
            return str(mapped) in _METADATA_IPS
        return str(ip) in _METADATA_IPS
    except Exception:
        return False


def _ip_blocked(ip):
    """Multicast/reserved/unspecified/link-local/loopback are always blocked;
    private/non-global ranges are blocked unless they are the Clash fake-IP
    benchmark range (allowed by default)."""
    try:
        mapped = getattr(ip, "ipv4_mapped", None)
        if mapped is not None:
            return _ip_blocked(mapped)
        if ip.is_multicast or ip.is_unspecified or ip.is_reserved or ip.is_link_local or ip.is_loopback:
            return True
    except Exception:
        return True
    if ip.version == 4 and ip in _BENCHMARK_NET and _ALLOW_BENCHMARK:
        return False
    return not ip.is_global


def _resolve_host(host):
    try:
        infos = socket.getaddrinfo(host, 0)
    except Exception:
        return []
    out = []
    for info in infos:
        try:
            out.append(ipaddress.ip_address(str(info[4][0]).split("%")[0]))
        except (ValueError, IndexError, TypeError):
            continue
    return out


def _normalize_host(host):
    h = str(host or "").strip()
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    h = unquote(h).strip().lower()
    h = h.replace("。", ".").replace("｡", ".")
    h = h.rstrip(".")
    return h


def _host_is_metadata(host):
    h = _normalize_host(host)
    if h in _METADATA_HOSTS:
        return True
    try:
        return _ip_is_metadata(ipaddress.ip_address(h))
    except ValueError:
        return False


def _looks_numeric_label(label):
    if not label:
        return False
    low = label.lower()
    if low.startswith("0x"):
        return len(low) > 2 and all(c in "0123456789abcdef" for c in low[2:])
    return all(c.isdigit() for c in low)


def _parse_ipv4_number(part):
    if part == "":
        return None
    low = part.lower()
    try:
        if low.startswith("0x"):
            return int(low[2:] or "0", 16)
        if len(low) > 1 and low.startswith("0"):
            return int(low[1:] or "0", 8)
        return int(low, 10)
    except ValueError:
        return None


def _parse_ipv4_whatwg(host):
    """Approximate the WHATWG IPv4 parser (decimal/octal/hex, 1-4 parts) so
    forms like 127.1, 0xA9FEA9FE, 2852039166 and 0251.0376.0251.0376 resolve
    to the same IP Chromium would connect to."""
    parts = host.split(".")
    if not parts or len(parts) > 4:
        return None
    nums = []
    for p in parts:
        n = _parse_ipv4_number(p)
        if n is None:
            return None
        nums.append(n)
    for n in nums[:-1]:
        if n > 255:
            return None
    if nums[-1] >= (256 ** (5 - len(nums))):
        return None
    value = nums[-1]
    for i, n in enumerate(nums[:-1]):
        value += n * (256 ** (3 - i))
    try:
        return ipaddress.IPv4Address(value)
    except Exception:
        return None


def _host_blocked(host, allow_private=False):
    """True when the host is metadata (always), malformed/numeric-but-invalid,
    unresolved, or private/loopback (unless allow_private)."""
    h = _normalize_host(host)
    if not h:
        return True
    if h in _METADATA_HOSTS:
        return True
    if h == "localhost" or h.endswith(".localhost") or h.endswith(".local") or h.endswith(".internal"):
        return not allow_private
    try:
        ip = ipaddress.ip_address(h)
        if _ip_is_metadata(ip):
            return True
        return (not allow_private) and _ip_blocked(ip)
    except ValueError:
        pass
    labels = h.split(".")
    if labels and _looks_numeric_label(labels[-1]):
        ip = _parse_ipv4_whatwg(h)
        if ip is None:
            return True  # Chromium would also treat this as an (invalid) IPv4 host
        if _ip_is_metadata(ip):
            return True
        return (not allow_private) and _ip_blocked(ip)
    addrs = _resolve_host(h)
    if any(_ip_is_metadata(ip) for ip in addrs):
        return True
    if allow_private:
        return False
    if not addrs:
        return True  # fail closed when the sidecar cannot resolve the host
    return any(_ip_blocked(ip) for ip in addrs)


def validate_url(url, allow_private=False):
    """Return (ok, error_code, error).  Only http/https; block local/private by
    default, metadata always.  Non-canonical IPv4 forms are normalised the same
    way Chromium does; backslashes/credentials are rejected.  Clash fake-IP
    198.18.0.0/15 is allowed so public domains work behind a fake-IP DNS."""
    raw = str(url or "").strip()
    if not raw:
        return False, "INVALID_URL", "URL 为空"
    if "\\" in raw:
        return False, "INVALID_URL", "URL 不允许包含反斜杠"
    if any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return False, "INVALID_URL", "URL 不允许包含空白或控制字符"
    try:
        u = urlparse(raw)
    except Exception:
        return False, "INVALID_URL", "URL 无法解析"
    if u.scheme.lower() not in ("http", "https") or not u.hostname:
        return False, "INVALID_URL", "只允许 http/https 地址"
    if u.username or u.password:
        return False, "INVALID_URL", "URL 不允许包含账号密码"
    if _host_blocked(u.hostname, allow_private=bool(allow_private)):
        return False, "URL_BLOCKED", "URL 指向本机/私网/链路本地/组播/保留/元数据地址（设置 BROWSER_PROBE_ALLOW_PRIVATE=1 可放开私网；元数据地址始终禁止）"
    return True, "OK", ""


def media_kind(url, content_type=""):
    """Map a URL/content-type to hls|file|dash (empty string when not media)."""
    u = str(url or "")
    if u.startswith("data:") or u.startswith("blob:"):
        return ""
    try:
        path = (urlparse(u).path or "").lower()
    except Exception:
        path = ""
    if path.endswith(".m3u8"):
        return "hls"
    if path.endswith(".mp4") or path.endswith(".flv"):
        return "file"
    if path.endswith(".mpd"):
        return "dash"
    ct = str(content_type or "").lower()
    if "mpegurl" in ct:
        return "hls"
    if "dash+xml" in ct:
        return "dash"
    if ct.startswith("video/"):
        return "file"
    return ""


def is_media_url(url, content_type=""):
    return bool(media_kind(url, content_type))


class SlotLimiter:
    """Small concurrency limiter with an observable active count."""

    def __init__(self, limit):
        try:
            self.limit = max(1, int(limit))
        except (TypeError, ValueError):
            self.limit = 2
        self._sem = threading.BoundedSemaphore(self.limit)
        self._lock = threading.Lock()
        self.active = 0

    def acquire(self, timeout=0):
        if timeout and timeout > 0:
            got = self._sem.acquire(timeout=float(timeout))
        else:
            got = self._sem.acquire(blocking=False)
        if got:
            with self._lock:
                self.active += 1
        return bool(got)

    def release(self):
        with self._lock:
            if self.active > 0:
                self.active -= 1
        try:
            self._sem.release()
        except ValueError:
            pass


def _system_browser_available(channel=""):
    """Cheap existence check for a system Chrome/Edge/Chromium (no launch)."""
    names = []
    if channel:
        names.append(channel)
    names.extend(["chrome", "google-chrome", "google-chrome-stable", "chromium",
                  "chromium-browser", "msedge", "microsoft-edge", "microsoft-edge-stable"])
    for n in names:
        try:
            p = shutil.which(n)
        except Exception:
            p = None
        if p and os.path.isfile(p):
            return True
    candidates = [
        "C:/Program Files/Google/Chrome/Application/chrome.exe",
        "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
        "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ]
    return any(os.path.isfile(p) for p in candidates)


def _headless_shell_installed():
    """Return True when Playwright headless shell exists (--only-shell installs).

    p.chromium.executable_path points at the full Chromium build; a --only-shell
    image has chromium_headless_shell-* instead, so check the browser cache too.
    """
    import glob
    bases = []
    envp = str(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "").strip()
    if envp:
        bases.append(envp)
    else:
        bases.append(os.path.expanduser("~/.cache/ms-playwright"))
        if os.name == "nt":
            bases.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright"))
        elif sys.platform == "darwin":
            bases.append(os.path.expanduser("~/Library/Caches/ms-playwright"))
    for base in bases:
        if not base or not os.path.isdir(base):
            continue
        for pat in ("chromium_headless_shell-*/**/headless_shell",
                    "chromium_headless_shell-*/**/headless_shell.exe",
                    "chromium_headless_shell-*/**/chrome-headless-shell*"):
            try:
                if any(os.path.isfile(hit) for hit in glob.glob(os.path.join(base, pat), recursive=True)):
                    return True
            except Exception:
                pass
    return False


def _playwright_executable_path():
    """Return Playwright's expected full-Chromium path (may not exist on disk)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        return str(p.chromium.executable_path or "")


def _browser_state(cfg):
    """Return (playwright_installed, browser_ready, error). Cached for 60s.
    Uses existence checks (no browser launch) so /health stays fast; a browser
    that exists but fails to launch is reported by /sniff as BROWSER_UNAVAILABLE."""
    now_ts = time.time()
    with _HEALTH_LOCK:
        cached = _HEALTH_CACHE.get("value")
        if cached is not None and (now_ts - float(_HEALTH_CACHE.get("ts") or 0)) < 60:
            return cached
    if importlib.util.find_spec("playwright") is None:
        value = (False, False, "未安装 playwright（pip install -r tools/requirements-browser.txt）")
        with _HEALTH_LOCK:
            _HEALTH_CACHE.update(ts=now_ts, value=value)
        return value
    value = (True, False, "Chromium 不可用")
    try:
        exe = _playwright_executable_path()
        if (exe and os.path.isfile(exe)) or _headless_shell_installed():
            value = (True, True, "")
        elif _system_browser_available(str(cfg.get("channel") or "")):
            value = (True, True, "")
        else:
            value = (True, False, "Chromium 未安装（运行 playwright install chromium，或安装 Chrome/Edge）")
    except Exception as e:
        value = (True, False, "浏览器不可用：" + _clean_error(e)[:100])
    with _HEALTH_LOCK:
        _HEALTH_CACHE.update(ts=now_ts, value=value)
    return value


def _finite_float(value, default=0.0):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return float(default)
    return f if math.isfinite(f) else float(default)


def _sanitize_video(video):
    """Normalise video state; Infinity/NaN (live HLS duration) becomes 0 so
    responses stay strict JSON for browser JSON.parse()."""
    if not isinstance(video, dict):
        video = {}
    try:
        rs = int(_finite_float(video.get("ready_state"), 0))
    except (TypeError, ValueError):
        rs = 0
    return {"found": bool(video.get("found")),
            "current_time": round(_finite_float(video.get("current_time"), 0.0), 2),
            "ready_state": max(0, min(4, rs)),
            "paused": bool(video.get("paused", True)),
            "duration": round(_finite_float(video.get("duration"), 0.0), 2),
            "error": str(video.get("error") or "")[:80]}


def _video_snapshot(page):
    try:
        raw = page.evaluate("() => { const vs = Array.from(document.querySelectorAll('video')); if (!vs.length) return {found: false}; const v = vs[0]; return {found: true, current_time: Number(v.currentTime) || 0, ready_state: Number(v.readyState) || 0, paused: !!v.paused, duration: Number(v.duration) || 0, error: v.error ? ('code ' + v.error.code) : ''}; }")
    except Exception:
        raw = {}
    return _sanitize_video(raw)


def _sorted_media(media_by_url):
    order = {"hls": 0, "dash": 1, "file": 2}
    items = list(media_by_url.values())
    items.sort(key=lambda m: (order.get(m.get("kind"), 9), str(m.get("redacted") or "")))
    return items[:20]


def _make_result(ok, media, video, title, page_url, requests, elapsed_ms, error_code, error):
    media = list(media or [])
    best = None
    if media:
        pick = next((m for m in media if m.get("kind") == "hls"), media[0])
        best = {"url": pick.get("url") or "", "redacted": pick.get("redacted") or "", "kind": pick.get("kind") or ""}
    v = _sanitize_video(video)
    # Echo the final page; redirect wrappers get query-stripped so embedded
    # target tokens never leak.  media/best/title/errors are redacted separately.
    return {"ok": bool(ok), "url": _final_page_url(page_url), "title": _clean_error(title)[:200],
            "media": media, "best": best, "video": v,
            "requests": max(0, int(requests or 0)), "elapsed_ms": max(0, int(elapsed_ms or 0)),
            "error_code": str(error_code or "OK"), "error": str(error or "")[:240]}


class _ValidatingProxy(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def _split_host_port(target, default_port=443):
    t = str(target or "").strip()
    if t.startswith("["):
        i = t.find("]")
        if i < 0:
            return "", default_port
        host = t[1:i]
        rest = t[i + 1:]
        port = default_port
        if rest.startswith(":"):
            try:
                port = int(rest[1:])
            except (TypeError, ValueError):
                port = default_port
        return host, port
    if ":" in t:
        host, _, p = t.rpartition(":")
        try:
            return host, int(p)
        except (TypeError, ValueError):
            return t, default_port
    return t, default_port


def _connect_target(host, port, allow_private):
    """Resolve + connect to an IP that still passes the block check at connect
    time (defends against DNS rebinding between validation and connect)."""
    try:
        infos = socket.getaddrinfo(host, int(port), type=socket.SOCK_STREAM)
    except Exception:
        return None
    for info in infos:
        try:
            ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        except (ValueError, IndexError, TypeError):
            continue
        if _ip_is_metadata(ip):
            continue
        if (not allow_private) and _ip_blocked(ip):
            continue
        s = None
        try:
            s = socket.socket(info[0], socket.SOCK_STREAM)
            s.settimeout(10)
            s.connect(info[4])
            return s
        except Exception:
            try:
                if s is not None:
                    s.close()
            except Exception:
                pass
            continue
    return None


def _proxy_url_for_connect(host, port):
    h = host
    if ":" in h and not h.startswith("["):
        h = "[" + h + "]"
    return "https://%s:%d/" % (h, port)


class _ProxyHandler(socketserver.BaseRequestHandler):
    def _error(self, code):
        body = b'{"ok":false,"error_code":"URL_BLOCKED"}' if code == 403 else b'{}'
        reason = "Forbidden" if code == 403 else "Bad Request"
        try:
            self.request.sendall(("HTTP/1.1 %d %s\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % (code, reason, len(body))).encode("latin-1") + body)
        except Exception:
            pass

    def _tunnel(self, upstream):
        try:
            self.request.settimeout(None)
            upstream.settimeout(None)
        except Exception:
            pass
        socks = [self.request, upstream]
        try:
            while True:
                r, _, _ = select.select(socks, [], [], 1.0)
                for s in r:
                    data = s.recv(65536)
                    if not data:
                        return
                    other = upstream if s is self.request else self.request
                    other.sendall(data)
        except Exception:
            return

    def handle(self):
        srv = self.server
        try:
            self.request.settimeout(20)
            data = b""
            while b"\r\n\r\n" not in data and len(data) < 65536:
                chunk = self.request.recv(4096)
                if not chunk:
                    return
                data += chunk
            head, sep, rest = data.partition(b"\r\n\r\n")
            if not sep:
                return
            lines = head.decode("latin-1", "replace").split("\r\n")
            if not lines:
                return
            parts = lines[0].split(" ")
            if len(parts) < 3:
                return
            method, target, version = parts[0].upper(), parts[1], parts[2]
            headers = []
            for ln in lines[1:]:
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    headers.append((k.strip(), v.strip()))
            if method == "CONNECT":
                host, port = _split_host_port(target, 443)
                if not host:
                    return self._error(400)
                url = _proxy_url_for_connect(host, port)
                try:
                    allowed, v_code, _v_err = srv.validator(url)
                except Exception:
                    allowed, v_code = False, "URL_BLOCKED"
                if not allowed:
                    srv.record_blocked(url, v_code)
                    return self._error(403)
                upstream = _connect_target(host, port, srv.allow_private)
                if upstream is None:
                    srv.record_blocked(url, "URL_BLOCKED")
                    return self._error(403)
                try:
                    self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    self._tunnel(upstream)
                finally:
                    try:
                        upstream.close()
                    except Exception:
                        pass
                return
            if target.startswith("/"):
                host_hdr = ""
                for k, v in headers:
                    if k.lower() == "host":
                        host_hdr = v
                        break
                url = "http://" + (host_hdr or "localhost") + target
            else:
                url = target
            try:
                allowed, v_code, _v_err = srv.validator(url)
            except Exception:
                allowed, v_code = False, "URL_BLOCKED"
            if not allowed:
                srv.record_blocked(url, v_code)
                return self._error(403)
            u = urlparse(url)
            host = u.hostname or ""
            try:
                port = u.port or (443 if (u.scheme or "").lower() == "https" else 80)
            except ValueError:
                port = 80
            if not host:
                return self._error(400)
            upstream = _connect_target(host, port, srv.allow_private)
            if upstream is None:
                srv.record_blocked(url, "URL_BLOCKED")
                return self._error(403)
            try:
                body = rest
                try:
                    cl = int(next((v for k, v in headers if k.lower() == "content-length"), "0") or 0)
                except (TypeError, ValueError):
                    cl = 0
                while len(body) < cl:
                    chunk = self.request.recv(65536)
                    if not chunk:
                        break
                    body += chunk
                path = u.path or "/"
                if u.query:
                    path += "?" + u.query
                out_lines = ["%s %s %s" % (method, path, version)]
                for k, v in headers:
                    if k.lower() in ("proxy-connection", "connection", "keep-alive"):
                        continue
                    out_lines.append("%s: %s" % (k, v))
                out_lines.append("Connection: close")
                upstream.sendall(("\r\n".join(out_lines) + "\r\n\r\n").encode("latin-1", "replace") + body)
                while True:
                    chunk = upstream.recv(65536)
                    if not chunk:
                        break
                    self.request.sendall(chunk)
            finally:
                try:
                    upstream.close()
                except Exception:
                    pass
        except Exception:
            return


class _ProxyHandle:
    """Ephemeral local HTTP proxy that validates every request (including
    redirects and CONNECT tunnels) before any packet leaves the machine."""

    def __init__(self, validator, allow_private, record_blocked):
        self.server = _ValidatingProxy(("127.0.0.1", 0), _ProxyHandler)
        self.server.validator = validator
        self.server.allow_private = bool(allow_private)
        self.server.record_blocked = record_blocked
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass


def _final_page_url(page, fallback=""):
    """Final page URL for the response.  Redirect wrappers can embed an encoded
    target (possibly with tokens) in their query, so in that case only
    scheme://host/path is echoed; plain pages keep the full URL."""
    try:
        u = str(page or fallback or "")
        low = u.lower()
        if "%3a%2f%2f" in low or "%2f" in low or "%3f" in low:
            p = urlparse(u)
            return ("%s://%s%s" % (p.scheme or "http", p.netloc or "", p.path or "/"))[:300]
        return u[:300]
    except Exception:
        return ""


def _launch_chromium(playwright, proxy_cfg, channel=None):
    options = {"headless": True, "args": LAUNCH_ARGS, "proxy": proxy_cfg}
    if channel:
        options["channel"] = channel
    return playwright.chromium.launch(**options)


def _browser_context(browser, **options):
    return browser.new_context(viewport={"width": 1280, "height": 800},
                               user_agent=USER_AGENT, locale="zh-CN", **options)


def _verify_managed_runtime():
    """Exercise the validation proxy and bundled browser with a fixed offline page."""
    from playwright.sync_api import sync_playwright

    # Fail closed even if Chromium tries background traffic before the offline context.
    proxy = _ProxyHandle(lambda _: (False, "URL_BLOCKED", "offline"), False, lambda *_: None)
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw, {"server": "http://127.0.0.1:%d" % proxy.port})
            try:
                context = _browser_context(browser, offline=True, service_workers="block")
                page = context.new_page()
                page.set_default_timeout(5000)
                page.set_content("<main id=proof></main><script>document.querySelector('#proof').textContent=6*7</script>")
                if page.text_content("#proof") != "42":
                    raise RuntimeError("Managed offline JS check failed")
            finally:
                browser.close()
    finally:
        proxy.close()


def sniff_page(url, timeout=20, wait=8, allow_private=False, channel="", url_validator=None):
    """Load one page in headless Chromium and collect media evidence.

    Returns the /sniff response dict.  Never raises; all failures map to a
    stable error_code.  Timeout is total navigation budget (2..60s); wait is
    how long to observe media/video after load (0..40s).

    Every request (main document, redirects, XHR/fetch, media) is re-validated
    through url_validator (defaults to validate_url) and aborted when blocked,
    so a public page cannot pivot into localhost/metadata via a 302 or JS.
    """
    started = time.time()

    def elapsed_ms():
        return int((time.time() - started) * 1000)

    validator = url_validator or (lambda target: validate_url(target, allow_private))
    ok, code, err = validator(url)
    if not ok:
        return _make_result(False, [], {}, "", "", 0, elapsed_ms(), code, err)
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return _make_result(False, [], {}, "", "", 0, elapsed_ms(), "BROWSER_UNAVAILABLE",
                            "未安装 playwright（pip install -r tools/requirements-browser.txt）")
    try:
        timeout_s = max(2.0, min(60.0, float(timeout)))
    except (TypeError, ValueError):
        timeout_s = 20.0
    try:
        wait_s = max(0.0, min(40.0, float(wait)))
    except (TypeError, ValueError):
        wait_s = 8.0

    media_by_url = {}
    state = {"requests": 0}

    def add_media(u, source="request", status=0, content_type=""):
        u = str(u or "")
        if not u or len(u) > 2048 or not is_media_url(u, content_type):
            return
        try:
            if not validator(u)[0]:
                return
        except Exception:
            return
        if u in media_by_url:
            m = media_by_url[u]
            if status and not m.get("status"):
                m["status"] = int(status)
            if content_type and not m.get("content_type"):
                m["content_type"] = str(content_type)[:80]
            if source == "response":
                m["source"] = "response"
            return
        if len(media_by_url) >= 40:
            return
        kind = media_kind(u, content_type)
        if not kind:
            return
        media_by_url[u] = {"url": u, "redacted": redact_url(u), "kind": kind,
                           "status": int(status or 0),
                           "content_type": str(content_type or "")[:80], "source": source}

    def on_request(req):
        state["requests"] += 1
        try:
            add_media(req.url, "request")
        except Exception:
            pass

    def on_response(resp):
        try:
            ct = (resp.headers or {}).get("content-type", "")
        except Exception:
            ct = ""
        try:
            add_media(resp.url, "response", int(resp.status or 0), ct)
        except Exception:
            pass

    blocked_urls = []
    blocked_lock = threading.Lock()

    def record_blocked(target, code):
        try:
            with blocked_lock:
                if len(blocked_urls) < 20:
                    blocked_urls.append({"redacted": redact_url(target), "code": code})
        except Exception:
            pass

    def on_route(route):
        """Defense in depth: re-validate requests seen by Playwright.  Main-frame
        HTTP redirects are NOT delivered to route, which is why the local
        validating proxy below is the primary network-level enforcement."""
        try:
            target = str(route.request.url or "")
        except Exception:
            target = ""
        if target.lower().startswith(("http://", "https://")):
            try:
                allowed, v_code, _v_err = validator(target)
            except Exception:
                allowed, v_code = False, "URL_BLOCKED"
            if not allowed:
                record_blocked(target, v_code)
                try:
                    route.abort()
                except Exception:
                    pass
                return
        try:
            route.continue_()
        except Exception:
            pass

    proxy = None
    try:
        proxy = _ProxyHandle(validator, allow_private, record_blocked)
    except Exception:
        proxy = None
    if proxy is None:
        return _make_result(False, [], {}, "", "", 0, elapsed_ms(), "BROWSER_ERROR",
                            "无法启动本地校验代理（已放弃嗅探）")
    proxy_cfg = {"server": "http://127.0.0.1:%d" % proxy.port}

    page_url = ""
    title = ""
    video = {}
    nav_timeout = False
    nav_error = ""
    try:
        with sync_playwright() as p:
            channels = []
            if channel:
                channels.append(channel)
            channels.append(None)
            channels.extend(["chrome", "msedge"])
            browser = None
            last_err = None
            for ch in channels:
                try:
                    browser = _launch_chromium(p, proxy_cfg, ch)
                    break
                except Exception as e:
                    last_err = e
            if browser is None:
                with _HEALTH_LOCK:
                    _HEALTH_CACHE.update(ts=0.0, value=None)
                return _make_result(False, [], {}, "", "", state["requests"], elapsed_ms(),
                                    "BROWSER_UNAVAILABLE", "无法启动 Chromium：" + _clean_error(last_err)[:120])
            try:
                context = _browser_context(browser, ignore_https_errors=True)
                try:
                    context.route("**/*", on_route)
                except Exception:
                    pass
                page = context.new_page()
                page.set_default_timeout(2500)
                page.on("request", on_request)
                page.on("response", on_response)
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=int(timeout_s * 1000))
                except Exception as e:
                    name = type(e).__name__
                    if "Timeout" in name or "Timeout" in str(e)[:100]:
                        nav_timeout = True
                    else:
                        nav_error = _clean_error(e)
                # Auto-click common play controls (share pages often gate media behind a click).
                try:
                    for sel in PLAY_SELECTORS:
                        try:
                            loc = page.locator(sel)
                            if loc.count() > 0:
                                try:
                                    loc.first.click(timeout=600)
                                    break
                                except Exception:
                                    pass
                        except Exception:
                            pass
                except Exception:
                    pass
                try:
                    page.evaluate("() => { document.querySelectorAll('video').forEach(v => { try { v.muted = true; const pr = v.play(); if (pr && pr.catch) pr.catch(() => {}); } catch (e) {} }); }")
                except Exception:
                    pass
                play_started = time.time()
                deadline = min(play_started + wait_s, started + timeout_s + 4.0)
                if nav_error:
                    deadline = min(deadline, play_started + 1.0)
                first_media = None
                while True:
                    try:
                        video = _video_snapshot(page)
                    except Exception:
                        video = {}
                    now_ts = time.time()
                    if media_by_url:
                        if first_media is None:
                            first_media = now_ts
                        try:
                            ct_now = float(video.get("current_time") or 0)
                        except (TypeError, ValueError):
                            ct_now = 0.0
                        try:
                            rs_now = int(video.get("ready_state") or 0)
                        except (TypeError, ValueError):
                            rs_now = 0
                        if ct_now > 0.05 or rs_now >= 2:
                            break
                        if (not video.get("found")) and (now_ts - first_media) >= 1.0:
                            break
                        if (now_ts - first_media) >= 3.0:
                            break
                    if now_ts >= deadline:
                        break
                    try:
                        page.wait_for_timeout(250)
                    except Exception:
                        time.sleep(0.25)
                # DOM fallback: <video src/currentSrc> and <source src>.
                try:
                    dom_urls = page.evaluate("() => { const out = []; document.querySelectorAll('video').forEach(v => { [v.currentSrc, v.src].forEach(x => { if (x) out.push(x); }); v.querySelectorAll('source').forEach(s => { if (s.src) out.push(s.src); }); }); return out; }")
                    if isinstance(dom_urls, list):
                        for u in dom_urls[:20]:
                            add_media(str(u or ""), "dom")
                except Exception:
                    pass
                try:
                    video = _video_snapshot(page)
                except Exception:
                    pass
                try:
                    page_url = str(page.url or "")
                except Exception:
                    page_url = ""
                try:
                    title = str(page.title() or "")[:200]
                except Exception:
                    title = ""
                try:
                    context.close()
                except Exception:
                    pass
            finally:
                try:
                    browser.close()
                except Exception:
                    pass
    except Exception as e:
        return _make_result(False, _sorted_media(media_by_url), video, title, page_url,
                            state["requests"], elapsed_ms(), "BROWSER_ERROR", _clean_error(e))
    finally:
        try:
            proxy.close()
        except Exception:
            pass

    media = _sorted_media(media_by_url)
    if media:
        return _make_result(True, media, video, title, page_url, state["requests"],
                            elapsed_ms(), "OK", "")
    with blocked_lock:
        blocked_n = len(blocked_urls)
    if blocked_n:
        return _make_result(False, media, video, title, page_url, state["requests"],
                            elapsed_ms(), "URL_BLOCKED",
                            "页面请求了受限地址（已拦截 %d 个）" % blocked_n)
    if nav_timeout:
        return _make_result(False, media, video, title, page_url, state["requests"],
                            elapsed_ms(), "NAVIGATION_TIMEOUT",
                            "页面加载超时（%s 秒）" % int(timeout_s))
    if nav_error:
        return _make_result(False, media, video, title, page_url, state["requests"],
                            elapsed_ms(), "BROWSER_ERROR", nav_error)
    return _make_result(False, media, video, title, page_url, state["requests"],
                        elapsed_ms(), "NO_MEDIA", "未发现媒体请求（也可能需要登录/验证码）")


class ProbeService:
    def __init__(self, cfg):
        self.cfg = dict(cfg or {})
        self.limiter = SlotLimiter(self.cfg.get("max_concurrent", 2))
        self._check_lock = threading.Lock()
        self._diagnostic = {"state": "untested"}

    def diagnostic(self):
        # Only one offline check may run; it shares the real probe slot limit.
        if not self._check_lock.acquire(blocking=False):
            return 429
        try:
            if not self.limiter.acquire(timeout=0):
                return 429
            start = time.monotonic()
            self._diagnostic = {"state": "running"}
            try:
                _verify_managed_runtime()
                state = "passed"
            except Exception:
                state = "failed"
            finally:
                self.limiter.release()
            self._diagnostic = {"state": state, "checkedAt": int(time.time()),
                                "elapsedMs": int((time.monotonic() - start) * 1000)}
            return 200 if state == "passed" else 503
        finally:
            self._check_lock.release()

    def health(self):
        pw, br, err = _browser_state(self.cfg)
        return {"ok": bool(pw and br), "service": SERVICE, "playwright": bool(pw),
                "browser": "chromium", "version": VERSION,
                "offlineCheck": bool(self.cfg.get("token")), "diagnostic": dict(self._diagnostic),
                "active": int(self.limiter.active),
                "max_concurrent": int(self.cfg.get("max_concurrent", 2)),
                "error": err}

    def sniff(self, url, timeout=20, wait=8):
        started = time.time()
        ok, code, err = validate_url(url, bool(self.cfg.get("allow_private")))
        if not ok:
            return _make_result(False, [], {}, "", "", 0,
                                int((time.time() - started) * 1000), code, err)
        if not self.limiter.acquire(timeout=1.5):
            return _make_result(False, [], {}, "", "", 0,
                                int((time.time() - started) * 1000), "BUSY",
                                "浏览器嗅探并发已满（最多 %d 个并发），请稍后重试" % int(self.cfg.get("max_concurrent", 2)))
        try:
            return sniff_page(url, timeout=timeout, wait=wait,
                              allow_private=bool(self.cfg.get("allow_private")),
                              channel=str(self.cfg.get("channel") or ""))
        finally:
            self.limiter.release()


class ProbeHandler(BaseHTTPRequestHandler):
    server_version = "TVBoxBrowserProbe/" + VERSION

    def log_message(self, fmt, *args):
        try:
            sys.stderr.write("[browser-probe] " + (fmt % args) + "\n")
        except Exception:
            pass

    def log_request(self, code="-", size="-"):
        """Never log raw query strings: ?token= and GET /sniff?url= may carry secrets."""
        try:
            path = urlparse(self.path).path or "/"
            sys.stderr.write("[browser-probe] %s %s -> %s\n" % (getattr(self, "command", "-"), path, code))
        except Exception:
            pass

    def _send(self, obj, code=200):
        try:
            body = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except Exception:
            body = b'{"ok":false,"error_code":"BROWSER_ERROR","error":"json encode failed"}'
            code = 500
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            pass

    def _auth_ok(self, query):
        token = str(getattr(self.server, "svc").cfg.get("token") or "")
        if not token:
            return True
        sent = str(self.headers.get("X-Browser-Probe-Token") or "")
        if not sent:
            sent = str((query.get("token") or [""])[0])
        try:
            return hmac.compare_digest(sent, token)
        except Exception:
            return False

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/health":
            health = self.server.svc.health()
            if self.server.svc.cfg.get("verified_runtime") and self._auth_ok(q):
                health["verified_runtime"] = True
            return self._send(health)
        if u.path == "/sniff":
            if not self._auth_ok(q):
                return self._send({"ok": False, "error_code": "UNAUTHORIZED", "error": "token 无效"}, 401)
            payload = {k: v[0] for k, v in q.items() if v}
            return self._sniff(payload)
        return self._send({"ok": False, "error_code": "NOT_FOUND", "error": "unknown path"}, 404)

    def _offline_check(self):
        self.close_connection = True
        if (self.path != "/selftest" or self.server.server_address[0] not in ("127.0.0.1", "::1")
                or self.client_address[0] not in ("127.0.0.1", "::1")
                or not self.server.svc.cfg.get("token") or not self._auth_ok({})):
            return self._send({"ok": False}, 403)
        if (self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding")
                or self.headers.get("Content-Length") != "2" or self.rfile.read(2) != b"{}"):
            return self._send({"ok": False}, 400)
        status = self.server.svc.diagnostic()
        if status != 200:
            return self._send({"ok": False}, status)
        return self._send({"ok": True, "scope": "offline_selftest", "passed": True, "playbackVerified": False})

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/selftest":
            return self._offline_check()
        q = parse_qs(u.query)
        if u.path != "/sniff":
            return self._send({"ok": False, "error_code": "NOT_FOUND", "error": "unknown path"}, 404)
        if not self._auth_ok(q):
            return self._send({"ok": False, "error_code": "UNAUTHORIZED", "error": "token 无效"}, 401)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            n = 0
        if n > 16384:
            return self._send({"ok": False, "error_code": "INVALID_URL", "error": "body 过大"}, 400)
        try:
            raw = self.rfile.read(n) if n > 0 else b"{}"
            body = json.loads(raw or b"{}")
            if not isinstance(body, dict):
                raise ValueError("not an object")
        except Exception:
            return self._send({"ok": False, "error_code": "INVALID_URL", "error": "body 不是合法 JSON"}, 400)
        return self._sniff(body)

    def _sniff(self, payload):
        url = str(payload.get("url") or "").strip()
        try:
            timeout = float(payload.get("timeout") if payload.get("timeout") is not None else 20)
        except (TypeError, ValueError):
            timeout = 20.0
        try:
            wait = float(payload.get("wait") if payload.get("wait") is not None else 8)
        except (TypeError, ValueError):
            wait = 8.0
        timeout = max(2.0, min(60.0, timeout))
        wait = max(0.0, min(40.0, wait))
        try:
            res = self.server.svc.sniff(url, timeout=timeout, wait=wait)
        except Exception as e:
            res = _make_result(False, [], {}, "", "", 0, 0, "BROWSER_ERROR", _clean_error(e))
        return self._send(res)


class ProbeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(host, port, cfg):
    srv = ProbeHTTPServer((str(host or "127.0.0.1"), int(port or 0)), ProbeHandler)
    srv.svc = ProbeService(cfg)
    return srv


def main(argv=None):
    cfg = load_config(argv)
    if cfg.get("print_health"):
        health = ProbeService(cfg).health()
        print(json.dumps(health, ensure_ascii=False))
        return 0 if health.get("ok") else 1
    if os.environ.get("TVBOX_VERIFY_MANAGED_PROBE") == "1":
        if not cfg["token"] or cfg["host"] != "127.0.0.1":
            raise RuntimeError("Managed verification requires a private loopback probe")
        _verify_managed_runtime()
        cfg["verified_runtime"] = True
    srv = make_server(cfg["host"], cfg["port"], cfg)
    host, port = srv.server_address[:2]
    print("[browser-probe] listening on http://%s:%d (token %s, allow_private=%s, max_concurrent=%d)" % (
        host, int(port), "on" if cfg["token"] else "off", cfg["allow_private"], cfg["max_concurrent"]), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            srv.server_close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

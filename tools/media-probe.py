#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""媒体探测：用宿主 ffprobe 判断链接能不能真正解码（TVBox-LAN 辅助服务）。"""
import base64
import json
import re
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 18098
_URL_RE = re.compile(r"https?://[^\s\"'<>]+")


def redact_urls(text):
    """Keep error diagnostics but remove playback URLs/tokens before persisting."""
    return _URL_RE.sub("[url]", str(text or ""))


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _fps(value):
    try:
        if isinstance(value, str) and "/" in value:
            num, den = value.split("/", 1)
            den = float(den)
            if not den:
                return 0.0
            return round(float(num) / den, 2)
        return round(float(value or 0), 2)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def extract_metrics(stdout_text):
    """Parse ffprobe JSON -> stable metric dict (never raises)."""
    try:
        doc = json.loads(stdout_text) if isinstance(stdout_text, str) else {}
    except (TypeError, ValueError):
        doc = {}
    if not isinstance(doc, dict):
        doc = {}
    streams = doc.get("streams") if isinstance(doc.get("streams"), list) else []
    video = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"), None)
    fmt = doc.get("format") if isinstance(doc.get("format"), dict) else {}
    video = video or {}
    audio = audio or {}
    video_bitrate = _int(video.get("bit_rate"))
    total_bitrate = _int(fmt.get("bit_rate")) or video_bitrate
    fps = _fps(video.get("avg_frame_rate") or video.get("r_frame_rate") or 0)
    return {
        "ok": bool(video or audio),
        "video": video.get("codec_name") or "",
        "audio": audio.get("codec_name") or "",
        "width": _int(video.get("width")),
        "height": _int(video.get("height")),
        "fps": fps,
        "bit_rate": total_bitrate,
        "video_bit_rate": video_bitrate,
        "format": fmt.get("format_name") or "",
        "duration": fmt.get("duration") or "",
        "streams": len(streams),
    }


def classify_error(stderr, exc=None):
    """Map ffprobe stderr / execution exceptions to a small stable error code set."""
    if isinstance(exc, subprocess.TimeoutExpired):
        return "FFMPEG_TIMEOUT"
    if isinstance(exc, FileNotFoundError):
        return "FFPROBE_NOT_FOUND"
    if isinstance(exc, TimeoutError):
        return "FFMPEG_TIMEOUT"
    text = str(stderr or "").lower()
    if not text and exc is not None:
        text = str(exc).lower()
    if "server returned 401" in text or "401 unauthorized" in text:
        return "HTTP_UNAUTHORIZED"
    if "server returned 403" in text or "403 forbidden" in text:
        return "HTTP_FORBIDDEN"
    if "server returned 404" in text or "404 not found" in text:
        return "HTTP_NOT_FOUND"
    if "server returned 5" in text or "http error 5" in text:
        return "HTTP_5XX"
    if "server returned 4" in text or "http error 4" in text:
        return "HTTP_4XX"
    if "invalid data found" in text:
        return "FFMPEG_INVALID_DATA"
    if ("output file does not contain any stream" in text
            or "could not find codec parameters" in text or "no streams" in text):
        return "NO_STREAMS"
    if any(x in text for x in ("connection refused", "connection timed out", "network is unreachable",
                               "name or service not known", "temporary failure in name resolution",
                               "connection reset", "input/output error")):
        return "NETWORK"
    if "timed out" in text or "timeout" in text:
        return "FFMPEG_TIMEOUT"
    return "FFMPEG_UNDEFINED"


def probe(url, headers=None, timeout=20):
    """Run ffprobe for one URL and return metrics + classified error code."""
    cmd = ["ffprobe", "-v", "error", "-probesize", "2000000", "-analyzeduration", "4000000",
           "-show_entries", "stream=codec_type,codec_name,height,width,avg_frame_rate,r_frame_rate,bit_rate:format=format_name,duration,bit_rate",
           "-of", "json"]
    if headers:
        hdr = "".join("%s: %s\r\n" % (k, v) for k, v in headers.items() if k.lower() != "host")
        cmd += ["-headers", hdr]
    cmd.append(url)
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "video": "", "audio": "", "width": 0, "height": 0, "fps": 0.0,
                "bit_rate": 0, "video_bit_rate": 0, "format": "", "duration": "", "streams": 0,
                "error": "ffprobe timeout", "error_code": "FFMPEG_TIMEOUT",
                "elapsed_ms": int((time.time() - t0) * 1000)}
    except FileNotFoundError:
        return {"ok": False, "video": "", "audio": "", "width": 0, "height": 0, "fps": 0.0,
                "bit_rate": 0, "video_bit_rate": 0, "format": "", "duration": "", "streams": 0,
                "error": "ffprobe not found", "error_code": "FFPROBE_NOT_FOUND",
                "elapsed_ms": int((time.time() - t0) * 1000)}
    except Exception as e:
        code = classify_error("", e)
        return {"ok": False, "video": "", "audio": "", "width": 0, "height": 0, "fps": 0.0,
                "bit_rate": 0, "video_bit_rate": 0, "format": "", "duration": "", "streams": 0,
                "error": ("%s: %s" % (type(e).__name__, str(e)[:120])), "error_code": code,
                "elapsed_ms": int((time.time() - t0) * 1000)}
    out = (r.stdout or b"").decode("utf-8", "replace")
    err = (r.stderr or b"").decode("utf-8", "replace")
    metrics = extract_metrics(out)
    metrics["elapsed_ms"] = int((time.time() - t0) * 1000)
    if metrics["ok"]:
        metrics["error"] = ""
        metrics["error_code"] = "OK"
        return metrics
    code = classify_error(err) if err.strip() else "NO_STREAMS"
    metrics["error"] = (redact_urls(err)[-300:] if err.strip() else "no media streams")
    metrics["error_code"] = code
    return metrics


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/health":
            return self._json(200, {"ok": True, "service": "tvbox-media-probe"})
        if u.path != "/probe":
            return self._json(404, {"error": "not found"})
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        url = q.get("url") or ""
        if not url.startswith(("http://", "https://")):
            return self._json(400, {"error": "bad url"})
        headers = {}
        if q.get("h"):
            try:
                headers = json.loads(base64.b64decode(q["h"]).decode("utf-8"))
            except Exception:
                headers = {}
        return self._json(200, probe(url, headers if isinstance(headers, dict) else {}))


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()

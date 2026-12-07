#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox-LAN ADB 代理：让后台通过 HTTP 操作电视端 adb。"""
import base64
import json
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 18099
ADB = "/usr/bin/adb"


def run(args, timeout=40):
    try:
        r = subprocess.run([ADB] + args, capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout or b"").decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return -1, "", "adb timeout"
    except Exception as e:
        return -1, "", "%s: %s" % (type(e).__name__, str(e)[:120])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path
        if p == "/health":
            return self._json(200, {"ok": True, "service": "tvbox-adb", "adb": ADB})
        if p == "/devices":
            code, out, err = run(["devices", "-l"])
            return self._json(200, {"ok": code == 0, "raw": out, "error": err})
        if p == "/connect":
            host = q.get("host") or ""
            if not host:
                return self._json(400, {"error": "missing host"})
            if ":" not in host:
                host += ":5555"
            code, out, err = run(["connect", host], 25)
            return self._json(200, {"ok": code == 0, "host": host, "raw": out.strip(), "error": err.strip()})
        if p == "/disconnect":
            host = q.get("host") or ""
            code, out, err = run(["disconnect", host], 20)
            return self._json(200, {"ok": code == 0, "raw": out.strip()})
        if p == "/shell":
            host = q.get("host") or ""
            cmd = q.get("cmd") or ""
            args = (["-s", host] if host else []) + ["shell", cmd]
            code, out, err = run(args, 40)
            return self._json(200, {"ok": code == 0, "code": code, "out": out, "error": err})
        if p == "/screencap":
            host = q.get("host") or ""
            args = (["-s", host] if host else []) + ["exec-out", "screencap", "-p"]
            try:
                r = subprocess.run([ADB] + args, capture_output=True, timeout=40)
                if r.returncode == 0 and r.stdout[:4] == b"\x89PNG":
                    return self._json(200, {"ok": True, "png": base64.b64encode(r.stdout).decode()})
                return self._json(200, {"ok": False, "error": (r.stderr or b"").decode("utf-8", "replace")[:200]})
            except Exception as e:
                return self._json(200, {"ok": False, "error": str(e)[:120]})
        if p == "/logcat":
            host = q.get("host") or ""
            lines = q.get("lines") or "200"
            args = (["-s", host] if host else []) + ["logcat", "-d", "-t", str(lines)]
            code, out, err = run(args, 40)
            return self._json(200, {"ok": code == 0, "out": out, "error": err})
        if p == "/install":
            host = q.get("host") or ""
            apk = q.get("apk") or "/vol1/1000/docker/tvbox-lan/android/OK影视Pro_5.2.1.apk"
            args = (["-s", host] if host else []) + ["install", "-r", "-g", apk]
            code, out, err = run(args, 300)
            return self._json(200, {"ok": code == 0, "out": out, "error": err})
        return self._json(404, {"error": "not found"})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()

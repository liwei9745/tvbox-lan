#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""媒体探测：用宿主 ffprobe 判断链接能不能真正解码（TVBox-LAN 辅助服务）。"""
import base64
import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 18098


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
        cmd = ["ffprobe", "-v", "error", "-probesize", "2000000", "-analyzeduration", "4000000",
               "-show_entries", "stream=codec_type,codec_name,height,width:format=format_name,duration",
               "-of", "json"]
        if headers:
            hdr = "".join("%s: %s\r\n" % (k, v) for k, v in headers.items() if k.lower() != "host")
            cmd += ["-headers", hdr]
        cmd.append(url)
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=20)
            out = (r.stdout or b"").decode("utf-8", "replace")
            d = json.loads(out) if out.strip().startswith("{") else {}
            streams = d.get("streams") or []
            v = next((x for x in streams if x.get("codec_type") == "video"), None)
            a = next((x for x in streams if x.get("codec_type") == "audio"), None)
            fmt = d.get("format") or {}
            return self._json(200, {
                "ok": bool(v or a),
                "video": v.get("codec_name") if v else "",
                "audio": a.get("codec_name") if a else "",
                "width": v.get("width") if v else 0,
                "height": v.get("height") if v else 0,
                "format": fmt.get("format_name") or "",
                "duration": fmt.get("duration") or "",
                "error": (r.stderr or b"").decode("utf-8", "replace")[-300:] if not (v or a) else "",
            })
        except subprocess.TimeoutExpired:
            return self._json(200, {"ok": False, "error": "ffprobe timeout"})
        except Exception as e:
            return self._json(200, {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120])})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()

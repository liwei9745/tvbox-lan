#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KO影视引擎探测代理（宿主侧，走 127.0.0.1 绕过远程鉴权限制）。"""
import json
import re
import subprocess
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 18101
NETPROBE = "/vol1/1000/docker/tvbox-lan/data/netprobe.json"
BASE = "http://127.0.0.1:9978/api/v1"


def call(path, payload=None, timeout=30):
    data = None
    headers = {"User-Agent": "tvbox-engine-agent"}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def load_proxy():
    try:
        with open(NETPROBE, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return ""
    base = (d.get("proxy") or "").strip()
    if not base:
        return ""
    if "@" in base.split("://")[-1]:
        return base
    if d.get("auth") and d.get("user"):
        u = urllib.parse.urlparse(base)
        return "%s://%s:%s@%s" % (u.scheme, urllib.parse.quote(str(d["user"]), safe=""),
                                  urllib.parse.quote(str(d.get("pass") or ""), safe=""), u.netloc)
    return base


def head_media(url, timeout=15, proxy=""):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})) if proxy else urllib.request.build_opener()
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-2047"})
        with opener.open(req, timeout=timeout) as r:
            ct = (r.headers.get("Content-Type") or "").lower()
            body = r.read(2048)
        media = any(x in ct for x in ("video/", "audio/", "mpegurl", "mp2t", "octet-stream"))
        if body[:7].upper() == b"#EXTM3U":
            media = True
        return media, ct
    except Exception as e:
        return False, "ERR:" + str(e)[:40]


def probe(key):
    out = {"key": key, "engine_ok": False, "media_ok": False, "media_ct": "", "direct": "",
           "plays": 0, "source": "", "error": ""}
    try:
        call("/sites", {"home": key})
        h = call("/home")
        lst = h.get("list") or []
        src = "home"
        if not lst:
            for cl in h.get("class") or []:
                for flt in cl.get("filters") or []:
                    if flt.get("key") == "class" and flt.get("value"):
                        try:
                            c = call("/category?tid=" + urllib.parse.quote(flt["value"][0].get("v", "")) + "&pg=1")
                        except Exception:
                            continue
                        if c.get("list"):
                            lst, src = c["list"], "category"
                            break
                if lst:
                    break
        out["source"] = src
        if not lst:
            out["error"] = "无首页/分类内容"
            return out
        vid = str(lst[0].get("vod_id") or "")
        d = call("/detail?id=" + urllib.parse.quote(vid, safe=""))
        flags = (d.get("vod") or {}).get("flags") or []
        out["plays"] = sum(len(f.get("episodes") or []) for f in flags)
        if not flags:
            out["error"] = "详情无线路"
            return out
        flag = str(flags[0].get("flag") or flags[0].get("name") or "")
        p = call("/play?vodId=%s&flag=%s&index=0" % (urllib.parse.quote(vid, safe=""),
                                                      urllib.parse.quote(flag, safe="")), timeout=45)
        direct = str(p.get("direct") or p.get("media") or "")
        out["direct"] = direct
        if not direct:
            out["error"] = str(p.get("error") or "无播放地址")[:80]
            return out
        out["engine_ok"] = True
        media, ct = head_media(direct)
        via = "direct"
        if not media:
            proxy = load_proxy()
            if proxy:
                media2, ct2 = head_media(direct, proxy=proxy)
                if media2:
                    media, ct, via = True, ct2, "proxy"
        out["media_ok"] = media
        out["media_ct"] = ct[:40]
        out["via"] = via
        if not media:
            out["error"] = "direct 非媒体: " + (ct or "?")[:40]
    except Exception as e:
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:80])
    return out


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
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path == "/health":
            return self._json(200, {"ok": True, "service": "tvbox-engine-agent"})
        if u.path == "/sites":
            try:
                d = call("/sites")
                return self._json(200, {"ok": True, "home": d.get("home"),
                                        "sites": [{"key": x.get("key"), "name": x.get("name")} for x in d.get("sites") or []]})
            except Exception as e:
                return self._json(200, {"ok": False, "error": str(e)[:120]})
        if u.path == "/probe":
            key = q.get("key") or ""
            return self._json(200, {"ok": True, "result": probe(key)})
        return self._json(404, {"error": "not found"})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()

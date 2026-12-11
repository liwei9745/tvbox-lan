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


MEDIA_PROBE = "http://127.0.0.1:18098/probe"


def ffprobe_ok(url, timeout=40):
    try:
        q = urllib.parse.urlencode({"url": url})
        with urllib.request.urlopen(MEDIA_PROBE + "?" + q, timeout=timeout) as r:
            d = json.loads(r.read())
        return bool(d.get("ok")), str(d.get("codec") or d.get("error") or "")[:40]
    except Exception as e:
        return False, "ERR:" + str(e)[:40]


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


def head_media(url, timeout=15, proxy="", headers=None):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})) if proxy else urllib.request.build_opener()
        hdrs = {"User-Agent": "Mozilla/5.0", "Range": "bytes=0-2047"}
        if isinstance(headers, dict):
            for k, v in headers.items():
                if isinstance(k, str) and isinstance(v, str):
                    hdrs[k] = v
        req = urllib.request.Request(url, headers=hdrs)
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
    started = time.time()
    def overtime():
        return time.time() - started > 75
    out = {"key": key, "engine_ok": False, "media_ok": False, "media_ct": "", "direct": "",
           "plays": 0, "source": "", "error": ""}
    try:
        call("/sites", {"home": key}, timeout=20)
        h = call("/home", timeout=20)
        lst = h.get("list") or []
        src = "home"
        if not lst:
            for cl in h.get("class") or []:
                for flt in cl.get("filters") or []:
                    if flt.get("key") == "class" and flt.get("value"):
                        try:
                            c = call("/category?tid=" + urllib.parse.quote(flt["value"][0].get("v", "")) + "&pg=1", timeout=15)
                        except Exception:
                            continue
                        if c.get("list"):
                            lst, src = c["list"], "category"
                            break
                if lst:
                    break
        out["source"] = src
        if not lst:
            # 兜底：很多源首页/分类为空但仍能搜索
            for wd in ("电影",):
                try:
                    if overtime():
                        break
                    h2 = call("/search?wd=" + urllib.parse.quote(wd) + "&pg=1", timeout=15)
                except Exception:
                    continue
                if h2.get("list"):
                    lst, src = h2["list"], "search:" + wd
                    break
        out["source"] = src
        if not lst:
            out["error"] = "无首页/分类/搜索结果"
            return out
        last_err = ""
        for item in lst[:2]:
            if overtime():
                break
            vid = str(item.get("vod_id") or "")
            try:
                d = call("/detail?id=" + urllib.parse.quote(vid, safe=""), timeout=20)
            except Exception:
                continue
            flags = (d.get("vod") or {}).get("flags") or []
            out["plays"] = sum(len(f.get("episodes") or []) for f in flags)
            for fl in flags[:3]:
                flag = str(fl.get("flag") or fl.get("name") or "")
                if not flag:
                    continue
                p = None
                for _idx in (0, 1):
                    try:
                        p = call("/play?vodId=%s&flag=%s&index=%d" % (urllib.parse.quote(vid, safe=""),
                                                                      urllib.parse.quote(flag, safe=""), _idx), timeout=45)
                    except Exception as e:
                        last_err = "%s" % str(e)[:60]
                        p = None
                        continue
                    if p and str(p.get("direct") or p.get("media") or ""):
                        break
                if not p:
                    continue
                direct = str(p.get("direct") or p.get("media") or "")
                if not direct:
                    last_err = str(p.get("error") or "无播放地址")[:80]
                    continue
                out["direct"] = direct
                out["engine_ok"] = True
                hdr = p.get("headers") if isinstance(p, dict) else None
                if isinstance(hdr, str):
                    try:
                        import ast as _ast
                        hdr = _ast.literal_eval(hdr)
                    except Exception:
                        hdr = None
                if not isinstance(hdr, dict):
                    hdr = None
                media, ct = head_media(direct, headers=hdr)
                via = "direct"
                if not media:
                    try:
                        proxy_url = str(p.get("media") or p.get("url") or "")
                        if proxy_url.startswith("http://127.0.0.1"):
                            m2, c2 = head_media(proxy_url, timeout=25)
                            if m2:
                                media, ct, via = True, c2, "engine-proxy"
                    except Exception:
                        pass
                if not media:
                    fok, fct = ffprobe_ok(direct)
                    if fok:
                        media, ct, via = True, fct, "ffprobe"
                if not media:
                    proxy = load_proxy()
                    if proxy:
                        media2, ct2 = head_media(direct, proxy=proxy, headers=hdr)
                        if media2:
                            media, ct, via = True, ct2, "proxy"
                out["media_ok"] = media
                out["media_ct"] = (ct or "")[:40]
                out["via"] = via
                if media:
                    return out
                last_err = "direct 非媒体: " + (ct or "?")[:40]
        if not out["engine_ok"]:
            out["error"] = last_err or "无首页/分类内容"
        else:
            out["error"] = last_err or "direct 非媒体"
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

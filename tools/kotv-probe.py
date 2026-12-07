#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 KO影视 引擎（127.0.0.1:9978）批量验证站点可用性。

用法: python3 kotv-probe.py [key ...] [--json out.json]
不带 key 时跑引擎当前配置里的全部站点。
"""
import json
import sys
import urllib.parse
import urllib.request

B = "http://127.0.0.1:9978/api/v1"


def get(path, timeout=30):
    with urllib.request.urlopen(B + path, timeout=timeout) as r:
        return json.loads(r.read())


def post(path, obj, timeout=30):
    req = urllib.request.Request(B + path, data=json.dumps(obj).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def first_item(site_key):
    post("/sites", {"home": site_key})
    h = get("/home")
    lst = h.get("list") or []
    if lst:
        return lst, "home"
    for cl in h.get("class") or []:
        for f in cl.get("filters") or []:
            if f.get("key") == "class" and f.get("value"):
                try:
                    c = get("/category?tid=" + urllib.parse.quote(f["value"][0].get("v", "")) + "&pg=1")
                except Exception:
                    continue
                lst = c.get("list") or []
                if lst:
                    return lst, "category"
    return [], ""


def check_media(url, timeout=15):
    """用 Range 小请求确认 direct 真是媒体（不是图片/网页）"""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-2047"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ct = (r.headers.get("Content-Type") or "").lower()
            body = r.read(4096)
        if any(x in ct for x in ("video/", "audio/", "mpegurl", "mp2t", "octet-stream")):
            return True, ct
        if body[:7].upper() == b"#EXTM3U":
            return True, ct or "hls"
        return False, ct or "?"
    except Exception as e:
        return False, "ERR:" + str(e)[:40]


def probe(key):
    out = {"key": key, "source": "", "home": 0, "detail": False, "plays": 0,
           "direct": "", "error": "", "engine_ok": False, "media_ok": False, "media_ct": ""}
    try:
        lst, src = first_item(key)
        out["source"] = src
        out["home"] = len(lst)
        if not lst:
            out["error"] = "无首页/分类内容"
            return out
        vid = str(lst[0].get("vod_id") or "")
        d = get("/detail?id=" + urllib.parse.quote(vid, safe=""))
        vod = d.get("vod") or {}
        flags = vod.get("flags") or []
        out["detail"] = bool(vod)
        out["plays"] = sum(len(f.get("episodes") or []) for f in flags)
        if not flags:
            out["error"] = "详情无线路"
            return out
        flag = str(flags[0].get("flag") or flags[0].get("name") or "")
        p = get("/play?vodId=%s&flag=%s&index=0" % (urllib.parse.quote(vid, safe=""),
                                                     urllib.parse.quote(flag, safe="")))
        direct = str(p.get("direct") or p.get("media") or "")
        out["direct"] = direct
        if direct:
            out["engine_ok"] = True
            ok, ct = check_media(direct)
            out["media_ok"] = ok
            out["media_ct"] = ct
            if not ok:
                out["error"] = "direct 非媒体: " + ct
        else:
            out["error"] = str(p.get("error") or "无播放地址")[:80]
    except Exception as e:
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:80])
    return out


def main():
    keys = []
    out_path = ""
    i = 1
    while i < len(sys.argv):
        a = sys.argv[i]
        if a == "--json" and i + 1 < len(sys.argv):
            out_path = sys.argv[i + 1]
            i += 2
            continue
        if not a.startswith("--"):
            keys.append(a)
        i += 1
    if not keys:
        keys = [s.get("key") for s in (get("/sites").get("sites") or []) if s.get("key")]
    results = []
    for k in keys:
        r = probe(k)
        results.append(r)
        print(json.dumps({x: r[x] for x in ("key", "home", "detail", "plays", "engine_ok", "media_ok", "media_ct", "direct", "error")},
                         ensure_ascii=False), flush=True)
    ok = sum(1 for r in results if r["engine_ok"])
    media = sum(1 for r in results if r.get("media_ok"))
    print("SUMMARY total=%d engine_ok=%d media_ok=%d" % (len(results), ok, media))
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"ts": __import__("time").time(), "results": results}, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox 源试播服务

- 在服务端加载 py 源，调用 home / category / search / detail / playerContent
- 把结果交给后台网页，由 hls.js / <video> 播放
- /p 负责带 Referer/UA 的播放代理，并重写 m3u8 分片地址

只在局域网使用，无鉴权。
"""

import base64
import json
import os
import re
import socket
try:
    import subprocess
except Exception:  # Android(Chaquopy) 没有子进程
    subprocess = None
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

import requests

try:
    requests.packages.urllib3.disable_warnings()
except Exception:
    pass

ROOT = os.environ.get("ROOT", "/srv")
WWW = os.path.join(ROOT, "www")
# 完整配置在 data/sites.json（后台可能只发布「健康源」，但试播要能测全部）
CFG_FULL = os.path.join(ROOT, "data", "sites.json")
CFG_PUB = os.path.join(WWW, "tvbox.json")


def config_path():
    return CFG_FULL if os.path.exists(CFG_FULL) else CFG_PUB
DATA = os.path.join(ROOT, "data")
TMP = os.path.join(DATA, "tmp")
CACHE = os.path.join(DATA, "cache")
PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "0.0.0.0")
RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner.py")
PUBLIC_BASE = os.environ.get("PUBLIC_BASE", "").strip().rstrip("/")

UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/116.0.0.0 Mobile Safari/537.36")

SEM = threading.BoundedSemaphore(int(os.environ.get("MAX_WORKERS", "6")))
SRC_LOCK = threading.Lock()
SRC_CACHE = {"mtime": 0, "items": {}}

# 内存 TTL 缓存：针对 homeContent 等高频读取方法，避免每次重复拉起子进程
CALL_CACHE = {}
CALL_CACHE_LOCK = threading.Lock()

# 可用性检测：真跑一遍 home → 详情 → 播放，找出"打开就没内容/播不了"的源
PROBE_FILE = os.path.join(DATA, "usability.json")
PROBE = {"running": False, "done": 0, "total": 0, "started": None,
         "finished": None, "results": {}}
PROBE_LOCK = threading.Lock()


def load_probe():
    try:
        with open(PROBE_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        PROBE["results"] = d.get("results") or {}
        PROBE["finished"] = d.get("finished")
        PROBE["total"] = len(PROBE["results"])
        PROBE["done"] = PROBE["total"]
    except Exception:
        pass


def save_probe():
    with PROBE_LOCK:
        payload = {"finished": PROBE["finished"], "results": dict(PROBE["results"])}
    try:
        tmp = PROBE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, PROBE_FILE)
    except Exception:
        pass


def ensure_dirs():
    for d in (DATA, TMP, CACHE):
        os.makedirs(d, exist_ok=True)


def site_group(name):
    if "·" in name:
        return name.split("·")[0].strip()
    return "未分类"


def load_sources():
    try:
        st = os.stat(config_path())
    except OSError:
        return {}
    with SRC_LOCK:
        if SRC_CACHE["mtime"] == st.st_mtime:
            return SRC_CACHE["items"]
        try:
            with open(config_path(), "r", encoding="utf-8-sig") as f:
                cfg = json.load(f)
        except Exception:
            return SRC_CACHE["items"]
        items = {}
        for s in cfg.get("sites") or []:
            api = str(s.get("api") or "")
            if not api.startswith("./"):
                continue
            p = os.path.normpath(os.path.join(WWW, api[2:]))
            if not p.startswith(WWW + os.sep) or not os.path.exists(p):
                continue
            key = str(s.get("key") or "")
            if not key:
                continue
            items[key] = {
                "key": key,
                "name": str(s.get("name") or key),
                "group": site_group(str(s.get("name") or "")),
                "file": os.path.basename(p),
                "path": p,
                "searchable": bool(s.get("searchable", 1)),
            }
        SRC_CACHE["mtime"] = st.st_mtime
        SRC_CACHE["items"] = items
        return items


def friendly_error(msg):
    m = str(msg or "")
    if "No module named 'java'" in m or "No module named 'jnius'" in m:
        return "该源依赖 Android Java 运行环境，网页试播不支持（电视端可播）"
    mm = re.search(r"No module named '([^']+)'", m)
    if mm:
        return "缺少 Python 依赖：%s（该源暂不支持网页试播）" % mm.group(1)
    return m


def call_source(key, method, args, timeout=45, base=None):
    ensure_dirs()
    # 针对 homeContent 开启 180 秒内存缓存加速
    cache_key = None
    if method in ("homeContent", "categoryContent") and len(str(args)) < 120:
        cache_key = (key, method, str(args))
        with CALL_CACHE_LOCK:
            hit = CALL_CACHE.get(cache_key)
            if hit and time.time() - hit["ts"] < 180:
                return hit["res"]
    src = load_sources().get(key)
    if not src:
        return {"ok": False, "error": "源不存在或 py 文件缺失"}
    out = os.path.join(TMP, "r-%s.json" % uuid.uuid4().hex)
    req = {"file": src["path"], "method": method, "args": args,
           "extend": "", "out": out}
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["TVBOX_CACHE_DIR"] = CACHE
    cred = load_cred(key)
    if cred.get("cookie"):
        env["TVBOX_CRED_COOKIE"] = str(cred["cookie"])
    if cred.get("ua"):
        env["TVBOX_CRED_UA"] = str(cred["ua"])
    pm = proxy_map()
    if pm:
        env["HTTP_PROXY"] = pm["http"]
        env["HTTPS_PROXY"] = pm["https"]
        env["ALL_PROXY"] = pm["https"]
        env["NO_PROXY"] = "127.0.0.1,localhost,::1"
    env["PLAYER_BASE"] = PUBLIC_BASE or base or ("http://127.0.0.1:%d" % PORT)
    started = time.time()
    proc = None
    if not SEM.acquire(timeout=timeout):
        return {"ok": False, "error": "服务器繁忙，请稍后再试"}
    try:
        if os.environ.get("TVBOX_INPROC") == "1":
            # 移动端（Chaquopy）没有 sys.executable 子进程：直接进程内执行 runner.execute
            try:
                import runner as _runner_mod
                _runner_mod.PLAYER_DIR = PLAYER_DIR
                _runner_mod.execute(req)
            except Exception as e:
                return {"ok": False, "error": "源执行失败: %s" % str(e)[:160],
                        "ms": int((time.time() - started) * 1000)}
        else:
            if cache_key:
                with CALL_CACHE_LOCK:
                    hit = CALL_CACHE.get(cache_key)
                    if hit and time.time() - hit["ts"] < 180:
                        return hit["res"]
            if getattr(sys, "frozen", False):
                runner_cmd = [sys.executable, "--tvbox-runner"]
            else:
                runner_cmd = [sys.executable, "-u", RUNNER]
            proc = subprocess.Popen(
                runner_cmd,
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, env=env,
            )
            try:
                proc.communicate(json.dumps(req).encode("utf-8"), timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                return {"ok": False, "error": "执行超时（%ds），该源响应过慢或已失效" % timeout,
                        "ms": int((time.time() - started) * 1000)}
    finally:
        SEM.release()
    data = None
    try:
        with open(out, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {"ok": False, "error": "源进程异常退出，没有返回结果"}
    finally:
        try:
            os.remove(out)
        except OSError:
            pass
    data["ms"] = int((time.time() - started) * 1000)
    if not data.get("ok"):
        data["error"] = friendly_error(data.get("error"))
    elif cache_key and data.get("ok"):
        with CALL_CACHE_LOCK:
            if len(CALL_CACHE) > 200:
                CALL_CACHE.clear()
            CALL_CACHE[cache_key] = {"ts": time.time(), "res": data}
    return data


# ---------------------------------------------------------------- 播放结果处理
def split_url_headers(url, header):
    """TVBox 约定：url|User-Agent=xx&Referer=yy"""
    headers = {}
    if isinstance(header, str):
        for kv in re.split(r"[&|]", header):
            if "=" in kv:
                k, v = kv.split("=", 1)
                headers[k.strip()] = v.strip()
    elif isinstance(header, dict):
        headers = {str(k): str(v) for k, v in header.items()}
    u = str(url or "")
    if "|" in u:
        head, tail = u.split("|", 1)
        if "=" in tail and "://" in head:
            u = head
            for kv in re.split(r"[&|]", tail):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    headers.setdefault(k.strip(), v.strip())
    if not any(k.lower() == "user-agent" for k in headers):
        headers["User-Agent"] = UA
    return u.strip(), headers


def b64_h(headers):
    raw = json.dumps(headers or {}, ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def proxy_url(url, headers, base):
    return "%s/p?u=%s&h=%s" % (base, quote(url, safe=""), b64_h(headers))


def probe_direct(url, headers):
    """返回 (is_direct, content_type)"""
    try:
        r = rget(url, headers=headers, timeout=(6, 12), stream=True,
                         verify=False, allow_redirects=True)
        ct = (r.headers.get("Content-Type") or "").lower()
        chunk = b""
        try:
            for part in r.iter_content(2048):
                chunk = part or b""
                break
        finally:
            r.close()
        low = chunk[:600].lower()
        if "mpegurl" in ct or ct.startswith("video/") or "octet-stream" in ct or "mp2t" in ct:
            return True, ct
        if chunk.startswith(b"#EXTM3U"):
            return True, "application/vnd.apple.mpegurl"
        if b"<html" in low or b"<!doctype html" in low:
            return False, ct or "text/html"
        return True, ct
    except Exception:
        return None, ""


M3U8_RE = re.compile(r"""https?://[^\s"'<>\\]+?\.m3u8[^\s"'<>\\]*""", re.I)


def extract_media(html, page_url, headers, depth=0):
    """从播放网页里尽力找出 m3u8 / mp4 直链（通用嗅探，覆盖 player_aaaa 等）"""
    if not html:
        return None
    text = html.replace("\\/", "/")
    # 常见 JSON 字段优先
    cands = []
    for pat in (r'"url"\s*:\s*"([^"]+)"', r"'url'\s*:\s*'([^']+)'",
                r'url\s*:\s*["\']([^"\']+)["\']'):
        for m in re.finditer(pat, text):
            u = m.group(1).strip()
            if ".m3u8" in u or ".mp4" in u:
                cands.append(u)
    cands.extend(M3U8_RE.findall(text))
    for u in cands:
        u = u.replace("\\", "")
        if u.startswith("//"):
            u = "https:" + u
        if not u.startswith(("http://", "https://")):
            u = urljoin(page_url, u)
        if ".m3u8" in u.lower() or ".mp4" in u.lower():
            return u
    if depth < 2:
        m = re.search(r"""<iframe[^>]+src=["']([^"']+)["']""", text, re.I)
        if m:
            sub = urljoin(page_url, m.group(1))
            try:
                r = rget(sub, headers=headers, timeout=(8, 15), verify=False)
                return extract_media(r.text, r.url or sub, headers, depth + 1)
            except Exception:
                return None
    return None


def sniff_play_url(url, headers):
    try:
        r = rget(url, headers=headers, timeout=(8, 20), verify=False)
        r.encoding = r.apparent_encoding or "utf-8"
        found = extract_media(r.text, r.url or url, headers)
        if not found:
            return None
        hh = dict(headers)
        hh.setdefault("Referer", r.url or url)
        return found, hh
    except Exception:
        return None


def normalize_detail(vod):
    if not isinstance(vod, dict):
        return None
    item = {
        "id": vod.get("vod_id"),
        "name": vod.get("vod_name"),
        "pic": vod.get("vod_pic"),
        "year": vod.get("vod_year"),
        "area": vod.get("vod_area"),
        "remarks": vod.get("vod_remarks"),
        "type": vod.get("type_name"),
        "actor": vod.get("vod_actor"),
        "director": vod.get("vod_director"),
        "content": vod.get("vod_content") or vod.get("vod_blurb") or "",
    }
    froms = str(vod.get("vod_play_from") or "").split("$$$")
    urls = str(vod.get("vod_play_url") or "").split("$$$")
    lines = []
    for i, block in enumerate(urls):
        fname = froms[i].strip() if i < len(froms) and froms[i].strip() else ("线路%d" % (i + 1))
        eps = []
        for part in str(block).split("#"):
            part = part.strip()
            if not part:
                continue
            if "$" in part:
                nm, u = part.split("$", 1)
            else:
                nm, u = "播放", part
            if u.strip():
                eps.append({"name": nm.strip() or "播放", "url": u.strip()})
        if eps:
            lines.append({"name": fname, "episodes": eps})
    item["lines"] = lines
    return item


# ---------------------------------------------------------------- HTTP
def _as_dict(x):
    if isinstance(x, dict):
        return x
    if isinstance(x, str):
        try:
            y = json.loads(x)
            return y if isinstance(y, dict) else {}
        except Exception:
            return {}
    return {}


NET_ERRORS = ("SSL", "SSLError", "Connection", "timed out", "Timeout", "timed out",
              "getaddrinfo", "Name or service", "Proxy", "RemoteDisconnected",
              "ConnectionError", "Max retries", "EOF occurred", "UNEXPECTED_EOF")


def _looks_network(msg):
    m = str(msg or "")
    return any(k.lower() in m.lower() for k in NET_ERRORS)


def probe_source(src):
    """跑一遍 首页→详情→播放，判定这个源到底能不能用

    ok   = 拿到了能直接播放的地址（含服务端 localProxy）
    weak = 能出内容，但首页/分类空、没线路、或播放页需要专用解析器
    fail = 首页/详情/播放任一步执行失败，或播放地址为空
    """
    key = src["key"]
    base = PUBLIC_BASE or ("http://127.0.0.1:%d" % PORT)
    res = {"name": src.get("name", ""), "status": "fail", "step": "",
           "error": "", "vod": "", "ms": 0}
    t0 = time.time()
    try:
        h = call_source(key, "home", [], 45, base)
        if not h.get("ok"):
            err = friendly_error(h.get("error"))
            if _looks_network(err):
                # 连不上多半是本机网络/代理的问题，别把源判死，免得被批量禁用
                res.update(status="weak", step="网络", error="连不上源站（网络/代理问题，不是源本身）：" + err[:80])
            else:
                res.update(step="首页", error=err)
            return key, res
        hd = _as_dict(h.get("data"))
        home = _as_dict(hd.get("home") or hd.get("homeContent"))
        video = _as_dict(hd.get("video"))
        classes = home.get("class") or home.get("classes") or []
        items = video.get("list") or home.get("list") or []
        if not items and classes:
            tid = (classes[0] or {}).get("type_id", "")
            c = call_source(key, "categoryContent", [tid, "1", False, {}], 40, base)
            if c.get("ok"):
                items = _as_dict(c.get("data")).get("list") or []
            if not items:
                res.update(status="weak", step="首页/分类", error="首页和第一个分类都没返回影片")
                return key, res
        elif not items:
            res.update(status="weak", step="首页", error="首页没返回影片，也没有分类")
            return key, res

        vod = items[0] or {}
        res["vod"] = str(vod.get("vod_name") or "")
        d = call_source(key, "detailContent", [vod.get("vod_id", "")], 40, base)
        if not d.get("ok"):
            res.update(step="详情", error=friendly_error(d.get("error")))
            return key, res
        dl = _as_dict(d.get("data")).get("list") or []
        if not dl:
            res.update(status="weak", step="详情", error="详情返回为空")
            return key, res
        detail = normalize_detail(dl[0]) or {}
        lines = detail.get("lines") or []
        if not lines or not (lines[0] or {}).get("episodes"):
            res.update(status="weak", step="详情", error="没有返回播放线路或剧集")
            return key, res
        line = lines[0]
        ep = line["episodes"][0]
        p = call_source(key, "playerContent", [line.get("name", ""), ep.get("url", ""), []], 40, base)
        if not p.get("ok"):
            res.update(step="播放", error=friendly_error(p.get("error")))
            return key, res
        pd = _as_dict(p.get("data"))
        url = pd.get("url") or pd.get("playUrl") or ""
        if isinstance(url, str):
            url, _ = split_url_headers(url, pd.get("header"))
        if not url:
            res.update(step="播放", error="播放地址为空")
            return key, res
        if int(pd.get("parse") or 0):
            _, hh = split_url_headers(pd.get("url") or "", pd.get("header"))
            if not sniff_play_url(url, hh):
                res.update(status="weak", step="播放", error="播放页需要专用网页解析器")
                return key, res
        res.update(status="ok", step="", error="")
    except Exception as e:
        res.update(step="检测异常", error=friendly_error(str(e)))
    finally:
        res["ms"] = int((time.time() - t0) * 1000)
    return key, res


def start_probe(keys=None):
    keys = {str(k) for k in (keys or []) if str(k)}
    with PROBE_LOCK:
        if PROBE["running"]:
            return False, PROBE["total"]
        sources = sorted(load_sources().values(), key=lambda x: (x["group"], x["name"]))
        if keys:
            sources = [s for s in sources if s["key"] in keys]
        PROBE.update(running=True, done=0, total=len(sources), started=time.strftime("%Y%m%d-%H%M%S"),
                     finished=None, results=dict(PROBE["results"]) if keys else {})
    save_probe()

    def worker():
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=3) as ex:
                futs = [ex.submit(probe_source, s) for s in sources]
                for fut in as_completed(futs):
                    try:
                        key, r = fut.result()
                    except Exception as e:
                        key, r = "", {"status": "fail", "step": "检测异常", "error": str(e)[:120], "ms": 0}
                    if not key:
                        continue
                    with PROBE_LOCK:
                        PROBE["results"][key] = r
                        PROBE["done"] += 1
                    save_probe()
        finally:
            with PROBE_LOCK:
                PROBE["running"] = False
                PROBE["finished"] = time.strftime("%Y%m%d-%H%M%S")
            save_probe()

    threading.Thread(target=worker, daemon=True).start()
    return True, len(sources)


# ---------------------------------------------------------------- 凭据（Cookie）
CRED_FILE = os.path.join(DATA, "creds.json")


def load_cred(key):
    try:
        with open(CRED_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d.get(str(key)) or {}
    except Exception:
        return {}


# ---------------------------------------------------------------- 代理设置（后台可配）
PROXY_FILE = os.path.join(DATA, "proxy.json")
PROXY_CACHE = {"mtime": 0, "map": None}


def proxy_map():
    """读 data/proxy.json；后台改了立即生效（按 mtime 缓存）"""
    try:
        st = os.stat(PROXY_FILE)
    except OSError:
        PROXY_CACHE.update(mtime=0, map=None)
        return None
    if PROXY_CACHE["mtime"] == st.st_mtime:
        return PROXY_CACHE["map"]
    pm = None
    try:
        with open(PROXY_FILE, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        if d.get("enabled") and str(d.get("url") or "").strip():
            url = str(d["url"]).strip()
            pm = {"http": url, "https": url}
    except Exception:
        pm = None
    PROXY_CACHE.update(mtime=st.st_mtime, map=pm)
    return pm


def rget(url, **kw):
    pm = proxy_map()
    if pm and "proxies" not in kw:
        kw["proxies"] = pm
    return requests.get(url, **kw)


# ---------------------------------------------------------------- 直播聚合
LIVE_CACHE = {"ts": 0.0, "m3u": "", "txt": ""}
LIVE_LOCK = threading.Lock()


def _parse_live_text(text, fallback):
    """把 m3u / tvbox txt 解析成 [(名称, 地址)]，过滤更新时间之类的伪频道"""
    out = []
    if "#EXTM3U" in text:
        cur = ""
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            if s.startswith("#EXTINF"):
                m = re.search(r",(.+)$", s)
                cur = m.group(1).strip() if m else ""
            elif s.startswith("#"):
                continue
            else:
                if not _is_junk_channel(cur):
                    out.append((cur or fallback, s))
                cur = ""
        return out
    genre = ""
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.endswith("#genre#"):
            genre = s[: -len("#genre#")].strip(",").strip()
            continue
        if genre in ("\U0001f558\ufe0f\u66f4\u65b0\u65f6\u95f4", "\u66f4\u65b0\u65f6\u95f4"):
            continue
        if "," in s:
            name, _, url = s.partition(",")
            name = name.strip()
        else:
            name, url = fallback, s
        if _is_junk_channel(name):
            continue
        out.append((name or fallback, url.strip()))
    return out


def _is_junk_channel(name):
    n = (name or "").strip()
    if not n:
        return False
    if n.lower() in ("url", "\u66f4\u65b0\u65f6\u95f4"):
        return True
    if re.match(r"^\d{4}-\d{2}-\d{2}", n):
        return True
    return False


def build_live(want_m3u=True):
    key = "m3u" if want_m3u else "txt"
    with LIVE_LOCK:
        if time.time() - LIVE_CACHE["ts"] < 120 and LIVE_CACHE[key]:
            return LIVE_CACHE[key]
    try:
        with open(config_path(), "r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}
    chans, seen = [], set()
    for i, l in enumerate(cfg.get("lives") or []):
        url = str((l or {}).get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        fallback = str(l.get("name") or ("直播%d" % (i + 1)))
        try:
            r = rget(url, timeout=(6, 20), verify=False, headers={"User-Agent": UA})
            text = r.content.decode("utf-8", "replace")
        except Exception:
            continue
        for nm, u in _parse_live_text(text, fallback):
            if not u.startswith(("http://", "https://", "rtmp://", "rtsp://")):
                continue
            if u in seen:
                continue
            seen.add(u)
            chans.append(((nm or fallback).replace(",", " ").strip(), u))
    if want_m3u:
        body = ["#EXTM3U"]
        for nm, u in chans:
            body.append('#EXTINF:-1 tvg-name="%s",%s' % (nm, nm))
            body.append(u)
        out = "\n".join(body) + "\n"
    else:
        lines = []
        for nm, u in chans:
            if not lines:
                lines.append("直播#genre#")
            lines.append("%s,%s" % (nm, u))
        out = "\n".join(lines) + "\n"
    with LIVE_LOCK:
        LIVE_CACHE["ts"] = time.time()
        LIVE_CACHE[key] = out
    return out


# ---------------------------------------------------------------- 源站诊断
HOST_ASSIGN = re.compile(
    r"(?:self\.)?(?:host|hosturl|host_url|base|baseurl|base_url|api|apiurl|api_url|"
    r"site|siteurl|site_url|domain|mainurl|main_url)\s*=\s*[\"'](https?://[^\"'\s]+)",
    re.I,
)


def source_host(path):
    """从 py 源码里猜这个源的主站地址"""
    try:
        text = open(path, "r", encoding="utf-8", errors="replace").read()
    except Exception:
        return None
    m = HOST_ASSIGN.search(text)
    if m:
        return m.group(1)
    urls = re.findall(r"https?://[A-Za-z0-9._-]+", text)
    if not urls:
        return None
    counts = {}
    for u in urls:
        counts[u] = counts.get(u, 0) + 1
    return max(counts.items(), key=lambda kv: kv[1])[0]


def diagnose(key):
    """检查这个源的站点域名：DNS 解析、HTTP 可达性、是否被代理 fake-IP 接管"""
    src = load_sources().get(key)
    if not src:
        return {"ok": False, "error": "源不存在或 py 文件缺失"}
    base = source_host(src["path"])
    if not base:
        return {"ok": False, "error": "源码里没找到站点域名"}
    host = urlparse(base).netloc or base
    out = {"ok": True, "name": src["name"], "host": host, "url": base}
    try:
        out["ip"] = socket.gethostbyname(host)
    except Exception as e:
        out["ip"] = ""
        out["dnsError"] = str(e)[:120]
    t0 = time.time()
    try:
        r = rget(base, timeout=(6, 12), verify=False, headers={"User-Agent": UA})
        out.update(status=r.status_code, ms=int((time.time() - t0) * 1000))
    except Exception as e:
        out.update(status=0, ms=int((time.time() - t0) * 1000),
                   error="%s: %s" % (type(e).__name__, str(e)[:160]))
    ip = out.get("ip") or ""
    hints = []
    if ip.startswith("198.18."):
        hints.append("DNS 解析到 198.18.x（代理软件的 fake-IP）：请求是被代理接管的，域名大概率被代理规则拦或节点连不上")
    if "CERTIFICATE_VERIFY_FAILED" in (out.get("error") or ""):
        hints.append("证书校验失败（源站证书过期/自签），一般不影响播放")
    if out.get("status"):
        hints.append("站点 HTTP 可达，源还可能因为接口改版而返回空内容")
    elif not hints:
        hints.append("站点连不上：域名已停用/被墙，或本机网络问题")
    out["hint"] = "；".join(hints)
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "TVBoxPlayer/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")

    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.cors()
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def send_bytes(self, data, ctype="text/plain; charset=utf-8", code=200):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.cors()
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 4 * 1024 * 1024:
            raise ValueError("请求体过大")
        raw = self.rfile.read(n) if n > 0 else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def base(self):
        if PUBLIC_BASE:
            return PUBLIC_BASE
        host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").strip()
        if not host:
            host = "127.0.0.1:%d" % PORT
        return "http://" + host

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        try:
            if u.path in ("/", "/health"):
                return self.send_json({"ok": True, "service": "tvbox-player",
                                       "sources": len(load_sources())})
            if u.path == "/api/sources":
                items = sorted(load_sources().values(), key=lambda x: (x["group"], x["name"]))
                out = []
                for it in items:
                    d = dict(it)
                    d.pop("path", None)
                    out.append(d)
                return self.send_json({"sources": out})
            if u.path == "/api/probe/status":
                with PROBE_LOCK:
                    return self.send_json({
                        "running": PROBE["running"], "done": PROBE["done"],
                        "total": PROBE["total"], "started": PROBE["started"],
                        "finished": PROBE["finished"],
                        "results": dict(PROBE["results"]),
                    })
            if u.path == "/api/diag":
                qs = {k: v[0] for k, v in parse_qs(u.query).items()}
                return self.send_json(diagnose(qs.get("key") or ""))
            if u.path == "/api/probe/result":
                qs = {k: v[0] for k, v in parse_qs(u.query).items()}
                with PROBE_LOCK:
                    return self.send_json({"result": PROBE["results"].get(qs.get("key") or "")})
            if u.path in ("/live.m3u", "/live.txt", "/live"):
                return self.handle_live(u)
            if u.path in ("/cms", "/api.php/provide/vod", "/api.php/provide/vod/"):
                return self.handle_cms(u)
            if u.path == "/r":
                return self.handle_redirect(u)
            if u.path in ("/parse", "/parse/"):
                return self.handle_parse(u)
            if u.path == "/p":
                return self.handle_proxy(u)
            if u.path == "/proxy":
                return self.handle_local_proxy(u)
            return self.send_json({"error": "not found"}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            body = self.body_json()
        except Exception as e:
            return self.send_json({"error": "请求体解析失败: %s" % e}, 400)
        try:
            if u.path in ("/api/probe/start", "/api/probe/run"):
                keys = body.get("keys") or ([body.get("key")] if body.get("key") else [])
                started, total = start_probe(keys)
                return self.send_json({"ok": True, "started": started, "total": total,
                                       "on_demand": bool(keys)})
            key = str(body.get("key") or "")
            method = u.path.rsplit("/", 1)[-1]
            if method == "home":
                r = call_source(key, "home", [], 55)
                if not r.get("ok"):
                    return self.send_json(r)
                d = r.get("data") or {}
                home = d.get("home") or {}
                video = d.get("video") or {}
                if isinstance(home, str):
                    try:
                        home = json.loads(home)
                    except Exception:
                        home = {}
                classes = home.get("class") or home.get("classes") or []
                items = (video.get("list") if isinstance(video, dict) else None) or home.get("list") or []
                fallback = None
                # 很多源首页不给列表、只给分类：自动回退到第一个分类，避免「首页空」
                if not items and isinstance(classes, list) and classes:
                    tid = str((classes[0] or {}).get("type_id") or "")
                    if tid:
                        c = call_source(key, "categoryContent", [tid, "1", False, {}], 55)
                        if c.get("ok"):
                            cd = _as_dict(c.get("data"))
                            got = cd.get("list") or []
                            if got:
                                items = got
                                fallback = (classes[0] or {}).get("type_name") or tid
                return self.send_json({
                    "ok": True, "ms": r.get("ms"),
                    "classes": classes,
                    "filters": home.get("filters") or {},
                    "list": items,
                    "fallback": fallback,
                })
            if method == "category":
                tid = str(body.get("tid") or "")
                pg = str(body.get("pg") or "1")
                ext = body.get("extend") or {}
                r = call_source(key, "categoryContent", [tid, pg, False, ext], 55)
                if not r.get("ok"):
                    return self.send_json(r)
                d = r.get("data") or {}
                if isinstance(d, str):
                    d = json.loads(d)
                return self.send_json({
                    "ok": True, "ms": r.get("ms"),
                    "list": d.get("list") or [],
                    "page": d.get("page") or pg,
                    "pagecount": d.get("pagecount") or 1,
                })
            if method == "search":
                wd = str(body.get("wd") or "").strip()
                if not wd:
                    return self.send_json({"ok": False, "error": "请输入片名"})
                r = call_source(key, "searchContent", [wd, True], 55)
                if not r.get("ok"):
                    return self.send_json(r)
                d = r.get("data") or {}
                if isinstance(d, str):
                    d = json.loads(d)
                return self.send_json({"ok": True, "ms": r.get("ms"),
                                       "list": d.get("list") or []})
            if method == "detail":
                vid = str(body.get("id") or "")
                r = call_source(key, "detailContent", [[vid]], 45)
                if not r.get("ok"):
                    return self.send_json(r)
                d = r.get("data") or {}
                if isinstance(d, str):
                    d = json.loads(d)
                lst = d.get("list") or []
                if not lst:
                    return self.send_json({"ok": False, "error": "详情为空"})
                return self.send_json({"ok": True, "ms": r.get("ms"),
                                       "vod": normalize_detail(lst[0])})
            if method == "play":
                return self.api_play(body)
            return self.send_json({"error": "not found"}, 404)
        except Exception as e:
            return self.send_json({"ok": False, "error": str(e)}, 500)

    def api_play(self, body):
        return self.send_json(self.resolve_play(body))

    def resolve_play(self, body):
        """把 playerContent 的结果解析成可播放地址（纯计算，不写响应）"""
        key = str(body.get("key") or "")
        flag = str(body.get("flag") or "")
        vid = str(body.get("id") or "")
        base = self.base()
        r = call_source(key, "playerContent", [flag, vid, []], 40, base=base)
        if not r.get("ok"):
            return r
        d = r.get("data") or {}
        if isinstance(d, str):
            try:
                d = json.loads(d)
            except Exception:
                d = {"url": d}
        url, headers = split_url_headers(d.get("url") or d.get("playUrl") or "", d.get("header"))
        if not url:
            return {"ok": False, "error": "播放地址为空", "raw": d}
        # 源在容器里拿到的 127.0.0.1:8000 地址，换成浏览器可达的地址
        for pref in ("http://127.0.0.1:8000", "http://localhost:8000",
                     "http://127.0.0.1:%d" % PORT, "http://localhost:%d" % PORT):
            if url.startswith(pref):
                url = base + url[len(pref):]
                break
        # 源自带本地代理（服务端 getProxyUrl）
        if url.startswith(base + "/proxy") or url.startswith(base + "/p?"):
            sep = "&" if "?" in url else "?"
            if "key=" not in url:
                url = url + sep + "key=" + quote(key, safe="")
            return {"ok": True, "mode": "local", "url": url,
                    "title": body.get("name") or "", "ms": r.get("ms")}
        parse = int(d.get("parse") or 0)
        direct, ctype = (True, "") if parse == 0 else probe_direct(url, headers)
        if direct is False:
            found = sniff_play_url(url, headers)
            if found:
                url, headers = found
                direct, ctype = probe_direct(url, headers)
                if direct is None:
                    direct = True
        if direct is False:
            return {"ok": True, "mode": "parse", "url": url,
                    "needParse": True, "header": headers,
                    "title": body.get("name") or "",
                    "error": "该线路返回的是网页，未能自动提取视频直链（可复制地址到外部播放器或电视端）",
                    "ms": r.get("ms")}
        pu = proxy_url(url, headers, base)
        fmt = "hls" if ("mpegurl" in (ctype or "") or ".m3u8" in url.lower()
                        or d.get("format") == "application/vnd.apple.mpegurl") else "file"
        return {"ok": True, "mode": "direct", "url": url, "proxy": pu,
                "header": headers, "format": fmt, "parse": parse,
                "contentType": ctype, "title": body.get("name") or "",
                "ms": r.get("ms")}

    # ---------------- 302 直连（客户端自己拉流，服务端不转发）
    def redirect_to(self, url, code=302):
        self.send_response(code)
        self.send_header("Location", url)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.cors()
        self.end_headers()

    def handle_parse(self, u):
        """FongMi/OK影视 parses.type=1 的 JSON 解析桥。

        官方常见格式是把待解析 URL 拼到 parses.url 后面；这里兼容：
          /parse?url=<url>
          /parse?url=<prefix><suffix>
          /parse/<url 或后缀>
        返回 {"url": ...}。媒体直链原样回，网页地址优先通用嗅探，
        嗅探失败则给 /r?u=... 重定向兜底。
        """
        qs = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        target = (qs.get("url") or qs.get("u") or "").strip()
        suffix = u.path[len("/parse"):].lstrip("/")
        if suffix:
            # 若 path 本身是完整 URL，则还原 http(s):// 前缀
            if suffix.startswith(("http:/", "https:/")) and "://" not in suffix:
                suffix = suffix.replace("http:/", "http://", 1).replace("https:/", "https://", 1)
            if suffix.startswith(("http://", "https://")):
                target = suffix
            else:
                target = target + suffix
        elif target and qs.get("id") and target.endswith("="):
            target = target + qs.get("id")
        if not target:
            return self.send_json({"url": "", "error": "missing url"}, 400)
        if target.startswith("//"):
            target = "https:" + target
        if not target.startswith(("http://", "https://")):
            return self.send_json({"url": "", "error": "bad url"}, 400)
        # 纯媒体直链无需再解析，直接返回给客户端
        low = target.split("?")[0].lower()
        if re.search(r"\.(m3u8|m3u|mp4|flv|ts|mkv|mov|m4a|mp3|aac|mpd)$", low):
            return self.send_json({"url": target, "parse": 0})
        # 网页地址：优先用本服务通用嗅探，再失败则交给 /r 兜底
        headers = {"User-Agent": UA}
        found = sniff_play_url(target, headers)
        if found:
            return self.send_json({"url": found[0], "parse": 0,
                                  "header": found[1], "mode": "sniff"})
        return self.send_json({
            "url": self.base() + "/r?u=" + quote(target, safe=""),
            "parse": 0,
            "mode": "redirect",
            "note": "交给 TVBox-LAN /r 二次解析",
        })

    def handle_redirect(self, u):
        qs = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        raw = (qs.get("u") or "").strip()
        if raw:
            target = raw
            if not target.startswith(("http://", "https://")):
                pad = "=" * (-len(raw) % 4)
                try:
                    target = base64.urlsafe_b64decode(raw + pad).decode("utf-8", "ignore")
                except Exception:
                    target = ""
            if not target.startswith(("http://", "https://")):
                return self.send_bytes("bad url", "text/plain", 400)
            return self.redirect_to(target)
        key = (qs.get("key") or "").strip()
        if not key:
            return self.send_bytes("missing key or u", "text/plain; charset=utf-8", 400)
        res = self.resolve_play({"key": key, "flag": qs.get("flag") or "",
                                 "id": qs.get("id") or "", "name": qs.get("name") or ""})
        target = res.get("url") or ""
        if not res.get("ok") or not target.startswith(("http://", "https://")):
            return self.send_bytes("resolve failed: %s" % (res.get("error") or "empty url"),
                                   "text/plain; charset=utf-8", 502)
        return self.redirect_to(target)

    # ---------------- 播放代理
    def handle_proxy(self, u):
        qs = parse_qs(u.query)
        url = unquote((qs.get("u") or [""])[0])
        if not url.startswith(("http://", "https://")):
            return self.send_bytes("bad url", "text/plain", 400)
        headers = {}
        hraw = (qs.get("h") or [""])[0]
        if hraw:
            pad = "=" * (-len(hraw) % 4)
            try:
                headers = json.loads(base64.urlsafe_b64decode(hraw + pad).decode("utf-8"))
            except Exception:
                headers = {}
        if not any(k.lower() == "user-agent" for k in headers):
            headers["User-Agent"] = UA
        hdrs = dict(headers)
        rng = self.headers.get("Range")
        if rng:
            hdrs["Range"] = rng
        try:
            r = rget(url, headers=hdrs, timeout=(10, 40), stream=True,
                             verify=False, allow_redirects=True)
        except Exception as e:
            return self.send_bytes("upstream error: %s" % e, "text/plain", 502)
        try:
            ctype = (r.headers.get("Content-Type") or "").lower()
            is_hls = "mpegurl" in ctype or ".m3u8" in url.lower() or url.lower().split("?")[0].endswith(".m3u")
            if is_hls:
                text = r.content.decode("utf-8", "replace")
                if not text.lstrip().startswith("#EXTM3U"):
                    # 可能被跳转到了错误页
                    return self.send_bytes(text[:2000], ctype or "text/plain", 200)
                body = self.rewrite_m3u8(text, r.url or url, hraw)
                return self.send_bytes(body, "application/vnd.apple.mpegurl")
            code = r.status_code if r.status_code in (200, 206, 416) else r.status_code
            self.send_response(code)
            for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                if r.headers.get(k):
                    self.send_header(k, r.headers[k])
            if not r.headers.get("Content-Length"):
                self.send_header("Transfer-Encoding", "chunked")
            self.cors()
            self.end_headers()
            try:
                if r.headers.get("Content-Length"):
                    for chunk in r.iter_content(64 * 1024):
                        if chunk:
                            self.wfile.write(chunk)
                else:
                    for chunk in r.iter_content(64 * 1024):
                        if not chunk:
                            continue
                        self.wfile.write(("%X\r\n" % len(chunk)).encode())
                        self.wfile.write(chunk)
                        self.wfile.write(b"\r\n")
                    self.wfile.write(b"0\r\n\r\n")
            except Exception:
                pass
        finally:
            try:
                r.close()
            except Exception:
                pass

    def rewrite_m3u8(self, text, base_url, hraw):
        base = self.base()

        def hdrs():
            if hraw:
                pad = "=" * (-len(hraw) % 4)
                try:
                    return json.loads(base64.urlsafe_b64decode(hraw + pad).decode("utf-8"))
                except Exception:
                    return {}
            return {}

        hh = hdrs()
        out = []
        for line in text.splitlines():
            s = line.strip()
            if not s:
                out.append(line)
                continue
            if s.startswith("#"):
                def repl(m):
                    target = urljoin(base_url, m.group(1))
                    if target.startswith(("http://", "https://")):
                        return 'URI="%s"' % proxy_url(target, hh, base)
                    return m.group(0)
                out.append(re.sub(r'URI="([^"]+)"', repl, line))
            else:
                target = urljoin(base_url, s)
                if target.startswith(("http://", "https://")):
                    out.append(proxy_url(target, hh, base))
                else:
                    out.append(line)
        return "\n".join(out) + "\n"

    def handle_local_proxy(self, u):
        qs = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        key = qs.pop("key", "")
        if not key:
            return self.send_bytes("missing key", "text/plain", 400)
        r = call_source(key, "localProxy", [qs], 40)
        d = r.get("data")
        if not r.get("ok") or not isinstance(d, (list, tuple)) or len(d) < 3:
            return self.send_bytes("localProxy error: %s" % (r.get("error") or d), "text/plain", 502)
        status, ctype, body = d[0], d[1], d[2]
        if isinstance(body, dict) and "__b64__" in body:
            body = base64.b64decode(body["__b64__"])
        if isinstance(body, str):
            body = body.encode("utf-8")
        if "mpegurl" in str(ctype or "").lower() and body.lstrip().startswith(b"#EXTM3U"):
            text = body.decode("utf-8", "replace")
            base_url = qs.get("url") or ""
            if not base_url.startswith("http"):
                pad = "=" * (-len(base_url) % 4)
                try:
                    dec = base64.b64decode(base_url + pad).decode("utf-8", "ignore")
                    if dec.startswith(("http://", "https://")):
                        base_url = dec
                except Exception:
                    pass
            text = self.rewrite_m3u8(text, base_url, "")
            return self.send_bytes(text, "application/vnd.apple.mpegurl")
        return self.send_bytes(body, ctype or "application/octet-stream", int(status or 200))


    # ---------------- 苹果CMS 兼容接口（猫影视 / 影视仓 / 其他只认 CMS JSON 的壳）
    def cms_query(self, u):
        return {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}

    def handle_cms(self, u):
        qs = self.cms_query(u)
        key = (qs.get("key") or qs.get("k") or "").strip()
        if not key:
            return self.send_json({"code": 0, "msg": "缺少 key 参数（?key=站点key）", "list": []})
        ac = (qs.get("ac") or "list").lower()
        tid = str(qs.get("t") or "").strip()
        wd = str(qs.get("wd") or qs.get("search") or "").strip()
        ids = str(qs.get("ids") or qs.get("id") or "").strip()
        try:
            pg = max(1, int(qs.get("pg") or qs.get("page") or 1))
        except Exception:
            pg = 1

        def fmt_from(classes):
            out = []
            for c in classes or []:
                if not isinstance(c, dict):
                    continue
                out.append({"type_id": str(c.get("type_id") or ""),
                            "type_name": str(c.get("type_name") or c.get("type_id") or "")})
            return out

        def short(it):
            return {
                "vod_id": str(it.get("vod_id") or ""),
                "vod_name": str(it.get("vod_name") or ""),
                "vod_pic": str(it.get("vod_pic") or ""),
                "vod_remarks": str(it.get("vod_remarks") or it.get("vod_year") or ""),
                "type_id": str(it.get("type_id") or tid or ""),
                "type_name": str(it.get("type_name") or ""),
            }

        def play_link(ep_url, flag):
            """给客户端返回能直接拉起播放的地址：直链原样给，网页地址给 /r（302）

            这样客户端拿到的永远是「自己连源站」，服务端只做一次 302，不转发媒体流。
            """
            url = str(ep_url or "").strip()
            if not url.startswith(("http://", "https://")):
                return url
            low = url.split("?")[0].lower()
            if re.search(r".(m3u8|m3u|mp4|flv|ts|mkv|mov|m4a|mp3|aac|mpd)$", low):
                return url
            if re.match(r"^https?://(127.0.0.1|localhost)(:d+)?/", url):
                url = self.base() + re.sub(r"^https?://(127.0.0.1|localhost)(:d+)?", "", url)
                return url
            q = {"key": key, "flag": flag, "id": url}
            return self.base() + "/r?" + "&".join(
                "%s=%s" % (k, quote(str(v), safe="")) for k, v in q.items())

        def full(vod):
            nd = normalize_detail(vod) or {}
            lines = nd.get("lines") or []
            froms, urls = [], []
            for i, line in enumerate(lines):
                flag = str(line.get("name") or ("线路%d" % (i + 1)))
                froms.append(flag)
                segs = []
                for ep in line.get("episodes") or []:
                    nm = str(ep.get("name") or "").replace("$", " ").replace("#", " ").strip()
                    segs.append("%s$%s" % (nm or ("第%d集" % (len(segs) + 1)),
                                           play_link(ep.get("url"), flag)))
                urls.append("#".join(segs))
            item = short(vod)
            item.update({
                "vod_year": str(vod.get("vod_year") or ""),
                "vod_area": str(vod.get("vod_area") or ""),
                "vod_lang": str(vod.get("vod_lang") or ""),
                "vod_actor": str(vod.get("vod_actor") or ""),
                "vod_director": str(vod.get("vod_director") or ""),
                "vod_content": str(nd.get("content") or vod.get("vod_content") or ""),
                "vod_play_from": "$$$".join(froms),
                "vod_play_url": "$$$".join(urls),
            })
            return item

        def respond(items, page=pg, pagecount=None, classes=None):
            body = {"code": 1, "msg": "数据列表", "page": page,
                    "pagecount": pagecount or page, "limit": "20",
                    "total": len(items), "list": items}
            if classes is not None:
                body["class"] = fmt_from(classes)
            return self.send_json(body)

        try:
            if wd:
                r = call_source(key, "searchContent", [wd, False], 55, base=self.base())
                if not r.get("ok"):
                    return self.send_json({"code": 0, "msg": r.get("error") or "搜索失败", "list": []})
                d = _as_dict(r.get("data"))
                return respond([full(v) for v in (d.get("list") or [])])

            if ids:
                out = []
                for vid in [x for x in ids.split(",") if x.strip()]:
                    r = call_source(key, "detailContent", [vid.strip()], 45, base=self.base())
                    if not r.get("ok"):
                        continue
                    d = _as_dict(r.get("data"))
                    for v in (d.get("list") or []):
                        out.append(full(v))
                return respond(out)

            r = call_source(key, "home", [], 55, base=self.base())
            if not r.get("ok"):
                return self.send_json({"code": 0, "msg": r.get("error") or "首页失败", "list": []})
            hd = _as_dict(r.get("data"))
            home = _as_dict(hd.get("home") or hd.get("homeContent"))
            video = _as_dict(hd.get("video"))
            classes = home.get("class") or home.get("classes") or []

            if ac in ("detail", "videolist"):
                if tid:
                    c = call_source(key, "categoryContent", [tid, str(pg), False, {}], 55, base=self.base())
                    if not c.get("ok"):
                        return self.send_json({"code": 0, "msg": c.get("error") or "分类失败", "list": []})
                    cd = _as_dict(c.get("data"))
                    lst = cd.get("list") or []
                    out = []
                    for v in lst:
                        rr = call_source(key, "detailContent", [str(v.get("vod_id") or "")], 45, base=self.base())
                        if not rr.get("ok"):
                            out.append(short(v))
                            continue
                        dd = _as_dict(rr.get("data"))
                        vl = dd.get("list") or []
                        out.append(full(vl[0]) if vl else short(v))
                    return respond(out, classes=classes)
                return respond([], classes=classes)

            if tid:
                c = call_source(key, "categoryContent", [tid, str(pg), False, {}], 55, base=self.base())
                if not c.get("ok"):
                    return self.send_json({"code": 0, "msg": c.get("error") or "分类失败", "list": []})
                cd = _as_dict(c.get("data"))
                lst = cd.get("list") or []
                pc = int(cd.get("pagecount") or 0) or (pg if len(lst) >= 20 else pg)
                return respond([short(v) for v in lst], pagecount=pc, classes=classes)

            items = video.get("list") or home.get("list") or []
            if not items and classes:
                first = str((classes[0] or {}).get("type_id") or "")
                if first:
                    c = call_source(key, "categoryContent", [first, "1", False, {}], 55, base=self.base())
                    if c.get("ok"):
                        items = _as_dict(c.get("data")).get("list") or []
            return respond([short(v) for v in items], classes=classes)
        except Exception as e:
            return self.send_json({"code": 0, "msg": str(e)[:200], "list": []})

    # ---------------- 直播聚合（把 lives 里的 txt/m3u 合成一份）
    def handle_live(self, u):
        m3u = u.path != "/live.txt"
        text = build_live(m3u)
        if m3u:
            return self.send_bytes(text, "application/vnd.apple.mpegurl")
        return self.send_bytes(text, "text/plain; charset=utf-8")

class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # 播放器会频繁中断分片请求，不当作错误刷屏
        pass

class DualStackQuietServer(QuietServer):
    address_family = socket.AF_INET6

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except OSError:
            pass
        super().server_bind()


def start_server():
    ensure_dirs()
    load_probe()
    httpd = None
    if HOST in ("0.0.0.0", "", "::") and getattr(socket, "has_ipv6", False):
        try:
            httpd = DualStackQuietServer(("::", PORT), Handler)
        except OSError:
            httpd = None
    if httpd is None:
        httpd = QuietServer((HOST, PORT), Handler)
    print("tvbox-player on %s:%d, sources=%s" % (HOST, PORT, len(load_sources())), flush=True)
    return httpd


def main():
    httpd = start_server()
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()

    main()

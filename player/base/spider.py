# -*- coding: utf-8 -*-
"""TVBox Python 源的 base.spider 兼容层（服务端试播用）

只实现试播需要的能力：HTTP 请求、缓存、日志、代理 URL。
不做完整 Android 外壳模拟。
"""

import hashlib
import json
import os
import sys
import threading
import time

try:
    import requests
except Exception:  # pragma: no cover
    requests = None

DEFAULT_UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/116.0.0.0 Mobile Safari/537.36"
)

CACHE_DIR = os.environ.get("TVBOX_CACHE_DIR") or os.path.join(
    os.environ.get("ROOT", "/srv"), "data", "cache"
)
PLAYER_BASE = (os.environ.get("PLAYER_BASE") or "http://127.0.0.1:8000").rstrip("/")

# 后台「凭据」里填的 Cookie / UA，由 player 通过环境变量传进来
CRED_COOKIE = (os.environ.get("TVBOX_CRED_COOKIE") or "").strip()
CRED_UA = (os.environ.get("TVBOX_CRED_UA") or "").strip()
COOKIE_KEYS = ("cookie", "ck", "cookies", "token", "authorization", "auth")

_cache_lock = threading.Lock()


def _cache_path(key):
    h = hashlib.sha1(str(key).encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, h + ".json")


class Spider(object):
    # 常见类属性，子类常常直接覆盖
    host = ""
    header = {"User-Agent": DEFAULT_UA}
    headers = {"User-Agent": DEFAULT_UA}
    timeout = 15
    verify = True
    extend = ""

    def __init__(self, *args, **kwargs):
        if args:
            self.extend = args[0]
        elif "extend" in kwargs:
            self.extend = kwargs.get("extend") or ""
        hdr = type(self).header
        if isinstance(hdr, dict):
            self.header = dict(hdr)
            self.header.setdefault("User-Agent", DEFAULT_UA)
        hds = type(self).headers
        if isinstance(hds, dict):
            self.headers = dict(hds)
        self.session = None

    # ---------------- 生命周期 ----------------
    def init(self, extend=""):
        return None

    def destroy(self):
        sess = getattr(self, "session", None)
        if sess is not None:
            try:
                sess.close()
            except Exception:
                pass

    def getName(self):
        return type(self).__name__

    def getDependence(self):
        return []

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return any(u.split("?")[0].endswith(x) for x in (".m3u8", ".mp4", ".flv", ".mkv", ".ts"))

    def manualVideoCheck(self):
        return False

    # ---------------- 日志 ----------------
    def log(self, msg):
        try:
            sys.stderr.write("[spider] %s\n" % (msg,))
            sys.stderr.flush()
        except Exception:
            pass

    # ---------------- HTTP ----------------
    def _req_headers(self, headers):
        if headers is None:
            headers = getattr(self, "headers", None)
            if not isinstance(headers, dict):
                headers = getattr(self, "header", None)
        if not isinstance(headers, dict):
            headers = {}
        h = dict(headers or {})
        if not any(str(k).lower() == "user-agent" for k in h):
            h["User-Agent"] = CRED_UA or getattr(self, "ua", None) or DEFAULT_UA
        if CRED_COOKIE and not any(str(k).lower() == "cookie" for k in h):
            h["Cookie"] = CRED_COOKIE
        return h

    def fetch(self, url, headers=None, timeout=None, verify=True, **kwargs):
        if requests is None:
            return None
        method = kwargs.pop("method", None)
        data = kwargs.get("data")
        if method is None:
            method = "POST" if data is not None else "GET"
        try:
            to = timeout or getattr(self, "timeout", 15) or 15
            h = self._req_headers(headers)
            if not verify:
                try:
                    requests.packages.urllib3.disable_warnings()
                except Exception:
                    pass
            sess = getattr(self, "session", None)
            if sess is not None and hasattr(sess, "request"):
                return sess.request(method.upper(), url, headers=h, timeout=to,
                                    verify=verify, **kwargs)
            return requests.request(method.upper(), url, headers=h, timeout=to,
                                    verify=verify, **kwargs)
        except Exception as e:
            self.log("fetch fail %s :: %s" % (str(url)[:160], e))
            return None

    def get(self, url, headers=None, **kwargs):
        kwargs.setdefault("method", "GET")
        return self.fetch(url, headers=headers, **kwargs)

    def post(self, url, data=None, headers=None, **kwargs):
        kwargs.setdefault("method", "POST")
        return self.fetch(url, headers=headers, data=data, **kwargs)

    # ---------------- 缓存 ----------------
    def getCache(self, key):
        # 没有缓存时，用后台配置的 Cookie 兜底（很多源第一句就是 cookie = self.getCache("cookie")）
        if CRED_COOKIE and str(key).strip().lower() in COOKIE_KEYS:
            p0 = _cache_path(key)
            if not os.path.exists(p0):
                return CRED_COOKIE
        p = _cache_path(key)
        try:
            with open(p, "r", encoding="utf-8") as f:
                obj = json.load(f)
            # 过期检查
            if obj.get("exp") and obj["exp"] < time.time():
                return ""
            return obj.get("v", "")
        except Exception:
            return ""

    def setCache(self, key, value, expire=None):
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            exp = 0
            if expire:
                try:
                    exp = time.time() + float(expire)
                except Exception:
                    exp = 0
            tmp = _cache_path(key) + ".tmp"
            with _cache_lock:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({"v": value, "exp": exp}, f, ensure_ascii=False)
                os.replace(tmp, _cache_path(key))
            return True
        except Exception as e:
            self.log("setCache fail: %s" % e)
            return False

    # ---------------- 代理 ----------------
    def getProxyUrl(self, local=True):
        return PLAYER_BASE + "/proxy?do=py"

    def _proxy_params(self, param):
        """把 localProxy 的 param 规范化成 dict，兼容 URL / base64 / dict。"""
        import base64 as _b64
        import urllib.parse as _up
        if isinstance(param, dict):
            return dict(param)
        s = str(param or "")
        if not s:
            return {}
        if "://" in s:
            q = _up.urlparse(s).query
            if q:
                return {k: v[-1] for k, v in _up.parse_qs(q, keep_blank_values=True).items()}
            return {"url": s}
        if "=" in s and any(k in s for k in ("url", "type", "do", "siteKey")):
            return {k: v[-1] for k, v in _up.parse_qs(s, keep_blank_values=True).items()}
        try:
            pad = "=" * (-len(s) % 4)
            dec = _b64.urlsafe_b64decode(s + pad).decode("utf-8", "ignore")
            if "://" in dec:
                return {"url": dec}
            if "=" in dec:
                return {k: v[-1] for k, v in _up.parse_qs(dec, keep_blank_values=True).items()}
        except Exception:
            pass
        return {"url": s}

    def _proxy_fetch(self, url, typ="media"):
        u = self._proxy_params(url).get("url") or str(url or "")
        if not u.startswith(("http://", "https://")):
            return [404, "text/plain", b"bad proxy url"]
        try:
            r = requests.get(u, headers={"User-Agent": DEFAULT_UA},
                             timeout=25, verify=False, allow_redirects=True)
            ctype = r.headers.get("Content-Type") or ""
            if typ == "m3u8" or "mpegurl" in ctype.lower() or ".m3u8" in u.lower():
                body = self._rewrite_m3u8_content(r.text, r.url or u)
                return [200, "application/vnd.apple.mpegurl", body.encode("utf-8")]
            return [r.status_code, ctype or "application/octet-stream", r.content]
        except Exception as e:
            self.log("proxy fetch fail %s :: %s" % (u[:120], e))
            return [502, "text/plain", str(e).encode("utf-8")]

    def _rewrite_m3u8_content(self, text, base_url):
        out = []
        for line in (text or "").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                out.append(line)
                continue
            try:
                target = requests.compat.urljoin(base_url, s)
            except Exception:
                out.append(line)
                continue
            out.append(PLAYER_BASE + "/p?u=" + requests.utils.quote(target, safe="")
                       if target.startswith(("http://", "https://")) else line)
        return "\n".join(out) + "\n"

    def proxyM3u8(self, param):
        return self._proxy_fetch(param, "m3u8")

    def proxyMedia(self, param):
        return self._proxy_fetch(param, "media")

    def proxyTs(self, param):
        return self._proxy_fetch(param, "ts")

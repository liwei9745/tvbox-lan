#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多空壳配置生成（纯标准库）

一次数据、多种输出：
  tvbox  —— TVBox / 影视仓 / OK影视 / FongMi（相对 api，客户端按配置地址解析）
  ok     —— OK影视：在 tvbox 基础上补齐 parses/flags，兼容性最好
  tgyy   —— 天光云影：TVBox 系字段 + 绝对 py 地址（跨域加载也不会错）
  catvod —— 猫影视：sites 走苹果CMS type=1，api 指向试播服务的 /cms 桥
  live   —— 直播 m3u / tvbox txt
"""

import io
import json
import os
import re
import zipfile
from urllib.parse import quote

FLAGS = ["qq", "iqiyi", "youku", "mgtv", "wasu", "bilibili"]

# 官方 FongMi/OK影视 文档：parses.type=1 = JSON API，客户端把待解析 URL 拼到 url 后面，
# 解析器返回 JSON 的 url 字段。空 parses 对「纯直链源」没问题，但 py 源返回 parse=1/jx=1
# 时客户端就没有可用解析器，表现是「首页能进、点播放失败」。
# 这里给一个默认规则；player_base 为空时（静态生成场景）再用 client base 兜底。
PARSE_DEFAULT = []


def parse_rules(base=None, player_base=""):
    """返回兼容 FongMi/OK影视 的解析规则（至少一条、url 非空）。"""
    pb = (player_base or "").strip().rstrip("/")
    b = (base or "").strip().rstrip("/")
    # 静态生成时 base/pb 可能为空（nginx 靠 Host 自动改写 ./py/）。
    # 解析桥是同机 systemd 服务，固定 18092，避免容器未重启时 ok.json 空 parses。
    host = ""
    if pb:
        host = pb.split("://", 1)[-1].split("/", 1)[0]
    elif b:
        host = b.split("://", 1)[-1].split("/", 1)[0]
    if not host:
        host = os.environ.get("PUBLIC_HOST", "192.168.100.5")
    if host.startswith("["):
        h = host.split("]")[0] + "]"
    elif ":" in host:
        h = host.rsplit(":", 1)[0]
    else:
        h = host
    endpoint = "http://%s:18092/parse?url=" % h
    return [{"name": "TVBox-LAN 解析桥", "type": 1, "url": endpoint, "ext": {"flag": []}}]


def _abs_api(api, base):
    api = str(api or "")
    if api.startswith("./") and base:
        return base.rstrip("/") + "/" + api[2:]
    return api


def _clean_lives(cfg):
    out = []
    for it in cfg.get("lives") or []:
        if not isinstance(it, dict):
            continue
        url = str(it.get("url") or "").strip()
        if not url:
            continue
        out.append({
            "name": str(it.get("name") or "直播源"),
            "type": int(it.get("type") or 0),
            "url": url,
            "playerType": int(it.get("playerType") if it.get("playerType") is not None else 1),
        })
    return out


def _sites(cfg, base=None):
    out = []
    for s in cfg.get("sites") or []:
        it = dict(s)
        # 这些是后台筛选元数据，绝不能进入给客户端的 tvbox.json（来源 URL 可能带 token）
        for _k in ("import_url", "import_name", "import_from", "imported_at", "import_sources"):
            it.pop(_k, None)
        if base:
            it["api"] = _abs_api(it.get("api"), base)
        out.append(it)
    return out


def source_risk(api):
    """静态判断 py 源是否属于 OK影视 兼容雷区。

    返回 dict：java / local / http_server / parse1 / jx1。只要命中就放实验室配置，
    不进 ok-safe.json。文件仍在 www/py，站点名、key、api 全不动。
    """
    p = api if os.path.isabs(str(api or "")) else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "www", str(api or "").lstrip("./"))
    try:
        t = open(p, "r", encoding="utf-8", errors="replace").read()
    except Exception:
        return {"missing": True}
    return {
        "java": bool(re.search(r"^\s*(?:from\s+java|import\s+java|from\s+jnius|import\s+jnius)", t, re.M)),
        "local": bool(re.search(r"127\.0\.0\.1:\d{2,5}|localhost:\d{2,5}", t)),
        "http_server": bool(re.search(r"^\s*(?:from\s+http\.server|import\s+http\.server|from\s+socketserver|import\s+socketserver)", t, re.M)),
        "parse1": bool(re.search(r"[{,]\s*['\"]parse['\"]\s*:\s*1\b", t)),
        "jx1": bool(re.search(r"[{,]\s*['\"]jx['\"]\s*:\s*1\b", t)),
    }


def verified_sites(cfg):
    """读取媒体响应确认白名单。只纳入已收到 HTTP 200/206 媒体字节或合法 HLS 的源。"""
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "data", "playback_verified.json")
    try:
        d = json.load(open(p, "r", encoding="utf-8"))
        keys = set(d.get("keys") or [])
        live = {}
        try:
            live = (json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "liveness.json"), encoding="utf-8")) or {}).get("results") or {}
        except Exception:
            pass
        return [dict(s) for s in cfg.get("sites") or []
                if str(s.get("key") or "") in keys and (live.get(str(s.get("key") or ""), {}).get("status") != "dead")]
    except Exception:
        return []


def build_ok_balanced(cfg, base=None, player_base=""):
    """平衡版：服务端已完成 home/detail/playerContent 复测的源。"""
    sub = dict(cfg)
    sub["sites"] = verified_sites(cfg)
    data = build_ok(sub, base, player_base)
    data["name"] = "TVBox-LAN Balanced"
    return data


def safe_sites(cfg, results=None, include_weak=False, include_unknown=False):
    """按服务端全链路可播检测结果，返回低风险源视图。

    默认只保留 usability.ok 且静态风险扫描未命中的源。数据很保守（当前 4 个），
    但能避免把 parse/java/local 源塞给 OK影视；爸爸可继续用 ok.json 看全部。
    """
    try:
        results = results or {}
        verified = set()
        try:
            vp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "data", "playback_verified.json")
            verified = set((json.load(open(vp, "r", encoding="utf-8")) or {}).get("keys") or [])
        except Exception:
            pass
        if not results:
            p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "data", "usability.json")
            if os.path.exists(p):
                with open(p, "r", encoding="utf-8") as f:
                    results = (json.load(f) or {}).get("results") or {}
        out = []
        for s in cfg.get("sites") or []:
            k = str(s.get("key") or "")
            st = str((results.get(k) or {}).get("status") or "")
            allow = st == "ok" or (include_weak and st in ("weak", "warn")) or (include_unknown and st == "")
            if not allow:
                continue
            risk = source_risk(s.get("api"))
            if any(risk.values()):
                continue
            if verified and k not in verified:
                continue
            out.append(dict(s))
        return out
    except Exception:
        return []


def build_tvbox(cfg, base=None, player_base=""):
    """TVBox / 影视仓 / OK影视 通用格式"""
    return {
        "spider": str(cfg.get("spider") or ""),
        "sites": _sites(cfg, base),
        "lives": _clean_lives(cfg),
        "parses": parse_rules(base, player_base),
        "flags": FLAGS,
    }


def build_ok(cfg, base=None, player_base=""):
    """OK影视：与 tvbox 同构，补齐 header 字段与解析桥"""
    data = build_tvbox(cfg, base, player_base)
    data["name"] = "TVBox-LAN"
    data["wallpaper"] = ""
    return data


def build_ok_safe(cfg, base=None, player_base="", results=None, include_weak=False, include_unknown=False):
    """OK影视安全配置：只发服务端实测可播源，避开 parse/java/local 兼容雷区。"""
    sites = safe_sites(cfg, results, include_weak, include_unknown)
    sub = dict(cfg)
    sub["sites"] = sites
    return build_ok(sub, base, player_base)


def build_tgyy(cfg, base=None, player_base=""):
    """天光云影：TVBox 系字段，py 用绝对地址，直播优先给合并后的 m3u"""
    data = build_tvbox(cfg, base, player_base)
    data["ver"] = 1
    data["name"] = "TVBox-LAN"
    return data


def build_catvod(cfg, base=None, player_base=""):
    """猫影视（CatVod）：sites 用苹果CMS type=1，交给试播服务的 /cms 桥"""
    pb = (player_base or "").rstrip("/")
    sites = []
    for s in cfg.get("sites") or []:
        key = str(s.get("key") or "")
        if not key:
            continue
        api = (pb + "/cms?key=" + quote(key, safe="")) if pb else ""
        sites.append({
            "key": key,
            "name": str(s.get("name") or key),
            "type": 1,
            "api": api,
            "searchable": 1,
            "quickSearch": 1,
            "filterable": 1,
            "ext": "",
        })
    return {
        "spider": str(cfg.get("spider") or ""),
        "wallpaper": "",
        "logo": "",
        "sites": sites,
        "parses": [],
        "flags": FLAGS,
        "lives": _clean_lives(cfg),
    }


def build_live_m3u(cfg, base=None):
    body = ["#EXTM3U"]
    for it in _clean_lives(cfg):
        name = str(it["name"]).replace(",", " ").replace('"', "")
        url = _abs_api(it["url"], base)
        body.append('#EXTINF:-1 tvg-name="%s",%s' % (name, name))
        body.append(url)
    return "\n".join(body) + "\n"


def build_live_txt(cfg, base=None):
    lines = []
    for it in _clean_lives(cfg):
        name = str(it["name"]).replace(",", " ")
        lines.append("%s,%s" % (name, _abs_api(it["url"], base)))
    return "\n".join(lines) + "\n"


BUILDERS = {
    "tvbox": build_tvbox,
    "ok": build_ok,
    "tgyy": build_tgyy,
    "catvod": build_catvod,
}

# 安全配置不进 BUILDERS 固定循环：它依赖可播检测结果，由 write_static 单独生成。
SAFE_BUILDERS = {
    "ok-safe": build_ok_safe,
}

TEXT_KINDS = {
    "live.m3u": ("application/vnd.apple.mpegurl", build_live_m3u),
    "live.txt": ("text/plain; charset=utf-8", build_live_txt),
}


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def build_all(cfg, base=None, player_base=""):
    """返回 {文件名: (content_type, 文本)}"""
    out = {}
    for name, fn in BUILDERS.items():
        text = dumps(fn(cfg, base, player_base) if name in ("catvod", "tvbox", "ok", "tgyy")
                     else fn(cfg, base))
        out[name + ".json"] = ("application/json; charset=utf-8", text)
    for name, (ctype, fn) in TEXT_KINDS.items():
        out[name] = (ctype, fn(cfg, base))
    return out


def write_static(www, cfg, base=None, player_base=""):
    """把能静态托管的配置写到 www/，nginx 可直接发"""
    written = []
    for name, (ctype, text) in build_all(cfg, base, player_base).items():
        if name in ("tvbox.json", "live.m3u", "live.txt"):
            continue  # tvbox.json 是本体配置；直播由试播服务合并后提供
        if name == "catvod.json" and not player_base:
            continue
        if name == "ok-lab.json":
            continue  # 全量实验版不写入默认静态路径，由后台动态接口提供
        path = os.path.join(www, name)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
        written.append(name)
    # OK影视安全配置：只含服务端实测可播且静态风险扫描未命中的源。
    # 不覆盖 ok.json；爸爸可在电视端单独导入 ok-safe.json 做 A/B 对照。
    try:
        obj = build_ok_safe(cfg, base=base, player_base=player_base)
        path = os.path.join(www, "ok-safe.json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(dumps(obj))
        os.replace(tmp, path)
        written.append("ok-safe.json")
    except Exception:
        pass
    return written


def export_zip(cfg, base=None, player_base="", py_dir=None, readme="", live_override=None, py_keep=None):
    """打包：四种配置 + 直播 + 全部 py + 说明"""
    live_override = live_override or {}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, (ctype, text) in build_all(cfg, base, player_base).items():
            z.writestr(name, live_override.get(name, text))
        if readme:
            z.writestr("README.txt", readme)
        if py_dir and os.path.isdir(py_dir):
            for fn in sorted(os.listdir(py_dir)):
                if not fn.lower().endswith(".py"):
                    continue
                if py_keep is not None and fn not in py_keep:
                    continue
                p = os.path.join(py_dir, fn)
                if os.path.isfile(p):
                    z.write(p, "py/" + fn)
    return buf.getvalue()

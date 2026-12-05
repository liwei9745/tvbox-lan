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

PARSE_DEFAULT = [
    {"name": "聚合解析", "type": 1, "url": "", "ext": {"flag": ["qq", "iqiyi", "youku", "mgtv", "wasu", "bilibili"]}},
]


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
        if base:
            it["api"] = _abs_api(it.get("api"), base)
        out.append(it)
    return out


def build_tvbox(cfg, base=None):
    """TVBox / 影视仓 / OK影视 通用格式"""
    return {
        "sites": _sites(cfg, base),
        "lives": _clean_lives(cfg),
        "parses": PARSE_DEFAULT,
        "flags": FLAGS,
    }


def build_ok(cfg, base=None):
    """OK影视：与 tvbox 同构，补齐 header 字段减少客户端差异"""
    data = build_tvbox(cfg, base)
    data["name"] = "TVBox-LAN"
    data["wallpaper"] = ""
    return data


def build_tgyy(cfg, base=None):
    """天光云影：TVBox 系字段，py 用绝对地址，直播优先给合并后的 m3u"""
    data = build_tvbox(cfg, base)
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
        "spider": "",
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
        text = dumps(fn(cfg, base, player_base) if name == "catvod" else fn(cfg, base))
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
        path = os.path.join(www, name)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
        written.append(name)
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

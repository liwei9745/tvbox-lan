# -*- coding: utf-8 -*-
"""预设接口目录、可移植源包和安全监测替换工具。"""
import hashlib
import io
import json
import os
import re
import time
import zipfile
from urllib.parse import urlparse

PRESETS = [
    {"id":"sikroo-4k","name":"SikROo 4K","format":"tvbox-json","url":"https://cdn.jsdelivr.net/gh/SikROo/tv18-4k-sources@v2/all.json","client":["TVBox","FongMi","CatVod"],"enabled":True},
    {"id":"fish","name":"摸鱼","format":"tvbox-json","url":"https://6800.kstore.vip/fish.json","client":["TVBox","FongMi"],"enabled":True},
    {"id":"rihou","name":"Vox","format":"tvbox-json","url":"https://rihou.cc:88/demo.php","client":["TVBox"],"enabled":True},
    {"id":"aooooowuuuuu","name":"嗷呜","format":"tvbox-json","url":"https://cnb.cool/aooooowuuuuu/FreeSpider/-/git/raw/main/config","client":["TVBox","CatVod"],"enabled":True},
    {"id":"niuer-1","name":"牛二猫源","format":"index-js-md5","url":"http://wexfnw:wexfnw@cat.xn--4kq62z5rby2qupq9ub.top/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"niuer-2","name":"牛二猫源 2","format":"index-js-md5","url":"https://9280.kstore.vip/cat/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"xuenai","name":"雪乃猫源","format":"index-js-md5","url":"https://raw.githubusercontent.com/Darklessing/catvod/refs/heads/main/xuenai/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"muchen","name":"沐辰猫源","format":"index-js-md5","url":"https://raw.githubusercontent.com/4TVBox/Cat/refs/heads/main/index.js.md5","client":["MiraPlay","CatVodOpen"],"enabled":True},
    {"id":"git8477","name":"GitHub 兜底猫源","format":"index-js-md5","url":"https://raw.githubusercontent.com/git8477/wexfnw/refs/heads/main/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"catpaw","name":"catpaw 猫影视Node","format":"index-js-md5","url":"https://catpaw.douer.me/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"xuenai-mirror","name":"雪乃猫源（国内代理）","format":"index-js-md5","url":"https://ghfast.top/https://raw.githubusercontent.com/Darklessing/catvod/refs/heads/main/xuenai/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"lmentor-mirror","name":"Lmentor猫源（国内代理）","format":"index-js-md5","url":"https://ghfast.top/https://raw.githubusercontent.com/Darklessing/catvod/refs/heads/main/lmentor/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"douer-mirror","name":"豆儿猫源（国内代理）","format":"index-js-md5","url":"https://ghfast.top/https://raw.githubusercontent.com/Darklessing/catvod/refs/heads/main/douer/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
]

def public_url(url):
    try:
        p=urlparse(str(url or "")); host=p.hostname or ""
        if p.port: host += ":"+str(p.port)
        return p._replace(netloc=host,query="",fragment="").geturl()
    except Exception: return ""

def pack_bytes(cfg, root, keys=None, include_files=True, app_version=""):
    wanted=set(keys or [x.get("key") for x in cfg.get("sites") or []])
    sites=[x for x in cfg.get("sites") or [] if x.get("key") in wanted]
    files={}
    if include_files:
        for site in sites:
            api=str(site.get("api") or "")
            if api.startswith("./") and api.lower().split("?")[0].endswith((".py",".js")):
                path=os.path.normpath(os.path.join(root,"www",api[2:].split("?")[0]))
                www=os.path.normpath(os.path.join(root,"www"))
                if path.startswith(www+os.sep) and os.path.isfile(path):
                    rel=os.path.relpath(path,root).replace(os.sep,"/")
                    files[rel]=open(path,"rb").read()
    manifest={"format":"tvbox-lan-source-pack","schema":1,"createdAt":time.strftime("%Y-%m-%dT%H:%M:%S%z"),"appVersion":app_version,"sites":len(sites),"files":len(files)}
    bio=io.BytesIO()
    with zipfile.ZipFile(bio,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2))
        z.writestr("sources.json",json.dumps({"sites":sites},ensure_ascii=False,indent=2))
        for rel,data in files.items(): z.writestr(rel,data)
    return bio.getvalue(),manifest

def safe_pack_path(root, rel):
    rel = str(rel or "").replace("\\", "/")
    if not rel.startswith("www/") or ".." in rel.split("/"):
        raise ValueError("源包文件路径不安全")
    path=os.path.normpath(os.path.join(root, rel))
    www=os.path.normpath(os.path.join(root, "www"))
    if not path.startswith(www+os.sep): raise ValueError("源包文件路径越界")
    return path

def inspect_pack(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names=z.namelist()
        if "manifest.json" not in names or "sources.json" not in names: raise ValueError("不是 TVBox-LAN 源包")
        m=json.loads(z.read("manifest.json")); s=json.loads(z.read("sources.json"))
        if m.get("format") != "tvbox-lan-source-pack": raise ValueError("源包格式不匹配")
        return {"manifest":m,"sites":s.get("sites") or [],"files":[n for n in names if n.startswith("www/")]}

def merge_preview(cfg, incoming):
    existing={str(x.get("api") or "").rstrip("/"):x for x in cfg.get("sites") or []}
    add=[]; duplicate=[]; conflict=[]
    for site in incoming:
        api=str(site.get("api") or "").strip()
        if not api: continue
        old=existing.get(api.rstrip("/"))
        if old:
            if old.get("type") == site.get("type") and old.get("ext") == site.get("ext"): duplicate.append({"name":site.get("name"),"key":old.get("key"),"api":api})
            else: conflict.append({"name":site.get("name"),"existing":old.get("key"),"api":api})
        else: add.append(site)
    return {"add":add,"duplicate":duplicate,"conflict":conflict,"total":len(incoming)}

def monitor_candidates(cfg, monitor):
    sites=monitor.get("sites") or {} if isinstance(monitor,dict) else {}
    out=[]
    for site in cfg.get("sites") or []:
        blob=json.dumps(site.get("ext"),ensure_ascii=False) if site.get("ext") is not None else ""
        name=str(site.get("name") or "")
        for mon in sites.values():
            mn=str(mon.get("site_name") or "")
            if not mn or mn not in name: continue
            best=mon.get("best_url")
            if mon.get("status") == "success" and best and best not in blob:
                out.append({"key":site.get("key"),"name":name,"old":blob[:500],"new":best,"monitor":mn,"confidence":"name"})
    return out

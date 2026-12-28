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
    # 2026-12-23: 本机网络实测部分入口失败（401/TLS/404等），但用户反馈此前可导入；
    # 不按单次探测删除入口，保留原目录并让导入结果卡片显示每次的真实原因。
    {"id":"sikroo-4k","name":"SikROo 4K","format":"tvbox-json","url":"https://cdn.jsdelivr.net/gh/SikROo/tv18-4k-sources@v2/all.json","client":["TVBox","FongMi","CatVod"],"enabled":True},
    {"id":"fish","name":"摸鱼","format":"tvbox-json","url":"https://6800.kstore.vip/fish.json","client":["TVBox","FongMi"],"enabled":True},
    # 2026-12-28 实测：原 Vox 端口 88 无响应；替换为公开聚合清单中可用的活跃猫源。
    {"id":"xiaosag","name":"潇洒猫源","format":"index-js-md5","url":"https://gh-proxy.org/https://raw.githubusercontent.com/xiaosag/hmtv/main/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"smdl","name":"神秘猫源","format":"index-js-md5","url":"https://gh-proxy.org/https://raw.githubusercontent.com/Darklessing/catvod/refs/heads/main/smdl/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"niuer-1","name":"牛二猫源","format":"index-js-md5","url":"http://wexfnw:wexfnw@cat.xn--4kq62z5rby2qupq9ub.top/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"niuer-2","name":"牛二猫源 2","format":"index-js-md5","url":"https://9280.kstore.vip/cat/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"nitan","name":"泥潭猫源","format":"index-js-md5","url":"https://gh-proxy.org/https://raw.githubusercontent.com/nitan-tv/nitan/refs/heads/main/js/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"muchen","name":"沐辰猫源","format":"index-js-md5","url":"https://raw.githubusercontent.com/4TVBox/Cat/refs/heads/main/index.js.md5","client":["MiraPlay","CatVodOpen"],"enabled":True},
    {"id":"git8477","name":"GitHub 兜底猫源","format":"index-js-md5","url":"https://raw.githubusercontent.com/git8477/wexfnw/refs/heads/main/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    # 豆儿/猫爪现要求 Basic Auth，使用其公开共享的获取账号；Lmentor/豆儿旧镜像已换用实测可用的 gh-proxy.org。
    {"id":"catpaw","name":"catpaw 猫影视Node","format":"index-js-md5","url":"https://woleigedouer:woleigedouer@catpaw.douer.me/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"luyett","name":"路也迢迢猫源","format":"index-js-md5","url":"https://gh-proxy.org/https://raw.githubusercontent.com/Darklessing/catvod/refs/heads/main/luyett/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"lmentor-mirror","name":"Lmentor猫源（国内代理）","format":"index-js-md5","url":"https://gh-proxy.org/https://raw.githubusercontent.com/Darklessing/catvod/refs/heads/main/lmentor/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    {"id":"catbox","name":"catbox 猫源","format":"index-js-md5","url":"https://gh-proxy.org/https://raw.githubusercontent.com/xymn2023/catbox/refs/heads/main/index.js.md5","client":["CatVodOpen","猫影视"],"enabled":True},
    # 用户提供的 4K-AV 使用说明内置为随包分发的只读预设；两条配置由用户选择导入。
    {"id":"4k-av-xbpq","name":"4K-AV JZ定制 XBPQ","format":"bundled-tvbox","file":"assets/presets/4k-av-jz.json","siteKeys":["4KAV"],"client":["TVBox","FongMi"],"enabled":True},
    {"id":"4k-av-py","name":"4K-AV JZ定制 PY","format":"bundled-tvbox","file":"assets/presets/4k-av-jz.json","siteKeys":["4KAV-PY"],"client":["TVBox","FongMi"],"enabled":True},
]

BUNDLED_PRESET_FORMAT = "bundled-tvbox"

def _bundled_asset(admin_dir, rel, suffix):
    rel = str(rel or "").replace("\\", "/")
    if not rel.startswith("assets/presets/") or ".." in rel.split("/") or not rel.endswith(suffix):
        raise ValueError("内置预设路径无效")
    base = os.path.normpath(os.path.join(admin_dir, "assets", "presets"))
    path = os.path.normpath(os.path.join(admin_dir, rel))
    if not path.startswith(base + os.sep):
        raise ValueError("内置预设路径越界")
    return path

def _load_bundled_doc(admin_dir, row):
    try:
        with open(_bundled_asset(admin_dir, row.get("file"), ".json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError("内置预设文件不可读: %s" % e)

def load_bundled_preset(preset_id, admin_dir):
    """Load one packaged preset row and its selected raw TVBox site configs."""
    row = next((x for x in PRESETS if x.get("id") == str(preset_id or "")
                and x.get("format") == BUNDLED_PRESET_FORMAT), None)
    if row is None:
        raise ValueError("未知的内置预设")
    data = _load_bundled_doc(admin_dir, row)
    sites = [s for s in (data.get("sites") or []) if isinstance(s, dict)]
    wanted = row.get("siteKeys")
    if isinstance(wanted, list) and wanted:
        allowed = {str(k) for k in wanted}
        sites = [s for s in sites if str(s.get("key") or "") in allowed]
    if not sites:
        raise ValueError("内置预设没有可用站点")
    return row, sites

def load_bundled_snapshot(site_key, admin_dir):
    """Return (filename, bytes) for a packaged Python snapshot of a bundled site, if any."""
    key = str(site_key or "")
    if not key:
        return None
    for row in PRESETS:
        if row.get("format") != BUNDLED_PRESET_FORMAT or key not in (row.get("siteKeys") or []):
            continue
        snap = (_load_bundled_doc(admin_dir, row).get("snapshots") or {}).get(key)
        if snap is None:
            return None
        if not isinstance(snap, dict):
            raise ValueError("内置脚本快照配置无效")
        fname = str(snap.get("file") or "")
        if not fname or "/" in fname or "\\" in fname or ".." in fname or not fname.lower().endswith(".py"):
            raise ValueError("内置脚本快照名无效")
        rel_dir = os.path.dirname(str(row.get("file") or "").replace("\\", "/"))
        path = _bundled_asset(admin_dir, rel_dir + "/" + fname, ".py")
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError as e:
            raise ValueError("内置脚本快照不可读: %s" % e)
        want = str(snap.get("sha256") or "").lower()
        if want and hashlib.sha256(raw).hexdigest() != want:
            raise ValueError("内置脚本快照校验失败")
        return fname, raw
    return None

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

def _source_type_of(site):
    api=str(site.get("api") or ""); low=api.lower().split("?")[0]; group=str(site.get("group") or "")
    if group=="Conflux": return "conflux"
    if group=="JAR" or api.startswith("csp_"): return "jar"
    if low.endswith(".py"): return "py"
    if low.endswith(".js"): return "js"
    if str(site.get("type") or "")=="1" or "/api.php" in low: return "cms"
    return "other"

def _origin(url):
    try:
        p=urlparse(str(url or "").strip()); return p.scheme+"://"+p.netloc if p.scheme in ("http","https") and p.netloc else ""
    except Exception: return ""

def _replaced_url(old, best):
    try:
        op=urlparse(str(old).strip()); bp=urlparse(str(best).strip())
        if op.scheme not in ("http","https") or bp.scheme not in ("http","https") or not bp.netloc: return ""
        return op._replace(scheme=bp.scheme, netloc=bp.netloc).geturl()
    except Exception: return ""

def _hostset(mon):
    hs=set()
    for item in mon.get("urls") or []:
        h=(urlparse(str(item.get("url") or "")).hostname or "").lower()
        if h: hs.add(h)
    return hs

def _local_py_text(site, root):
    api=str(site.get("api") or "")
    if not root or not api.startswith("./") or not api.lower().split("?")[0].endswith(".py"): return None
    base=os.path.normpath(os.path.join(root,"www")); p=os.path.normpath(os.path.join(base,api[2:].split("?")[0]))
    if not p.startswith(base+os.sep) or not os.path.isfile(p): return None
    raw=open(p,"rb").read(); return p,os.path.relpath(p,root).replace(os.sep,"/"),raw,raw.decode("utf-8","replace")

def _script_replacements(text, mon, best_origin):
    hosts=_hostset(mon); out=[]; seen=set()
    for item in mon.get("urls") or []:
        origin=_origin(item.get("url")); h=(urlparse(origin).hostname or "").lower()
        if not origin or h not in hosts or origin in seen or h==(urlparse(best_origin).hostname or "").lower(): continue
        seen.add(origin); cnt=text.count(origin)
        if cnt: out.append({"old":origin,"new":best_origin,"count":cnt})
    return out

def monitor_candidates(cfg, monitor, root=None):
    """Field-level preview. Only exact monitored hosts in api/ext or local py text are replaceable."""
    mon_sites=(monitor.get("sites") or {}) if isinstance(monitor,dict) else {}
    out=[]
    for site in cfg.get("sites") or []:
        name=str(site.get("name") or ""); key=str(site.get("key") or "")
        st=_source_type_of(site)
        for mon in mon_sites.values():
            mn=str(mon.get("site_name") or ""); best=str(mon.get("best_url") or "")
            if not mn or mn not in name or mon.get("status")!="success" or not best: continue
            hosts=_hostset(mon); best_origin=_origin(best); best_host=(urlparse(best_origin).hostname or "").lower()
            pairs=[("api",site.get("api")),("ext",site.get("ext"))]
            url_fields=[(f,v) for f,v in pairs if isinstance(v,str) and v.startswith(("http://","https://"))]
            if url_fields:
                made=False; seen_monitored=False
                for field,val in url_fields:
                    old_host=(urlparse(val).hostname or "").lower()
                    if old_host not in hosts: continue
                    seen_monitored=True; newv=_replaced_url(val,best)
                    if newv and newv!=val:
                        out.append({"key":key,"name":name,"sourceType":st,"field":field,"oldValue":val,"newValue":newv,"old":val,"new":newv,"monitor":mn,"confidence":"host-in-monitor","canApply":True,"reason":"旧域名在监测站点 URL 列表中，可替换同一个源配置字段"})
                        made=True; break
                if made: break
                if seen_monitored: break
                out.append({"key":key,"name":name,"sourceType":st,"field":"api/ext 域名不在监测列表","oldValue":"","newValue":best,"old":"","new":best,"monitor":mn,"confidence":"name","canApply":False,"reason":"名称匹配，但旧域名不在监测站点 URL 列表，不能自动替换"})
                break
            if st=="py" and root:
                rec=_local_py_text(site,root)
                if rec:
                    path,rel,raw,text=rec; reps=_script_replacements(text,mon,best_origin)
                    if reps:
                        out.append({"key":key,"name":name,"sourceType":st,"field":"script","oldValue":" | ".join("%s×%d"%(r["old"],r["count"]) for r in reps),"newValue":best_origin,"old":reps[0]["old"],"new":best_origin,"monitor":mn,"confidence":"script-host-in-monitor","canApply":True,"scriptFile":rel,"fileHash":__import__("hashlib").sha256(raw).hexdigest(),"replacements":reps,"reason":"本地 Python 脚本中存在监测站点列出的旧域名，可替换这些 URL 主机"})
                        break
                    if best_origin in text: break
            if isinstance(site.get("ext"),(dict,list)):
                out.append({"key":key,"name":name,"sourceType":st,"field":"ext(嵌套)","oldValue":"","newValue":best,"old":"","new":best,"monitor":mn,"confidence":"name","canApply":False,"reason":"ext 是嵌套结构，暂不自动替换，需人工确认字段"})
            else:
                out.append({"key":key,"name":name,"sourceType":st,"field":"脚本内部" if st in ("py","js","jar") else "无 URL 字段","oldValue":"","newValue":best,"old":"","new":best,"monitor":mn,"confidence":"name","canApply":False,"reason":"本地脚本或客户端类源，URL 在代码/JAR 内，不能仅靠源配置自动替换"})
            break
    return out

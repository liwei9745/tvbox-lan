#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可移植 ZIP 备份 + 极简 WebDAV 客户端（只用标准库）。

ZIP 内路径全部相对 ROOT：data/... / www/...，不写死本机盘符或安装路径，
所以 Windows / macOS / Linux / Docker / Android 之间可以互相恢复。
"""
import base64
import hashlib
import io
import json
import os
import platform
import shutil
import time
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

FORMAT = "tvbox-lan-backup"
SCHEMA = 1

# 只备份设置字段（不含源）
SETTINGS_FILES = ["data/settings.json", "data/publish.json", "data/split.json", "data/views.json",
                   "data/bases.json", "data/proxy.json", "data/tasks.json", "data/rollout.json"]
# 源与检测/筛选有关的配置；py/js/live 资源另由 SOURCE_DIRS 带出
SOURCE_FILES = ["data/sites.json", "data/disabled.json", "data/web_sources.json", "data/staging.json",
                "data/extensions.json", "data/bundles.json"]
SOURCE_DIRS = ["www/py", "www/js", "www/live", "www/catpaw"]

# 全量备份排除：体积大的 APK 缓存、备份快照、收件箱和临时缓存
FULL_EXCLUDE_PREFIXES = (
    "data/backups/", "data/versions/", "data/apk/", "data/inbox/", "data/cache/",
    "data/tmp/", "data/l5_adb/", "www/android/",
)
SECRET_FILES = {"data/creds.json", "data/github.json", "data/webdav.json"}
MAX_ENTRIES = 12000
MAX_UNCOMPRESSED = 300 * 1024 * 1024


class BackupError(ValueError):
    pass


class WebDAVError(RuntimeError):
    pass


def _norm_scope(scope):
    s = str(scope or "full").strip().lower()
    if s not in ("settings", "sources", "full"):
        raise BackupError("未知备份范围")
    return s


def _all_rel_files(root):
    """相对 root 的 data/ 与 www/ 下普通文件，统一使用 / 分隔。"""
    out = []
    for sub in ("data", "www"):
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for d, dirs, names in os.walk(base):
            dirs.sort()
            for fn in sorted(names):
                ap = os.path.join(d, fn)
                if os.path.isfile(ap) and not os.path.islink(ap):
                    out.append(os.path.relpath(ap, root).replace(os.sep, "/"))
    return out


def select_files(root, scope="full", include_secrets=False):
    scope = _norm_scope(scope)
    allrel = _all_rel_files(root)
    if scope == "full":
        sel = [r for r in allrel if not r.startswith(FULL_EXCLUDE_PREFIXES)]
    elif scope == "settings":
        sel = [r for r in allrel if r in SETTINGS_FILES]
    else:
        sel = [r for r in allrel if r in SOURCE_FILES or any(r == d or r.startswith(d + "/") for d in SOURCE_DIRS)]
    if not include_secrets:
        sel = [r for r in sel if r not in SECRET_FILES]
    return sorted(set(sel))


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def build_backup(root, version="", scope="full", include_secrets=False):
    scope = _norm_scope(scope)
    rels = select_files(root, scope, include_secrets)
    if not rels:
        raise BackupError("没有可备份的文件（%s）" % scope)
    entries = []
    total = 0
    site_count = 0
    for rel in rels:
        ap = os.path.join(root, *rel.split("/"))
        try:
            sz = os.path.getsize(ap)
        except OSError:
            continue
        entries.append({"path": rel, "size": sz, "sha256": _sha256_file(ap)})
        total += sz
        if rel == "data/sites.json":
            try:
                d = json.load(open(ap, "r", encoding="utf-8-sig"))
                site_count = len(d.get("sites") or [])
            except Exception:
                pass
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    manifest = {
        "format": FORMAT, "schema": SCHEMA,
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "appVersion": str(version or ""), "scope": scope,
        "includeSecrets": bool(include_secrets),
        "sourcePlatform": {"system": platform.system(), "machine": platform.machine(), "python": platform.python_version()},
        "summary": {"files": len(entries), "bytes": total, "sites": site_count},
        "files": entries,
    }
    readme = (
        "TVBox-LAN 可移植备份包\n"
        "范围: %s\n创建时间: %s\n应用版本: %s\n\n"
        "ZIP 内是相对当前安装目录的 data/ 与 www/，不包含系统绝对路径；\n"
        "Windows / macOS / Linux / Docker / Android 之间可以互相恢复。\n"
        "恢复入口：管理台 → 备份与回滚 → 可移植 ZIP 备份 → 导入 ZIP。\n"
        "恢复后配置中的本机/局域网地址（例如 PUBLIC_BASE、代理地址）可能需要按新环境调整。\n"
    ) % (scope, manifest["createdAt"], manifest["appVersion"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr("README.txt", readme)
        for e in entries:
            ap = os.path.join(root, *e["path"].split("/"))
            z.write(ap, e["path"])
    name = "tvbox-lan-backup-%s-%s.zip" % (stamp, scope)
    return buf.getvalue(), name, manifest


def _safe_name(name):
    if not name or "\\" in name:
        return False
    p = PurePosixPath(name)
    if p.is_absolute() or any(x in ("", ".", "..") for x in p.parts):
        return False
    if not (name.startswith("data/") or name.startswith("www/")):
        return False
    return True


def _open_zip(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except Exception as e:
        raise BackupError("不是有效的 ZIP 文件：%s" % str(e)[:120])
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES:
        raise BackupError("ZIP 文件条目过多")
    total = sum(max(0, i.file_size) for i in infos)
    if total > MAX_UNCOMPRESSED:
        raise BackupError("ZIP 解压后过大（超过 300MB）")
    names = z.namelist()
    for n in names:
        if n in ("manifest.json", "README.txt"):
            continue
        if not _safe_name(n):
            raise BackupError("ZIP 包含不安全路径：%s" % n[:100])
    if "manifest.json" not in names:
        raise BackupError("不是 TVBox-LAN 可移植备份包（缺少 manifest.json）")
    try:
        m = json.loads(z.read("manifest.json").decode("utf-8"))
    except Exception:
        raise BackupError("manifest.json 无法解析")
    if m.get("format") != FORMAT or m.get("schema") != SCHEMA:
        raise BackupError("不支持的备份格式 / 版本")
    return z, m


def inspect_backup(data):
    z, m = _open_zip(data)
    listed = set(z.namelist())
    for e in m.get("files") or []:
        p = e.get("path") or ""
        if p not in listed:
            raise BackupError("manifest 里的文件缺失：%s" % p)
        if e.get("sha256"):
            h = hashlib.sha256(z.read(p)).hexdigest()
            if h != e.get("sha256"):
                raise BackupError("校验失败：%s" % p)
    files = [n for n in z.namelist() if n not in ("manifest.json", "README.txt")]
    return {
        "ok": True, "format": FORMAT, "schema": SCHEMA,
        "appVersion": m.get("appVersion") or "", "scope": m.get("scope") or "",
        "createdAt": m.get("createdAt") or "", "includeSecrets": bool(m.get("includeSecrets")),
        "summary": m.get("summary") or {"files": len(files)},
        "sourcePlatform": m.get("sourcePlatform") or {},
        "fileCount": len(files),
        "sampleFiles": files[:30],
    }


def restore_backup(data, root):
    z, m = _open_zip(data)
    # 先校验所有 checksum，再写盘，避免半恢复
    inspect_backup(data)
    restored = 0
    for name in z.namelist():
        if name in ("manifest.json", "README.txt"):
            continue
        dest = os.path.join(root, *name.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with z.open(name) as src, open(dest, "wb") as dst:
            shutil.copyfileobj(src, dst)
        restored += 1
    return {"ok": True, "restored": restored, "scope": m.get("scope") or "",
            "createdAt": m.get("createdAt") or "", "appVersion": m.get("appVersion") or ""}


# ---------------- 极简 WebDAV 客户端 ----------------
def _cfg_url(cfg):
    u = str((cfg or {}).get("url") or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        raise WebDAVError("WebDAV 地址必须以 http:// 或 https:// 开头")
    return u.rstrip("/") + "/"


def _dav_request(cfg, method, url, body=None, headers=None, timeout=30):
    h = {"User-Agent": "TVBox-LAN-WebDAV/1"}
    if cfg.get("username"):
        h["Authorization"] = "Basic " + base64.b64encode(("%s:%s" % (cfg.get("username") or "", cfg.get("password") or "")).encode("utf-8")).decode("ascii")
    if headers:
        h.update(headers)
    req = Request(url, data=body, headers=h, method=method)
    try:
        with urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except HTTPError as e:
        try: detail = e.read(400).decode("utf-8", "replace")
        except Exception: detail = ""
        raise WebDAVError("WebDAV HTTP %s: %s" % (e.code, detail[:200] or e.reason))
    except URLError as e:
        raise WebDAVError("无法连接 WebDAV：%s" % str(e.reason)[:160])
    except Exception as e:
        raise WebDAVError("WebDAV 请求失败：%s" % str(e)[:160])


PROPFIND_BODY = (b'<?xml version="1.0" encoding="utf-8"?>'
                 b'<d:propfind xmlns:d="DAV:"><d:prop><d:displayname/><d:getcontentlength/>'
                 b'<d:getlastmodified/><d:resourcetype/></d:prop></d:propfind>')


def webdav_test(cfg):
    status, hdrs, _ = _dav_request(cfg, "PROPFIND", _cfg_url(cfg), body=PROPFIND_BODY,
                                  headers={"Depth": "0", "Content-Type": "application/xml; charset=utf-8"}, timeout=20)
    if status not in (200, 207):
        raise WebDAVError("PROPFIND 返回 HTTP %s" % status)
    return {"ok": True, "status": status}


def webdav_list(cfg):
    status, hdrs, data = _dav_request(cfg, "PROPFIND", _cfg_url(cfg), body=PROPFIND_BODY,
                                      headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"}, timeout=30)
    if status not in (200, 207):
        raise WebDAVError("PROPFIND 返回 HTTP %s" % status)
    try:
        root = ET.fromstring(data)
    except Exception as e:
        raise WebDAVError("WebDAV 目录列表解析失败：%s" % str(e)[:100])
    items = []
    for el in root.iter():
        if not el.tag.endswith("response"):
            continue
        href = ""; size = 0; mtime = ""; isdir = False
        for c in el.iter():
            if c.tag.endswith("href") and c.text:
                href = c.text.strip()
            elif c.tag.endswith("getcontentlength") and c.text:
                try: size = int(c.text.strip())
                except Exception: size = 0
            elif c.tag.endswith("getlastmodified") and c.text:
                mtime = c.text.strip()
            elif c.tag.endswith("collection"):
                isdir = True
        name = href.rstrip("/").rsplit("/", 1)[-1] if href else ""
        try: name = unquote(name)
        except Exception: pass
        if not name:
            continue
        items.append({"name": name, "href": href, "size": size, "modified": mtime, "isDir": isdir})
    items.sort(key=lambda x: x.get("modified") or "", reverse=True)
    return [x for x in items if not x.get("isDir")]


def webdav_put(cfg, name, data):
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise WebDAVError("远程文件名不合法")
    url = _cfg_url(cfg) + quote(name)
    status, hdrs, _ = _dav_request(cfg, "PUT", url, body=data, headers={"Content-Type": "application/zip"}, timeout=120)
    if not (200 <= int(status) < 300):
        raise WebDAVError("PUT 返回 HTTP %s" % status)
    return {"ok": True, "name": name, "status": status}


def webdav_get(cfg, name):
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise WebDAVError("远程文件名不合法")
    url = _cfg_url(cfg) + __import__("urllib.parse", fromlist=["quote"]).quote(name)
    status, hdrs, data = _dav_request(cfg, "GET", url, timeout=120)
    if status != 200:
        raise WebDAVError("GET 返回 HTTP %s" % status)
    return data
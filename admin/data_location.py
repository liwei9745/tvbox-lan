#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据保存目录：位置指针、目标校验与整目录迁移（只用标准库）。

设计：
- 数据目录（ROOT）下放 data/ 与 www/；切换数据目录需要重启服务（admin/player 在 import 时固化路径）。
- 用户选择的目录记录在一个「稳定配置位置」（与数据目录无关），下次启动 standalone.py 优先使用；
  若新目录不可用则回退默认目录并在接口中暴露配置不一致，避免误用旧数据。
- 迁移 = 复制整棵数据树到空目录 → 校验/冲突补拷 → 写指针 → 重启服务；旧目录原样保留可回退。
"""
import json
import os
import shutil
import stat
import sys
import time


class DataLocationError(ValueError):
    """用户可读的校验 / 迁移错误。"""


def _norm(path):
    return os.path.normcase(os.path.abspath(path))


def config_dir():
    """与数据目录无关的稳定配置目录（可被 TVBOX_CONFIG_DIR 覆盖）。"""
    env = os.environ.get("TVBOX_CONFIG_DIR", "").strip()
    if env:
        return os.path.abspath(os.path.expanduser(env))
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        return os.path.join(base, "tvbox-lan")
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "tvbox-lan")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "tvbox-lan")


def location_file():
    env = os.environ.get("TVBOX_LOCATION_FILE", "").strip()
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.join(config_dir(), "data-location.json")


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def read_location():
    """返回已保存的目录记录 {path, previous, updatedAt}；损坏/不存在返回 None。"""
    d = _read_json(location_file())
    if not d:
        return None
    p = str(d.get("path") or "").strip()
    if not p:
        return None
    prev = str(d.get("previous") or "").strip()
    return {"path": os.path.abspath(os.path.expanduser(p)), "previous": os.path.abspath(os.path.expanduser(prev)) if prev else "",
            "updatedAt": d.get("updatedAt") or 0}


def write_location(path, previous=""):
    target = os.path.abspath(os.path.expanduser(path))
    rec = {"path": target, "previous": os.path.abspath(os.path.expanduser(previous)) if previous else "", "updatedAt": int(time.time())}
    f = location_file()
    os.makedirs(os.path.dirname(f), exist_ok=True)
    tmp = f + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, f)
    return rec


def clear_location():
    try:
        os.remove(location_file())
    except OSError:
        pass


def dir_stats(root):
    """统计目录下普通文件数量与总字节数（不跟随符号链接）。"""
    files = 0
    total = 0
    if not root or not os.path.isdir(root):
        return {"files": 0, "bytes": 0, "exists": False}
    for d, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x))]
        for fn in names:
            ap = os.path.join(d, fn)
            try:
                if os.path.isfile(ap) and not os.path.islink(ap):
                    files += 1
                    total += os.path.getsize(ap)
            except OSError:
                pass
    return {"files": files, "bytes": total, "exists": True}


_IGNORABLE = {".DS_Store", "Thumbs.db", "desktop.ini"}


def _nonempty_entries(d):
    try:
        return [x for x in os.listdir(d) if x not in _IGNORABLE]
    except OSError:
        return []


def validate_target(current_root, raw_path, migrate=True):
    """校验目标目录，返回规范化的绝对路径；不合法时抛出 DataLocationError。"""
    import os as _os
    raw = str(raw_path or "").strip().strip('"').strip("'")
    if not raw:
        raise DataLocationError("请填写新的数据保存目录")
    if "\x00" in raw:
        raise DataLocationError("路径包含非法字符")
    expanded = _os.path.expandvars(_os.path.expanduser(raw))
    if not _os.path.isabs(expanded):
        raise DataLocationError("请填写绝对路径（例如 D:\\TVBox-LAN-Data）")
    target = _os.path.abspath(expanded)
    cur = _os.path.abspath(current_root)
    if _os.path.normcase(target) == _os.path.normcase(cur):
        raise DataLocationError("新目录与当前数据目录相同")
    # 禁止嵌套：避免复制到自己内部 / 把父目录当目标导致递归复制；跨磁盘是允许的
    rc, rt = _os.path.normcase(_os.path.realpath(cur)), _os.path.normcase(_os.path.realpath(target))
    try:
        common = _os.path.commonpath([rc, rt])
    except ValueError:
        common = ""  # 不同盘符 / 不同根：不构成嵌套
    if common:
        if common == rt:
            raise DataLocationError("目标目录不能是当前数据目录的上级目录")
        if common == rc:
            raise DataLocationError("目标目录不能位于当前数据目录内部")
    drive, tail = _os.path.splitdrive(target)
    if tail in ("\\", "/", ""):
        raise DataLocationError("不能直接使用磁盘根目录，请选择其下的子目录（如 D:\\TVBox-LAN-Data）")
    existed = _os.path.isdir(target)
    if _os.path.exists(target) and not existed:
        raise DataLocationError("目标路径已存在且不是目录")
    if migrate and existed and _nonempty_entries(target):
        sample = "、".join(_nonempty_entries(target)[:3])
        raise DataLocationError("目标目录必须为空（迁移会整目录复制）；当前已有：%s%s" % (sample, " 等" if len(_nonempty_entries(target)) > 3 else ""))
    try:
        _os.makedirs(target, exist_ok=True)
        probe = _os.path.join(target, ".tvbox-write-test-%d" % _os.getpid())
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        _os.remove(probe)
    except OSError as e:
        raise DataLocationError("目标目录不可写：%s" % e)
    if migrate:
        need = dir_stats(cur)["bytes"]
        try:
            free = shutil.disk_usage(target).free
        except OSError:
            free = None
        if free is not None and free < int(need * 1.05) + 8 * 1024 * 1024:
            raise DataLocationError("目标磁盘空间不足：需要约 %.1f MB，可用 %.1f MB" % (need / 1048576.0, free / 1048576.0))
    return target


def _copy_tree(src, dst, progress=None):
    """复制 src 下所有内容到 dst，返回统计。progress(files, bytes, total_files, total_bytes) 节流回调。"""
    st = dir_stats(src)
    total_files, total_bytes = st["files"], st["bytes"]
    done_files = 0
    done_bytes = 0
    last = 0.0
    for d, dirs, names in os.walk(src, followlinks=False):
        dirs[:] = sorted(x for x in dirs if not os.path.islink(os.path.join(d, x)))
        rel = os.path.relpath(d, src)
        out_dir = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(out_dir, exist_ok=True)
        for fn in sorted(names):
            ap = os.path.join(d, fn)
            if not os.path.isfile(ap) or os.path.islink(ap):
                continue
            bp = os.path.join(out_dir, fn)
            shutil.copy2(ap, bp)
            done_files += 1
            try:
                done_bytes += os.path.getsize(ap)
            except OSError:
                pass
            if progress:
                now = time.time()
                if now - last >= 0.25 or done_files == total_files:
                    last = now
                    try:
                        progress(done_files, done_bytes, total_files, total_bytes)
                    except Exception:
                        pass
    return {"files": done_files, "bytes": done_bytes, "totalFiles": total_files, "totalBytes": total_bytes}


def _sync_changes(src, dst):
    """补拷复制期间发生变化的文件（源比目标新/大小不同/缺失），返回补拷数量。"""
    changed = 0
    for d, dirs, names in os.walk(src, followlinks=False):
        dirs[:] = sorted(x for x in dirs if not os.path.islink(os.path.join(d, x)))
        rel = os.path.relpath(d, src)
        out_dir = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(out_dir, exist_ok=True)
        for fn in sorted(names):
            ap = os.path.join(d, fn)
            if not os.path.isfile(ap) or os.path.islink(ap):
                continue
            bp = os.path.join(out_dir, fn)
            try:
                sa, sb = os.stat(ap), os.stat(bp)
            except OSError:
                changed += 1
                shutil.copy2(ap, bp)
                continue
            if sa.st_size != sb.st_size or abs(sa.st_mtime - sb.st_mtime) > 0.001:
                changed += 1
                shutil.copy2(ap, bp)
    return changed


def _verify_same(src, dst):
    """逐文件校验：目标缺失或大小不同则返回差异列表。"""
    diffs = []
    for d, dirs, names in os.walk(src, followlinks=False):
        dirs[:] = sorted(x for x in dirs if not os.path.islink(os.path.join(d, x)))
        rel = os.path.relpath(d, src)
        out_dir = dst if rel == "." else os.path.join(dst, rel)
        for fn in sorted(names):
            ap = os.path.join(d, fn)
            if not os.path.isfile(ap) or os.path.islink(ap):
                continue
            bp = os.path.join(out_dir, fn)
            try:
                if not os.path.isfile(bp) or os.path.getsize(ap) != os.path.getsize(bp):
                    diffs.append(os.path.join(rel, fn) if rel != "." else fn)
            except OSError:
                diffs.append(os.path.join(rel, fn) if rel != "." else fn)
    return diffs


def migrate_tree(src, dst, progress=None):
    """迁移整棵数据目录到 dst（调用方须保证 dst 已校验且为空）。失败时清理目标目录内容并抛出 DataLocationError。"""
    src = os.path.abspath(src)
    dst = os.path.abspath(dst)
    existed_before = os.path.isdir(dst)
    try:
        os.makedirs(dst, exist_ok=True)
        stats = _copy_tree(src, dst, progress)
        # 迁移窗口内可能有残留写入：补拷差异（最多两轮）并校验
        for _ in range(2):
            if progress:
                try:
                    progress(stats.get("totalFiles", 0), stats.get("totalBytes", 0), stats.get("totalFiles", 0), stats.get("totalBytes", 0))
                except Exception:
                    pass
            changed = _sync_changes(src, dst)
            diffs = _verify_same(src, dst)
            if not diffs:
                break
            if not changed:
                raise DataLocationError("复制校验失败（%d 个文件不一致）：%s" % (len(diffs), "、".join(diffs[:3])))
        else:
            diffs = _verify_same(src, dst)
            if diffs:
                raise DataLocationError("复制校验失败（%d 个文件不一致）：%s" % (len(diffs), "、".join(diffs[:3])))
        return {"source": src, "target": dst, "files": stats.get("files", 0), "bytes": stats.get("bytes", 0)}
    except Exception as e:
        # 清理半成品：目标目录在迁移前为空或不存在，删除其中内容不会误伤用户数据
        try:
            if os.path.isdir(dst):
                if existed_before:
                    for name in os.listdir(dst):
                        p = os.path.join(dst, name)
                        if os.path.isdir(p) and not os.path.islink(p):
                            shutil.rmtree(p, ignore_errors=True)
                        else:
                            try:
                                os.remove(p)
                            except OSError:
                                pass
                else:
                    shutil.rmtree(dst, ignore_errors=True)
        except Exception:
            pass
        if isinstance(e, DataLocationError):
            raise
        raise DataLocationError("数据迁移失败：%s" % e)


def default_data_root():
    """与 standalone._data_root 一致的默认数据目录（不含已保存指针）。"""
    home = os.path.expanduser("~")
    return os.path.join(home, ".tvbox-lan")


BROWSE_LIMIT = 300


def _hidden_dir(ent):
    if ent.name.startswith("."):
        return True
    if os.name == "nt":
        try:
            attrs = ent.stat(follow_symlinks=False).st_file_attributes
            return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0x2))
        except OSError:
            return False
    return False


def browse_roots():
    """返回宿主机的文件系统起点（Windows 为可用盘符，其他平台为根目录）。"""
    roots = []
    if os.name == "nt":
        import string
        for ch in string.ascii_uppercase:
            root = ch + ":\\"
            if os.path.isdir(root):
                roots.append({"path": root, "label": ch + " 盘"})
    else:
        roots.append({"path": "/", "label": "根目录"})
    return roots


def browse_quick(current_root):
    """文件夹选择器的快捷位置：当前数据目录、默认目录、用户目录、建议目录与磁盘根。"""
    out = []
    seen = set()
    def add(label, path):
        if not path:
            return
        try:
            p = os.path.abspath(os.path.expanduser(str(path)))
        except Exception:
            return
        key = _norm(p)
        if key in seen:
            return
        seen.add(key)
        out.append({"label": label, "path": p})
    add("当前数据目录", current_root)
    add("默认目录", default_data_root())
    add("用户目录", os.path.expanduser("~"))
    for p in suggestions(current_root):
        label = "建议目录"
        try:
            drive = os.path.splitdrive(p)[0]
            if drive:
                label = "建议 · " + drive.rstrip(":\\") + " 盘"
            else:
                label = "建议 · " + (os.path.basename(p.rstrip("/")) or p)
        except Exception:
            pass
        add(label, p)
    for r in browse_roots():
        add(r["label"], r["path"])
    return out


def browse_dirs(raw_path="", current_root=""):
    """列出宿主机某个目录的直接子文件夹，供目录选择弹窗使用。只返回目录名，不读取文件内容。"""
    raw = str(raw_path or "").strip().strip('"').strip("'")
    if not raw:
        raw = current_root or default_data_root()
    if "\x00" in raw:
        raise DataLocationError("路径包含非法字符")
    expanded = os.path.expandvars(os.path.expanduser(raw))
    if not os.path.isabs(expanded):
        raise DataLocationError("请输入绝对路径（例如 D:\\TVBox-LAN-Data）")
    target = os.path.abspath(expanded)
    if not os.path.isdir(target):
        if os.path.exists(target):
            raise DataLocationError("该路径不是文件夹：%s" % target)
        raise DataLocationError("目录不存在：%s" % target)
    entries = []
    try:
        with os.scandir(target) as it:
            for ent in it:
                try:
                    if ent.is_dir(follow_symlinks=True):
                        entries.append(ent)
                except OSError:
                    continue
    except PermissionError:
        raise DataLocationError("没有权限读取该目录：%s" % target)
    except OSError as e:
        raise DataLocationError("无法读取目录：%s" % (str(e)[:160] or "未知错误"))
    dirs = []
    for ent in entries:
        dirs.append({"name": ent.name, "path": os.path.join(target, ent.name), "hidden": _hidden_dir(ent)})
    dirs.sort(key=lambda x: (x["hidden"], x["name"].casefold()))
    truncated = len(dirs) > BROWSE_LIMIT
    if truncated:
        dirs = dirs[:BROWSE_LIMIT]
    parent = os.path.dirname(target)
    if not parent or os.path.normcase(parent.rstrip("\\/")) == os.path.normcase(target.rstrip("\\/")):
        parent = ""
    name = os.path.basename(target.rstrip("\\/")) or target
    return {"ok": True, "path": target, "name": name, "parent": parent, "dirs": dirs,
            "roots": browse_roots(), "quick": browse_quick(current_root),
            "truncated": truncated, "separator": os.sep}


def suggestions(current_root):
    """给出常见可写建议路径（Windows 列出非系统盘，其他平台列出家目录）。"""
    out = []
    cur = _norm(current_root)
    if os.name == "nt":
        drives = []
        try:
            import string
            for ch in string.ascii_uppercase:
                root = ch + ":\\"
                if os.path.isdir(root) and ch not in ("A", "B"):
                    drives.append(root)
        except Exception:
            drives = []
        for d in drives:
            p = os.path.join(d, "TVBox-LAN-Data")
            if _norm(p) != cur and p not in out:
                out.append(p)
    else:
        p = os.path.join(os.path.expanduser("~"), "TVBox-LAN-Data")
        if _norm(p) != cur:
            out.append(p)
        p2 = os.path.join(os.path.expanduser("~"), ".tvbox-lan-2")
        if _norm(p2) != cur and p2 not in out:
            out.append(p2)
    return out[:8]

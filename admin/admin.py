#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox LAN 管理后台（仅标准库，无第三方依赖）

目录约定（容器内）：
  /srv/www            nginx 静态目录（tvbox.json + py/）
  /srv/data/inbox     把 .py / .zip 丢这里，点"导入收件箱"即可
  /srv/data/backups   每次改动前的 tvbox.json 备份
  /srv/data/disabled  被停用的站点记录
  /srv/data/deleted   被删除的 py（可找回）
"""

import base64
import copy
import gzip
import hashlib
import io
import ipaddress
import importlib
import json
import os
import random
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from datetime import datetime
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse
from urllib.request import (HTTPSHandler, ProxyHandler, Request, build_opener, urlopen)
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shells  # noqa: E402
import portable_backup  # noqa: E402
import source_catalog  # noqa: E402
import runtime_checks
import source_network
import service_policy
import service_state
import service_sync
import device_links
import lan_capability
import adb_console
import player_clients
import validation_evidence
import source_agent
import health_score
import health_history
import doh_pin
import subscription_policy
import data_location

ROOT = os.environ.get("ROOT", "/srv")
# 资源目录：优先 TVBOX_RES_DIR（独立版/打包时由入口指定）；PyInstaller = sys._MEIPASS；否则 = ROOT
RES_DIR = os.environ.get("TVBOX_RES_DIR") or getattr(sys, "_MEIPASS", None) or ROOT
ADMIN_DIR = os.path.join(RES_DIR, "admin") if os.path.isdir(os.path.join(RES_DIR, "admin")) else os.path.join(ROOT, "admin")
WWW = os.path.join(ROOT, "www")
PYDIR = os.path.join(WWW, "py")
# 完整配置放 data/（后台增删改都改它）；www/tvbox.json 是「发布给客户端的视图」
CFG = os.path.join(ROOT, "data", "sites.json")
PUB = os.path.join(WWW, "tvbox.json")
PUBLISH_FILE = os.path.join(ROOT, "data", "publish.json")
DATA = os.path.join(ROOT, "data")
PLAYER_CLIENT_FILE = os.path.join(DATA, "player_client.json")
INBOX = os.path.join(DATA, "inbox")
JSDIR = os.path.join(WWW, "js")
BACKUPS = os.path.join(DATA, "backups")
MONITOR_MIGRATIONS_FILE = os.path.join(DATA, "monitor_migrations.json")
DISABLED = os.path.join(DATA, "disabled.json")
DELETED = os.path.join(DATA, "deleted")
LIVEDIR = os.path.join(WWW, "live")
QRDIR = os.path.join(WWW, "qr")
CRED_FILE = os.path.join(ROOT, "data", "creds.json")
WEB_FILE = os.path.join(ROOT, "data", "web_sources.json")
L5_FILE = os.path.join(ROOT, "data", "android_playback_verified.json")
PARSECHECK_FILE = os.path.join(ROOT, "data", "parsecheck.json")
STAGE_FILE = os.path.join(ROOT, "data", "staging.json")
GH_FILE = os.path.join(ROOT, "data", "github.json")
VERSIONS = os.path.join(ROOT, "data", "versions")
CURRENT_V = os.path.join(ROOT, "data", "current_version.json")
SAMPLES = os.path.join(ROOT, "data", "samples.jsonl")
ROLLOUT = os.path.join(ROOT, "data", "rollout.json")
PUB_FILES = ("tvbox.json", "ok.json", "ok-safe.json", "tgyy.json", "catvod.json")
DEEP_FILE = os.path.join(ROOT, "data", "deepscan.json")
ENGINE_FILE = os.path.join(ROOT, "data", "engine_probe.json")
MEDIA_PROBE = os.environ.get("MEDIA_PROBE", "http://172.17.0.1:18098").rstrip("/")
ADB_AGENT = os.environ.get("ADB_AGENT", "http://172.17.0.1:18099").rstrip("/")
JS_DEV = os.environ.get("JS_DEV", "http://172.17.0.1:18097").rstrip("/")
JS_DEV_TOKEN = os.environ.get("JSDEV_TOKEN", "")
JSDEV_STARTER = None  # Installed by Android boot only for on-demand embedded Node.
JS_TEST_FILE = os.path.join(ROOT, "data", "js_test.json")
JS_BATCH_FILE = os.path.join(ROOT, "data", "js_batch.json")
SUB_TEST_FILE = os.path.join(ROOT, "data", "sub_test.json")
TVVERIFY_FILE = os.path.join(ROOT, "data", "l5_tv.json")
NETPROBE_FILE = os.path.join(ROOT, "data", "netprobe.json")
HEALTH_FILE = os.path.join(ROOT, "data", "health.json")
HEALTH_LOCK = threading.Lock()
HEALTH_HISTORY_FILE = os.path.join(ROOT, "data", "health_history.json")
HEALTH_HISTORY_LOCK = threading.Lock()
# 数据保存目录切换 / 迁移状态（仅当前进程有效）
DATA_MIGRATION_LOCK = threading.Lock()
DATA_SWITCHED = False
DATA_MIGRATION = {"state": "idle", "phase": "", "path": "", "source": "", "error": "",
                  "files": 0, "totalFiles": 0, "bytes": 0, "totalBytes": 0,
                  "startedAt": 0, "finishedAt": 0, "previous": "", "restart": ""}
_ADMIN_SERVER = None
try:
    HEALTH_HISTORY_DAYS = max(7, min(90, int(os.environ.get("HEALTH_HISTORY_DAYS", "90") or 90)))
except Exception:
    HEALTH_HISTORY_DAYS = 90
VIEWS_FILE = os.path.join(ROOT, "data", "views.json")
BUNDLES_FILE = os.path.join(ROOT, "data", "bundles.json")
ENGINE_BASE = os.environ.get("ENGINE_BASE", "http://172.17.0.1:18101").rstrip("/")
ENGINE_AUTO_HOURS = float(os.environ.get("ENGINE_AUTO_HOURS", "6"))
TVVERIFY = {"running": False, "done": 0, "total": 0, "host": "", "started": None, "current": ""}
ENGSCAN = {"running": False, "done": 0, "total": 0, "started": None, "current": "", "stop": False}
ENGSCAN_LOCK = threading.Lock()
TVVERIFY_LOCK = threading.Lock()
SPLIT_FILE = os.path.join(DATA, "split.json")
PROXY_FILE = os.path.join(DATA, "proxy.json")
AUDIT = os.path.join(DATA, "audit.log")
UIFILE = os.path.join(ADMIN_DIR, "ui.html")
APP_VERSION = os.environ.get("APP_VERSION", "2026.12.07")
REPO_URL = "https://github.com/liwei9745/tvbox-lan"


# Android embeds the service; Docker host defaults must never become device destinations.
def _is_android_runtime():
    return os.environ.get("TVBOX_INPROC") == "1" or hasattr(sys, "getandroidapilevel")


_ANDROID = _is_android_runtime()
PARSE_BRIDGE = os.environ.get("PARSE_BRIDGE", "" if _ANDROID else "http://172.17.0.1:18092").strip().rstrip("/")
# Only packaged standalone servers own a private probe by default. Explicit remote
# URLs and an explicitly empty value remain administrator-controlled.
_BUNDLED_PROBE = not _ANDROID and bool(getattr(sys, "frozen", False) and os.environ.get("TVBOX_STANDALONE") == "1")
BROWSER_PROBE = os.environ.get("BROWSER_PROBE", "" if _ANDROID else "http://172.17.0.1:18093").strip().rstrip("/")
BROWSER_PROBE_TOKEN = os.environ.get("BROWSER_PROBE_TOKEN", "").strip()
# 开箱即用：BROWSER_PROBE_AUTOSTART=1（默认）时，若探针不可达且本机存在
# tools/browser-probe.py + playwright，admin 会以子进程方式拉起它（仅回环）。
BROWSER_PROBE_AUTOSTART = not _ANDROID and os.environ.get("BROWSER_PROBE_AUTOSTART", "1").strip().lower() not in ("0", "false", "no", "off", "")
LAN_CAPABILITY = lan_capability.CapabilityGrant()
LAN_OFFER = lan_capability.OfflineOffer()
_BROWSER_PROBE_PROC = {"proc": None, "ts": 0.0}
_BROWSER_PROBE_PROC_LOCK = threading.Lock()
BROWSER_PROBE_CODES = ("OK", "NO_MEDIA", "NAVIGATION_TIMEOUT", "INVALID_URL", "URL_BLOCKED",
                       "BROWSER_ERROR", "BROWSER_UNAVAILABLE", "PROBE_UNAVAILABLE", "BUSY")
UPSTREAM = os.environ.get("UPSTREAM", "http://tvbox-lan").rstrip("/")
PASSWORD = os.environ.get("ADMIN_PASSWORD", "").strip()
PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "0.0.0.0")
PLAYER_PORT = os.environ.get("PLAYER_PORT", "18091")
PLAYER_INTERNAL = os.environ.get("PLAYER_INTERNAL", "http://tvbox-player:8000").rstrip("/")
LOGIN_INTERNAL = os.environ.get("LOGIN_INTERNAL", "http://tvbox-login:8000").rstrip("/")
BILI_SESS = {}
BILI_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")
PUBLIC_PLAYER = os.environ.get("PUBLIC_PLAYER", "").strip().rstrip("/")

LOCK = threading.RLock()
MAX_BODY = 64 * 1024 * 1024
BACKUP_KEEP = 30


# ---------------------------------------------------------------- 基础工具
def ensure_dirs():
    for d in (WWW, PYDIR, DATA, INBOX, BACKUPS, DELETED, LIVEDIR, QRDIR):
        os.makedirs(d, exist_ok=True)
    if not os.path.exists(CFG):
        # 老版本把完整配置直接放在 www/tvbox.json —— 迁移一次，再生成发布视图
        seed = {"sites": [], "lives": []}
        if os.path.exists(PUB):
            try:
                with open(PUB, "r", encoding="utf-8-sig") as f:
                    seed = json.load(f)
            except Exception:
                pass
        atomic_write(CFG, json.dumps(seed, ensure_ascii=False, indent=2) + "\n")


def atomic_write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

SUBSCRIPTION_POLICY_FILE = os.path.join(DATA, "subscription_policy.json")
SUBSCRIPTION_POLICY_LOCK = threading.RLock()
SUBSCRIPTION_GUIDE_LINK_IDS = {"tvbox", "ok", "ok-safe", "ok-deep", "ok-android", "tgyy", "arcane", "catvod", "ok-lab"}


def load_subscription_policy():
    d = _read_json(SUBSCRIPTION_POLICY_FILE, {})
    if not isinstance(d, dict):
        d = {}
    links = {}
    for k, v in (d.get("links") if isinstance(d.get("links"), dict) else {}).items():
        if isinstance(v, dict):
            v = v.get("enabled", True)
        links[str(k)] = bool(v)
    ratings = {}
    for k, v in (d.get("ratings") if isinstance(d.get("ratings"), dict) else {}).items():
        v = str(v or "").lower()
        if v in subscription_policy.VALID_RATINGS:
            ratings[str(k)] = v
    return {"adult_master_enabled": bool(d.get("adult_master_enabled", True)),
            "links": links, "ratings": ratings}


def save_subscription_policy(policy):
    os.makedirs(DATA, exist_ok=True)
    atomic_write(SUBSCRIPTION_POLICY_FILE, json.dumps(policy, ensure_ascii=False, indent=2) + "\n")


def subscription_view_from_path(path):
    try:
        raw = (parse_qs(urlparse(path).query).get("view") or ["full"])[0]
    except Exception:
        raw = "full"
    return "green" if str(raw).strip().lower() == "green" else "full"


def subscription_link_enabled(policy, link_id):
    return bool((policy.get("links") or {}).get(str(link_id), True))


def subscription_block_reason(policy, link_id, view, sites):
    if view == "green" or link_id not in SUBSCRIPTION_GUIDE_LINK_IDS:
        return ""
    if not subscription_link_enabled(policy, link_id):
        return "link_disabled"
    adult = int(subscription_policy.summarize(sites, policy.get("ratings") or {}).get("adult", 0))
    if adult > 0 and not policy.get("adult_master_enabled", True):
        return "adult_master_off"
    return ""


def subscription_block_message(reason):
    if reason == "link_disabled":
        return "该订阅链接已单独停用，可在客户端订阅页重新启用"
    if reason == "adult_master_off":
        return "该订阅包含成人内容，已被成人订阅总闸暂停"
    return "该订阅当前不可用"


def apply_subscription_view_doc(doc, view, policy):
    if view == "green" and isinstance(doc, dict) and isinstance(doc.get("sites"), list):
        out = dict(doc)
        out["sites"] = subscription_policy.filter_sites(doc["sites"], "green", policy.get("ratings") or {})
        return out
    return doc


def subscription_policy_public():
    p = load_subscription_policy()
    return {"ok": True, "adult_master_enabled": p["adult_master_enabled"],
            "links": p["links"], "ratings": p["ratings"]}


def load_cfg():
    with open(CFG, "r", encoding="utf-8-sig") as f:
        cfg = json.load(f)
    cfg.setdefault("sites", [])
    cfg.setdefault("lives", [])
    return cfg


def now():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


TASKS_FILE = os.path.join(ROOT, "data", "tasks.json")
SETTINGS_FILE = os.path.join(ROOT, "data", "settings.json")
BASES_FILE = os.path.join(ROOT, "data", "bases.json")
RECORDS_FILE = os.path.join(ROOT, "data", "records.jsonl")
RECORD_MAX = 400


def record_add(kind, title, total, ok, fail, note="", extra=None):
    try:
        row = {"ts": int(time.time()), "kind": kind, "title": title,
               "total": int(total or 0), "ok": int(ok or 0), "fail": int(fail or 0),
               "note": str(note or "")[:160]}
        if isinstance(extra, dict):
            row.update({k: v for k, v in list(extra.items())[:6]})
        with open(RECORDS_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        try:
            tg_async("【TVBox-LAN】%s：总数 %d / 通过 %d / 失败 %d" %
                     (title, int(total or 0), int(ok or 0), int(fail or 0)))
        except Exception:
            pass
    except Exception:
        pass


def records_list(kind="", limit=100):
    if not os.path.exists(RECORDS_FILE):
        return []
    try:
        with open(RECORDS_FILE, "r", encoding="utf-8") as fh:
            lines = fh.readlines()[-RECORD_MAX:]
    except Exception:
        return []
    rows = []
    for line in lines:
        try:
            r = json.loads(line)
        except Exception:
            continue
        if kind and r.get("kind") != kind:
            continue
        rows.append(r)
    rows.reverse()
    return rows[:max(1, min(int(limit or 100), 300))]


def load_tasks():
    d = _read_json(TASKS_FILE, {}) or {}
    if not isinstance(d, dict):
        d = {}
    for k in ("engine", "monitor"):
        d.setdefault(k, {})
        d[k].setdefault("enabled", True)
    return d


def save_tasks(d):
    atomic_write(TASKS_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def task_enabled(name):
    try:
        return bool(load_tasks().get(name, {}).get("enabled", True))
    except Exception:
        return True


def _fmt_interval(sec):
    sec = int(sec or 0)
    if sec % 3600 == 0:
        return "%d 小时" % (sec // 3600)
    if sec % 60 == 0:
        return "%d 分钟" % (sec // 60)
    return "%d 秒" % sec


def tasks_view():
    t = load_tasks()
    eng_sec = max(1800, int(ENGINE_AUTO_HOURS * 3600))
    try:
        ro = load_rollout()
        mon_sec = max(300, int(ro.get("interval") or 3600))
        mon_last = ro.get("last_run")
    except Exception:
        mon_sec, mon_last = 3600, None
    eng_last = None
    for r in records_list("engine", 1):
        eng_last = r.get("ts")
        break
    out = []
    out.append({"id": "engine", "name": "全源直连检测",
                "desc": "按间隔跑 CMS 直连检测 + Conflux 扩展检测（不再依赖 KO 引擎）",
                "interval": eng_sec, "interval_text": _fmt_interval(eng_sec),
                "enabled": bool(t["engine"].get("enabled", True)),
                "last_run": eng_last, "running": bool(ENGSCAN.get("running")),
                "action": "engine-scan"})
    out.append({"id": "monitor", "name": "分流监控",
                "desc": "定期刷新直连/代理分流结果，影响发布接口里的线路选择",
                "interval": mon_sec, "interval_text": _fmt_interval(mon_sec),
                "enabled": bool(t["monitor"].get("enabled", True)),
                "last_run": mon_last, "running": False,
                "action": "monitor-once"})
    crawl_last = None
    try:
        for t in crawl_view():
            if t.get("last_run"):
                crawl_last = max(crawl_last or 0, int(t["last_run"]))
    except Exception:
        crawl_last = None
    try:
        cw = float((load_settings().get("crawl") or {}).get("interval_hours") or 12)
    except Exception:
        cw = 12.0
    try:
        jd = _read_json(JS_TEST_FILE, {}) or {}
        js_last = jd.get("ts")
    except Exception:
        js_last = None
    out.append({"id": "jscheck", "name": "JS 源预检",
                "desc": "Node 执行器深扫所有 JS 源（home→分类→详情→播放，ESM 自动打包；CatPaw CommonJS 猫爪源启动后校验 /check+/config），ok_full / catpaw_ok 自动转正",
                "interval": 12 * 3600, "interval_text": _fmt_interval(12 * 3600),
                "enabled": bool(t.get("jscheck", {}).get("enabled", True)),
                "last_run": js_last, "running": False, "count": len(js_sources()),
                "action": "jscheck-run"})
    out.append({"id": "crawl", "name": "订阅爬取",
                "desc": "按间隔递归爬取已保存的订阅地址，新增源自动入候选并检测",
                "interval": int(cw * 3600), "interval_text": _fmt_interval(int(cw * 3600)),
                "enabled": bool(t.get("crawl", {}).get("enabled", True)),
                "last_run": crawl_last, "running": bool(CRAWL_JOB.get("running")),
                "count": len(crawl_view()), "action": "crawl-run"})
    for x in out:
        x["next_run"] = (int(x["last_run"]) + x["interval"]) if x.get("last_run") else None
    return out


LOG_LEVELS = {"fail": "bad", "error": "bad", "timeout": "bad", "warn": "warn", "skip": "warn"}


def audit_read(limit=200, q="", kind=""):
    if not os.path.exists(AUDIT):
        return []
    try:
        with open(AUDIT, "r", encoding="utf-8") as fh:
            lines = fh.readlines()[-2000:]
    except Exception:
        return []
    out = []
    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        action = str(r.get("action") or "")
        detail = str(r.get("detail") or "")
        if q and q.lower() not in (action + " " + detail).lower():
            continue
        if kind and not action.startswith(kind):
            continue
        r["level"] = "bad" if any(w in (action + detail).lower() for w in ("fail", "error", "失败", "超时")) else \
                     "warn" if any(w in (action + detail).lower() for w in ("skip", "warn", "停用", "跳过")) else "ok"
        out.append(r)
        if len(out) >= max(1, min(int(limit or 200), 500)):
            break
    return out


def audit_tail_stream(handler, seconds=900):
    """SSE：从当前 audit.log 末尾开始增量推送。"""
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Connection", "keep-alive")
    handler.send_header("X-Accel-Buffering", "no")
    handler.end_headers()
    try:
        offset = os.path.getsize(AUDIT) if os.path.exists(AUDIT) else 0
    except Exception:
        offset = 0
    deadline = time.time() + seconds
    last_beat = time.time()
    try:
        while time.time() < deadline:
            time.sleep(1.0)
            try:
                size = os.path.getsize(AUDIT)
            except Exception:
                size = offset
            if size < offset:
                offset = 0
            if size > offset:
                try:
                    with open(AUDIT, "r", encoding="utf-8", errors="replace") as fh:
                        fh.seek(offset)
                        chunk = fh.read()
                        offset = fh.tell()
                except Exception:
                    chunk = ""
                for line in chunk.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except Exception:
                        row = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "action": "raw", "detail": line[:300]}
                    handler.wfile.write(("data: " + json.dumps(row, ensure_ascii=False) + "\n\n").encode("utf-8"))
                handler.wfile.flush()
            if time.time() - last_beat > 15:
                handler.wfile.write(b": ping\n\n")
                handler.wfile.flush()
                last_beat = time.time()
    except (BrokenPipeError, ConnectionResetError):
        return


def load_settings():
    d = _read_json(SETTINGS_FILE, {}) or {}
    if not isinstance(d, dict):
        d = {}
    d.setdefault("net", {})
    d.setdefault("scan", {})
    return d


def save_settings(d):
    atomic_write(SETTINGS_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def data_migration_status():
    with DATA_MIGRATION_LOCK:
        d = dict(DATA_MIGRATION)
    total = d.get("totalBytes") or 0
    if d.get("state") == "running":
        d["percent"] = min(99, int(round(100.0 * (d.get("bytes") or 0) / total))) if total else 0
    else:
        d["percent"] = 100 if d.get("state") == "done" else 0
    return d


def data_location_view():
    rt = update_runtime()
    kind = rt.get("kind") or ""
    saved = {}
    try:
        saved = data_location.read_location() or {}
    except Exception:
        saved = {}
    standalone = os.environ.get("TVBOX_STANDALONE") == "1"
    editable = kind not in ("android", "docker") and standalone
    reason = ""
    if kind == "android":
        reason = "Android 的数据保存目录由应用管理，暂不支持在 Web 中修改"
    elif kind == "docker":
        reason = "Docker 部署请通过 compose 挂载卷（/srv）更改数据目录；容器内切换不会持久化"
    elif not standalone:
        reason = "当前是直接启动的管理后台（非独立版/桌面一体版入口），数据目录由启动参数决定，无法在 Web 中切换"
    saved_path = saved.get("path") or ""
    in_use = False
    if saved_path:
        try:
            in_use = os.path.normcase(os.path.abspath(saved_path)) == os.path.normcase(os.path.abspath(ROOT))
        except Exception:
            in_use = False
    return {"ok": True, "current": ROOT, "data": DATA, "saved": saved_path, "effective": ROOT,
            "savedInUse": in_use, "previous": saved.get("previous") or "",
            "default": data_location.default_data_root(), "kind": kind, "label": rt.get("label") or "",
            "editable": editable, "reason": reason, "switched": bool(DATA_SWITCHED),
            "migration": data_migration_status(),
            "suggestions": data_location.suggestions(ROOT) if editable else []}


def _stop_admin_background():
    srv = _ADMIN_SERVER
    if srv is not None:
        try:
            srv._stop_background.set()
        except Exception:
            pass


def _relaunch_argv():
    """构造自动重启的命令行：保留原参数，但去掉显式 --data（否则重启后仍用旧目录）。"""
    if getattr(sys, "frozen", False):
        raw = [sys.executable] + list(sys.argv[1:])
    else:
        raw = [sys.executable] + list(sys.argv)
    out = []
    i = 0
    while i < len(raw):
        a = raw[i]
        if a == "--data":
            i += 2
            continue
        if isinstance(a, str) and a.startswith("--data="):
            i += 1
            continue
        out.append(a)
        i += 1
    return out


def _trigger_admin_restart():
    """切换数据目录后重启服务。返回 "auto"（已安排自动重启）或 "manual"（需用户手动重启）。"""
    if os.environ.get("TVBOX_NO_RELAUNCH") == "1":
        return "manual"
    kind = update_runtime().get("kind") or ""
    if kind.startswith("desktop-"):
        # Electron 主进程监听退出码 75，并重新拉起内置服务
        def _exit_desktop():
            time.sleep(0.4)
            os._exit(75)
        threading.Thread(target=_exit_desktop, daemon=True).start()
        return "auto"
    if os.environ.get("TVBOX_STANDALONE") == "1":
        cmd = _relaunch_argv()
        env = os.environ.copy()
        # 显式数据目录环境变量不能压过刚保存的新目录指针
        env.pop("TVBOX_DATA", None)
        env.pop("TVBOX_DATA_CLI", None)
        env["TVBOX_RELAUNCH_WAIT_PORT"] = str(PORT)
        env["TVBOX_RELAUNCHED"] = "1"
        kwargs = {"cwd": os.getcwd(), "env": env, "stdin": subprocess.DEVNULL,
                  "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen(cmd, **kwargs)
        def _exit_standalone():
            time.sleep(0.6)
            os._exit(0)
        threading.Thread(target=_exit_standalone, daemon=True).start()
        return "auto"
    return "manual"


def _schedule_restart_after_switch():
    def _go():
        time.sleep(1.2)
        try:
            how = _trigger_admin_restart()
        except Exception as e:
            with DATA_MIGRATION_LOCK:
                DATA_MIGRATION["restart"] = "手动重启：" + str(e)[:120]
            return
        with DATA_MIGRATION_LOCK:
            DATA_MIGRATION["restart"] = "auto" if how == "auto" else "manual"
    threading.Thread(target=_go, daemon=True).start()


def _run_data_migration(src, dst):
    global DATA_SWITCHED
    def _progress(files, bytes_, total_files, total_bytes):
        with DATA_MIGRATION_LOCK:
            DATA_MIGRATION.update({"files": int(files), "bytes": int(bytes_),
                                   "totalFiles": int(total_files), "totalBytes": int(total_bytes),
                                   "percent": min(99, int(round(100.0 * int(bytes_) / int(total_bytes)))) if int(total_bytes) else 0})
    try:
        res = data_location.migrate_tree(src, dst, progress=_progress)
        with DATA_MIGRATION_LOCK:
            DATA_MIGRATION["phase"] = "校验完成，切换目录"
            DATA_SWITCHED = True  # 先挡住新的写请求，再写指针
        try:
            data_location.write_location(dst, previous=src)
        except Exception:
            DATA_SWITCHED = False
            raise
        with DATA_MIGRATION_LOCK:
            DATA_MIGRATION.update({"state": "done", "phase": "已完成，正在重启服务",
                                   "finishedAt": int(time.time()), "error": "",
                                   "files": int(res.get("files") or 0), "bytes": int(res.get("bytes") or 0),
                                   "totalFiles": int(res.get("files") or 0), "totalBytes": int(res.get("bytes") or 0),
                                   "percent": 100, "restart": "scheduled"})
        _schedule_restart_after_switch()
    except Exception as e:
        DATA_SWITCHED = False
        with DATA_MIGRATION_LOCK:
            DATA_MIGRATION.update({"state": "error", "phase": "迁移失败", "error": str(e)[:300],
                                   "finishedAt": int(time.time()), "restart": ""})


def api_data_location_start(body):
    """POST /api/data-location：{path, migrate} 切换数据目录（可选迁移）。返回 (status, payload)。"""
    global DATA_SWITCHED
    view = data_location_view()
    if not view["editable"]:
        return 400, {"ok": False, "error": view["reason"] or "当前环境不支持修改数据目录"}
    if DATA_MIGRATION.get("state") == "running":
        return 409, {"ok": False, "error": "数据迁移正在进行，请等待完成"}
    if DATA_SWITCHED:
        return 409, {"ok": False, "error": "数据目录已切换，请等待服务重启完成"}
    migrate = body.get("migrate", True)
    if isinstance(migrate, str):
        migrate = migrate.strip().lower() not in ("0", "false", "no", "off", "")
    migrate = bool(migrate)
    try:
        target = data_location.validate_target(ROOT, body.get("path"), migrate=migrate)
    except data_location.DataLocationError as e:
        return 400, {"ok": False, "error": str(e)}
    except Exception as e:
        return 400, {"ok": False, "error": "目录校验失败：%s" % str(e)[:160]}
    if migrate:
        with DATA_MIGRATION_LOCK:
            DATA_MIGRATION.update({"state": "running", "phase": "准备迁移", "path": target, "source": ROOT,
                                   "error": "", "files": 0, "totalFiles": 0, "bytes": 0, "totalBytes": 0,
                                   "startedAt": int(time.time()), "finishedAt": 0, "previous": ROOT,
                                   "restart": "", "percent": 0})
        _stop_admin_background()
        threading.Thread(target=_run_data_migration, args=(ROOT, target), daemon=True).start()
        return 200, {"ok": True, "started": True, "target": target}
    # 不迁移：直接写入指针并重启（目标目录已有数据时相当于切换到该数据）
    try:
        data_location.write_location(target, previous=ROOT)
    except Exception as e:
        return 500, {"ok": False, "error": "保存数据目录设置失败：%s" % str(e)[:160]}
    DATA_SWITCHED = True
    _stop_admin_background()
    with DATA_MIGRATION_LOCK:
        DATA_MIGRATION.update({"state": "done", "phase": "已切换，正在重启服务", "path": target,
                               "source": ROOT, "error": "", "files": 0, "totalFiles": 0,
                               "bytes": 0, "totalBytes": 0, "startedAt": int(time.time()),
                               "finishedAt": int(time.time()), "previous": ROOT, "restart": "scheduled",
                               "percent": 100})
    _schedule_restart_after_switch()
    return 200, {"ok": True, "started": False, "switched": True, "target": target}

def api_data_location_browse(body):
    """POST /api/data-location/browse：列出宿主机文件夹（仅独立版且数据目录可编辑时开放）。"""
    view = data_location_view()
    if not view["editable"]:
        return 400, {"ok": False, "error": view["reason"] or "当前环境不支持浏览宿主机目录"}
    if DATA_MIGRATION.get("state") == "running" or DATA_SWITCHED:
        return 409, {"ok": False, "error": "数据迁移/重启进行中，请稍后再浏览目录"}
    raw = ""
    if isinstance(body, dict):
        raw = str(body.get("path") or "")
    if not raw.strip():
        raw = view["current"]
    try:
        payload = data_location.browse_dirs(raw, current_root=view["current"])
    except data_location.DataLocationError as e:
        return 400, {"ok": False, "error": str(e)}
    except Exception as e:
        return 400, {"ok": False, "error": "读取目录失败：%s" % str(e)[:160]}
    return 200, payload


def settings_view():
    st = load_settings()
    scan = st.get("scan") or {}
    auto_hours = scan.get("auto_hours")
    try:
        auto_hours = float(auto_hours) if auto_hours not in (None, "", 0) else ENGINE_AUTO_HOURS
    except Exception:
        auto_hours = ENGINE_AUTO_HOURS
    backups = []
    try:
        if os.path.isdir(BACKUPS):
            backups = sorted(os.listdir(BACKUPS), reverse=True)[:6]
    except Exception:
        backups = []
    disabled_n = 0
    try:
        if os.path.exists(DISABLED):
            disabled_n = len(json.load(open(DISABLED, "r", encoding="utf-8")) or {})
    except Exception:
        disabled_n = 0
    net = st.get("net") or {}
    if "proxy_url" in net:
        cur_proxy = net.get("proxy_url") or ""
    else:
        try:
            npd = _read_json(NETPROBE_FILE, {}) or {}
            cur_proxy = str(npd.get("proxy") or ((npd.get("config") or {}).get("proxy")) or "")
            if not cur_proxy:
                with LOCK:
                    cur_proxy = str(load_cfg().get("proxy") or "")
        except Exception:
            cur_proxy = ""
    lg = st.get("legacy") or {}
    tvcfg = st.get("tv") or {}
    cw = st.get("crawl") or {}
    tg = st.get("tg") or {}
    if update_runtime()["kind"] == "android":
        # Do not expose legacy endpoint credentials on Android; leave them intact on disk.
        executor = {"node": {"startup_mode": js_embedded_startup_mode()}}
    else:
        js = st.get("js") or {}
        executor = {"js": {"dev_url": str(js.get("dev_url") or ""), "token": str(js.get("token") or "")}}
    return {"tg": {"enabled": bool(tg.get("enabled")), "bot_token": str(tg.get("bot_token") or ""),
                   "chat_id": str(tg.get("chat_id") or "")},
            "legacy": {"mode": str(lg.get("mode") or "on")},
            "tv": {"host": str(tvcfg.get("host") or ""),
                   "auto_tv": bool(tvcfg.get("auto_tv")),
                   "client": str(tvcfg.get("client") or "fongmi"),
                   "max_tv": int(tvcfg.get("max_tv") or 6)},
            "crawl": {"interval_hours": float(cw.get("interval_hours") or 12),
                      "max_fails": int(cw.get("max_fails") or 5),
                      "auto_resume_hours": float(cw.get("auto_resume_hours") or 24),
                      "prune_every": int(cw.get("prune_every") or 0),
                      "runs_since_prune": int(cw.get("runs_since_prune") or 0),
                      "last_prune": cw.get("last_prune") or None},
            "net": {"proxy_url": cur_proxy, "mode": "override" if "proxy_url" in net else "default"},
            "scan": {"auto_hours": auto_hours, "default_hours": ENGINE_AUTO_HOURS,
                     "engine_timeout": 120, "deep_workers": 4},
            "maintenance": {"backups": backups, "disabled": disabled_n,
                            "records": len(records_list("", 400))},
            **executor}


PACK_CLIENTS = {
    "arcane": {"label": "ArcaneTV", "file": "ok.json", "note": "插件接口；内置 Python 运行库"},
    "ok": {"label": "OK影视", "file": "ok.json", "note": "补了 parses/flags"},
    "tvbox": {"label": "TVBox / FongMi", "file": "tvbox.json", "note": "通用 TVBox 配置"},
    "tgyy": {"label": "天光云影", "file": "tgyy.json", "note": "嗅探更宽容"},
    "catvod": {"label": "猫影视 / CatVod", "file": "catvod.json", "note": "CMS 桥 + py 混合"},
}


def _norm_site(site):
    it = dict(site or {})
    api = str(it.get("api") or "")
    if "type" not in it:
        if api.startswith("cms") or "/api.php" in api:
            it["type"] = 1
        elif api.endswith(".js"):
            it["type"] = 3
        else:
            it["type"] = 3
    it.setdefault("searchable", 1)
    return it


def _cached_base():
    try:
        return str((_read_json(BASES_FILE, {}) or {}).get("base") or "").rstrip("/")
    except Exception:
        return ""


def pack_config(client, mode="published"):
    meta = PACK_CLIENTS.get(client)
    if not meta:
        return None
    if mode in ("lab", "deep"):
        if mode == "deep":
            try:
                deep = load_deep().get("items") or {}
                keep = {k for k, v in deep.items()
                        if (v or {}).get("tier") in ("direct", "client")
                        and int((v or {}).get("score") or 0) >= 50
                        and (v or {}).get("probe_ok") is not False}
            except Exception:
                keep = set()
            try:
                cfg = load_cfg()
            except Exception:
                cfg = {}
            base = _cached_base()
            sites = []
            for it in cfg.get("sites") or []:
                if it.get("key") not in keep or (it.get("stage") or "") == "rejected":
                    continue
                n = _norm_site(it)
                api = str(n.get("api") or "")
                if api.startswith("./") and base:
                    n["api"] = base + api[1:]
                sites.append(n)
            return {"sites": sites, "parses": [],
                    "lives": _clean_lives(cfg) if "_clean_lives" in globals() else [],
                    "flags": [], "_client": client, "_label": meta["label"], "_mode": "deep"}
        try:
            cfg = load_cfg()
        except Exception:
            cfg = {}
        base = _cached_base()
        sites = []
        for it in cfg.get("sites") or []:
            n = _norm_site(it)
            api = str(n.get("api") or "")
            if api.startswith("./") and base:
                n["api"] = base + api[1:]
            sites.append(n)
        return {"sites": sites, "parses": [],
                "lives": _clean_lives(cfg) if "_clean_lives" in globals() else [],
                "flags": [], "_client": client, "_label": meta["label"], "_mode": "lab"}
    path = os.path.join(WWW, meta["file"])
    doc = {}
    for cand in (path, os.path.join(WWW, "ok.json"), os.path.join(WWW, "tvbox.json")):
        if os.path.exists(cand):
            try:
                doc = json.load(open(cand, "r", encoding="utf-8")) or {}
                break
            except Exception:
                doc = {}
    sites = doc.get("sites") or []
    try:
        pub_doc = json.load(open(os.path.join(WWW, "tvbox.json"), "r", encoding="utf-8")) or {}
        pub_keys = {x.get("key") for x in (pub_doc.get("sites") or []) if x.get("key")}
        if pub_keys:
            filtered = [x for x in sites if x.get("key") in pub_keys]
            if filtered:
                sites = filtered
    except Exception:
        pass
    out = {"sites": [_norm_site(x) for x in sites]}
    for k in ("parses", "lives", "flags", "wallpaper", "logo", "spider"):
        if k in doc:
            out[k] = doc[k]
    out.setdefault("parses", [])
    out.setdefault("lives", [])
    out.setdefault("flags", [])
    out["_client"] = client
    out["_label"] = meta["label"]
    return out


def pack_check():
    rows = []
    for cid, meta in PACK_CLIENTS.items():
        row = {"id": cid, "label": meta["label"], "note": meta["note"], "ok": False, "errors": [], "warnings": []}
        try:
            doc = pack_config(cid) or {}
            sites = doc.get("sites") or []
            row["sites"] = len(sites)
            row["py"] = sum(1 for s in sites if str(s.get("api") or "").endswith(".py"))
            row["js"] = sum(1 for s in sites if str(s.get("api") or "").split("?")[0].endswith(".js"))
            row["cms"] = sum(1 for s in sites if int(s.get("type") or 0) == 1)
            row["parses"] = len(doc.get("parses") or [])
            if not sites:
                row["errors"].append("没有任何站点")
            for s in sites[:200]:
                if not s.get("key") or not s.get("name") or not s.get("api"):
                    row["errors"].append("存在缺少 key/name/api 的站点")
                    break
            if not doc.get("spider") and cid in ("tvbox",):
                row["warnings"].append("未配置 spider（依赖客户端自带运行库）")
            if cid == "arcane" and row["py"] == 0:
                row["warnings"].append("没有 py 源，ArcaneTV 的 Python 运行库用不上")
            row["ok"] = not row["errors"]
            modes = {}
            for m in ("published", "deep", "lab"):
                try:
                    modes[m] = len((pack_config(cid, m) or {}).get("sites") or [])
                except Exception:
                    modes[m] = None
            row["modes"] = modes
        except Exception as e:
            row["errors"].append(str(e)[:120])
        rows.append(row)
    return {"clients": rows, "ts": int(time.time())}


def pack_multi():
    base = ""
    try:
        cfg = load_cfg()
        base = str(cfg.get("base") or "").rstrip("/")
    except Exception:
        base = ""
    rows = []
    for cid, meta in PACK_CLIENTS.items():
        rows.append({"name": meta["label"], "url": "/api/cfg/pack?client=" + cid})
    return {"urls": rows, "name": "TVBox-LAN 多仓", "note": "客户端可直接填多仓地址"}


EXT_FILE = os.path.join(ROOT, "data", "extensions.json")


def load_extensions():
    d = _read_json(EXT_FILE, {}) or {}
    return d if isinstance(d, dict) and "items" in d else {"items": {}}


def save_extensions(d):
    atomic_write(EXT_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


CRAWL_SKIP_HOSTS = ("example.com", "json-schema.org", "w3.org", "schema.org", "openai.com",
                    "cloudflare.com", "vercel.com", "netlify.com", "github.com")


def _api_dup_of(cfg, api, ignore_key=None):
    """返回与 api 规范化后相同的既有站点（排除 ignore_key）。"""
    want = api_canon(api)
    for x in cfg.get("sites") or []:
        if ignore_key and x.get("key") == ignore_key:
            continue
        if api_canon(x.get("api")) == want:
            return x
    return None


def _crawl_add_cms(cfg, name, api, have, tag=None):
    api = str(api or "").strip()
    if not api.startswith("http") or api in have:
        return None
    dup = _api_dup_of(cfg, api)
    if dup:
        return "DUP:" + str(dup.get("key"))
    key = "cms_" + hashlib.sha1(api.encode()).hexdigest()[:10]
    site = {"key": key, "name": str(name or api)[:40], "type": 1, "api": api,
            "searchable": 1, "group": "CMS", "stage": "candidate"}
    if tag:
        site["crawl_tag"] = str(tag)[:40]
    cfg["sites"].append(site)
    have.add(api)
    return key


def _crawl_add_generic(cfg, name, api, have, typ=3, tag=None):
    api = str(api or "").strip()
    if not api.startswith("http") or api in have:
        return None
    dup = _api_dup_of(cfg, api)
    if dup:
        return "DUP:" + str(dup.get("key"))
    key = ("js_" if api.split("?")[0].endswith(".js") else "src_") + hashlib.sha1(api.encode()).hexdigest()[:10]
    site = {"key": key, "name": str(name or api)[:40], "type": typ, "api": api,
            "searchable": 1, "group": "爬取", "stage": "candidate"}
    if tag:
        site["crawl_tag"] = str(tag)[:40]
    cfg["sites"].append(site)
    have.add(api)
    return key


def prune_dead_sources():
    """删除彻底失效的源（引擎/电视/深度全部无通过，且失败≥2 或已有引擎记录）。返回 (deleted, items)。"""
    with LOCK:
        cfg = load_cfg()
        eng = load_engine().get("items") or {}
        tv = load_tvverify().get("items") or {}
        deep = load_deep().get("items") or {}
    dead = []
    for x in cfg["sites"]:
        k = x.get("key")
        if is_pan_source(x.get("name")):
            continue
        e = eng.get(k) or {}
        t = tv.get(k) or {}
        d = deep.get(k) or {}
        if (e.get("media_ok") or (t.get("verdict") == "ok")
                or d.get("server_ok") or d.get("seg_ok") or d.get("direct_ok")):
            continue
        if int(x.get("engine_fails") or 0) < 2 and not e:
            continue
        dead.append({"key": k, "name": x.get("name")})
    keys = [d["key"] for d in dead]
    if not keys:
        return 0, []
    with LOCK:
        cfg = load_cfg()
        deadset = set(keys)
        before = len(cfg["sites"])
        cfg["sites"] = [x for x in cfg["sites"] if x.get("key") not in deadset]
        save_cfg(cfg, "prune-dead")
    for path, field in ((os.path.join(ROOT, "data", "deepscan.json"), "items"),
                        (ENGINE_FILE, "results"),
                        (os.path.join(ROOT, "data", "l5.json"), "items")):
        try:
            d = _read_json(path, {}) or {}
            if field == "results":
                d["results"] = [x for x in (d.get("results") or []) if x.get("key") not in deadset]
            else:
                for k in list((d.get(field) or {}).keys()):
                    if k in deadset:
                        (d.get(field) or {}).pop(k, None)
            atomic_write(path, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
        except Exception:
            pass
    audit("prune", "删除 %d 个彻底失效源" % (before - len(cfg["sites"])))
    return before - len(cfg["sites"]), dead


CRAWL_FILE = os.path.join(ROOT, "data", "crawls.json")
CRAWL_LOCK = threading.Lock()
CRAWL_JOB = {"running": False, "current": "", "done": 0, "total": 0, "started": None, "last": None}


def load_crawls():
    d = _read_json(CRAWL_FILE, {}) or {}
    if not isinstance(d, dict) or "items" not in d:
        return {"items": []}
    return d


def save_crawls(d):
    atomic_write(CRAWL_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def crawl_view():
    d = load_crawls()
    return list(d.get("items") or [])


def run_crawl_task(task, scan=True):
    filt = task.get("filter") or "all"
    filters = None if filt in ("", "all", None) else [filt]
    stats = {}
    try:
        stats = crawl_import(task.get("url") or "", depth=int(task.get("depth") or 2),
                             max_urls=int(task.get("max") or 40), do_scan=bool(scan),
                             filters=filters, tag=task.get("name") or "")
    except Exception as e:
        stats = {"urls": 0, "added_keys": 0, "errors": [str(e)[:120]]}
    errs = (stats.get("errors") or [])[:5]
    ok_run = not errs
    auto_paused = ""
    with LOCK:
        d = load_crawls()
        items = d.get("items") or []
        for it in items:
            if it.get("id") == task.get("id"):
                it["last_run"] = int(time.time())
                it["last_stats"] = {k: v for k, v in (stats or {}).items() if k != "errors"}
                it["last_errors"] = errs
                it["added_total"] = int(it.get("added_total") or 0) + int(stats.get("added_keys") or 0)
                prev_added = {}
                for h in (it.get("history") or [])[:1]:
                    for a in (h.get("added") or []):
                        prev_added[a.get("key")] = a
                gone = []
                if prev_added:
                    with LOCK:
                        cur_keys = {x.get("key") for x in load_cfg()["sites"]}
                    gone = [a for k2, a in prev_added.items() if k2 not in cur_keys]
                entry = {"ts": int(time.time()),
                         "added": (stats.get("added_sites") or [])[:60],
                         "added_keys": int(stats.get("added_keys") or 0),
                         "gone": gone[:30], "gone_keys": len(gone),
                         "urls": int(stats.get("urls") or 0),
                         "errors": errs}
                cutoff = int(time.time()) - 7 * 86400
                hist = [h for h in ([entry] + (it.get("history") or [])) if int(h.get("ts") or 0) >= cutoff]
                it["history"] = hist[:20]
                it["run_count"] = int(it.get("run_count") or 0) + 1
                if ok_run:
                    it["fails"] = 0
                    it["next_run"] = 0
                    it.pop("paused_reason", None)
                    it.pop("paused_at", None)
                else:
                    fails = int(it.get("fails") or 0) + 1
                    it["fails"] = fails
                    try:
                        max_f = int((load_settings().get("crawl") or {}).get("max_fails") or 5)
                    except Exception:
                        max_f = 5
                    if max_f > 0 and fails >= max_f and it.get("enabled", True):
                        it["enabled"] = False
                        it["paused_reason"] = "连续失败 %d 次，已自动暂停" % fails
                        it["paused_at"] = int(time.time())
                        auto_paused = str(it.get("name") or "")
                    else:
                        auto_paused = ""
                    backoff_min = min(720, 30 * (2 ** min(fails - 1, 4)))
                    it["next_run"] = int(time.time()) + backoff_min * 60
                    it["backoff_min"] = backoff_min
        d["items"] = items
        save_crawls(d)
    if auto_paused:
        tg_async("【TVBox-LAN】爬取任务「%s」连续失败已自动暂停，请在订阅页检查地址后重新启用" % auto_paused)
    if errs:
        tg_async("【TVBox-LAN】爬取任务「%s」失败 %d 条，%d 分钟后重试：%s" %
                 (str(task.get("name") or task.get("url"))[:40], len(errs),
                  int(backoff_min), errs[0][:120]))
    # 每 N 次爬取自动清理失效源
    try:
        st = load_settings()
        cw = st.get("crawl") or {}
        every = int(cw.get("prune_every") or 0)
        if every > 0:
            cnt = int(cw.get("runs_since_prune") or 0) + 1
            if cnt >= every:
                deleted, items = prune_dead_sources()
                st = load_settings()
                st.setdefault("crawl", {})
                st["crawl"]["runs_since_prune"] = 0
                st["crawl"]["last_prune"] = {"ts": int(time.time()), "deleted": deleted}
                save_settings(st)
                audit("crawl-prune", "自动清理 %d 个失效源" % deleted)
                try:
                    record_add("prune", "自动清理失效源", deleted, 0, 0, note="爬取任务触发")
                except Exception:
                    pass
            else:
                st.setdefault("crawl", {})
                st["crawl"]["runs_since_prune"] = cnt
                save_settings(st)
    except Exception:
        pass
    try:
        record_add("crawl", "订阅爬取", stats.get("urls") or 0, stats.get("added_keys") or 0,
                   0, note=str(task.get("url") or "")[:80])
    except Exception:
        pass
    return stats


def run_crawls(ids=None, scan=True):
    tasks = [t for t in crawl_view() if t.get("enabled", True)]
    if ids:
        want = set(ids)
        tasks = [t for t in tasks if t.get("id") in want]
    if not tasks:
        return {"started": False, "total": 0}
    with CRAWL_LOCK:
        if CRAWL_JOB["running"]:
            return {"started": False, "total": 0, "error": "已有爬取任务在运行"}
        CRAWL_JOB.update(running=True, done=0, total=len(tasks), started=int(time.time()), current="", last=None)

    def worker():
        try:
            for t in tasks:
                with CRAWL_LOCK:
                    CRAWL_JOB["current"] = t.get("name") or t.get("url") or ""
                try:
                    run_crawl_task(t, scan=scan)
                except Exception as e:
                    with LOCK:
                        d = load_crawls()
                        for it in d.get("items") or []:
                            if it.get("id") == t.get("id"):
                                it["last_errors"] = [str(e)[:120]]
                        save_crawls(d)
                with CRAWL_LOCK:
                    CRAWL_JOB["done"] += 1
        finally:
            with CRAWL_LOCK:
                CRAWL_JOB["running"] = False
                CRAWL_JOB["current"] = ""
                CRAWL_JOB["last"] = int(time.time())
    threading.Thread(target=worker, daemon=True).start()
    return {"started": True, "total": len(tasks)}


def revive_paused():
    """自动暂停到点后恢复（探活式）：返回恢复数量。"""
    try:
        resume_h = float((load_settings().get("crawl") or {}).get("auto_resume_hours") or 24)
    except Exception:
        resume_h = 24.0
    if resume_h <= 0:
        return 0
    now_ts = int(time.time())
    count = 0
    with LOCK:
        d = load_crawls()
        for t in d.get("items") or []:
            if (not t.get("enabled", True)) and t.get("paused_at"):
                if int(t.get("paused_at") or 0) + int(resume_h * 3600) <= now_ts:
                    t["enabled"] = True
                    t["fails"] = 0
                    t["next_run"] = 0
                    t["last_auto_resume"] = now_ts
                    t.pop("paused_reason", None)
                    count += 1
        if count:
            save_crawls(d)
    return count

def task_in_window(task, now=None):
    ws = str(task.get("win_start") or "").strip()
    we = str(task.get("win_end") or "").strip()
    if not ws or not we:
        return True
    try:
        sh, sm = [int(x) for x in ws.split(":")[:2]]
        eh, em = [int(x) for x in we.split(":")[:2]]
    except Exception:
        return True
    t = now or time.localtime()
    cur = t.tm_hour * 60 + t.tm_min
    a = sh * 60 + sm
    b = eh * 60 + em
    if a <= b:
        return a <= cur < b
    return cur >= a or cur < b


def jscheck_loop(stop):
    while not stop.is_set():
        try:
            if stop.wait(6 * 3600):
                return
            if not task_enabled("jscheck"):
                continue
            if js_sources():
                js_scan(promote=True, deep=True, demote_bad=True, start_embedded=False)
        except Exception:
            if stop.wait(600):
                return


def crawl_loop(stop):
    while not stop.is_set():
        try:
            hrs = 12.0
            try:
                v = (load_settings().get("crawl") or {}).get("interval_hours")
                if v:
                    hrs = float(v)
            except Exception:
                pass
            if stop.wait(max(600, int(hrs * 3600))):
                return
            if not task_enabled("crawl"):
                continue
            now_ts = int(time.time())
            try:
                revive_paused()
            except Exception:
                pass
            due = [t for t in crawl_view() if t.get("enabled", True)
                   and (not t.get("next_run") or int(t.get("next_run") or 0) <= now_ts)
                   and task_in_window(t)]
            if due and not CRAWL_JOB["running"]:
                run_crawls(ids=[t["id"] for t in due], scan=True)
        except Exception:
            if stop.wait(600):
                return


def _crawl_add_jar(cfg, name, api, spider, have, tag=None):
    api = str(api or "").strip()
    spider = str(spider or "").strip()
    if not api:
        return None
    dup = _api_dup_of(cfg, api)
    if dup:
        return "DUP:" + str(dup.get("key"))
    key = "jar_" + hashlib.sha1((api + "|" + spider).encode()).hexdigest()[:10]
    if key in {x.get("key") for x in cfg.get("sites") or []}:
        return None
    site = {"key": key, "name": str(name or api)[:40], "type": 3, "api": api,
            "spider": spider, "searchable": 1, "group": "JAR", "stage": "candidate"}
    if tag:
        site["crawl_tag"] = str(tag)[:40]
    cfg["sites"].append(site)
    return key


def jar_probe(url, timeout=40):
    """下载 jar 蜘蛛（支持 ;md5; 校验）并检查结构（zip/dex/so）。"""
    out = {"ok": False, "size": 0, "dex": 0, "so": 0, "error": "", "md5": ""}
    raw_url = str(url or "").strip()
    if not raw_url.startswith("http"):
        out["error"] = "非 http 地址"
        return out
    url = raw_url
    want_md5 = ""
    if ";md5;" in raw_url:
        url, want_md5 = raw_url.split(";md5;", 1)
        want_md5 = want_md5.split(";")[0].strip().lower()
    out["md5"] = want_md5
    try:
        raw = fetch_url(url, timeout=timeout)
    except Exception as e:
        out["error"] = "下载失败: %s" % str(e)[:80]
        return out
    out["size"] = len(raw)
    if not raw or len(raw) < 1024:
        out["error"] = "文件过小或为空"
        return out
    if want_md5:
        got = hashlib.md5(raw).hexdigest().lower()
        if got != want_md5:
            out["error"] = "md5 不匹配（可能被篡改/防盗链）"
            return out
    try:
        import zipfile, io as _io
        zf = zipfile.ZipFile(_io.BytesIO(raw))
        names = zf.namelist()
        out["dex"] = sum(1 for n in names if n.endswith(".dex"))
        out["so"] = sum(1 for n in names if n.endswith(".so"))
        out["ok"] = out["dex"] > 0
        if not out["ok"]:
            out["error"] = "jar 内没有 classes.dex"
    except Exception as e:
        out["error"] = "不是有效 jar/zip: %s" % str(e)[:60]
    return out


def crawl_import(seed, depth=2, max_urls=40, do_scan=True, filters=None, tag=None):
    """像 EcoHub 一样递归爬取订阅：多仓/配置/libretv/CMS 行/扩展。
    filters: None=全部；否则为允许的类型集合（cms/js/py/other）。
    """
    allow = set(filters or [])
    def _allow(kind):
        return (not allow) or (kind in allow)
    from collections import deque
    queue = deque([(str(seed).strip(), 0)])
    seen = set()
    stats = {"urls": 0, "sites": 0, "cms": 0, "js": 0, "py": 0, "multi": 0,
             "extensions": 0, "lives": 0, "skipped": 0, "errors": []}
    added_keys = []
    added_sites = []
    with LOCK:
        cfg = load_cfg()
    have = {x.get("api") for x in cfg["sites"]}
    ext_items = {}
    lives_new = []
    probe_budget = [15]
    while queue and stats["urls"] < max_urls:
        url, lvl = queue.popleft()
        if not url.startswith("http") or url in seen:
            continue
        host = urlparse(url).hostname or ""
        if any(h in host for h in CRAWL_SKIP_HOSTS):
            stats["skipped"] += 1
            continue
        seen.add(url)
        stats["urls"] += 1
        try:
            raw = fetch_url(url, timeout=25, limit=8 * 1024 * 1024)
        except Exception as e:
            stats["errors"].append("%s: %s" % (url[:60], str(e)[:60]))
            continue
        text = raw.decode("utf-8", "replace")
        doc = None
        try:
            doc = json.loads(text)
        except Exception:
            doc = None
        if isinstance(doc, dict):
            # 多仓
            if isinstance(doc.get("urls"), list):
                stats["multi"] += 1
                for it in (doc.get("urls") or [])[:30]:
                    nxt = it.get("url") if isinstance(it, dict) else str(it)
                    if nxt and nxt.startswith("http") and lvl < depth:
                        queue.append((nxt, lvl + 1))
            # TVBox 配置
            for site in (doc.get("sites") or []):
                if not isinstance(site, dict):
                    continue
                api = str(site.get("api") or "").strip()
                name = str(site.get("name") or site.get("key") or "")[:40]
                if not api:
                    continue
                if api.split("?")[0].endswith(".js"):
                    if not _allow("js"):
                        stats["skipped"] += 1
                        continue
                    if probe_budget[0] <= 0:
                        stats["skipped"] += 1
                        continue
                    probe_budget[0] -= 1
                    probe = probe_js(api)
                    if probe.get("kind") == "spider":
                        k = _crawl_add_generic(cfg, name, api, have, tag=tag)
                        if k:
                            stats["js"] += 1
                            added_keys.append(k)
                            added_sites.append({"key": k, "name": name, "api": api, "type": 3})
                    else:
                        stats["skipped"] += 1
                elif api.split("?")[0].endswith(".py"):
                    if not _allow("py"):
                        stats["skipped"] += 1
                        continue
                    k = _crawl_add_generic(cfg, name, api, have)
                    if k:
                        stats["py"] += 1
                        added_keys.append(k)
                elif cms_looks_real(api) or "/api.php" in api:
                    if not _allow("cms"):
                        stats["skipped"] += 1
                        continue
                    k = _crawl_add_cms(cfg, name, api, have, tag=tag)
                    if k:
                        stats["cms"] += 1
                        added_keys.append(k)
                        added_sites.append({"key": k, "name": name, "api": api, "type": 1})
                else:
                    if not _allow("other"):
                        stats["skipped"] += 1
                        continue
                    typ_out = 3
                    k = _crawl_add_generic(cfg, name, api, have, tag=tag)
                    if k:
                        stats["sites"] += 1
                        added_keys.append(k)
                        added_sites.append({"key": k, "name": name, "api": api, "type": typ_out})
            # libretv
            for src in (doc.get("sources") or []):
                if isinstance(src, dict) and _allow("cms"):
                    k = _crawl_add_cms(cfg, src.get("name"), src.get("url"), have, tag=tag)
                    if k:
                        stats["cms"] += 1
                        added_keys.append(k)
                        added_sites.append({"key": k, "name": str(src.get("name") or "")[:40],
                                            "api": str(src.get("url") or ""), "type": 1})
            # conflux
            for pkg in (doc.get("packages") or []):
                if isinstance(pkg, dict) and pkg.get("id"):
                    ext_items[pkg["id"]] = {"id": pkg["id"], "name": str(pkg.get("title") or pkg["id"]),
                                            "version": str(pkg.get("version") or ""),
                                            "url": str(pkg.get("url") or ""), "md5": str(pkg.get("md5") or ""),
                                            "source": url, "ts": int(time.time())}
                    stats["extensions"] += 1
            continue
        # 文本：CMS 行 / m3u
        if not any(ln.strip().startswith("http") for ln in text.splitlines()) and not _is_live_text(text):
            stats["errors"].append("%s: 内容无法识别（可能 404 或非订阅格式）" % url[:60])
            continue
        if "#EXTM3U" in text[:200]:
            lives_new.append(url)
            stats["lives"] += 1
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("http"):
                continue
            if "/api.php" in line or "provide/vod" in line:
                k = _crawl_add_cms(cfg, "crawl", line, have, tag=tag)
                if k:
                    stats["cms"] += 1
                    added_keys.append(k)
    if added_keys:
        with LOCK:
            save_cfg(cfg, "crawl")
            audit("crawl", "%s -> %d 新增" % (str(seed)[:60], len(added_keys)))
    if ext_items:
        d = load_extensions()
        d.setdefault("items", {}).update(ext_items)
        save_extensions(d)
    if lives_new:
        with LOCK:
            cfg2 = load_cfg()
            lives = cfg2.get("lives") or []
            have_l = {x.get("url") for x in lives}
            for u in lives_new:
                if u not in have_l:
                    lives.append({"name": "爬取直播", "type": 1, "url": u, "playerType": 1})
            cfg2["lives"] = lives
            save_cfg(cfg2, "crawl-lives")
    started = False
    if do_scan and added_keys:
        try:
            started = start_cms_scan([k for k in added_keys if k.startswith("cms_")])
        except Exception:
            started = False
    stats["added_keys"] = len(added_keys)
    stats["added_sites"] = added_sites[:60]
    stats["scan"] = bool(started)
    return stats


def subscribe_detect(url):
    """识别一个订阅地址的格式，返回 {format, meta, items}。"""
    url = str(url or "").strip()
    if not url.startswith("http"):
        return {"ok": False, "error": "地址必须是 http(s)"}
    try:
        raw = fetch_url(url, timeout=30, limit=12 * 1024 * 1024)
    except Exception as e:
        return {"ok": False, "error": "下载失败: %s" % str(e)[:100]}
    text = raw.decode("utf-8", "replace")
    low = url.lower()
    low_path = urlparse(url).path.lower().rstrip("/")
    if low_path.endswith(".md5"):
        mm = re.search(r"[0-9a-fA-F]{32}", text)
        return {"ok": True, "format": "js_md5", "meta": {"md5": mm.group(0).lower() if mm else "", "bytes": len(raw)}, "items": []}
    if low_path.endswith(".js"):
        try:
            low_text = text.lower()
            if text[:40].startswith(("ENC1:", "ENC2:")):
                fmt = "js_encrypted"
            elif any(sig.lower() in low_text for sig in JS_SPIDER_SIGNS):
                fmt = "js_spider"
            else:
                fmt = "js_other"
        except Exception:
            fmt = "js_other"
        return {"ok": True, "format": fmt, "meta": {"bytes": len(raw)}, "items": []}
    if low.endswith((".m3u", ".m3u8")) or text.lstrip().startswith("#EXTM3U"):
        return {"ok": True, "format": "m3u", "meta": {"lines": text.count("\n") + 1}, "items": []}
    doc = None
    try:
        doc = json.loads(text)
    except Exception:
        doc = None
    if isinstance(doc, dict):
        if isinstance(doc.get("sites"), list):
            sites = doc.get("sites") or []
            return {"ok": True, "format": "tvbox_json",
                    "meta": {"sites": len(sites), "parses": len(doc.get("parses") or []),
                             "lives": len(doc.get("lives") or [])},
                    "items": [{"name": str(x.get("name") or x.get("key") or "")[:40]} for x in sites[:20]]}
        if isinstance(doc.get("urls"), list):
            return {"ok": True, "format": "multi_repo",
                    "meta": {"urls": len(doc.get("urls") or [])},
                    "items": [{"name": str((x or {}).get("name") or (x or {}).get("url") or "")[:60],
                               "url": str((x or {}).get("url") or "")[:300]}
                              for x in (doc.get("urls") or [])[:10]]}
        if isinstance(doc.get("sources"), list):
            return {"ok": True, "format": "libretv",
                    "meta": {"sources": len(doc.get("sources") or [])},
                    "items": [{"name": str(x.get("name") or "")[:40], "url": str(x.get("url") or "")[:120]}
                              for x in (doc.get("sources") or [])[:80]]}
        if isinstance(doc.get("packages"), list):
            return {"ok": True, "format": "conflux",
                    "meta": {"packages": len(doc.get("packages") or [])},
                    "items": [{"id": str(p.get("id") or ""), "name": str(p.get("title") or ""),
                               "version": str(p.get("version") or ""), "url": str(p.get("url") or ""),
                               "md5": str(p.get("md5") or "")} for p in (doc.get("packages") or [])
                              if isinstance(p, dict)][:80]}
        if isinstance(doc.get("list"), list) and any(k in doc for k in ("page", "pagecount", "page_count", "total")):
            return {"ok": True, "format": "cms_api", "meta": {"list": len(doc.get("list") or [])}, "items": []}
        return {"ok": True, "format": "json_other", "meta": {"keys": list(doc.keys())[:8]}, "items": []}
    if isinstance(doc, list):
        return {"ok": True, "format": "json_other", "meta": {"array": len(doc)}, "items": []}
    if any("api.php" in ln or "provide/vod" in ln for ln in text.splitlines()[:5]):
        return {"ok": True, "format": "cms_api", "meta": {"lines": len(text.splitlines())}, "items": []}
    return {"ok": True, "format": "unknown", "meta": {"bytes": len(raw)}, "items": []}


RETRY_FILE = os.path.join(ROOT, "data", "retry_queue.json")


def load_retry():
    d = _read_json(RETRY_FILE, {}) or {}
    return d if isinstance(d, dict) and "items" in d else {"items": {}}


def save_retry(d):
    atomic_write(RETRY_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def retry_add(key, checker="engine", reason=""):
    if not key:
        return
    d = load_retry()
    items = d.get("items") or {}
    it = items.get(key) or {"fails": 0}
    it["fails"] = int(it.get("fails") or 0) + 1
    it["last"] = int(time.time())
    it["checker"] = checker
    it["reason"] = str(reason or "")[:120]
    items[key] = it
    d["items"] = items
    save_retry(d)


def retry_remove(key):
    d = load_retry()
    items = d.get("items") or {}
    if items.pop(key, None) is not None:
        d["items"] = items
        save_retry(d)


def retry_view(limit=200):
    d = load_retry()
    items = d.get("items") or {}
    try:
        with LOCK:
            names = {x.get("key"): x.get("name") for x in load_cfg().get("sites") or []}
    except Exception:
        names = {}
    rows = []
    for k, v in items.items():
        rows.append({"key": k, "name": names.get(k) or k, "fails": int(v.get("fails") or 0),
                     "last": v.get("last"), "checker": v.get("checker") or "engine",
                     "reason": v.get("reason") or ""})
    rows.sort(key=lambda x: -(x.get("last") or 0))
    return rows[:limit]


def tg_settings():
    try:
        tg = (load_settings().get("tg") or {})
    except Exception:
        tg = {}
    return {"enabled": bool(tg.get("enabled")), "bot_token": str(tg.get("bot_token") or ""),
            "chat_id": str(tg.get("chat_id") or "")}


def tg_send(text):
    tg = tg_settings()
    if not tg["enabled"] or not tg["bot_token"] or not tg["chat_id"]:
        return {"ok": False, "error": "未启用或缺少 token/chat_id"}
    url = "https://api.telegram.org/bot%s/sendMessage" % tg["bot_token"]
    payload = json.dumps({"chat_id": tg["chat_id"], "text": text[:3500],
                          "disable_web_page_preview": True}).encode()
    proxy = ""
    try:
        proxy = net_proxy_url() or ""
    except Exception:
        proxy = ""
    try:
        handlers = []
        if proxy:
            u = urlparse(proxy)
            hostport = "%s://%s:%s" % (u.scheme, u.hostname, u.port)
            handlers.append(ProxyHandler({"http": hostport, "https": hostport}))
        opener = build_opener(*(handlers + [HTTPSHandler(context=_SSL)]))
        req = Request(url, data=payload, headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=20) as r:
            return {"ok": bool(json.loads(r.read()).get("ok")), "proxy": bool(proxy)}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120]), "proxy": bool(proxy)}


def tg_async(text):
    try:
        threading.Thread(target=tg_send, args=(text,), daemon=True).start()
    except Exception:
        pass


def audit(action, detail=""):
    try:
        line = json.dumps({"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                           "action": action, "detail": detail}, ensure_ascii=False)
        with open(AUDIT, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def backup_cfg(tag="auto"):
    """改动前备份，返回备份文件名"""
    name = f"tvbox-{now()}-{tag}.json"
    dst = os.path.join(BACKUPS, name)
    try:
        os.makedirs(BACKUPS, exist_ok=True)
    except OSError:
        pass
    # Android app-private filesystems can reject shutil.copystat utime (Python issue 28141);
    # copy contents only. save_cfg also survives a backup OSError so a validated import is not lost.
    shutil.copyfile(CFG, dst)
    files = sorted(f for f in os.listdir(BACKUPS) if f.endswith(".json"))
    for old in files[:-BACKUP_KEEP]:
        try:
            os.remove(os.path.join(BACKUPS, old))
        except OSError:
            pass
    return name


def load_publish():
    try:
        with open(PUBLISH_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    mode = str(d.get("mode") or "all")
    if mode not in ("all", "healthy", "playable"):
        mode = "all"
    return {"mode": mode,
            "dropDead": bool(d.get("dropDead", True)),
            "dropUnplayable": bool(d.get("dropUnplayable", False)),
            "dropWeak": bool(d.get("dropWeak", False)),
            "dropRisky": bool(d.get("dropRisky", False))}


def save_publish(d):
    atomic_write(PUBLISH_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def load_usability():
    try:
        with open(os.path.join(DATA, "usability.json"), "r", encoding="utf-8") as f:
            return json.load(f).get("results") or {}
    except Exception:
        return {}


def published_cfg(cfg):
    """按发布策略过滤：只把「健康 / 可播」的源放进给客户端的配置。

    mode=playable 时以 data/playback_verified.json 的逐源媒体响应白名单为准；
    不能仅凭首页有数据或静态 parse/java 风险标签判可播/不可播。
    """
    st = load_publish()
    if st["mode"] not in ("healthy", "playable"):
        return cfg
    live = (load_liveness() or {}).get("results") or {}
    probe = load_usability()
    verified = set()
    try:
        vp = os.path.join(DATA, "playback_verified.json")
        verified = set((json.load(open(vp, "r", encoding="utf-8")) or {}).get("keys") or [])
    except Exception:
        verified = set()
    keep = []
    for s in cfg["sites"]:
        k = s.get("key")
        # Conflux 扩展源与 jar 蜘蛛源不是 FongMi 插件接口能直接消费的格式，不进常规发布配置
        if str(k or "").startswith(("cfx_", "jar_")):
            continue
        stage = (s.get("stage") or "").strip()
        if stage in ("candidate", "rejected"):
            continue
        if st["dropDead"] and (live.get(k) or {}).get("status") == "dead":
            continue
        if stage == "promoted":
            # 人工/L5 转正的源不再受"playable 白名单"限制，但仍受 dead 过滤
            keep.append(s)
            continue
        ust = (probe.get(k) or {}).get("status")
        if st["mode"] == "playable" and k not in verified:
            continue
        if st["dropUnplayable"] and ust == "fail":
            continue
        if st["dropWeak"] and ust in ("weak", "warn"):
            continue
        if st["dropRisky"] and any(shells.source_risk(s.get("api")).values()):
            continue
        keep.append(s)
    out = dict(cfg)
    out["sites"] = keep
    return out


def _cache_bases(base="", player=""):
    try:
        old = _read_json(BASES_FILE, {}) or {}
        if base:
            old["base"] = base
        if player:
            old["player"] = player
        old["ts"] = int(time.time())
        atomic_write(BASES_FILE, json.dumps(old, ensure_ascii=False) + "\n")
    except Exception:
        pass


def cached_player_base():
    if PUBLIC_PLAYER:
        return PUBLIC_PLAYER.rstrip("/")
    try:
        d = _read_json(BASES_FILE, {}) or {}
        return str(d.get("player") or "").rstrip("/")
    except Exception:
        return ""


def publish(cfg):
    """把发布视图写到 www/tvbox.json，并同步生成其它空壳配置"""
    pub = published_cfg(cfg)
    try:
        # tvbox.json 需要带 parses/flags（否则 parse=1 的 py 源在客户端播不了）
        pb = cached_player_base()
        doc = pub
        try:
            doc = shells.build_tvbox(pub, "", pb)
        except Exception:
            doc = pub
        atomic_write(PUB, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    except Exception:
        pass
    try:
        shells.write_static(WWW, pub, base="", player_base=cached_player_base())
    except Exception:
        pass
    try:
        catpaw_build()
    except Exception:
        pass
    snapshot_publish("publish")
    return pub


def regen_configs(cfg):
    """每次改动后同步生成多空壳配置（失败不影响主流程）"""
    publish(cfg)


def save_cfg(cfg, tag="edit"):
    try:
        backup_cfg(tag)
    except OSError as e:
        # Backup metadata/permission trouble must not discard a validated import.
        # The config write below is atomic; leave a visible audit record instead.
        try:
            audit("backup-warning", ("%s: %s" % (tag, e))[:160])
        except Exception:
            pass
    atomic_write(CFG, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
    regen_configs(cfg)


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def py_path_of(site):
    api = str(site.get("api") or "")
    if not api.startswith("./"):
        return None
    p = os.path.normpath(os.path.join(WWW, api[2:]))
    if not p.startswith(WWW + os.sep):
        return None
    return p


def norm_name(name):
    s = str(name or "")
    s = re.sub(r"[\U00010000-\U0010ffff]", "", s)
    s = re.sub(r"[\[\]()（）·•\s\-_.,，。!！?？]+", "", s)
    return s.lower()


def clean_name(filename):
    base = os.path.basename(filename)
    base = re.sub(r"\.(py|PY)$", "", base)
    base = re.sub(r"\s*\(\d+\)\s*$", "", base)
    base = re.sub(r"\.py$", "", base, flags=re.I)
    return base.strip() or "未命名"


def site_group(name):
    if "·" in name:
        return name.split("·")[0].strip()
    return "未分类"


def decode_source(raw):
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def validate_source(text):
    if "class Spider" not in text:
        return "缺少 class Spider 定义"
    if "def homeContent" not in text:
        return "缺少 homeContent 方法"
    return None


def dedupe_key(base):
    k = re.sub(r"[^0-9a-zA-Z_.-]", "", base)[:24] or "site"
    return k.lower()


def unique_key(cfg, base):
    used = {s.get("key") for s in cfg["sites"]}
    k = dedupe_key(base)
    n = 1
    cand = k
    while cand in used:
        n += 1
        cand = f"{k}-{n}"
    return cand


def unique_name(cfg, name):
    used = {str(s.get("name") or "") for s in cfg["sites"]}
    if name not in used:
        return name
    n = 2
    while f"{name} ({n})" in used:
        n += 1
    return f"{name} ({n})"


# ---------------------------------------------------------------- 业务
def site_view(site, checks=None, split=None):
    p = py_path_of(site)
    size = os.path.getsize(p) if p and os.path.exists(p) else 0
    item = {
        "key": site.get("key"),
        "name": site.get("name"),
        "group": site_group(str(site.get("name") or "")),
        "api": site.get("api"),
        "file": os.path.basename(p) if p else "",
        "size": size,
        "ok": bool(p and os.path.exists(p)),
    }
    if site.get("stage"):
        item["stage"] = site.get("stage")
    if site.get("stage_view"):
        item["stageView"] = site.get("stage_view")
    if checks and item["file"]:
        item["http"] = checks.get(item["file"])
    if p and os.path.exists(p):
        flags = scan_py(p)
        if flags:
            item["flags"] = flags
    host = site_host(site)
    if host:
        item["host"] = host
        st = split_of(host, split)
        if st:
            item["split"] = st
    return item


def stats(cfg):
    sites = cfg["sites"]
    py_files = [f for f in os.listdir(PYDIR) if f.lower().endswith(".py")]
    referenced = set()
    missing = 0
    total = 0
    for s in sites:
        p = py_path_of(s)
        if p and os.path.exists(p):
            referenced.add(os.path.basename(p))
            total += os.path.getsize(p)
        else:
            missing += 1
    orphan = [f for f in py_files if f not in referenced]
    content, names = dup_groups(cfg)
    disabled = 0
    if os.path.exists(DISABLED):
        try:
            disabled = len(json.load(open(DISABLED, "r", encoding="utf-8")))
        except Exception:
            disabled = 0
    split = load_split()
    sp = {"direct": 0, "proxy": 0, "unknown": 0}
    for s in sites:
        st = split_of(site_host(s), split)
        sp[st if st in sp else "unknown"] += 1
    return {
        "sites": len(sites),
        "splits": sp,
        "splitTs": split.get("ts"),
        "pyFiles": len(py_files),
        "missing": missing,
        "orphan": len(orphan),
        "bytes": total,
        "dupContent": len(content),
        "dupName": len(names),
        "disabled": disabled,
        "lives": len(cfg.get("lives") or []),
    }


def load_disabled():
    if not os.path.exists(DISABLED):
        return {}
    try:
        return json.load(open(DISABLED, "r", encoding="utf-8"))
    except Exception:
        return {}


def save_disabled(store):
    atomic_write(DISABLED, json.dumps(store, ensure_ascii=False, indent=2))


def api_canon(api):
    """把接口地址规范化成去重键：忽略大小写/www/scheme/默认端口/末尾斜杠/
    """
    api = str(api or "").strip()
    if not api.startswith(("http://", "https://")):
        return api.lower().rstrip("/")
    u = urlparse(api)
    host = (u.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = u.path or "/"
    path = re.sub(r"/{2,}", "/", path).rstrip("/") or "/"
    # CMS 站常见变体：/api.php/provide/vod/from/xxx、/at/json、/at/xml —— 都是同一个接口的线路参数
    path = re.sub(r"/from/[^/]+$", "", path, flags=re.I) or "/"
    path = re.sub(r"/at/(json|xml)$", "", path, flags=re.I) or "/"
    q = parse_qs(u.query, keep_blank_values=True)
    ignore = ("ac", "wd", "pg", "ids", "t", "from", "limit", "page", "at", "json")
    items = []
    for k in sorted(q):
        if k.lower() in ignore:
            continue
        for v in sorted(q[k]):
            items.append((k, v))
    qs = urllib_qs(items)
    return "%s%s%s" % (host, path, ("?" + qs) if qs else "")


def urllib_qs(items):
    from urllib.parse import urlencode as _ue
    return _ue(items)


def api_dup_groups(cfg):
    """按规范化接口地址分组（名称不同但指向同一接口的视为重复）。"""
    by = {}
    for x in cfg["sites"]:
        api = str(x.get("api") or "")
        if not api.startswith(("http://", "https://")):
            continue
        key = api_canon(api)
        by.setdefault(key, []).append(x)
    return {k: v for k, v in by.items() if len(v) > 1}


def api_dup_preview(cfg):
    """生成接口去重预览：每组保留一个（优先已转正/评分高/键名短），其余作为待合并。"""
    groups = api_dup_groups(cfg)
    out = []
    for canon, items in groups.items():
        items = sorted(items, key=lambda x: (
            0 if x.get("stage") == "promoted" else 1 if x.get("stage") in (None, "", "plain") else 2,
            len(str(x.get("key") or "")),
            str(x.get("key") or "")))
        keep = items[0]
        out.append({
            "canon": canon,
            "api": keep.get("api"),
            "keep": {"key": keep.get("key"), "name": keep.get("name"), "stage": keep.get("stage") or "plain"},
            "drop": [{"key": x.get("key"), "name": x.get("name"),
                      "stage": x.get("stage") or "plain", "api": x.get("api")} for x in items[1:]],
        })
    return out


def api_similar_candidates(cfg):
    """同主机不同路径 / 名字相近（去符号后相同）的候选重复：仅提示，不自动合并。"""
    from urllib.parse import urlsplit as _us
    import re as _re
    sites = cfg.get("sites") or []
    def _nm(x):
        return _re.sub(r"[\W_]+", "", str(x or "")).lower()
    by_host = {}
    by_nm = {}
    for x in sites:
        api = str(x.get("api") or "")
        if api.startswith(("http://", "https://")):
            h = (_us(api).hostname or "").lower()
            if h.startswith("www."):
                h = h[4:]
            by_host.setdefault(h, []).append(x)
        by_nm.setdefault(_nm(x.get("name")), []).append(x)
    out = []
    for h, arr in by_host.items():
        if len(arr) < 2:
            continue
        out.append({"kind": "host", "host": h,
                    "items": [{"key": x.get("key"), "name": x.get("name"), "api": x.get("api"),
                               "stage": x.get("stage") or "plain"} for x in arr]})
    for nm, arr in by_nm.items():
        if not nm or len(arr) < 2:
            continue
        out.append({"kind": "name", "name": nm,
                    "items": [{"key": x.get("key"), "name": x.get("name"), "api": x.get("api"),
                               "stage": x.get("stage") or "plain"} for x in arr]})
    return out


def dup_groups(cfg):
    by_hash = {}
    for s in cfg["sites"]:
        p = py_path_of(s)
        if not p or not os.path.exists(p):
            continue
        by_hash.setdefault(sha_file(p), []).append(s)
    content = [v for v in by_hash.values() if len(v) > 1]

    by_name = {}
    for s in cfg["sites"]:
        by_name.setdefault(norm_name(s.get("name")), []).append(s)
    names = [v for v in by_name.values() if len(v) > 1]
    return content, names


def remove_site(cfg, site, reason="dedupe"):
    """从配置移除站点并把 py 归档到 data/deleted"""
    cfg["sites"] = [s for s in cfg["sites"] if s.get("key") != site.get("key")]
    p = py_path_of(site)
    if p and os.path.exists(p):
        dst_dir = os.path.join(DELETED, now()[:8])
        os.makedirs(dst_dir, exist_ok=True)
        try:
            shutil.move(p, os.path.join(dst_dir, f"{reason}-{os.path.basename(p)}"))
        except OSError:
            pass


class _PhoneDraft(dict):
    """Private config and output files for one upload, shared by all nested parsers."""

    def __init__(self, cfg, directory):
        super().__init__(copy.deepcopy(cfg))
        self.directory = directory
        self.outputs = {}
        self.events = []

    def stage(self, target, raw):
        # Keep extracted content off the public tree and out of the in-memory config.
        if target in self.outputs:
            if sha_file(self.outputs[target]) != hashlib.sha256(raw).hexdigest():
                raise FileExistsError
            return
        path = os.path.join(self.directory, str(len(self.outputs)))
        with open(path, "xb") as out:
            out.write(raw)
        self.outputs[target] = path

    def publish(self):
        # Never replace an existing file, even on a truncated hash collision.
        created = {}
        try:
            for target, staged in self.outputs.items():
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.lexists(target):
                    if os.path.islink(target) or not os.path.isfile(target) or sha_file(target) != sha_file(staged):
                        raise FileExistsError
                    continue
                with open(staged, "rb") as src, open(target, "xb") as dest:
                    created[target] = os.fstat(dest.fileno())
                    shutil.copyfileobj(src, dest)
        except Exception:
            # Roll back only outputs exclusively created for this upload.
            for target, identity in created.items():
                try:
                    if os.path.samestat(identity, os.stat(target, follow_symlinks=False)):
                        os.unlink(target)
                except FileNotFoundError:
                    pass
            raise
        for action, detail in self.events:
            audit(action, detail)


def _audit_source_import(cfg, action, detail):
    if isinstance(cfg, _PhoneDraft):
        cfg.events.append((action, detail))
    else:
        audit(action, detail)


def import_source(cfg, filename, raw, replace_same_name=False):
    text = decode_source(raw)
    err = validate_source(text)
    if err:
        return {"file": filename, "status": "invalid", "reason": err}

    digest = hashlib.sha256(raw).hexdigest()
    for s in cfg["sites"]:
        p = py_path_of(s)
        if isinstance(cfg, _PhoneDraft):
            p = cfg.outputs.get(p, p)
        if p and os.path.exists(p) and sha_file(p) == digest:
            return {"file": filename, "status": "duplicate",
                    "reason": f"内容与 {s.get('name')} 完全相同", "key": s.get("key")}

    name = clean_name(filename)
    target_name = None
    if replace_same_name:
        for s in cfg["sites"]:
            if norm_name(s.get("name")) == norm_name(name):
                target_name = s
                break

    stem = f"py_{digest[:10]}"
    pyname = stem + ".py"
    target = os.path.join(PYDIR, pyname)
    if isinstance(cfg, _PhoneDraft):
        cfg.stage(target, raw)
    else:
        with open(target, "wb") as f:
            f.write(raw)

    if target_name:
        target_name["api"] = f"./py/{pyname}"
        _audit_source_import(cfg, "replace", f"{name} -> {pyname}")
        return {"file": filename, "status": "replaced", "key": target_name.get("key"), "name": name}

    site = {
        "key": unique_key(cfg, stem),
        "name": unique_name(cfg, name),
        "type": 3,
        "api": f"./py/{pyname}",
        "searchable": 1,
        "quickSearch": 1,
        "filterable": 1,
    }
    cfg["sites"].append(site)
    _audit_source_import(cfg, "import", f"{site['name']} -> {pyname}")
    return {"file": filename, "status": "imported", "key": site["key"], "name": site["name"]}


def _import_bundled_preset_site(cfg, site, replace_same=False, base=""):
    """Import one packaged TVBox site; keep client-only JAR/csp configs intact."""
    site = dict(site or {})
    api = str(site.get("api") or "").strip()
    name = str(site.get("name") or "").strip() or api or "未命名"
    if not api:
        return [{"file": name, "status": "invalid", "reason": "站点缺少 api"}]
    low = api.lower().split("?")[0]
    jar = str(site.get("jar") or "").strip()
    if api.startswith("csp_") and jar.startswith(("http://", "https://")):
        # JAR/csp 由客户端运行；完整保留 jar/ext 等字段，让导出给客户端的订阅仍可使用。
        sig = _catvod_ext_sig(site.get("ext"))
        for old in cfg.get("sites") or []:
            if (str(old.get("api") or "").strip() == api and
                    str(old.get("jar") or "").strip() == jar and
                    _catvod_ext_sig(old.get("ext")) == sig):
                return [{"file": name, "status": "duplicate", "key": old.get("key"),
                         "reason": "接口与已有源相同（%s），已跳过" % old.get("key")}]
        used = {str(x.get("key") or "") for x in cfg.get("sites") or []}
        raw_key = str(site.get("key") or "").strip()
        key = raw_key if raw_key and raw_key not in used else unique_key(cfg, raw_key or api)
        new_site = dict(site)
        new_site["key"] = key
        new_site["name"] = unique_name(cfg, name)
        new_site.setdefault("stage", "candidate")
        cfg.setdefault("sites", []).append(new_site)
        return [{"file": name, "status": "imported", "key": key, "name": new_site["name"],
                 "reason": "已按客户端配置保留（JAR/csp 源需在 TVBox 客户端运行）"}]
    if low.startswith(("http://", "https://")) and low.endswith(".py"):
        # 优先使用随包脚本快照（离线导入）；未携带快照的内置预设才按常规流程下载。
        try:
            snapshot = source_catalog.load_bundled_snapshot(site.get("key"), ADMIN_DIR)
        except ValueError as e:
            return [{"file": name, "status": "invalid", "reason": "内置 PY 快照不可用: %s" % e}]
        if snapshot is not None:
            _snapshot_name, raw = snapshot
        else:
            try:
                raw = fetch_url(api)
            except Exception as e:
                return [{"file": name, "status": "invalid", "reason": "下载 py 失败: %s" % e}]
        filename = name if name.lower().endswith(".py") else name + ".py"
        res = import_source(cfg, filename, raw, replace_same)
        if res.get("status") in ("imported", "replaced"):
            target = next((x for x in cfg.get("sites") or [] if x.get("key") == res.get("key")), None)
            if target is not None:
                for field in ("searchable", "quickSearch", "filterable", "logo", "playerType", "changeable"):
                    if field in site:
                        target[field] = site[field]
                if site.get("ext") is not None:
                    target["ext"] = site["ext"]
        res["file"] = name
        return [res]
    raw = json.dumps({"sites": [site]}, ensure_ascii=False).encode("utf-8")
    return import_any(cfg, name + ".json", raw, replace_same, base)

def http_check_all(cfg):
    deadline = time.time() + 30

    def one(site):
        p = py_path_of(site)
        if not p:
            return None, "noapi"
        rel = "/py/" + os.path.basename(p)
        if time.time() > deadline:
            return rel, "skip"
        try:
            req = Request(UPSTREAM + rel, method="GET")
            with urlopen(req, timeout=5) as r:
                return rel, r.status
        except Exception as e:
            code = getattr(e, "code", None)
            return rel, code or "err"

    checks = {}
    with ThreadPoolExecutor(max_workers=16) as ex:
        for rel, code in ex.map(one, cfg["sites"]):
            if rel:
                checks[os.path.basename(rel)] = code
    return checks


# ---------------------------------------------------------------- 直连/代理分流
HOST_ASSIGN_RE = re.compile(
    r"(?:self\.)?(?:host|hosturl|host_url|base|baseurl|base_url|api|apiurl|api_url|"
    r"site|siteurl|site_url|domain|mainurl|main_url)\s*=\s*[\"'](https?://[^\"'\s]+)",
    re.I,
)
HOST_SKIP = {"github.com", "raw.githubusercontent.com", "cdn.jsdelivr.net", "jsdelivr.net",
             "w3.org", "www.w3.org", "schema.org", "localhost", "127.0.0.1", "0.0.0.0",
             "example.com", "img.shields.io", "api.github.com", "fonts.googleapis.com",
             "fonts.gstatic.com", "mozilla.org", "python.org", "pypi.org"}
_HOST_CACHE = {}


def extract_host(text):
    m = HOST_ASSIGN_RE.search(text or "")
    if m:
        url = m.group(1)
    else:
        hosts = {}
        for h in re.findall(r"https?://([A-Za-z0-9._-]+)", text or ""):
            h = h.lower()
            if h in HOST_SKIP or "." not in h:
                continue
            hosts[h] = hosts.get(h, 0) + 1
        if not hosts:
            return ""
        url = "https://" + max(hosts.items(), key=lambda kv: kv[1])[0]
    host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0].lower().strip(".")
    return host


def site_host(site):
    p = py_path_of(site)
    if not p or not os.path.exists(p):
        return ""
    try:
        mt = os.path.getmtime(p)
    except OSError:
        return ""
    cached = _HOST_CACHE.get(p)
    if cached and cached[0] == mt:
        return cached[1]
    try:
        text = decode_source(open(p, "rb").read())
    except Exception:
        text = ""
    host = extract_host(text)
    _HOST_CACHE[p] = (mt, host)
    return host


def load_split():
    try:
        with open(SPLIT_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_split(d):
    atomic_write(SPLIT_FILE, json.dumps(d, ensure_ascii=False, indent=2))


def load_proxy():
    try:
        with open(PROXY_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    return {"enabled": bool(d.get("enabled")), "url": str(d.get("url") or "")}


def save_proxy(d):
    atomic_write(PROXY_FILE, json.dumps(d, ensure_ascii=False, indent=2))


def split_of(host, split):
    if not host or not split:
        return ""
    item = (split.get("domains") or {}).get(host)
    if not item:
        return ""
    return item.get("status") or ""


# ---------------------------------------------------------------- 源特性扫描 / 凭据
_SCAN_CACHE = {}


def load_creds():
    try:
        with open(CRED_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_creds(d):
    atomic_write(CRED_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def scan_py(path):
    """静态扫描 py：要不要 Java、有没有本地服务、要不要 Cookie/扫码"""
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return []
    cached = _SCAN_CACHE.get(path)
    if cached and cached[0] == mt:
        return cached[1]
    try:
        text = decode_source(open(path, "rb").read())
    except Exception:
        text = ""
    low = text.lower()
    flags = []
    if ("app_process" in text or "dexclassloader" in low or "com.chaquo" in low
            or "from java import" in text or "import java" in text):
        flags.append("java")
    if re.search(r"127\.0\.0\.1:(\d{2,5})", text):
        flags.append("local")
    if re.search(r"getcache\(\s*[\"'](cookie|ck|cookies)[\"']", low) or "getcookie" in low:
        flags.append("cookie")
    if re.search("扫码|二维码|qrcode|qr_code", text, re.I):
        flags.append("qr")
    _SCAN_CACHE[path] = (mt, flags)
    return flags


# ---------------------------------------------------------------- 候选区（staging）
STAGE = {"running": False, "done": 0, "total": 0, "started": None, "finished": None, "keys": [], "stop": False, "current": ""}
STAGE_LOCK = threading.Lock()
_SSL = ssl.create_default_context()
_SSL.check_hostname = False
_SSL.verify_mode = ssl.CERT_NONE
BARE_UA = "Mozilla/5.0 (Linux; Android 13; TV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0 Mobile Safari/537.36"


def load_stage():
    try:
        with open(STAGE_FILE, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict) and isinstance(d.get("items"), dict):
            return d
    except Exception:
        pass
    return {"items": {}, "updated": None}


def save_stage(d):
    d["updated"] = int(time.time())
    atomic_write(STAGE_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


_FETCH_LIMIT = 5 * 1024 * 1024
_FETCH_RETRIES = 1
_FETCH_BACKOFF = 0.35
_RETRY_AFTER_CAP = 2.0


class _TruncatedBody(Exception):
    pass


def _retry_after_seconds(headers):
    try:
        raw = headers.get("Retry-After") if headers is not None else None
        if raw is None:
            return 0.0
        return max(0.0, min(float(str(raw).strip()), _RETRY_AFTER_CAP))
    except (TypeError, ValueError, AttributeError):
        return 0.0


def _gunzip_limited(raw, limit):
    """Decompress gzip with a hard output cap (compressed bytes are already capped)."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
            out = gz.read(limit + 1)
    except (OSError, EOFError, zlib.error):
        raise
    if len(out) > limit:
        raise _TruncatedBody("truncated response: gzip output exceeds limit")
    return out


def _http_get_bytes(url, timeout=20, retries=_FETCH_RETRIES, backoff=_FETCH_BACKOFF,
                    headers=None, limit=_FETCH_LIMIT):
    """GET bytes with gzip transparency and bounded retries.

    Retries only 408/429/5xx and connection/timeout/truncation failures; a 404 or
    other 4xx is surfaced immediately.  The final failure is re-raised unchanged
    so callers such as _cms_transient_exception keep their 429 detection.
    """
    h = {"User-Agent": BARE_UA, "Accept": "application/json, text/plain, */*",
         "Accept-Encoding": "gzip"}
    if headers:
        h.update(headers)
    attempts = max(1, int(retries) + 1)
    last = None
    for attempt in range(attempts):
        try:
            req = Request(url, headers=h)
            with urlopen(req, timeout=timeout) as r:
                raw = r.read(limit)
                hdrs = r.headers
                enc = (hdrs.get("Content-Encoding") or "").lower()
                cl = str(hdrs.get("Content-Length") or "").strip()
                if cl.isdigit() and int(cl) <= limit and len(raw) != int(cl):
                    raise _TruncatedBody("truncated response: Content-Length %s but read %d" % (cl, len(raw)))
                if "gzip" in enc:
                    raw = _gunzip_limited(raw, limit)
                return {"data": raw, "headers": dict(hdrs.items()),
                        "status": int(getattr(r, "status", 200) or 200),
                        "url": r.geturl() or url, "attempts": attempt + 1}
        except HTTPError as e:
            status = int(getattr(e, "code", 0) or 0)
            if (status in (408, 429) or 500 <= status < 600) and attempt < attempts - 1:
                wait = max(float(backoff or 0) * (2 ** attempt), _retry_after_seconds(e.headers))
                if wait > 0:
                    time.sleep(min(wait, _RETRY_AFTER_CAP))
                continue
            e.close()
            raise
        except (OSError, TimeoutError, http.client.HTTPException, _TruncatedBody,
                EOFError, zlib.error) as e:
            last = e
            if attempt < attempts - 1:
                wait = float(backoff or 0) * (2 ** attempt)
                if wait > 0:
                    time.sleep(min(wait, _RETRY_AFTER_CAP))
                continue
            raise
    raise last if last is not None else RuntimeError("GET failed")


def _fetch_json(url, timeout=20, retries=_FETCH_RETRIES, backoff=_FETCH_BACKOFF, headers=None):
    res = _http_get_bytes(url, timeout=timeout, retries=retries, backoff=backoff, headers=headers)
    text = res["data"].decode("utf-8", "replace").lstrip("\ufeff")
    return json.loads(text)


def _network_error_for_doh(exc):
    """True only for transport-style failures; HTTP status errors never trigger DoH."""
    if isinstance(exc, HTTPError):
        return False
    if isinstance(exc, doh_pin.DohError):
        return True
    if isinstance(exc, (http.client.HTTPException, _TruncatedBody, TimeoutError,
                        ConnectionError, OSError, EOFError, zlib.error)):
        return True
    return is_net_failure(str(exc))


_URL_RE = re.compile(r"https?://[^\s\"'<>]+")


def _redact_urls(text):
    """Strip embedded playback URLs/tokens from errors before persisting or exposing."""
    return _URL_RE.sub("[url]", str(text or ""))


def _media_check_detail(url, timeout=15, headers=None):
    """HTTP Range（带 Referer/UA）→ ffprobe（MEDIA_PROBE）→ 代理 三重探测。

    Returns {ok, ct, via, error_code, probe, error} and never raises.  The
    legacy (ok, ct) pair is still available through _media_check().
    """
    u0 = urlparse(url)
    hdr = {"User-Agent": BARE_UA, "Referer": "%s://%s/" % (u0.scheme, u0.netloc)}
    if isinstance(headers, dict):
        hdr.update(headers)
    out = {"ok": False, "ct": "", "via": "", "error_code": "", "probe": {}, "error": ""}
    try:
        r = _fetch_head(url, hdr, timeout=timeout)
        ct = (r.get("ct") or "").lower()
        b = r.get("body") or b""
        out["ct"] = ct
        if r.get("ok") and (_is_media_ct(ct) or b[:7].upper() == b"#EXTM3U"):
            out.update(ok=True, via="head", error_code="OK")
            return out
    except Exception as e:
        out["error"] = _redact_urls("%s: %s" % (type(e).__name__, str(e)[:100]))[:200]
    try:
        pj = _probe_media(url, hdr, timeout=max(30, timeout + 25))
        if isinstance(pj, dict):
            out["probe"] = {k: pj.get(k) for k in ("video", "audio", "width", "height", "fps",
                                                   "bit_rate", "format", "duration", "error",
                                                   "error_code", "elapsed_ms")
                            if pj.get(k) not in (None, "")}
            if "error" in out["probe"]:
                out["probe"]["error"] = _redact_urls(out["probe"]["error"])[:300]
            if pj.get("ok"):
                # Prefer a media content-type; a text/html HEAD must not mask the real codec/format.
                ct = out["ct"] if _is_media_ct(out["ct"]) else str(pj.get("format") or "ffprobe")
                out.update(ok=True, via="ffprobe", error_code="OK", ct=ct)
                return out
            out["error_code"] = str(pj.get("error_code") or "")
            if pj.get("error"):
                out["error"] = _redact_urls(pj.get("error"))[:200]
    except Exception as e:
        out["error_code"] = "PROBE_UNAVAILABLE"
        out["error"] = _redact_urls("%s: %s" % (type(e).__name__, str(e)[:80]))[:200]
    try:
        p = net_proxy_url()
        if p and url.startswith("http"):
            u = urlparse(p)
            hostport = "%s://%s:%s" % (u.scheme, u.hostname, u.port)
            opener = build_opener(ProxyHandler({"http": hostport, "https": hostport}),
                                  HTTPSHandler(context=_SSL))
            req = Request(url, headers={"User-Agent": BARE_UA, "Range": "bytes=0-2047"})
            with opener.open(req, timeout=timeout) as r2:
                ct = (r2.headers.get("Content-Type") or "").lower()
                body = r2.read(2048)
            if _is_media_ct(ct) or body[:7].upper() == b"#EXTM3U":
                out.update(ok=True, via="proxy", error_code="OK", ct=ct + "(proxy)")
                return out
    except Exception:
        pass
    return out


def _media_check(url, timeout=15):
    """Backward-compatible wrapper: Range → ffprobe → proxy, return (ok, ct)."""
    res = _media_check_detail(url, timeout=timeout)
    return bool(res.get("ok")), str(res.get("ct") or "")


NET_FAIL_HINTS = ("timed out", "timeout", "connection", "remote end", "getaddrinfo",
                  "temporary failure", "name or service", "connection reset", "12306",
                  "incomplete read", "truncated", "remote disconnected")
def is_net_failure(text):
    t = str(text or "").lower()
    return any(h in t for h in NET_FAIL_HINTS)

_CMS_POLLUTION_WORD = "zzqx9k2m7v"

def _cms_transient_exception(exc):
    """429/408/504 and transport/truncation failures are transient; other HTTP errors are not."""
    if isinstance(exc, HTTPError):
        try:
            return int(getattr(exc, "code", 0) or 0) in (408, 429, 504)
        except Exception:
            return False
    if isinstance(exc, doh_pin.DohError):
        return True
    if isinstance(exc, (http.client.HTTPException, _TruncatedBody, TimeoutError,
                        ConnectionError, OSError, EOFError, zlib.error)):
        return True
    return is_net_failure(str(exc))


def _cms_search_probe(base, word, timeout=15, fetcher=None):
    """One CMS search request for the P1 search gate; return state + count + ms, never raise."""
    sep = "&" if "?" in base else "?"
    url = base + sep + "ac=videolist&wd=" + quote(str(word), safe="")
    t0 = time.time()
    fetch = fetcher or _fetch_json
    def _done(state, **kw):
        kw["ms"] = int((time.time() - t0) * 1000)
        kw["state"] = state
        return kw
    try:
        doc = fetch(url, timeout=timeout)
    except Exception as e:
        return _done("unknown" if _cms_transient_exception(e) else "list_only",
                     error=str(e)[:120])
    if not isinstance(doc, dict):
        return _done("list_only", error="搜索响应不是 JSON 对象")
    if "list" not in doc:
        return _done("list_only", error="搜索响应没有 list 字段")
    lst = doc.get("list")
    if lst is None:
        return _done("ok", count=0)
    if not isinstance(lst, list):
        return _done("list_only", error="搜索响应 list 不是数组")
    return _done("ok", count=len(lst))


def fetch_json_proxy(url, timeout=20):
    p = js_proxy()
    if not p:
        raise RuntimeError("未配置代理")
    h = {"User-Agent": BARE_UA}
    opener = build_opener(ProxyHandler({"http": p, "https": p}))
    req = Request(url, headers=h)
    with opener.open(req, timeout=timeout) as r:
        raw = r.read(5 * 1024 * 1024)
    return json.loads(raw.decode("utf-8", "replace"))


def cms_probe(api, timeout=15):
    """直接验证苹果CMS 接口：ac=list → ac=detail → 多播放地址 → 媒体探测。"""
    out = {"engine_ok": False, "media_ok": False, "media_ct": "", "direct": "",
           "plays": 0, "source": "cms", "error": "", "net": False, "via_proxy": False,
           "transient": False, "search_state": "unchecked", "search_checked": False,
           "search_items": 0, "pollution_items": 0, "search_error": "", "search_keyword": "",
           "search_self_ok": None, "search_ms": 0, "detail_ok": False,
           "detail_checked": False, "detail_ms": 0, "detail_transient": False,
           "media_error": "", "via_doh": False, "doh": {}}
    base = str(api or "").rstrip("/")
    if not base.startswith("http"):
        out["error"] = "非绝对地址"
        return out
    sep = "&" if "?" in base else "?"
    _probe_timeout = timeout
    _deadline = time.monotonic() + max(30.0, float(timeout) * 5.0)

    def _time_left(default):
        rem = _deadline - time.monotonic()
        if rem <= 0.2:
            raise TimeoutError("cms_probe deadline exceeded")
        return max(0.2, min(float(default), rem))

    def _decode_doh_json(resp):
        if int(resp.get("status") or 0) != 200:
            raise doh_pin.DohFetchError("DoH HTTP %s" % resp.get("status"))
        try:
            return json.loads(resp["body"].decode("utf-8", "replace").lstrip("\ufeff"))
        except (UnicodeError, ValueError) as e:
            raise doh_pin.DohFetchError("DoH 响应不是 JSON: %s" % str(e)[:80]) from e

    def _json_fetch(url, timeout=None):
        """Use the same transport for the whole probe (direct, or DoH after fallback)."""
        t = _time_left(_probe_timeout if timeout is None else timeout)
        if out.get("via_doh"):
            return _decode_doh_json(doh_pin.fetch(url, timeout=t, deadline=_deadline))
        return _fetch_json(url, timeout=t)

    def _doh_list(reason):
        """Fallback ac=list via DoH-pinned fetch; records evidence, never raises."""
        try:
            resp = doh_pin.fetch(base + sep + "ac=list", timeout=_time_left(timeout), deadline=_deadline)
            doc_d = _decode_doh_json(resp)
        except Exception as de:
            out["doh"] = {"ok": False, "reason": reason, "error": str(de)[:120]}
            return None
        lst_d = [x for x in (doc_d.get("list") or []) if isinstance(x, dict) and x.get("vod_id")]
        out["doh"] = {"ok": bool(lst_d), "reason": reason, "ip": resp.get("ip") or "",
                      "final": str(resp.get("final") or "")[:200],
                      "hops": int(resp.get("hops") or 0)}
        if lst_d:
            out["via_doh"] = True
            out["via_proxy"] = False
            out["net"] = False
            out["transient"] = False
        return doc_d

    try:
        doc = _json_fetch(base + sep + "ac=list", timeout=timeout)
    except Exception as e:
        raw_err = str(e)
        err = raw_err[:80]
        out["transient"] = _cms_transient_exception(e)
        try:
            doc = fetch_json_proxy(base + sep + "ac=list", timeout=_time_left(timeout))
            out["via_proxy"] = True
            out["transient"] = False
        except Exception:
            doc = _doh_list("list-network-failure") if _network_error_for_doh(e) else None
            if doc is None:
                net_like = is_net_failure(raw_err) and not isinstance(e, HTTPError)
                if net_like:
                    out["net"] = True
                    out["error"] = "服务端不可达（需客户端/代理验证）: %s" % err[:60]
                else:
                    out["error"] = "ac=list 失败: %s" % err[:60]
                return out
    lst = [x for x in (doc.get("list") or []) if isinstance(x, dict) and x.get("vod_id")]
    if not lst and not out.get("via_proxy") and not out.get("via_doh") and not out.get("doh"):
        try:
            doc2 = fetch_json_proxy(base + sep + "ac=list", timeout=_time_left(timeout))
            lst = [x for x in (doc2.get("list") or []) if isinstance(x, dict) and x.get("vod_id")]
            if lst:
                out["via_proxy"] = True
        except Exception:
            pass
    if not lst and not out.get("via_doh") and not out.get("doh"):
        doc_d = _doh_list("empty-list")
        if doc_d is not None:
            lst = [x for x in (doc_d.get("list") or []) if isinstance(x, dict) and x.get("vod_id")]
    if not lst:
        out["error"] = "列表为空"
        out["net"] = True
        out["error"] = "服务端返回空列表（可能被地区/风控拦截，需客户端验证）"
        return out
    # P1 search gate: self-search with one real title, a "你好" fallback, then a nonsense control.
    out["search_checked"] = True
    sample = ""
    for it in lst[:5]:
        t = str(it.get("vod_name") or "").strip()
        if 2 <= len(t) <= 30:
            sample = t
            break
    if not sample:
        sample = "你好"
    out["search_keyword"] = sample[:40]
    t_search = time.time()
    sr = _cms_search_probe(base, sample, timeout=timeout, fetcher=_json_fetch)
    if sr.get("state") == "unknown":
        out["search_state"] = "unknown"; out["search_error"] = sr.get("error") or "搜索请求超时"
    elif sr.get("state") != "ok":
        out["search_state"] = "list_only"; out["search_error"] = sr.get("error") or "搜索接口不可用"
    else:
        good_count = int(sr.get("count") or 0)
        if good_count > 0:
            out["search_state"] = "pending"
            out["search_self_ok"] = True
            out["search_items"] = good_count
        else:
            # A missing result for one long/odd title is not enough to call the search broken.
            fb = _cms_search_probe(base, "你好", timeout=timeout, fetcher=_json_fetch)
            if fb.get("state") == "ok" and int(fb.get("count") or 0) > 0:
                out["search_state"] = "pending"
                out["search_self_ok"] = False
                out["search_keyword"] = "你好"
                out["search_items"] = int(fb.get("count") or 0)
            elif fb.get("state") == "unknown":
                out["search_state"] = "unknown"; out["search_error"] = "自搜0；你好重试未完成：" + (fb.get("error") or "")
            elif fb.get("state") != "ok":
                out["search_state"] = "list_only"; out["search_error"] = fb.get("error") or "搜索接口不可用"
            else:
                out["search_state"] = "unsearchable"; out["search_error"] = "源自己的标题与你好都搜不到内容"
        if out.get("search_state") == "pending":
            neg = _cms_search_probe(base, _CMS_POLLUTION_WORD, timeout=timeout, fetcher=_json_fetch)
            if neg.get("state") == "ok" and int(neg.get("count") or 0) > 0:
                out["search_state"] = "polluting"; out["pollution_items"] = int(neg.get("count") or 0)
            elif neg.get("state") != "ok":
                out["search_state"] = "unknown"; out["search_error"] = "污染词检查未完成：" + (neg.get("error") or "")
            else:
                out["search_state"] = "ok"
    out["search_ms"] = int((time.time() - t_search) * 1000)
    out["detail_checked"] = True
    t_detail = time.time()
    for item in lst[:2]:
        vid = item.get("vod_id")
        try:
            doc2 = _json_fetch(base + sep + "ac=detail&ids=" + quote(str(vid), safe=""), timeout=timeout + 15)
        except Exception as e:
            out["error"] = "ac=detail 失败: %s" % str(e)[:50]
            if is_net_failure(str(e)) or _cms_transient_exception(e):
                out["detail_transient"] = True
            continue
        vod = (doc2.get("list") or [{}])[0] if (doc2.get("list") or []) else {}
        play = str(vod.get("vod_play_url") or "")
        if play.strip():
            out["detail_ok"] = True
        parts = []
        for line in play.split("$$"):
            for seg in line.split("#"):
                if "$" in seg:
                    parts.append(seg.rsplit("$", 1)[1].strip())
                elif seg.startswith("http"):
                    parts.append(seg.strip())
        out["plays"] = max(int(out.get("plays") or 0), len(parts))
        for url in parts[:4]:
            url = str(url).strip()
            if not url.startswith("http"):
                continue
            md = _media_check_detail(url)
            ok = bool(md.get("ok"))
            ct = str(md.get("ct") or "")
            out["engine_ok"] = True
            out["direct"] = url
            if ok:
                out["media_ok"] = True
                out["media_ct"] = (ct or "")[:40]
                out["media_error"] = ""
                out["detail_ms"] = int((time.time() - t_detail) * 1000)
                return out
            if not out.get("media_error"):
                out["media_error"] = str(md.get("error_code") or md.get("error") or "")[:160]
        out["error"] = out["error"] or "播放地址非媒体"
    out["detail_ms"] = int((time.time() - t_detail) * 1000)
    return out


def start_cms_scan(keys=None):
    with LOCK:
        cfg = load_cfg()
    targets = [x for x in cfg["sites"]
               if str(x.get("type") or 3) == "1" or str(x.get("key", "")).startswith("cms_")]
    if keys:
        want = set(keys)
        targets = [x for x in targets if x.get("key") in want]
    if not targets:
        return False
    with ENGSCAN_LOCK:
        if ENGSCAN["running"]:
            return False
        ENGSCAN.update(running=True, done=0, total=len(targets), started=now(), current="", stop=False)
    audit("cmsscan", "%d 个 CMS 源" % len(targets))

    def worker():
        try:
            for x in targets:
                if ENGSCAN.get("stop"):
                    break
                k = x.get("key")
                name = x.get("name") or k
                with ENGSCAN_LOCK:
                    ENGSCAN["current"] = name
                res = cms_probe(x.get("api"))
                res.update({"key": k, "name": name, "ts": int(time.time())})
                with LOCK:
                    d = load_engine_raw()
                    items = {i.get("key"): i for i in d.get("results") or [] if i.get("key")}
                    items[k] = res
                    d["results"] = list(items.values())
                    d["ts"] = int(time.time())
                    atomic_write(ENGINE_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
                    cfg2 = load_cfg()
                    site = next((s for s in cfg2["sites"] if s.get("key") == k), None)
                    if site is not None:
                        ss = str(res.get("search_state") or "unchecked")
                        sbad = ss in ("polluting", "unsearchable", "list_only")
                        transient = bool(res.get("transient")) or bool(res.get("net")) or ss == "unknown"
                        if res["media_ok"] and not sbad and ss != "unknown":
                            retry_remove(k)
                            health_update(k, True)
                            site["engine_fails"] = 0
                            if (site.get("stage") or "") != "promoted":
                                site["stage"] = "promoted"
                                site["stage_view"] = "ok-engine"
                                site["promoted_at"] = int(time.time())
                                save_cfg(cfg2, "cms-ok")
                        elif sbad:
                            if (site.get("stage") or "") == "promoted":
                                site["stage"] = "candidate"
                                site.pop("stage_view", None)
                                save_cfg(cfg2, "cms-search-quarantine")
                        elif transient:
                            pass
                        else:
                            retry_add(k, "cms", res.get("error") or "")
                            health_update(k, False)
                            site["engine_fails"] = int(site.get("engine_fails") or 0) + 1
                            save_cfg(cfg2, "cms-fail")
                try:
                    _record_cms_health(k, res)
                except Exception:
                    pass
                with ENGSCAN_LOCK:
                    ENGSCAN["done"] += 1
        finally:
            try:
                with LOCK:
                    d = load_engine_raw()
                    rs = [r for r in (d.get("results") or []) if r.get("key") in
                          {x.get("key") for x in targets}]
                okn = sum(1 for r in rs if r.get("media_ok"))
                record_add("cms", "CMS 检测", len(rs), okn, len(rs) - okn)
            except Exception:
                pass
            try:
                health_history_snapshot()
            except Exception:
                pass
            with ENGSCAN_LOCK:
                ENGSCAN["running"] = False
                ENGSCAN["current"] = ""
    threading.Thread(target=worker, daemon=True).start()
    return True


def governance_stats():
    with LOCK:
        cfg = load_cfg()
    eng = load_engine().get("items") or {}
    deep = load_deep().get("items") or {}
    hl = load_health().get("items") or {}
    tv = load_tvverify().get("items") or {}
    total = len(cfg["sites"])
    ok = dead = pan = client = untested = searchbad = unknown = 0
    dead_list = []
    for x in cfg["sites"]:
        k = x.get("key") or ""
        name = str(x.get("name") or k)
        e = eng.get(k) or {}
        d = deep.get(k) or {}
        t = tv.get(k) or {}
        h = hl.get(k) or {}
        if e.get("pan") or is_pan_source(name):
            pan += 1
            continue
        if str(e.get("search_state") or "") in ("polluting", "unsearchable", "list_only"):
            searchbad += 1
            continue
        if e.get("transient") is True or str(e.get("search_state") or "") == "unknown":
            unknown += 1
            continue
        engine_ok = bool(e.get("media_ok"))
        deep_ok = bool(d.get("direct_ok") or d.get("seg_ok")) or d.get("tier") in ("direct", "client")
        tv_ok = (t.get("verdict") == "ok")
        tested = bool(e) or bool(d) or bool(t)
        if engine_ok or deep_ok or tv_ok:
            ok += 1
        elif e.get("engine_ok") or d.get("tier") in ("proxy", "parse", "weak"):
            client += 1
        elif not tested:
            untested += 1
            continue
        else:
            dead += 1
            fails = int(x.get("engine_fails") or 0)
            rate = None
            if int(h.get("ok") or 0) + int(h.get("fail") or 0):
                rate = round(int(h["ok"]) * 100.0 / (int(h["ok"]) + int(h["fail"])))
            dead_list.append({"key": k, "name": name, "fails": fails, "rate": rate,
                              "error": (e.get("error") or d.get("fail") or "")[:80]})
    dead_list.sort(key=lambda r: (-r["fails"], r["name"]))
    tested = max(0, total - untested)
    pct = round(dead * 100.0 / tested) if tested else 0
    return {"total": total, "ok": ok, "client": client, "pan": pan, "dead": dead,
            "untested": untested, "searchbad": searchbad, "unknown": unknown, "tested": tested,
            "engine_ok": sum(1 for x in cfg["sites"]
                             if (eng.get(x.get("key")) or {}).get("media_ok")),
            "dead_pct": pct, "target_ok": 60, "target_dead_pct": 40,
            "on_track_ok": ok >= 60, "on_track_dead": pct <= 40,
            "dead_preview": dead_list[:40], "dead_items": dead_list, "ts": int(time.time())}


def api_library(qs):
    q = str(qs.get("q") or "").strip().lower()
    tag = str(qs.get("tag") or "").strip()
    jsf = str(qs.get("js") or "").strip()
    flt = str(qs.get("f") or "all")
    sort = str(qs.get("sort") or "score")
    try:
        page = max(1, int(qs.get("page") or 1))
    except Exception:
        page = 1
    try:
        size = min(120, max(6, int(qs.get("size") or 24)))
    except Exception:
        size = 24
    with LOCK:
        cfg = load_cfg()
    eng = load_engine().get("items") or {}
    deep = load_deep().get("items") or {}
    hl = load_health().get("items") or {}
    tv = load_tvverify().get("items") or {}
    cfx = load_conflux().get("items") or {}
    mn = load_multinode().get("items") or {}
    mnf = str(qs.get("mn") or "").strip()
    rows = []
    for x in cfg["sites"]:
        k = x.get("key") or ""
        name = str(x.get("name") or k)
        if q and q not in name.lower() and q not in k.lower():
            continue
        if tag and str(x.get("crawl_tag") or "") != tag:
            continue
        if jsf and str(x.get("js_verdict") or "") != jsf:
            continue
        e = eng.get(k) or {}
        d = deep.get(k) or {}
        h = hl.get(k) or {}
        t = tv.get(k) or {}
        pan = bool(e.get("pan")) or is_pan_source(name)
        media = bool(e.get("media_ok")) or (t.get("verdict") == "ok")
        stage = x.get("stage") or "plain"
        c = cfx.get(k)
        if c and not e.get("engine_ok"):
            e = {"engine_ok": bool(c.get("ok")), "media_ok": False,
                 "error": "" if c.get("ok") else (c.get("error") or "扩展无返回"),
                 "conflux": True, "items": c.get("items")}
        status, _reason = unified_status(x, e, d, t)
        if c and c.get("ok") and status == "client":
            _reason = "扩展可用（%d 条），需客户端播放" % int(c.get("items") or 0)
        m = mn.get(k)
        if m and not (e or {}).get("engine_ok"):
            if m.get("ok", 0) > 0:
                status = "client"
                _reason = "外部节点可达 %d/%d（本机不可达，地区/网络限制）" % (m.get("ok", 0), m.get("total", 0))
            elif m.get("total"):
                status = "dead"
                _reason = "外部节点也不可达（%d 个节点全失败）" % m.get("total", 0)
        if flt != "all":
            if flt == "ok" and status != "ok":
                continue
            if flt == "pan" and status != "pan":
                continue
            if flt == "dead" and status != "dead":
                continue
            if flt == "client" and status != "client":
                continue
            if flt == "untested" and status != "untested":
                continue
            if flt == "candidate" and stage != "candidate":
                continue
            if flt == "promoted" and stage != "promoted":
                continue
        mn_tag, mn_code = _mn_tag(m)
        if mnf and mn_code != mnf:
            continue
        rate = None
        ok_n = int(h.get("ok") or 0)
        fail_n = int(h.get("fail") or 0)
        if ok_n + fail_n:
            rate = round(ok_n * 100.0 / (ok_n + fail_n))
        hres = health_score.evaluate(h)
        rows.append({"key": k, "name": name, "stage": stage, "status": status,
                     "healthScore": hres["score"], "healthStatus": hres["status"],
                     "healthBreakdown": hres["breakdown"],
                     "engine_ok": bool(e.get("engine_ok")), "media_ok": bool(e.get("media_ok")),
                     "pan": pan, "rate": rate, "tier": d.get("tier") or "",
                     "error": ("" if status == "ok" else (_reason or e.get("error") or d.get("fail") or ""))[:120],
                     "tag": x.get("crawl_tag") or "",
                     "js_verdict": x.get("js_verdict") or "",
                     "mn_tag": mn_tag, "mn_code": mn_code,
                     "mn_ok": int(m.get("ok") or 0) if m else 0,
                     "mn_total": int(m.get("total") or 0) if m else 0,
                     "url": "/api/cfg/one?key=" + k})
    if sort == "name":
        rows.sort(key=lambda r: r["name"])
    elif sort == "rate":
        rows.sort(key=lambda r: (-(r["rate"] if r["rate"] is not None else -1), r["name"]))
    elif sort == "health":
        rows.sort(key=lambda r: (1 if r["healthStatus"] == "unknown" else 0,
                                 -(r.get("healthScore") or 0), r["name"]))
    else:
        order = {"ok": 0, "client": 1, "pan": 2, "dead": 3, "untested": 4}
        rows.sort(key=lambda r: (order.get(r["status"], 9), -(r["rate"] or 0), r["name"]))
    total = len(rows)
    start = (page - 1) * size
    items = rows[start:start + size]
    counts = {"total": total}
    for k2, st in (("ok", "ok"), ("pan", "pan"), ("client", "client"), ("dead", "dead"), ("untested", "untested")):
        counts[k2] = sum(1 for r in rows if r["status"] == st)
    counts["candidate"] = sum(1 for r in rows if r["stage"] == "candidate")
    counts["promoted"] = sum(1 for r in rows if r["stage"] == "promoted")
    mn_counts = {}
    for r0 in rows:
        c0 = r0.get("mn_code") or ""
        if c0:
            mn_counts[c0] = mn_counts.get(c0, 0) + 1
    js_counts = {}
    for x in cfg["sites"]:
        jv = str(x.get("js_verdict") or "")
        if jv:
            js_counts[jv] = js_counts.get(jv, 0) + 1
    tags = {}
    for x in cfg["sites"]:
        tg = str(x.get("crawl_tag") or "")
        if tg:
            tags[tg] = tags.get(tg, 0) + 1
    return {"items": items, "total": total, "page": page, "size": size,
            "pageCount": (total + size - 1) // size if total else 0, "counts": counts,
            "js_counts": js_counts,
            "mn_counts": mn_counts,
            "tags": sorted([{"tag": k2, "count": v} for k2, v in tags.items()],
                           key=lambda r: -r["count"])}




class _RedirectCounter(HTTPRedirectHandler):
    max_redirections = 5

    def __init__(self):
        self.count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.count += 1
        return HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)


def _is_private_host(url):
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return True
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
        return True
    return bool(re.match(r"^(10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", host))


def _is_media_ct(ct):
    ct = (ct or "").lower()
    return any(x in ct for x in ("video/", "audio/", "mpegurl", "mp2t", "octet-stream"))


def _media_like(res):
    """content-type 或文件头像媒体/播放列表都算（不少源把 m3u8 标成 text/plain）"""
    if _is_media_ct(res.get("ct")):
        return True
    body = res.get("body") or b""
    head = body[:16].lstrip()
    if head[:7].upper() == b"#EXTM3U":
        return True
    return bool(re.match(rb"^(ID3|\xff\xfb|\x00\x00\x00.{4}ftyp)", body[:16], re.S))


def _fetch_head(url, headers=None, timeout=18, rng="bytes=0-4095"):
    """按客户端视角抓一小段：跟随 302（<=5 次），返回状态、内容类型、最终地址、重定向次数。"""
    opener = build_opener(ProxyHandler({}), _RedirectCounter(), HTTPSHandler(context=_SSL))
    h = {"User-Agent": BARE_UA, "Accept": "*/*"}
    h.update(headers or {})
    if rng:
        h["Range"] = rng
    req = Request(url, headers=h)
    t0 = time.time()
    try:
        with opener.open(req, timeout=timeout) as r:
            body = r.read(8192)
            return {"ok": r.status in (200, 206), "code": r.status, "ct": r.headers.get("Content-Type") or "",
                    "final": r.url, "ms": int((time.time() - t0) * 1000), "body": body,
                    "redirects": 0, "error": ""}
    except HTTPError as e:
        body = b""
        try:
            body = e.read(2048)
        except Exception:
            pass
        return {"ok": e.code in (200, 206), "code": e.code, "ct": (e.headers or {}).get("Content-Type") or "",
                "final": getattr(e, "url", url), "ms": int((time.time() - t0) * 1000), "body": body,
                "redirects": 0, "error": "HTTP %s" % e.code}
    except Exception as e:
        return {"ok": False, "code": 0, "ct": "", "final": url, "ms": int((time.time() - t0) * 1000),
                "body": b"", "redirects": 0, "error": "%s: %s" % (type(e).__name__, str(e)[:80])}


def _hls_codec(body):
    try:
        t = body.decode("utf-8", "replace")
    except Exception:
        return ""
    m = re.search(r"CODECS=\"?([^\",\r\n]+)", t, re.I)
    if not m:
        return ""
    c = m.group(1).lower()
    if "hvc1" in c or "hev1" in c:
        return "hevc"
    if "avc1" in c:
        return "h264"
    if "dvh" in c or "dolby" in c:
        return "dolby"
    return c[:20]


def _hls_first_seg(url, body, headers=None):
    try:
        t = body.decode("utf-8", "replace")
    except Exception:
        return ""
    base = url.split("?")[0]
    base = base[:base.rfind("/") + 1]
    for line in t.splitlines():
        ln = line.strip()
        if ln and not ln.startswith("#"):
            return urljoin(base, ln)
    return ""


def _stage_check_one(key):
    out = {"key": key, "l1": False, "l2": False, "l3": False,
           "server_ok": False, "direct_ok": False, "seg_ok": False,
           "verdict": "none", "codec": "", "fail": "", "url": "", "final": "",
           "ct": "", "code": 0, "check_mode": "", "headers": {},
           "checked": int(time.time()), "samples": []}
    try:
        h = _pj(PLAYER_INTERNAL + "/api/home", {"key": key}, 60)
        if not h.get("ok"):
            out["fail"] = "L1 首页失败: " + str(h.get("error") or "")[:80]
            return out
        lst = h.get("list") or []
        if not lst:
            c = _pj(PLAYER_INTERNAL + "/api/category", {"key": key, "tid": "", "pg": "1"}, 60)
            lst = c.get("list") or []
        if not lst:
            out["fail"] = "L1 首页/分类无内容"
            return out
        out["l1"] = True
        d = _pj(PLAYER_INTERNAL + "/api/detail", {"key": key, "id": str(lst[0].get("vod_id") or "")}, 60)
        if not d.get("ok"):
            out["fail"] = "L2 详情失败: " + str(d.get("error") or "")[:80]
            return out
        lines = ((d.get("vod") or {}).get("lines") or [])
        eps = (lines[0].get("episodes") or []) if lines else []
        if not lines or not eps:
            out["fail"] = "L2 无线路/剧集"
            return out
        out["l2"] = True
        p = _pj(PLAYER_INTERNAL + "/api/play",
                {"key": key, "flag": lines[0].get("name") or "", "id": eps[0].get("url") or ""}, 90)
        url = str(p.get("url") or "")
        out["url"] = url
        out["check_mode"] = str(p.get("mode") or "")
        hdr = p.get("header") or {}
        if isinstance(hdr, str):
            try:
                hdr = json.loads(hdr)
            except Exception:
                hdr = {}
        out["headers"] = hdr if isinstance(hdr, dict) else {}
        if not url:
            out["fail"] = "L3 播放地址为空: " + str(p.get("error") or "")[:80]
            return out
        out["l3"] = True
        if _is_private_host(url):
            out["fail"] = "L3 地址是内网/本机（Android 端不可达）"
            out["verdict"] = "local"
            return out
        if out["check_mode"] == "parse":
            out["fail"] = "L3 返回网页，需要专用解析"
            out["verdict"] = "page"
            return out
        # 服务端视角：带着源声明的 headers 拉
        srv = _fetch_head(url, out["headers"])
        out["samples"].append({"who": "server", "code": srv["code"], "ct": srv["ct"],
                               "ok": srv["ok"] and _is_media_ct(srv["ct"]), "ms": srv["ms"],
                               "error": srv["error"]})
        out["server_ok"] = bool(srv["ok"] and _media_like(srv))
        # 客户端 302 视角：裸请求（不额外带 Referer/Cookie，模拟电视直接拉）
        cli = _fetch_head(url, {})
        out["samples"].append({"who": "client", "code": cli["code"], "ct": cli["ct"],
                               "ok": cli["ok"] and _is_media_ct(cli["ct"]), "ms": cli["ms"],
                               "error": cli["error"]})
        out["direct_ok"] = bool(cli["ok"] and _media_like(cli))
        out["final"] = cli["final"]
        out["ct"] = cli["ct"] or srv["ct"]
        out["code"] = cli["code"] or srv["code"]
        hls = ("mpegurl" in (out["ct"] or "").lower()) or (".m3u8" in url.lower()) \
              or (cli["body"] or srv["body"] or b"")[:7].upper() == b"#EXTM3U"
        if hls:
            out["codec"] = _hls_codec(cli["body"] or srv["body"])
            seg = _hls_first_seg(out["final"] or url, cli["body"] or srv["body"], out["headers"])
            if seg:
                sg = _fetch_head(seg, out["headers"], rng="bytes=0-2047")
                out["seg_ok"] = bool(sg["ok"] and len(sg["body"] or b"") > 0)
                out["samples"].append({"who": "segment", "code": sg["code"], "ct": sg["ct"],
                                       "ok": out["seg_ok"], "ms": sg["ms"], "error": sg["error"]})
        if out["direct_ok"] and out["server_ok"]:
            out["verdict"] = "dual"
        elif out["direct_ok"]:
            out["verdict"] = "client302"
        elif out["server_ok"]:
            out["verdict"] = "server"
        elif out["l3"]:
            out["verdict"] = "page"
            out["fail"] = "直链拉不到媒体（可能已失效/需要签名）"
        if hls and out["verdict"] in ("dual", "client302", "server") and not out["seg_ok"]:
            out["verdict"] = "weak_hls"
            out["fail"] = "m3u8 能取到但首个分片失败"
    except Exception as e:
        out["fail"] = "%s: %s" % (type(e).__name__, str(e)[:90])
    return out


def start_stage_check(keys):
    with LOCK:
        cfg = load_cfg()
    by_key = {x.get("key"): x for x in cfg["sites"]}
    if not keys:
        keys = [k for k, x in by_key.items() if (x.get("stage") or "") == "candidate"]
    keys = [k for k in keys if k in by_key][:60]
    with STAGE_LOCK:
        if STAGE["running"]:
            return False
        STAGE.update(running=True, done=0, total=len(keys), started=now(), finished=None, keys=keys, stop=False, current="")
    audit("stage", "检测 %d 个候选" % len(keys))

    def worker():
        try:
            for k in keys:
                if STAGE.get("stop"):
                    break
                with STAGE_LOCK:
                    STAGE["current"] = (by_key.get(k) or {}).get("name") or k
                res = _stage_check_one(k)
                with LOCK:
                    d = load_stage()
                    items = d.get("items") or {}
                    items[k] = res
                    d["items"] = items
                    save_stage(d)
                with STAGE_LOCK:
                    STAGE["done"] += 1
        finally:
            with STAGE_LOCK:
                STAGE["running"] = False
                STAGE["finished"] = now()
    threading.Thread(target=worker, daemon=True).start()
    return True


# ---------------------------------------------------------------- 在线源 / L5 证据
def load_web():
    try:
        with open(WEB_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, list) else []
    except Exception:
        return []


def save_web(items):
    atomic_write(WEB_FILE, json.dumps(items, ensure_ascii=False, indent=2) + "\n")


def classify_web(url, body, ctype):
    low = (ctype or "").lower()
    try:
        text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
    except Exception:
        text = ""
    head = text[:8192].lstrip()
    if head.startswith("{") or "json" in low:
        try:
            d = json.loads(body if isinstance(body, (str, bytes)) else text)
            if isinstance(d, dict) and isinstance(d.get("sites"), list):
                return "tvbox_json"
            if isinstance(d, dict) and isinstance(d.get("urls"), list):
                return "multi_repo"
            if isinstance(d, dict) and isinstance(d.get("plugins"), list):
                return "idj_sub"
            if isinstance(d, dict) and ("list" in d or "code" in d) and "vod" in json.dumps(d)[:4000].lower():
                return "cms_api"
        except Exception:
            pass
        return "json_other"
    if head.startswith("#EXTM3U"):
        return "m3u"
    if re.search(r"(?m)^[^,#\n]{1,40},https?://", text[:20000]) and "text/plain" in low:
        return "txt_live"
    if "class Spider" in text[:20000] or "python" in low:
        return "py"
    if "html" in low:
        return "web_app"
    return "unknown"


def web_check(item, timeout=15):
    url = item.get("url") or ""
    t0 = time.time()
    try:
        req = Request(url, headers={"User-Agent": UA_PROBE, "Accept": "*/*"})
        with urlopen(req, timeout=timeout) as r:
            body = r.read(300000)
            code = r.status
            ctype = r.headers.get("Content-Type") or ""
            final = r.url or url
        item.update(http=code, ctype=ctype.split(";")[0], size=len(body),
                    ms=int((time.time() - t0) * 1000), final=final, error="")
        item["type"] = classify_web(final, body, ctype)
        if item["type"] == "web_app":
            m = re.search(r"<title>(.*?)</title>", body.decode("utf-8", "replace"), re.S)
            item["title"] = (m.group(1).strip()[:60] if m else "")
        item["issues"] = []
        if item["type"] == "idj_sub":
            try:
                item["sites"] = len((json.loads(body) or {}).get("plugins") or [])
                item["title"] = str((json.loads(body) or {}).get("name") or "")[:40]
            except Exception:
                item["sites"] = 0
        if item["type"] in ("tvbox_json", "multi_repo"):
            try:
                d = json.loads(body)
                sites = d.get("sites") or []
                item["sites"] = len(sites)
                if item["type"] == "tvbox_json":
                    if not sites:
                        item["issues"].append("sites 为空")
                    bad = [x for x in sites if not str((x or {}).get("key") or "").strip()
                           or not str((x or {}).get("api") or "").strip()]
                    if bad:
                        item["issues"].append("%d 个站点缺 key/api" % len(bad))
                    keys = [str((x or {}).get("key") or "") for x in sites]
                    dup = len(keys) - len(set(keys))
                    if dup:
                        item["issues"].append("%d 个重复 key" % dup)
                    rel = [x for x in sites if str((x or {}).get("api") or "").startswith("./")]
                    if rel:
                        item["issues"].append("%d 个站点用相对路径（客户端可能解析不了）" % len(rel))
            except Exception as e:
                item["sites"] = 0
                item["issues"].append("JSON 解析失败: %s" % str(e)[:60])
        item["status"] = "ok" if code < 400 else "warn"
    except Exception as e:
        item.update(http=0, ms=int((time.time() - t0) * 1000), status="dead",
                    error="%s: %s" % (type(e).__name__, str(e)[:100]))
    item["checked"] = int(time.time())
    return item


def load_l5():
    try:
        with open(L5_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {"items": {}, "updated": None}
    except Exception:
        return {"items": {}, "updated": None}


def save_l5(d):
    d["updated"] = int(time.time())
    atomic_write(L5_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


# ---------------------------------------------------------------- 多格式导入
UA_FETCH = UA_PROBE if "UA_PROBE" in globals() else "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def fetch_url(url, timeout=25, limit=12 * 1024 * 1024):
    # 支持 URL 内嵌 basic auth（如 G-box 的 http://alist:alist@host:4567/open）：
    # urllib 不会自动处理 userinfo，这里转成 Authorization 头并从 URL 里移除。
    from urllib.parse import unquote as _uq
    p = urlparse(str(url))
    headers = {"User-Agent": UA_FETCH, "Accept": "*/*"}
    clean = str(url)
    if p.username is not None:
        tok = base64.b64encode(("%s:%s" % (_uq(p.username or ""), _uq(p.password or ""))).encode()).decode()
        headers["Authorization"] = "Basic " + tok
        host = p.hostname or ""
        if p.port:
            host += ":" + str(p.port)
        clean = p._replace(netloc=host).geturl()
    req = Request(clean, headers=headers)
    with urlopen(req, timeout=timeout) as r:
        return r.read(limit)


def _is_live_text(text):
    if "#EXTM3U" in text:
        return True
    hits = 0
    for line in text.splitlines()[:80]:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if "," in s and re.search(r"https?://|rtmp://|rtsp://", s):
            hits += 1
    return hits >= 2


def _import_live_file(cfg, filename, raw, base, *, phone=False):
    text = decode_source(raw)
    ext = ".m3u" if "#EXTM3U" in text else ".txt"
    stem = (re.sub(r"[^0-9a-z]", "", dedupe_key(os.path.splitext(os.path.basename(filename))[0])) or "live")[:32]
    digest = hashlib.sha256(raw).hexdigest()[:8]
    out = os.path.join(LIVEDIR, "%s-%s%s" % (stem, digest, ext))
    if not isinstance(cfg, _PhoneDraft):
        os.makedirs(LIVEDIR, exist_ok=True)
        with open(out, "wb") as fh:
            fh.write(raw)
    name = os.path.splitext(os.path.basename(filename))[0] or "直播源"
    url = (base or "") + "/live/" + os.path.basename(out)
    lives = cfg.setdefault("lives", [])
    if not any(str(it.get("url")) == url for it in lives):
        if isinstance(cfg, _PhoneDraft):
            cfg.stage(out, raw)
        lives.append({"name": name, "type": 0, "url": url, "playerType": 1})
    elif phone:
        return {"file": filename, "status": "duplicate", "name": name, "reason": "直播源已存在"}
    return {"file": filename, "status": "imported", "name": name, "reason": "已接入直播源 " + url}


def _catvod_ext_sig(ext):
    try:
        return json.dumps(ext, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except Exception:
        return str(ext)


def _resolve_relative_refs(v, source_url, depth=0):
    # 只对字符串 ext 做同源补全；dict/list 形 ext 内的 startPage 等字段保持原样（"/" 有语义，不能瞎改）。
    if not source_url or not isinstance(v, str):
        return v
    t = v.strip()
    if t.startswith(("./", "../")) or (t.startswith("/") and not t.startswith("//")):
        try:
            return urljoin(source_url, t)
        except Exception:
            return v
    return v


def _crawl_add_csp(cfg, name, api, ext, have, tag=None):
    """导入需要全局 spider 的 csp_ class 站点（类型 3，api 不是 URL）。"""
    api = str(api or "").strip()
    if not api:
        return None
    sig = _catvod_ext_sig(ext)
    for x in cfg.get("sites") or []:
        if str(x.get("api") or "") == api and _catvod_ext_sig(x.get("ext")) == sig:
            return "DUP:" + str(x.get("key"))
    key = "csp_" + hashlib.sha1((api + "|" + sig).encode()).hexdigest()[:10]
    site = {"key": key, "name": str(name or api)[:40], "type": 3, "api": api,
            "searchable": 1, "group": "客户端csp", "stage": "candidate"}
    if ext is not None:
        site["ext"] = ext
    cfg["sites"].append(site)
    return key

def _crawl_add_catvod(cfg, name, api, typ, ext, tag=None, orig_key=None, section=None):
    """CatVod/G-box JS 源：同一个 api 可能靠 ext 区分多个站，去重必须带 ext。"""
    api = str(api or "").strip()
    if not api.startswith(("http://", "https://")):
        return None
    sig = _catvod_ext_sig(ext)
    for x in cfg.get("sites") or []:
        if api_canon(str(x.get("api") or "")) == api_canon(api) and _catvod_ext_sig(x.get("ext")) == sig:
            return "DUP:" + str(x.get("key"))
    key = "cat_" + hashlib.sha1((api + "|" + sig + "|" + str(typ)).encode()).hexdigest()[:10]
    site = {"key": key, "name": str(name or api)[:40], "type": int(typ or 3), "api": api,
            "searchable": 1, "group": "CatVod/G-box", "stage": "candidate"}
    if ext is not None:
        site["ext"] = ext
    if orig_key:
        site["catvod_key"] = str(orig_key)[:80]
    if section:
        site["catvod_section"] = str(section)
    cfg["sites"].append(site)
    return key


class _PhoneDependencyConflict(Exception):
    """Stop the whole uploaded file, including any nested JSON or archive siblings."""


def _uses_global_spider(site):
    if not isinstance(site, dict) or str(site.get("spider") or "").strip():
        return False
    api = str(site.get("api") or "").strip()
    if api.startswith("csp_"):
        return True
    return (str(site.get("type")) == "3" and bool(api)
            and not api.startswith(("http://", "https://", "./", "file://", "clan://", "assets://")))


def _import_json(cfg, filename, raw, replace_same, base, depth=0, source_url="", *, phone=False):
    try:
        data = json.loads(decode_source(raw))
    except Exception as e:
        return [{"file": filename, "status": "invalid", "reason": "JSON 解析失败: %s" % e}]
    if isinstance(data, list):
        data = {"sites": data}
    if not isinstance(data, dict):
        return [{"file": filename, "status": "invalid", "reason": "不是 TVBox / 猫影视 配置"}]
    if depth > 1:
        return [{"file": filename, "status": "invalid", "reason": "多仓嵌套过深，已跳过"}]

    results = []
    _top_spider = str(data.get("spider") or "").strip()
    if _top_spider:
        if source_url and not _top_spider.startswith(("http://", "https://")):
            try:
                _top_spider = urljoin(source_url, _top_spider)
            except Exception:
                pass
        if phone:
            # A phone preview confirms files, not a change to existing sources.
            # Never install metadata by itself; bind only when adding a CSP below.
            if (_top_spider != str(cfg.get("spider") or "").strip()
                    and any(_uses_global_spider(site) for site in cfg.get("sites") or [])):
                raise _PhoneDependencyConflict
        elif cfg.get("spider") != _top_spider:
            cfg["spider"] = _top_spider
            results.append({"file": filename, "status": "imported",
                            "reason": "已设置 TVBox 全局 spider：" + _top_spider[:120]})
    sites_flat = []
    for _sec in ("video", "read", "comic", "pan"):
        _sv = data.get(_sec)
        if isinstance(_sv, dict) and isinstance(_sv.get("sites"), list):
            for _s in _sv.get("sites") or []:
                if isinstance(_s, dict):
                    _ss = dict(_s); _ss["_catvod_section"] = _sec; sites_flat.append(_ss)
                elif phone:
                    sites_flat.append({})
    for _s in data.get("sites") or []:
        if isinstance(_s, dict):
            _ss = dict(_s); _ss.setdefault("_catvod_section", ""); sites_flat.append(_ss)
        elif phone:
            sites_flat.append({})
    for u in (data.get("urls") or [])[:10]:
        try:
            sub = fetch_url(str(u))
            results.extend(_import_json(cfg, "%s → %s" % (filename, str(u)[:70]), sub, replace_same,
                                        base, depth + 1, source_url=str(u), phone=phone))
        except _PhoneDependencyConflict:
            raise
        except Exception as e:
            results.append({"file": filename, "status": "invalid", "reason": "多仓拉取失败: %s" % e})

    py_ok = 0
    for s in sites_flat:
        api = str(s.get("api") or "").strip()
        name = str(s.get("name") or "").strip() or os.path.basename(api) or "未命名"
        if not api:
            if phone:
                results.append({"file": filename, "status": "invalid", "reason": "站点缺少 API"})
            continue
        # 只把真正的路径型 api 当相对地址；csp_Xxx 是类名(不依赖 URL)，不能 urljoin 成 jsdelivr 链接。
        if (source_url and not api.startswith(("http://", "https://", "file://", "clan://", "assets://", "data:"))
                and not api.startswith("csp_")
                and (api.startswith(("/", "./", "../")) or "/" in api
                     or api.lower().split("?")[0].endswith((".js", ".json", ".py", ".m3u", ".txt")))):
            try:
                api = urljoin(source_url, api)
            except Exception:
                pass
        if api.startswith(("./", "file://", "clan://", "assets://")):
            results.append({"file": name, "status": "skip", "reason": "本地/相对路径源，不需要导入"})
            continue
        target = api.split("|")[0]
        ext = _resolve_relative_refs(s.get("ext"), source_url) if source_url else s.get("ext")
        if target.startswith(("http://", "https://")) and target.lower().split("?")[0].endswith(".py"):
            try:
                content = fetch_url(target)
            except Exception as e:
                results.append({"file": name, "status": "invalid", "reason": "下载 py 失败: %s" % e})
                continue
            r = import_source(cfg, name + ".py", content, replace_same)
            r["file"] = "%s（%s）" % (name, target.split("/")[-1][:40])
            results.append(r)
            py_ok += 1
        else:
            typ = int(s.get("type") or 0)
            low = target.lower()
            have = {str(x.get("api") or "") for x in (cfg.get("sites") or [])}
            k = None
            spider = str(s.get("spider") or "").strip()
            if typ == 3 and spider:
                have = {str(x.get("api") or "") for x in (cfg.get("sites") or [])}
                k = _crawl_add_jar(cfg, name, target, spider, have, tag="jar·需客户端")
                if isinstance(k, str) and k.startswith("DUP:"):
                    results.append({"file": name, "status": "duplicate", "key": k[4:],
                                    "reason": "接口与已有源相同（%s），已跳过" % k[4:]})
                    continue
                if k:
                    results.append({"file": name, "status": "imported", "key": k,
                                    "reason": "已导入 jar 蜘蛛源（需客户端运行，标记为客户端源）"})
                    continue
            if typ == 3 and not target.startswith(("http://", "https://")) and (phone or cfg.get("spider")):
                if phone:
                    # Never inherit a dependency from another document, even in one zip.
                    current = str(cfg.get("spider") or "").strip()
                    if spider or not _top_spider or (current and current != _top_spider):
                        raise _PhoneDependencyConflict
                k = _crawl_add_csp(cfg, name, target, ext, have, tag="spider")
                if isinstance(k, str) and k.startswith("DUP:"):
                    results.append({"file": name, "status": "duplicate", "key": k[4:],
                                    "reason": "接口与已有源相同（%s），已跳过" % k[4:]})
                elif k:
                    if phone and not current:
                        cfg["spider"] = _top_spider
                    results.append({"file": name, "status": "imported", "key": k,
                                    "reason": "已导入 csp 类客户端源（需要全局 spider：%s）" % str(cfg.get("spider"))[:80]})
                continue
            if target.startswith(("http://", "https://")):
                if low.split("?")[0].endswith(".js"):
                    if source_url:
                        k = _crawl_add_catvod(cfg, name, target, typ or 3, ext, tag="G-box",
                                               orig_key=s.get("key"), section=s.get("_catvod_section"))
                        kind = "CatVod/G-box JS 源"
                    else:
                        k = _crawl_add_generic(cfg, name, target, have, typ=3, tag="订阅")
                        kind = "JS 源"
                elif typ == 1 or "/api.php" in low or "provide/vod" in low or "json.php" in low:
                    k = _crawl_add_cms(cfg, name, target, have, tag="订阅")
                    kind = "CMS 站"
                else:
                    k = _crawl_add_generic(cfg, name, target, have, typ=typ or 3, tag="订阅")
                    kind = "其他站"
            if isinstance(k, str) and k.startswith("DUP:"):
                dup_key = k[4:]
                results.append({"file": name, "status": "duplicate", "key": dup_key,
                                "reason": "接口与已有源相同（%s），已跳过" % dup_key})
            elif k:
                results.append({"file": name, "status": "imported", "key": k,
                                "reason": "已导入 %s（%s）" % (kind, target[:60])})
                cms_ok = locals().get("cms_ok", 0)
            else:
                _same = next((x for x in (cfg.get("sites") or []) if str(x.get("api") or "") == target), None)
                if _same:
                    results.append({"file": name, "status": "duplicate", "key": _same.get("key"),
                                    "reason": "接口已存在（%s），已跳过" % _same.get("key")})
                else:
                    results.append({"file": name, "status": "skip",
                                    "reason": "jar/JS 客户端源（加固 jar 或需网盘登录），服务端无法直接使用；如需保留请在电视端用原始配置"})

    live_added = 0
    for l in data.get("lives") or []:
        url = str(l.get("url") or "").strip() if isinstance(l, dict) else ""
        if not url.startswith(("http://", "https://")):
            if phone:
                results.append({"file": filename, "status": "invalid", "reason": "直播地址无效"})
            continue
        lives = cfg.setdefault("lives", [])
        if any(str(it.get("url")) == url for it in lives):
            if phone:
                results.append({"file": filename, "status": "duplicate", "reason": "直播源已存在"})
            continue
        lives.append({"name": str(l.get("name") or "直播源"), "type": int(l.get("type") or 0),
                      "url": url, "playerType": int(l.get("playerType") if l.get("playerType") is not None else 1)})
        live_added += 1
        if phone:
            results.append({"file": filename, "status": "imported", "name": lives[-1]["name"], "reason": "已接入直播源"})
    if phone:
        # Only item outcomes feed scan counts and auto-detection. The old summary
        # below is presentation metadata, not a successfully imported source.
        return results or [{"file": filename, "status": "invalid", "reason": "文件中没有可导入的内容"}]
    results.append({"file": filename, "status": "imported",
                    "reason": "配置解析完成：py 源 %d 个，直播源 %d 条" % (py_ok, live_added)})
    return results


def _import_archive(cfg, filename, raw, replace_same, base, *, phone=False):
    results = []
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except Exception as e:
        return [{"file": filename, "status": "invalid", "reason": "压缩包无法读取: %s" % e}]
    for zi in zf.infolist():
        if zi.is_dir() or "__MACOSX" in zi.filename or zi.filename.startswith("."):
            continue
        inner = zi.filename
        try:
            data = zf.read(zi)
        except Exception as e:
            results.append({"file": inner, "status": "invalid", "reason": "解压失败: %s" % e})
            continue
        if inner.lower().endswith(".py"):
            results.append(import_source(cfg, inner, data, replace_same))
        elif inner.lower().endswith((".json", ".m3u", ".m3u8", ".txt")):
            results.extend(import_any(cfg, inner, data, replace_same, base, phone=phone))
    names = [n.lower() for n in zf.namelist()]
    if any(n.endswith(".jar") for n in names) or any(n.startswith("js/") and n.endswith(".js") for n in names):
        return results + [{"file": filename, "status": "unsupported",
                           "reason": "这是 PG/drpy 包（pg.jar + js/），只能放电视端（影视/OK影视）用；服务端跑不了 jar/js"}]
    return results or [{"file": filename, "status": "invalid", "reason": "压缩包里没有可导入的 py/json/m3u/txt"}]


def _import_tar(cfg, filename, raw, replace_same, base):
    results = []
    try:
        tf = tarfile.open(fileobj=io.BytesIO(raw), mode="r:*")
    except Exception as e:
        return [{"file": filename, "status": "invalid", "reason": "压缩包无法读取: %s" % e}]
    try:
        for m in tf.getmembers():
            if not m.isfile() or m.name.startswith(".") or "__MACOSX" in m.name:
                continue
            fh = tf.extractfile(m)
            if not fh:
                continue
            data = fh.read()
            if m.name.lower().endswith(".py"):
                results.append(import_source(cfg, m.name, data, replace_same))
            elif m.name.lower().endswith((".json", ".m3u", ".m3u8", ".txt")):
                results.extend(import_any(cfg, m.name, data, replace_same, base))
    finally:
        tf.close()
    return results or [{"file": filename, "status": "invalid", "reason": "压缩包里没有可导入的 py/json/m3u/txt"}]


def import_any(cfg, filename, raw, replace_same=False, base="", source_url="", *, phone=False):
    fn = str(filename or "upload.bin")
    low = fn.lower()
    if low.endswith(".py"):
        return [import_source(cfg, fn, raw, replace_same)]
    if low.endswith(".zip"):
        return _import_archive(cfg, fn, raw, replace_same, base, phone=phone)
    if low.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        return _import_tar(cfg, fn, raw, replace_same, base)
    if low.endswith(".json"):
        return _import_json(cfg, fn, raw, replace_same, base, source_url=source_url, phone=phone)
    if low.endswith((".m3u", ".m3u8", ".txt")):
        text = decode_source(raw)
        if low.endswith(".txt") and not _is_live_text(text):
            return [{"file": fn, "status": "invalid",
                     "reason": "txt 不是直播频道表（需要 名称,地址 每行一条，或 #EXTM3U）"}]
        return [_import_live_file(cfg, fn, raw, base, phone=phone)]
    if low.endswith((".jar", ".apk", ".so")):
        return [{"file": fn, "status": "unsupported",
                 "reason": "jar/apk 插件源不能在服务端转成 py，请把原 jar 接口直接填给电视端"}]
    return [{"file": fn, "status": "invalid", "reason": "不支持的文件类型"}]


# ---------------------------------------------------------------- 测活
LIVE_FILE = os.path.join(DATA, "liveness.json")
LIVE_LOCK = threading.Lock()
LIVE_STATE = {"running": False, "done": 0, "total": 0, "started": None,
              "finished": None, "results": {}}

# 这些是公共库/文档/CDN 域名，出现在 py 里不代表源能用，测活时跳过
LIVE_SKIP_HOSTS = {
    "github.com", "raw.githubusercontent.com", "gitee.com", "cdn.jsdelivr.net",
    "jsdelivr.net", "unpkg.com", "www.w3.org", "w3.org", "schema.org",
    "localhost", "127.0.0.1", "0.0.0.0", "example.com", "www.example.com",
    "img.shields.io", "api.github.com", "ghproxy.com", "mirror.ghproxy.com",
    "fonts.googleapis.com", "fonts.gstatic.com", "developer.mozilla.org",
    "mozilla.org", "json-schema.org", "opensource.org", "creativecommons.org",
    "python.org", "pypi.org", "npmjs.com", "cloudflare.com", "gstatic.com",
}

URL_RE = re.compile(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+")
HOST_RE = re.compile(r"^(https?)://([^/:?#]+)", re.I)
# 优先认这些显式赋值，比"出现次数最多的域名"准得多
ASSIGN_RE = re.compile(
    r"(?:self\.)?(?:host|hosturl|host_url|base|baseurl|base_url|api|apiurl|api_url|"
    r"site|siteurl|site_url|domain|mainurl|main_url|homeurl|home_url)\s*=\s*[\"']"
    r"(https?://[^\"'\s]+)",
    re.I,
)
TRAIL = "'\"`[](){}<>,;、。 \t\r\n"


def _host_of(url):
    m = HOST_RE.match(url or "")
    if not m:
        return None
    scheme, host = m.group(1).lower(), m.group(2).lower().strip(TRAIL).strip(".")
    # 源码里偶尔写成 "https://api.xx.com','path/" 这种拼接串，截掉域名后面的垃圾
    host = re.split(r"[^a-z0-9.\-_]", host)[0].strip(".-_")
    if not host or "." not in host and not re.match(r"^\d+\.\d+\.\d+\.\d+$", host):
        return None
    if host in LIVE_SKIP_HOSTS or host.endswith(".local") or host.endswith(".invalid"):
        return None
    if re.match(r"^\d+\.\d+\.\d+\.\d+$", host) and host.startswith(("10.", "127.", "192.168.", "169.254.")):
        return None
    return scheme, host


def probe_target(text):
    """挑出最可能代表该源的主域名：先看显式赋值，再退回统计"""
    text = text or ""
    for m in ASSIGN_RE.finditer(text):
        got = _host_of(m.group(1))
        if got:
            return got[1], f"{got[0]}://{got[1]}/"

    hosts = {}
    for raw in URL_RE.findall(text):
        got = _host_of(raw)
        if not got:
            continue
        hosts[got] = hosts.get(got, 0) + 1
    if not hosts:
        return None, None
    (scheme, host), _ = max(hosts.items(), key=lambda kv: kv[1])
    return host, f"{scheme}://{host}/"


def load_liveness():
    if not os.path.exists(LIVE_FILE):
        return
    try:
        data = json.load(open(LIVE_FILE, "r", encoding="utf-8"))
        LIVE_STATE["results"] = data.get("results") or {}
        LIVE_STATE["finished"] = data.get("finished")
        LIVE_STATE["total"] = len(LIVE_STATE["results"])
        LIVE_STATE["done"] = LIVE_STATE["total"]
    except Exception:
        pass


def save_liveness():
    with LIVE_LOCK:
        payload = {"finished": LIVE_STATE.get("finished"), "results": LIVE_STATE.get("results") or {}}
    try:
        atomic_write(LIVE_FILE, json.dumps(payload, ensure_ascii=False))
    except Exception:
        pass


_NO_VERIFY = ssl.create_default_context()
_NO_VERIFY.check_hostname = False
_NO_VERIFY.verify_mode = ssl.CERT_NONE

UA_PROBE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")


def probe_url(url):
    t0 = time.time()
    req = Request(url, headers={"User-Agent": UA_PROBE, "Accept": "*/*"}, method="GET")
    try:
        with urlopen(req, timeout=6) as r:
            return r.status, int((time.time() - t0) * 1000), ""
    except HTTPError as e:
        return e.code, int((time.time() - t0) * 1000), ""
    except Exception as e:
        err = f"{type(e).__name__}: {str(e)[:90]}"
        # 证书过期/自签很常见，但源在电视上是 verify=False 的，站点其实是通的
        if "CERTIFICATE_VERIFY_FAILED" in err or "certificate verify failed" in err.lower():
            try:
                with urlopen(req, timeout=6, context=_NO_VERIFY) as r:
                    return r.status, int((time.time() - t0) * 1000), ""
            except HTTPError as e2:
                return e2.code, int((time.time() - t0) * 1000), ""
            except Exception as e2:
                return 0, int((time.time() - t0) * 1000), f"{type(e2).__name__}: {str(e2)[:90]}"
        return 0, int((time.time() - t0) * 1000), err


def classify(code, err):
    """code=0 表示没拿到 HTTP 响应，再区分'连不上'和'连上了但被拒'

    soft = 连上了但对端主动断开/证书问题/间歇性 DNS 抖动，不代表源已失效；
    只有 DNS 查不到、连接被拒、超时这类才当 dead。
    """
    if code:
        return "ok" if code < 500 else "warn"
    e = err or ""
    soft = ("SSL", "handshake", "RemoteDisconnected", "Remote end closed",
            "Connection reset", "ConnectionReset", "Connection aborted",
            "BadStatusLine", "IncompleteRead", "EOF occurred",
            # 瞬时故障：DNS 暂时解析不了、路由暂时不通，过一会儿往往又好了
            "Try again", "temporarily unavailable", "Temporary failure",
            "Network is unreachable", "Network unreachable", "No route to host",
            "getaddrinfo failed", "EAI_AGAIN")
    if any(k in e for k in soft):
        return "warn"
    return "dead"


def probe_with_retry(url):
    """失败再试一次，避免一次网络抖动就把好源判死"""
    code, ms, err = probe_url(url)
    if code:
        return code, ms, err
    time.sleep(0.6)
    code2, ms2, err2 = probe_url(url)
    if code2:
        return code2, ms2, err2
    # 两次都失败，保留信息量更大的那条（一般第二次的超时/拒连更可信）
    return code, ms, err2 or err


def liveness_worker(sites):
    results = {}
    try:
        def work(site):
            key = site.get("key")
            p = py_path_of(site)
            if not p or not os.path.exists(p):
                return key, {"status": "skip", "reason": "py 文件缺失", "host": "", "url": "",
                             "code": 0, "ms": 0, "err": ""}
            try:
                text = decode_source(open(p, "rb").read())
            except Exception:
                text = ""
            host, url = probe_target(text)
            if not host:
                return key, {"status": "skip", "reason": "源码里没找到站点域名", "host": "", "url": "",
                             "code": 0, "ms": 0, "err": ""}
            code, ms, err = probe_with_retry(url)
            status = classify(code, err)
            return key, {"status": status, "reason": "", "host": host, "url": url,
                         "code": code, "ms": ms, "err": err}

        # 并发别开太大：太多并发容易触发对端风控/防火墙，也会把家用路由的连接表打满，
        # 表现为"连接被拒绝"，把好源误判成 dead
        with ThreadPoolExecutor(max_workers=10) as ex:
            futures = {ex.submit(work, s): s for s in sites}
            for fut in as_completed(futures):
                try:
                    key, res = fut.result()
                except Exception as e:
                    key = futures[fut].get("key")
                    res = {"status": "dead", "reason": "", "host": "", "url": "",
                           "code": 0, "ms": 0, "err": f"{type(e).__name__}: {e}"}
                if not key:
                    continue
                results[key] = res
                with LIVE_LOCK:
                    LIVE_STATE["done"] += 1
                    LIVE_STATE["results"] = dict(results)
    finally:
        with LIVE_LOCK:
            LIVE_STATE["running"] = False
            LIVE_STATE["finished"] = now()
            LIVE_STATE["results"] = dict(results)
        save_liveness()


def start_liveness():
    with LIVE_LOCK:
        if LIVE_STATE["running"]:
            return False, LIVE_STATE["total"]
        LIVE_STATE.update(running=True, done=0, total=0, started=now(), finished=None, results={})
    with LOCK:
        cfg = load_cfg()
        sites = list(cfg["sites"])
    with LIVE_LOCK:
        LIVE_STATE["total"] = len(sites)
    threading.Thread(target=liveness_worker, args=(sites,), daemon=True).start()
    audit("liveness", f"开始测活 {len(sites)} 个站点")
    return True, len(sites)


# ---------------------------------------------------------------- HTTP
# ---------------------------------------------------------------- 解析候选批量验证（P4）
PARSECHECK = {"running": False, "done": 0, "total": 0, "started": None,
              "finished": None, "results": {}, "scope": "", "selected_by": "",
              "keys": [], "cancelled": False, "error": "", "events": []}
PARSECHECK_LOCK = threading.Lock()
try:
    PARSE_WORKERS = max(1, min(6, int(os.environ.get("PARSE_CHECK_WORKERS", "3") or 3)))
except Exception:
    PARSE_WORKERS = 3


def _parsecheck_evidence(row):
    """Classify recorded observations only; automatic discovery is not playback."""
    status = row.get("status")
    browser = row.get("browser") if isinstance(row.get("browser"), dict) else {}
    code = str(browser.get("error_code") or row.get("probe_error_code") or "")
    media = row.get("media")
    has_media = isinstance(media, str) and _valid_browser_url(media)
    consistent = code in ("", "OK") and row.get("probe_error_code") in (None, "", "OK")
    # Android stores the observation instead of media URLs, only after full validation.
    recorded = (_ANDROID and row.get("media_observed") is True
                and "media" not in row and "media" not in browser)
    candidates = browser.get("media")
    browser_media = isinstance(candidates, list) and any(
        isinstance(m, str) and _valid_browser_url(m) for m in candidates)
    if status == "bridged" and consistent and (has_media or recorded):
        level, reason = "media_found", "bridge_media"
    elif (status == "browser" and consistent and browser.get("ok") is True
          and (recorded or (has_media and browser_media))):
        level, reason = "media_found", "browser_media"
    elif status == "skip":
        level, reason = "unsupported", "unsupported_source"
    elif code in ("PROBE_UNAVAILABLE", "BROWSER_UNAVAILABLE"):
        level, reason = "environment_unavailable", code.lower()
    elif status in ("weak", "bridged", "browser") or code in BROWSER_PROBE_CODES:
        level = "inconclusive"
        reason = {"BUSY": "busy", "URL_BLOCKED": "url_blocked", "NAVIGATION_TIMEOUT": "timeout",
                  "INVALID_URL": "invalid_url", "BROWSER_ERROR": "browser_error"}.get(code, "no_media")
    else:
        level, reason = "failed", "check_failed"
    return {"level": level, "reason": reason, "playbackVerified": False}


def _android_parse_row(row):
    """Keep observations, never upstream text, URLs, player headers or bridge payloads."""
    row = row if isinstance(row, dict) else {}
    status, step = row.get("status"), row.get("step")
    if status not in ("fail", "skip", "weak", "bridged", "browser"):
        status = "fail"
    if step not in ("home", "detail", "play", "browser"):
        step = ""
    result = {"status": status, "step": step}
    observation = _parsecheck_evidence(row)
    if observation["level"] == "media_found":
        result["media_observed"] = True
    elif row.get("error"):
        result["error"] = {"fail": "检测未完成", "skip": "不支持此检测"}.get(status, "未确认媒体")
    if row.get("probe_error_code") in BROWSER_PROBE_CODES:
        result["probe_error_code"] = row["probe_error_code"]
    browser = row.get("browser")
    if isinstance(browser, dict):
        summary = {"ok": browser.get("ok") is True}
        if browser.get("error_code") in BROWSER_PROBE_CODES:
            summary["error_code"] = browser["error_code"]
        if type(browser.get("elapsed_ms")) is int and browser["elapsed_ms"] >= 0:
            summary["elapsed_ms"] = browser["elapsed_ms"]
        result["browser"] = summary
    return result


def _android_parse_key(value):
    # Imported source IDs can themselves be URLs. Keep ordinary IDs usable by the UI.
    key = str(value)
    if re.fullmatch(r"[\w.-]{1,160}", key):
        return key
    return "source-" + hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:16]


def _android_parse_snapshot(snapshot):
    """Project both live and legacy histories without mutating the stored original."""
    rows = {_android_parse_key(k): _android_parse_row(v) for k, v in snapshot["results"].items()}
    out = {"running": snapshot.get("running") is True, "cancelled": snapshot.get("cancelled") is True,
           "results": rows, "events": [], "error": "未能完成解析检测" if snapshot.get("error") else ""}
    keys = snapshot.get("keys")
    out["keys"] = [_android_parse_key(k) for k in keys] if isinstance(keys, list) else []
    for field in ("total", "done", "updated"):
        if type(snapshot.get(field)) is int:
            out[field] = snapshot[field]
    for field in ("started", "finished"):
        stamp = snapshot.get(field)
        out[field] = stamp if isinstance(stamp, str) and re.fullmatch(r"[0-9]{8}-[0-9]{6}", stamp) else None
    scope, selected = snapshot.get("scope"), snapshot.get("selected_by")
    out["scope"] = scope if scope in ("auto", "all", "custom") else ""
    out["selected_by"] = selected if isinstance(selected, str) and selected in PARSE_BY_LABEL else ""
    messages = {"start": "开始检测", "done": "检测完成", "cancelled": "已停止检测", "error": "未能完成解析检测"}
    events = snapshot.get("events")
    for ev in events[-500:] if isinstance(events, list) else []:
        if not isinstance(ev, dict) or not isinstance(ev.get("kind"), str):
            continue
        kind = ev["kind"]
        event = {"kind": kind, "ts": ev.get("ts") if type(ev.get("ts")) is int else 0}
        if kind == "result":
            key = _android_parse_key(ev.get("key", ""))
            if key not in rows:
                continue
            event.update(key=key, status=rows[key]["status"], step=rows[key]["step"])
        elif kind in messages:
            event["message"] = messages[kind]
        else:
            continue
        out["events"].append(event)
    return out


def load_parsecheck():
    snapshot = _load_parsecheck_snapshot()
    if _ANDROID:
        snapshot = _android_parse_snapshot(snapshot)
    # Never annotate shared worker rows or write derived evidence into history.
    results = {}
    for key, row in snapshot["results"].items():
        if not isinstance(row, dict):
            row = {}
        results[key] = dict(row, evidence=_parsecheck_evidence(row))
    return dict(snapshot, results=results)


def _load_parsecheck_snapshot():
    try:
        with open(PARSECHECK_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("results"), dict) and d["results"]:
            for k, dv in (("scope", ""), ("selected_by", ""), ("keys", []), ("cancelled", False),
                          ("error", ""), ("events", [])):
                d.setdefault(k, dv)
            return d
    except Exception:
        pass
    with PARSECHECK_LOCK:
        return {k: (dict(v) if isinstance(v, dict) else v) for k, v in PARSECHECK.items()}


def save_parsecheck():
    with PARSECHECK_LOCK:
        payload = {"running": PARSECHECK["running"], "done": PARSECHECK["done"],
                   "total": PARSECHECK["total"], "started": PARSECHECK["started"],
                   "finished": PARSECHECK["finished"],
                   "scope": PARSECHECK.get("scope") or "",
                   "selected_by": PARSECHECK.get("selected_by") or "",
                   "keys": list(PARSECHECK.get("keys") or []),
                   "cancelled": bool(PARSECHECK.get("cancelled")),
                   "error": PARSECHECK.get("error") or "",
                   "events": list(PARSECHECK.get("events") or []),
                   "results": dict(PARSECHECK["results"]), "updated": int(time.time())}
    if _ANDROID:
        payload = _android_parse_snapshot(payload)
    try:
        atomic_write(PARSECHECK_FILE, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    except Exception:
        pass


def _pj(url, payload, timeout=90):
    req = Request(url, data=json.dumps(payload).encode(),
                  headers={"Content-Type": "application/json", "User-Agent": "tvbox-parsecheck"})
    with urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _browser_probe_headers():
    h = {"User-Agent": "tvbox-admin"}
    if BROWSER_PROBE_TOKEN:
        h["X-Browser-Probe-Token"] = BROWSER_PROBE_TOKEN
    return h


def _valid_browser_url(url):
    """http/https only, no credentials, no whitespace/control chars/backslash
    (mirrors the sidecar so admin never forwards URLs the probe would reject)."""
    raw = str(url or "").strip()
    if not raw or "\\" in raw:
        return False
    if any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return False
    try:
        u = urlparse(raw)
    except Exception:
        return False
    return u.scheme.lower() in ("http", "https") and bool(u.hostname) \
        and not u.username and not u.password


def _redact_probe_url(url):
    """scheme://host[:port]/<basename>… — path segments and query/fragment are
    never exposed (m3u8 tokens often live in the path).  Empty/invalid -> [url]."""
    try:
        u = urlparse(str(url or "").strip())
        host = u.hostname or ""
        if not host:
            return "[url]"
        if ":" in host and not host.startswith("["):
            host = "[" + host + "]"
        if u.port:
            host += ":%d" % u.port
        path = (u.path or "").replace("\\", "/")
        base = path.rsplit("/", 1)[-1]
        tail = ("/" + base + "…") if base else "/…"
        return ("%s://%s%s" % (u.scheme or "http", host, tail))[:200]
    except Exception:
        return "[url]"


def _browser_probe_local_base():
    """Loopback URL of a locally auto-started probe (never the Docker default
    172.17.0.1, which only exists inside a container)."""
    try:
        u = urlparse(BROWSER_PROBE)
        host = (u.hostname or "").lower()
    except Exception:
        return ""
    if host in ("127.0.0.1", "localhost", "::1"):
        try:
            return "http://127.0.0.1:%d" % (u.port or 18093)
        except (TypeError, ValueError):
            return "http://127.0.0.1:18093"
    return ""


def _configure_bundled_probe():
    global BROWSER_PROBE, BROWSER_PROBE_TOKEN
    if not _BUNDLED_PROBE or "BROWSER_PROBE" in os.environ:
        return
    BROWSER_PROBE = ""
    if not BROWSER_PROBE_AUTOSTART:
        return
    try:
        # Desktop and standalone may coexist; do not attach to another instance.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
    except OSError:
        return  # Optional probe failure must not block the main service.
    BROWSER_PROBE = "http://127.0.0.1:%d" % port
    BROWSER_PROBE_TOKEN = os.urandom(32).hex()


def _supervise_bundled_probe(stop):
    while not stop.is_set():
        _browser_probe_ensure_running()
        if stop.wait(5):
            break


def _shutdown_bundled_probe():
    with _BROWSER_PROBE_PROC_LOCK:
        proc = _BROWSER_PROBE_PROC["proc"]
        _BROWSER_PROBE_PROC["proc"] = None
    if proc is None:
        return
    if proc.stdin:
        proc.stdin.close()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _browser_probe_ensure_running():
    """Best-effort local autostart of tools/browser-probe.py (open-the-box mode).

    Only when: enabled, BROWSER_PROBE points at loopback, the script + playwright
    exist, and no probe is already listening.  One attempt per 30s; the child
    outlives API calls and is reused.  Never raises.
    """
    if not BROWSER_PROBE_AUTOSTART:
        return
    base = _browser_probe_local_base()
    if not base:
        return
    if _BUNDLED_PROBE:
        command = [sys.executable, "--browser-probe"]
        workdir = os.path.dirname(sys.executable)
    else:
        if getattr(sys, "frozen", False):
            return
        candidates = [
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "browser-probe.py"),
            os.path.join(ADMIN_DIR, "tools", "browser-probe.py"),
            "/opt/tvbox/browser-probe.py",
        ]
        probe_py = next((p for p in candidates if os.path.isfile(p)), "")
        if not probe_py:
            return
        try:
            importlib.import_module("playwright")
        except Exception:
            return
        command = [sys.executable, "-B", probe_py]
        workdir = os.path.dirname(probe_py)
    with _BROWSER_PROBE_PROC_LOCK:
        proc = _BROWSER_PROBE_PROC.get("proc")
        if proc is not None and proc.poll() is not None:
            if _BUNDLED_PROBE and proc.stdin:
                proc.stdin.close()
            _BROWSER_PROBE_PROC["proc"] = None
            proc = None
        if proc is not None:
            return
        if time.time() - float(_BROWSER_PROBE_PROC.get("ts") or 0) < 30:
            return
        try:
            # Already running (e.g. started by the Docker entrypoint)?
            req = Request(base + "/health", headers=_browser_probe_headers())
            with urlopen(req, timeout=1.5) as r:
                if isinstance(json.loads(r.read()), dict):
                    _BROWSER_PROBE_PROC["ts"] = time.time()
                    return
        except Exception:
            pass
        try:
            port = urlparse(base).port or 18093
            if port < 1024:
                return  # privileged/well-known port: never spawn on it
            kw = {}
            if os.name != "nt":
                kw["start_new_session"] = True
            if _BUNDLED_PROBE:
                kw["env"] = dict(os.environ, BROWSER_PROBE_TOKEN=BROWSER_PROBE_TOKEN,
                                 TVBOX_PROBE_WATCH_STDIN="1")
            proc = subprocess.Popen(
                command + ["--host", "127.0.0.1", "--port", str(port)],
                stdin=subprocess.PIPE if _BUNDLED_PROBE else subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=workdir, **kw)
            _BROWSER_PROBE_PROC["proc"] = proc
            _BROWSER_PROBE_PROC["ts"] = time.time()
        except Exception:
            _BROWSER_PROBE_PROC["ts"] = time.time()


def browser_probe_status():
    """Check the optional browser-probe sidecar (short timeout, never raises)."""
    info = {"configured": bool(BROWSER_PROBE), "available": False, "service": "tvbox-browser-probe",
            "parseBridgeConfigured": bool(PARSE_BRIDGE),
            "playwright": False, "browser": "chromium", "version": "", "active": 0,
            "max_concurrent": 0, "base": _redact_probe_url(BROWSER_PROBE) if BROWSER_PROBE else "", "error": ""}
    try:
        info["platform"] = update_runtime().get("kind") or ""
    except Exception:
        info["platform"] = ""
    if not BROWSER_PROBE:
        info["error"] = "未配置 BROWSER_PROBE（可选浏览器嗅探服务）"
        return info
    try:
        req = Request(BROWSER_PROBE + "/health", headers=_browser_probe_headers())
        with urlopen(req, timeout=5.0) as r:
            d = json.loads(r.read())
    except Exception as e:
        info["error"] = _redact_urls("%s: %s" % (type(e).__name__, str(e)[:80]))[:160]
        _browser_probe_ensure_running()
        return info
    if not isinstance(d, dict) or d.get("service") != info["service"]:
        info["error"] = "未收到 TVBox-LAN 浏览器探针的有效响应"
        return info
    info["available"] = d.get("ok") is True and d.get("playwright") is True
    if d.get("offlineCheck") is True:
        info["canSelftest"] = lan_capability.supports_local_fixture(BROWSER_PROBE, BROWSER_PROBE_TOKEN)
        report = d.get("diagnostic")
        if isinstance(report, dict) and report.get("state") in ("untested", "running", "passed", "failed"):
            diagnostic = {"state": report["state"]}
            if report["state"] in ("passed", "failed"):
                for field in ("checkedAt", "elapsedMs"):
                    val = report.get(field)
                    if type(val) is int and 0 <= val < 10**12:
                        diagnostic[field] = val
                if not diagnostic.get("checkedAt"):
                    diagnostic = {"state": "untested"}
            info["diagnostic"] = diagnostic
    if _BUNDLED_PROBE and os.environ.get("TVBOX_VERIFY_MANAGED_PROBE") == "1":
        info["verifiedRuntime"] = d.get("verified_runtime") is True
    info["playwright"] = d.get("playwright") is True
    info["browser"] = str(d.get("browser") or "chromium")[:20]
    info["version"] = str(d.get("version") or "")[:24]
    for field in ("active", "max_concurrent"):
        try:
            info[field] = max(0, int(d.get(field) or 0))
        except (TypeError, ValueError):
            info[field] = 0
    if not info["available"]:
        info["error"] = _redact_urls(str(d.get("error") or "浏览器嗅探服务不可用"))[:160]
    return info


def _browser_sniff(url, timeout=20, wait=8):
    """Call optional browser-probe /sniff.  Returns sanitized evidence only
    (never a full media URL, page query string or cookie)."""
    out = {"ok": False, "error_code": "PROBE_UNAVAILABLE", "error": "", "title": "",
           "media": [], "best": None, "video": {}, "requests": 0, "elapsed_ms": 0,
           "page": _redact_probe_url(url)}
    if not _valid_browser_url(url):
        out.update(error_code="INVALID_URL", error="只允许 http/https 播放页地址")
        return out
    if not BROWSER_PROBE:
        out["error"] = "未配置浏览器嗅探服务"
        return out
    try:
        to = max(5, min(60, int(timeout or 20)))
    except (TypeError, ValueError):
        to = 20
    try:
        wt = max(0, min(40, int(wait if wait is not None else 8)))
    except (TypeError, ValueError):
        wt = 8
    try:
        headers = _browser_probe_headers()
        headers["Content-Type"] = "application/json"
        req = Request(BROWSER_PROBE + "/sniff",
                      data=json.dumps({"url": str(url), "timeout": to, "wait": wt}).encode("utf-8"),
                      headers=headers)
        with urlopen(req, timeout=to + 10) as r:
            d = json.loads(r.read())
    except Exception as e:
        out["error"] = _redact_urls("%s: %s" % (type(e).__name__, str(e)[:80]))[:160]
        return out
    if not isinstance(d, dict):
        out.update(error_code="BROWSER_ERROR", error="浏览器嗅探服务返回格式异常")
        return out
    code = str(d.get("error_code") or "").upper()
    if code not in BROWSER_PROBE_CODES:
        code = "OK" if not code and d.get("ok") is True else "BROWSER_ERROR"
    media = []
    for m in d["media"][:10] if isinstance(d.get("media"), list) else []:
        if not isinstance(m, dict):
            continue
        raw = str(m.get("url") or "")
        fallback = str(m.get("redacted") or "")
        if raw:
            red = _redact_probe_url(raw)
        elif fallback.lower().startswith(("http://", "https://")):
            red = _redact_probe_url(fallback)
        else:
            red = "[url]"  # never trust non-http fallback values from the sidecar
        if not red:
            continue
        try:
            status = int(m.get("status") or 0)
        except (TypeError, ValueError):
            status = 0
        media.append({"redacted": red, "kind": str(m.get("kind") or "")[:12],
                      "status": status, "content_type": str(m.get("content_type") or "")[:80],
                      "source": str(m.get("source") or "")[:12]})
    best = None
    best_raw = d.get("best") if isinstance(d.get("best"), dict) else None
    if best_raw:
        braw = str(best_raw.get("url") or "")
        bfallback = str(best_raw.get("redacted") or "")
        if braw:
            bred = _redact_probe_url(braw)
        elif bfallback.lower().startswith(("http://", "https://")):
            bred = _redact_probe_url(bfallback)
        else:
            bred = "[url]"
        if bred:
            best = {"redacted": bred, "kind": str(best_raw.get("kind") or "")[:12]}
    if best is None and media:
        best = {"redacted": media[0]["redacted"], "kind": media[0]["kind"]}
    vin = d.get("video") if isinstance(d.get("video"), dict) else {}
    video = {"found": bool(vin.get("found")), "current_time": 0.0, "ready_state": 0,
             "paused": bool(vin.get("paused", True)), "duration": 0.0,
             "error": _redact_urls(str(vin.get("error") or ""))[:120]}
    for field in ("current_time", "duration"):
        try:
            f = float(vin.get(field) or 0)
        except (TypeError, ValueError):
            continue
        # Live HLS can report Infinity; keep the JSON valid for browser JSON.parse().
        video[field] = round(f, 2) if (f == f and f not in (float("inf"), float("-inf"))) else 0.0
    try:
        video["ready_state"] = max(0, min(4, int(vin.get("ready_state") or 0)))
    except (TypeError, ValueError):
        pass
    try:
        elapsed = max(0, int(d.get("elapsed_ms") or 0))
    except (TypeError, ValueError):
        elapsed = 0
    try:
        reqs = max(0, int(d.get("requests") or 0))
    except (TypeError, ValueError):
        reqs = 0
    ok = d.get("ok") is True and code == "OK" and any(_valid_browser_url(m["redacted"]) for m in media)
    if not ok and code == "OK":
        code = "NO_MEDIA"
    text = json.dumps({"ok": ok, "code": code, "error": d.get("error") or "",
                       "title": d.get("title") or "", "media": media, "best": best,
                       "video": video}, allow_nan=False)
    if "Infinity" in text or "NaN" in text:
        video = {"found": bool(video.get("found")), "current_time": 0.0,
                 "ready_state": int(video.get("ready_state") or 0),
                 "paused": bool(video.get("paused", True)), "duration": 0.0,
                 "error": video.get("error") or ""}
    out.update(ok=ok, error_code=code, error=_redact_urls(str(d.get("error") or ""))[:160],
               title=_redact_urls(str(d.get("title") or ""))[:120], media=media, best=best,
               video=video, requests=reqs, elapsed_ms=elapsed)
    return out


def _parsecheck_browser_fallback(out, page_url):
    """After the parse bridge yields no media, try the optional browser sidecar.

    Only upgrades weak -> browser when media is actually found.  On failure the
    original weak status/error stays, with compact redacted browser evidence.
    """
    if not isinstance(out, dict) or out.get("status") != "weak":
        return out
    if not _valid_browser_url(page_url):
        return out
    try:
        st = browser_probe_status()
    except Exception:
        st = {}
    if st.get("available") is not True:
        out["probe_error_code"] = "PROBE_UNAVAILABLE"
        return out
    res = _browser_sniff(page_url, timeout=20, wait=8)
    media = [m["redacted"] for m in (res.get("media") or [])
             if isinstance(m, dict) and _valid_browser_url(m.get("redacted"))]
    code = res.get("error_code") or ("OK" if res.get("ok") is True and media else "NO_MEDIA")
    evidence = {"ok": res.get("ok") is True and code == "OK" and bool(media),
                "error_code": code if code in BROWSER_PROBE_CODES else "BROWSER_ERROR",
                "elapsed_ms": int(res.get("elapsed_ms") or 0),
                "media": media[:5],
                "best_redacted": str(((res.get("best") or {}) or {}).get("redacted") or ""),
                "video": res.get("video") or {}}
    out["browser"] = evidence
    if evidence["ok"]:
        best = evidence["best_redacted"] if evidence["best_redacted"] in media else evidence["media"][0]
        out.update(status="browser", media=best, error="", step="browser")
    return out


def _parsecheck_one(key):
    row = _parsecheck_one_raw(key)
    return _android_parse_row(row) if _ANDROID else row


def _parsecheck_one_raw(key):
    """home -> detail -> play -> 交给解析桥，看能不能出媒体"""
    out = {"status": "fail", "step": "", "error": "", "play_url": "", "parse": {}}
    try:
        with LOCK:
            cfg = load_cfg()
        site = next((s for s in (cfg.get("sites") or []) if str(s.get("key") or "") == str(key)), None)
        reason = _parsecheck_support_reason(site)
        if reason:
            out.update(status="skip", step="", error=reason)
            return out
        h = _pj(PLAYER_INTERNAL + "/api/home", {"key": key}, 60)
        out["step"] = "home"
        if not h.get("ok"):
            out["error"] = str(h.get("error") or "")[:100]
            return out
        lst = h.get("list") or []
        if not lst:
            import time as _t
            c = _pj(PLAYER_INTERNAL + "/api/category", {"key": key, "tid": "", "pg": "1"}, 60)
            lst = c.get("list") or []
        if not lst:
            out.update(status="weak", step="home", error="首页/分类无内容")
            return out
        d = _pj(PLAYER_INTERNAL + "/api/detail", {"key": key, "id": str(lst[0].get("vod_id") or "")}, 60)
        out["step"] = "detail"
        if not d.get("ok"):
            out["error"] = str(d.get("error") or "")[:100]
            return out
        lines = ((d.get("vod") or {}).get("lines") or [])
        if not lines:
            out.update(status="weak", step="detail", error="无线路")
            return out
        ep = (lines[0].get("episodes") or [{}])[0]
        p = _pj(PLAYER_INTERNAL + "/api/play",
                {"key": key, "flag": lines[0].get("name") or "", "id": ep.get("url") or ""}, 90)
        out["step"] = "play"
        url = str(p.get("url") or "")
        out["play_url"] = url
        if not url:
            out["error"] = str(p.get("error") or "播放地址为空")[:100]
            return out
        if not PARSE_BRIDGE:
            out.update(status="weak", error="未配置解析桥")
            if not BROWSER_PROBE:
                out["probe_error_code"] = "PROBE_UNAVAILABLE"
                return out
            return _parsecheck_browser_fallback(out, url)
        try:
            req = Request(PARSE_BRIDGE + "/parse?url=" + quote(url, safe=""),
                          headers={"User-Agent": "tvbox-parsecheck"})
            with urlopen(req, timeout=40) as r:
                out["parse"] = json.loads(r.read())
            p = out["parse"] or {}
            media = str(p.get("media") or p.get("play") or "")
            if not media:
                cand = str(p.get("url") or "")
                if re.search(r"\.(m3u8|mp4|flv|ts|m4a|mp3)(\?|$)", cand, re.I) or p.get("format") in ("hls", "file"):
                    media = cand
            if isinstance(media, str) and _valid_browser_url(media) and p.get("ok", True) is True:
                out["status"] = "bridged"
                out["media"] = media
            else:
                out["status"] = "weak"
                out["error"] = "解析桥只回页面地址（%s），未出媒体" % str((p or {}).get("mode") or "?")[:20]
        except Exception as e:
            out["status"] = "weak"
            out["error"] = "解析桥: %s" % str(e)[:80]
        try:
            _parsecheck_browser_fallback(out, url)
        except Exception:
            pass
    except OSError as exc:
        # Local player transport failures say nothing about the source.
        timeout = isinstance(getattr(exc, "reason", exc), (TimeoutError, socket.timeout))
        out.update(status="weak", probe_error_code="NAVIGATION_TIMEOUT" if timeout else "PROBE_UNAVAILABLE",
                   error="检测超时" if timeout else "检测环境暂不可用")
    except Exception as e:
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:90])
    return out


PARSE_AUTO_MARKS = ("FoFo", "优酷", "君念", "初见", "影巢", "手机影院", "第九短剧")
PARSE_BY_LABEL = {"auto": "自动挑选", "auto-all": "自动挑选（回退全部本地源）", "all": "全部本地源", "explicit": "指定源"}

def _pc_append_event_locked(kind, **kw):
    """追加一条自动检测日志（调用方需持有 PARSECHECK_LOCK）。最多保留 500 条。"""
    ev = {"ts": int(time.time() * 1000), "kind": str(kind or "info")}
    ev.update(kw)
    evs = PARSECHECK.setdefault("events", [])
    evs.append(ev)
    if len(evs) > 500:
        del evs[:len(evs) - 500]


def _pc_append_event(kind, **kw):
    with PARSECHECK_LOCK:
        _pc_append_event_locked(kind, **kw)


def _parsecheck_eligible_sites(cfg):
    """可交给试播服务解析链的源：仅本地 .py 文件存在者。

    CMS / 远程 API 源由「CMS 直连检测」负责；JS 源由「JS 源本地测试」负责；
    二者都不能走 home→detail→play→解析桥 这条链，自动检测必须排除，
    否则会把「源不存在或 py 文件缺失」误报给用户。
    """
    out = {}
    for s in (cfg.get("sites") or []):
        k = str(s.get("key") or "")
        if not k:
            continue
        p = py_path_of(s)
        if not p or not str(p).lower().endswith(".py"):
            continue
        try:
            if os.path.isfile(p):
                out[k] = str(s.get("name") or k)
        except OSError:
            pass
    return out


def _parsecheck_support_reason(site):
    """说明某源为何不能进入解析/浏览器检测；返回空串表示支持。"""
    if not site:
        return "源不存在"
    api = str((site or {}).get("api") or "")
    p = py_path_of(site)
    if api.startswith("./"):
        if not p or not str(p).lower().endswith(".py"):
            if str(api).lower().endswith(".js"):
                return "JS 源不支持解析检测，请用「JS 源本地测试」"
            return "仅支持本地 Python 源"
        if not os.path.isfile(p):
            return "本地 PY 文件缺失（%s）" % os.path.basename(p)
        return ""
    if api.lower().startswith(("http://", "https://")):
        return "CMS/远程 API 源不支持解析检测，请用「CMS 直连检测」"
    return "该源类型不支持解析检测（仅支持本地 Python 源）"


def select_parsecheck_keys(scope="auto"):
    """自动挑选批量检测源，返回 (keys, selected_by)。

    仅选择本地 .py 源（player 解析链可用）：CMS/远程 API 源与 JS 源不参与，
    分别由「CMS 直连检测」「JS 源本地测试」负责。
    - scope="all"：全部本地 Python 源；
    - scope="auto"：优先「可解析(client)」+ 名称命中常见分享页的本地 Python 源（排除网盘）；
      没有命中时回退到全部本地 Python 源。
    """
    want_all = str(scope or "").strip().lower() == "all"
    with LOCK:
        cfg = load_cfg()
    eligible = _parsecheck_eligible_sites(cfg)
    if want_all:
        return list(eligible.keys()), "all"
    client_keys, pan_keys = [], set()
    try:
        for x in (health_summary().get("items") or []):
            k = str(x.get("key") or "")
            if k not in eligible:
                continue
            st = x.get("status")
            if st == "client" and k not in client_keys:
                client_keys.append(k)
            elif st == "pan":
                pan_keys.add(k)
    except Exception:
        pass
    mark_keys = [k for k, n in eligible.items() if n and any(m in n for m in PARSE_AUTO_MARKS)]
    keys = []
    for k in client_keys + mark_keys:
        if k in eligible and k not in pan_keys and k not in keys:
            keys.append(k)
    if keys:
        return keys, "auto"
    return [k for k in eligible if k not in pan_keys], "auto-all"

def start_parsecheck(keys, scope="auto"):
    """启动批量解析检测（并发、可取消、带事件日志）。keys 非空时仅检测指定 key（最多 12 个）。"""
    with LOCK:
        cfg = load_cfg()
    names = {s.get("key"): s.get("name") for s in cfg["sites"] if s.get("key")}
    if keys:
        selected = [str(k) for k in keys if str(k) in names][:12]
        selected_by = "explicit"
        scope = "custom"
    else:
        selected, selected_by = select_parsecheck_keys(scope)
        scope = "all" if str(scope or "").strip().lower() == "all" else "auto"
    no_src_msg = "没有可检测的本地 Python 源（CMS 源请用「CMS 直连检测」，JS 源请用「JS 源本地测试」）"
    with PARSECHECK_LOCK:
        if PARSECHECK["running"]:
            return False
        if not selected:
            PARSECHECK.update(running=False, done=0, total=0, started=now(), finished=now(),
                              results={}, scope=scope, selected_by=selected_by, keys=[],
                              cancelled=False, error=no_src_msg, events=[])
            _pc_append_event_locked("error", message=no_src_msg)
        else:
            PARSECHECK.update(running=True, done=0, total=len(selected), started=now(),
                              finished=None, results={}, scope=scope, selected_by=selected_by,
                              keys=list(selected), cancelled=False, error="", events=[])
            _pc_append_event_locked("start", total=len(selected), scope=scope, selected_by=selected_by,
                                    message="开始检测 %d 个本地 Python 源（%s）" % (len(selected), PARSE_BY_LABEL.get(selected_by, selected_by)))
    save_parsecheck()
    if not selected:
        return False

    def worker():
        pool = ThreadPoolExecutor(max_workers=PARSE_WORKERS)
        it = iter(selected)
        futs = {}
        try:
            def submit_next():
                try:
                    k = next(it)
                except StopIteration:
                    return False
                futs[pool.submit(_parsecheck_one, k)] = k
                return True
            for _ in range(PARSE_WORKERS):
                if not submit_next():
                    break
            while futs:
                done, _ = wait(list(futs.keys()), timeout=0.5, return_when=FIRST_COMPLETED)
                for f in done:
                    k = futs.pop(f)
                    if PARSECHECK.get("cancelled"):
                        continue
                    try:
                        res = f.result()
                    except Exception as e:
                        res = {"status": "fail", "step": "", "play_url": "", "parse": {},
                               "error": "%s: %s" % (type(e).__name__, str(e)[:90])}
                        if _ANDROID:
                            res = _android_parse_row(res)
                    with PARSECHECK_LOCK:
                        if PARSECHECK.get("cancelled"):
                            continue
                        PARSECHECK["results"][k] = res
                        PARSECHECK["done"] = int(PARSECHECK.get("done") or 0) + 1
                        _pc_append_event_locked("result", key=k, name=str(names.get(k) or k),
                                                status=str(res.get("status") or "fail"),
                                                step=str(res.get("step") or ""),
                                                error=str(res.get("error") or "")[:180])
                    save_parsecheck()
                if PARSECHECK.get("cancelled"):
                    break
                while len(futs) < PARSE_WORKERS and submit_next():
                    pass
        finally:
            try:
                pool.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                pool.shutdown(wait=False)
            with PARSECHECK_LOCK:
                was_cancelled = bool(PARSECHECK.get("cancelled"))
                done_n = int(PARSECHECK.get("done") or 0)
                total_n = int(PARSECHECK.get("total") or 0)
                PARSECHECK["running"] = False
                PARSECHECK["finished"] = now()
                if was_cancelled:
                    _pc_append_event_locked("cancelled", message="已手动停止：完成 %d/%d 个源" % (done_n, total_n))
                else:
                    _pc_append_event_locked("done", message="检测完成：共 %d 个源" % total_n)
            save_parsecheck()

    threading.Thread(target=worker, daemon=True).start()
    audit("parsecheck", "%d 个源（%s）" % (len(selected), selected_by))
    return True

_LAN_HOST_CACHE = {"ts": 0.0, "host": ""}
_LAN_VIRTUAL_IFACE_RE = re.compile(r"^(lo(?:\d+)?$|rmnet|ccmni|tun|ppp|dummy|sit|ip6tnl|wg|tailscale|zt|veth|docker|br-|virbr|vmnet|vboxnet|utun|awdl|llw)", re.I)

def _is_virtual_iface(name):
    return bool(_LAN_VIRTUAL_IFACE_RE.match(str(name or "")))

def _lan_interface_ipv4s():
    """Return IPv4 addresses of real NICs, so an Android VPN tun address cannot win."""
    try:
        import fcntl, struct
    except Exception:
        return []
    try:
        names = socket.if_nameindex()
    except Exception:
        return []
    found = []
    for _idx, name in names:
        try:
            nm = str(name)
            if _is_virtual_iface(nm):
                continue
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                req = struct.pack("256s", nm.encode("utf-8", "ignore")[:15])
                res = fcntl.ioctl(s.fileno(), 0x8915, req)  # SIOCGIFADDR
                ip = socket.inet_ntoa(res[20:24])
            finally:
                s.close()
            if ip and not is_loopback_host(ip) and not ip.startswith("169.254."):
                if ip not in found:
                    found.append(ip)
        except Exception:
            continue
    return found

def is_loopback_host(host):
    h = str(host or "").strip().strip("[]").lower()
    if h in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "::"):
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except Exception:
        return False

def preferred_lan_host():
    now = time.time()
    cache = _LAN_HOST_CACHE
    if cache["host"] and now - cache["ts"] < 30:
        return cache["host"]
    cands = []
    # Android VPN 拦截默认路由时，UDP connect 会拿到 tun 地址（如 10.10.14.1）。
    # 先取真实网卡的 IPv4，并排除 VPN/容器等虚拟接口，避免生成不可达的订阅地址。
    try:
        cands.extend(_lan_interface_ipv4s())
    except Exception:
        pass
    s = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        ip = s.getsockname()[0]
        if ip and not is_loopback_host(ip):
            cands.append(ip)
    except Exception:
        pass
    finally:
        try:
            if s is not None: s.close()
        except Exception:
            pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            fam = info[0]; ip = info[4][0]
            if is_loopback_host(ip): continue
            if fam == socket.AF_INET and str(ip).startswith("169.254."): continue
            if fam == socket.AF_INET6 and str(ip).lower().startswith("fe80"): continue
            cands.append(ip)
    except Exception:
        pass
    def rank(ip):
        try:
            a = ipaddress.ip_address(ip)
            if a.version == 4 and a.is_private: return 0
            if a.version == 4: return 3
            if a.version == 6 and a.is_global: return 2
            return 4
        except Exception:
            return 9
    cands = list(dict.fromkeys(cands))
    cands.sort(key=rank)
    host = cands[0] if cands else ""
    cache.update(ts=now, host=host)
    return host


def rewrite_local_service_hosts(txt, host_header):
    """Rewrite cached local service origins (18090-18092) to the current request host."""
    try:
        up = urlparse("//" + ((host_header or "").strip() or "127.0.0.1:18090"))
        hn = up.hostname or "127.0.0.1"
        hp = ("[%s]" % hn) if ":" in hn else hn
        for p in (18090, 18091, 18092):
            txt = re.sub(r"http://(?:\[[0-9a-fA-F:.]+\]|[A-Za-z0-9._-]+):%d" % p,
                         "http://%s:%d" % (hp, p), txt)
    except Exception:
        pass
    return txt


_PHONE_EXTENSIONS = (".py", ".zip", ".json", ".m3u", ".m3u8", ".txt")
_INBOX_EXTENSIONS = _PHONE_EXTENSIONS + (".tar", ".tgz", ".tar.gz")


def _valid_inbox_name(name, extensions):
    return (isinstance(name, str) and name == name.strip() and not name.startswith(".")
            and not re.search(r"[\x00-\x1f\x7f/\\:]", name) and name.lower().endswith(extensions))


def _import_phone_file(cfg, name, raw, base):
    # A dependency conflict anywhere in this upload discards both config and files.
    with tempfile.TemporaryDirectory(prefix=".phone-import-", dir=DATA) as directory:
        draft = _PhoneDraft(cfg, directory)
        results = import_any(draft, name, raw, False, base, phone=True)
        if not any(r.get("status") in ("imported", "replaced") for r in results):
            return cfg, results
        draft.publish()
        return dict(draft), results


def _phone_preview(names):
    """Return the exact, once-delivered batch under LOCK. No partial or stale imports."""
    with IMPORT_PAIR_LOCK:
        wanted = set(names)
        batch = next((e for e in IMPORT_PAIRS.values()
                      if e.get("kind") == "file" and e.get("delivered") and not e.get("confirmed")
                      and 0 <= time.time() - e["ts"] <= 900 and e.get("digests", {}).keys() == wanted), None)
    if not batch:
        return None
    # Retain the exact bytes we verified. Uploads are capped at 32 MiB per batch.
    files = {}
    for item in batch["files"]:
        name = item["name"]
        with open(os.path.join(INBOX, name), "rb") as fh:
            raw = fh.read(item["size"] + 1)
        if hashlib.sha256(raw).digest() != batch["digests"][name]:
            return None
        files[name] = (item["original"], raw)
    with IMPORT_PAIR_LOCK:
        if time.time() - batch["ts"] > 900:
            return None
        batch["confirmed"] = True
    return files


class Handler(BaseHTTPRequestHandler):
    server_version = "TVBoxAdmin/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ---- helpers
    def authed(self):
        if not PASSWORD:
            return True
        hdr = self.headers.get("Authorization") or ""
        if not hdr.startswith("Basic "):
            return False
        try:
            pair = base64.b64decode(hdr[6:]).decode("utf-8", "ignore")
        except Exception:
            return False
        user, _, pw = pair.partition(":")
        return pw == PASSWORD

    def need_auth(self):
        self.close_connection = True
        body = b"auth required"
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="TVBox Admin"')
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def send_json(self, obj, code=200):
        try:
            if code == 200 and isinstance(obj, dict) and getattr(self, "path", "").startswith("/api/cfg/"):
                view = subscription_view_from_path(self.path)
                policy = load_subscription_policy()
                sites = obj.get("sites")
                if isinstance(sites, list):
                    if view == "green":
                        obj = apply_subscription_view_doc(obj, view, policy)
                    else:
                        link_id = urlparse(self.path).path[len("/api/cfg/"):].strip("/")
                        reason = subscription_block_reason(policy, link_id, view, sites)
                        if reason:
                            obj = {"ok": False, "error": subscription_block_message(reason), "code": reason}
                            code = 403
        except Exception:
            pass
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_text(self, text, ctype="text/html; charset=utf-8", code=200):
        data = text.encode("utf-8") if isinstance(text, str) else text
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("请求体过大")
        raw = self.rfile.read(n) if n > 0 else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def app_html(self):
        p = os.path.join(ADMIN_DIR, "app.html")
        with open(p, "r", encoding="utf-8") as fh:
            html = fh.read()
        try:
            html = html.replace("</head>", "<script>window.__TVBOX_PUBLIC_ORIGIN=" + json.dumps(self.client_base()) + ";</script>\n</head>", 1)
        except Exception:
            pass
        return html

    def public_host_port(self):
        raw = (self.headers.get("Host") or "").strip() or "localhost"
        try:
            up = urlparse("//" + raw)
            host = up.hostname or "localhost"
            port = up.port
        except Exception:
            host, port = "localhost", None
        if is_loopback_host(host):
            host = preferred_lan_host() or host
        if ":" in host and not host.startswith("["):
            host = "[" + host + "]"
        return host, port

    def client_base(self):
        env = os.environ.get("PUBLIC_BASE", "").strip()
        if env:
            return env.rstrip("/")
        host, req_port = self.public_host_port()
        port = req_port or os.environ.get("LAN_PORT") or os.environ.get("ADMIN_PORT") or os.environ.get("PORT") or "18090"
        url = f"http://{host}:{port}"
        _cache_bases(base=url)
        return url

    def player_base(self):
        env = os.environ.get("PLAYER_BASE", "").strip()
        if env:
            return env.rstrip("/")
        host, _req_port = self.public_host_port()
        url = f"http://{host}:{PLAYER_PORT}"
        _cache_bases(player=url)
        return url

    # ---- GET
    def api_update_download(self, query):
        qs = parse_qs(query)
        asset = qs.get("asset", [""])[0]
        route = qs.get("source", ["auto"])[0]
        release = gh_update_check(asset or None)
        if not release.get("ok"):
            return self.send_json({"error": release.get("error") or "请重新检查版本"}, 502)
        if asset and asset != release.get("asset"):
            return self.send_json({"error": "版本或安装包已变化，请重新检测"}, 409)
        asset = release["asset"]
        if not re.fullmatch(r"TVBox-LAN-[A-Za-z0-9._+-]+", asset):
            return self.send_json({"error": "安装包名称无效"}, 400)
        # 更新前自动备份（同一目标版本 30 分钟内复用已有备份；失败不阻断下载）。
        backup_name = ""
        if release.get("hasUpdate"):
            try:
                b = create_update_backup(str(release.get("latest") or ""))
                if b.get("ok"):
                    backup_name = b.get("name") or ""
                else:
                    audit("update-backup-failed", b.get("error") or "")
            except Exception as e:
                audit("update-backup-failed", str(e)[:120])
        routes = [s for s in release["sources"] if s.get("ok") and route in ("auto", s["id"])]
        size = release.get("assetSize") or 0
        sha = release.get("assetSha256") or ""
        for src in routes:
            try:
                up = urlopen(Request(src["url"], headers={"User-Agent": UA_FETCH,
                             "Accept-Encoding": "identity"}), timeout=45)
                try:
                    length = int(up.headers.get("Content-Length", "0"))
                    if (up.status != 200 or up.headers.get("Content-Range") or
                            up.headers.get("Content-Encoding", "identity").lower() != "identity" or
                            length < 0 or (size and length and size != length)):
                        raise ValueError("响应不是完整安装包")
                    first = up.read(2048)
                    if not _up_is_file(asset, first):
                        raise ValueError("响应格式与安装包不符")
                    break
                except Exception:
                    up.close()
                    raise
            except Exception:
                continue
        else:
            return self.send_json({"error": "未取得完整安装包，请重新检测或更换线路"}, 502)
        # Delay the last block until size and digest have been verified. Incomplete
        # chunked transfers must never receive the closing zero-length chunk.
        total = size or length
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            if total:
                self.send_header("Content-Length", str(total))
            else:
                self.send_header("Transfer-Encoding", "chunked")
            if sha:
                self.send_header("X-TVBox-Update-SHA256", sha)
            if size:
                self.send_header("X-TVBox-Update-Size", str(size))
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % asset)
            self.send_header("Cache-Control", "no-store, no-transform")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("X-TVBox-Update-Source", src["id"])
            if backup_name:
                self.send_header("X-TVBox-Update-Backup", backup_name)
            self.end_headers()
            digest = hashlib.sha256()
            received = 0
            block = first
            while block:
                digest.update(block)
                received += len(block)
                following = up.read(65536)
                if total and (received > total or (following and received == total)):
                    raise ValueError("安装包超出声明大小")
                if not following and ((total and received != total) or (sha and digest.hexdigest() != sha)):
                    raise ValueError("安装包大小或摘要不一致")
                if not total:
                    self.wfile.write(b"%x\r\n" % len(block))
                self.wfile.write(block)
                if not total:
                    self.wfile.write(b"\r\n")
                self.wfile.flush()
                block = following
            if not total:
                self.wfile.write(b"0\r\n\r\n")
        except (OSError, ValueError, http.client.HTTPException):
            self.close_connection = True
        finally:
            up.close()

    def api_update_backup_download(self, query):
        qs = parse_qs(query)
        name = (qs.get("name") or [""])[0]
        if not re.fullmatch(r"pre-update-[A-Za-z0-9._-]+\.zip", name or ""):
            return self.send_json({"error": "无效的备份文件名"}, 400)
        path = os.path.join(BACKUPS, name)
        if not os.path.isfile(path):
            return self.send_json({"error": "备份文件不存在"}, 404)
        with open(path, "rb") as fh:
            data = fh.read()
        audit("update-backup-download", name)
        return self.send_file(data, name, "application/zip")

    def api_backup_zip_download(self, query):
        qs = {k: v[0] for k, v in parse_qs(query).items()}
        scope = qs.get("scope") or "full"
        include = qs.get("secrets") == "1"
        groups = [x.strip() for x in (qs.get("groups") or "").split(",") if x.strip()] or None
        if groups and "secrets" in groups:
            include = True
        try:
            data, name, manifest = portable_backup.build_backup(ROOT, RELEASE_VERSION, scope, include, groups=groups)
        except Exception as e:
            return self.send_json({"ok": False, "error": str(e)}, 400)
        audit("backup-zip", "%s (%d entries, %d bytes)" % (scope, manifest.get("summary", {}).get("files", 0), len(data)))
        return self.send_file(data, name, "application/zip")

    def api_backup_zip_inspect(self, body):
        try:
            raw = base64.b64decode(str(body.get("data") or ""))
            info = portable_backup.inspect_backup(raw)
        except Exception as e:
            return self.send_json({"ok": False, "error": str(e)[:200]}, 400)
        return self.send_json(info)

    def api_backup_zip_restore(self, body):
        try:
            raw = base64.b64decode(str(body.get("data") or ""))
            preview = portable_backup.inspect_backup(raw)
            _mode = str(body.get("mode") or "overwrite").lower()
            if _mode not in ("overwrite", "merge"):
                return self.send_json({"ok": False, "error": "未知恢复模式"}, 400)
            with LOCK:
                backup_cfg("before-portable-restore")
                res = portable_backup.restore_backup(raw, ROOT, mode=_mode)
                try:
                    publish(load_cfg())
                except Exception:
                    pass
                audit("restore-zip", "%s (%s files)" % (preview.get("scope"), res.get("restored")))
            res["ok"] = True
            res["scope"] = preview.get("scope")
            res["appVersion"] = preview.get("appVersion")
            return self.send_json(res)
        except Exception as e:
            return self.send_json({"ok": False, "error": str(e)[:200]}, 400)

    def api_backup_webdav(self, body):
        action = str(body.get("action") or "get").lower()
        cfg = _read_json(WEBDAV_FILE, {}) or {}
        def view_cfg(c):
            return {"url": c.get("url") or "", "username": c.get("username") or "",
                    "password": c.get("password") or "", "dir": c.get("dir") or ""}
        if action == "get":
            return self.send_json({"ok": True, "config": view_cfg(cfg)})
        if action == "save":
            c = {"url": str(body.get("url") or "").strip(), "username": str(body.get("username") or ""),
                 "password": str(body.get("password") or ""), "dir": str(body.get("dir") or "")}
            if c["url"] and not c["url"].lower().startswith(("http://", "https://")):
                return self.send_json({"ok": False, "error": "WebDAV 地址必须以 http:// 或 https:// 开头"}, 400)
            try:
                atomic_write(WEBDAV_FILE, json.dumps(c, ensure_ascii=False, indent=2) + "\n")
                os.chmod(WEBDAV_FILE, 0o600)
            except Exception:
                pass
            audit("webdav-config", "saved")
            return self.send_json({"ok": True, "config": view_cfg(c)})
        try:
            if action == "test":
                if not (cfg.get("url") or ""):
                    return self.send_json({"ok": False, "error": "先填写并保存 WebDAV 地址"}, 400)
                return self.send_json(dict(portable_backup.webdav_test(cfg), ok=True))
            if action == "list":
                items = [x for x in portable_backup.webdav_list(cfg) if (x.get("name") or "").lower().endswith(".zip")]
                return self.send_json({"ok": True, "items": items})
            if action == "upload":
                ug = body.get("groups") or None
                uinc = bool(body.get("includeSecrets")) or (isinstance(ug, list) and "secrets" in ug)
                data, name, manifest = portable_backup.build_backup(ROOT, RELEASE_VERSION, str(body.get("scope") or "full"), uinc, groups=ug)
                r = portable_backup.webdav_put(cfg, name, data)
                audit("webdav-upload", "%s (%d bytes)" % (name, len(data)))
                return self.send_json({"ok": True, "name": name, "size": len(data), "summary": manifest.get("summary") or {}})
            if action == "restore":
                name = os.path.basename(str(body.get("name") or ""))
                if not name.lower().endswith(".zip"):
                    return self.send_json({"ok": False, "error": "远程备份文件名不合法"}, 400)
                data = portable_backup.webdav_get(cfg, name)
                preview = portable_backup.inspect_backup(data)
                _mode = str(body.get("mode") or "overwrite").lower()
                if _mode not in ("overwrite", "merge"):
                    return self.send_json({"ok": False, "error": "未知恢复模式"}, 400)
                with LOCK:
                    backup_cfg("before-webdav-restore")
                    res = portable_backup.restore_backup(data, ROOT, mode=_mode)
                    try:
                        publish(load_cfg())
                    except Exception:
                        pass
                    audit("webdav-restore", "%s (%s files)" % (name, res.get("restored")))
                res.update({"ok": True, "name": name, "scope": preview.get("scope"), "appVersion": preview.get("appVersion")})
                return self.send_json(res)
            return self.send_json({"ok": False, "error": "未知 WebDAV 动作"}, 400)
        except Exception as e:
            return self.send_json({"ok": False, "error": str(e)[:200]}, 400)


    def api_backup_webdav_pair(self, body):
        action = str(body.get("action") or "").lower()
        nowt = time.time()
        with WEBDAV_PAIR_LOCK:
            for k in list(WEBDAV_PAIRS):
                if nowt - float(WEBDAV_PAIRS[k].get("ts") or 0) > 900:
                    WEBDAV_PAIRS.pop(k, None)
            if action == "start":
                token = os.urandom(18).hex()
                WEBDAV_PAIRS[token] = {"ts": nowt, "done": False, "delivered": False, "config": None}
        if action == "start":
            base = self.admin_base()
            host = urlparse(base).hostname or ""
            if host in ("localhost", "127.0.0.1", "::1"):
                try:
                    import socket as _sock
                    sk = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
                    sk.connect(("223.5.5.5", 80)); ip = sk.getsockname()[0]; sk.close()
                    if ip and not ip.startswith("127."):
                        base = "http://%s:%s" % (ip, os.environ.get("ADMIN_PORT", "18090"))
                except Exception:
                    pass
            return self.send_json({"ok": True, "id": token, "url": base.rstrip("/") + "/backup-webdav-pair?id=" + token, "ttl": 900})
        if action == "status":
            pid = str(body.get("id") or "")
            with WEBDAV_PAIR_LOCK:
                e = WEBDAV_PAIRS.get(pid)
                if not e:
                    return self.send_json({"ok": True, "status": "expired"})
                if not e.get("done"):
                    return self.send_json({"ok": True, "status": "pending"})
                if e.get("delivered"):
                    return self.send_json({"ok": True, "status": "delivered"})
                e["delivered"] = True
                c = dict(e.get("config") or {})
            return self.send_json({"ok": True, "status": "done", "config": {"url": c.get("url") or "", "username": c.get("username") or "", "password": c.get("password") or "", "dir": c.get("dir") or ""}})
        return self.send_json({"ok": False, "error": "未知扫码配对动作"}, 400)

    def webdav_pair_submit(self, body):
        pid = str(body.get("id") or "")
        with WEBDAV_PAIR_LOCK:
            e = WEBDAV_PAIRS.get(pid)
        if not e or e.get("done"):
            return self.send_json({"ok": False, "error": "二维码已过期或已使用，请在设备端重新生成"}, 400)
        try:
            url = portable_backup.normalize_webdav_url(body.get("protocol") or "https", body.get("address") or "", body.get("path") or "")
        except Exception as ex:
            return self.send_json({"ok": False, "error": str(ex)}, 400)
        c = {"url": url, "username": str(body.get("username") or ""), "password": str(body.get("password") or ""), "dir": ""}
        atomic_write(WEBDAV_FILE, json.dumps(c, ensure_ascii=False, indent=2) + "\n")
        try: os.chmod(WEBDAV_FILE, 0o600)
        except Exception: pass
        with WEBDAV_PAIR_LOCK:
            e["done"] = True; e["delivered"] = False; e["config"] = c
        audit("webdav-pair", url[:120])
        return self.send_json({"ok": True, "url": url})

    def webdav_pair_form(self, query):
        qs = {k: v[0] for k, v in parse_qs(query).items()}
        pid = str(qs.get("id") or "")
        with WEBDAV_PAIR_LOCK:
            e = WEBDAV_PAIRS.get(pid)
        if not e or e.get("done") or time.time() - float(e.get("ts") or 0) > 900:
            return self.send_text("<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><body style='font-family:sans-serif;padding:24px'><h2>二维码已过期</h2><p>请回到 TVBox-LAN 的 WebDAV 页面重新点击「手机扫码填写」。</p></body>", "text/html; charset=utf-8", 404)
        html = '''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>手机填写 WebDAV · TVBox-LAN</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:#0f172a;color:#e6edf9}main{max-width:560px;margin:0 auto;padding:20px}
h1{font-size:22px;margin:16px 0 8px}.muted,.preview{color:#9fb0cc;font-size:13px;line-height:1.6}
label{display:block;margin:12px 0 4px;font-size:13px;color:#c7d6ec}input,select{width:100%;padding:11px 12px;border-radius:10px;border:1px solid #34445e;background:#17233a;color:#e6edf9;font-size:16px}
#preview{margin:14px 0;word-break:break-all}button{width:100%;padding:13px;border:0;border-radius:10px;background:#3d8bfd;color:white;font-size:16px;font-weight:600}
#msg{margin-top:14px;line-height:1.6;white-space:pre-wrap}#msg.ok{color:#9bebc0}#msg.err{color:#ffb3ae}
</style></head><body><main>
<h1>📱 手机填写 WebDAV</h1>
<p class="muted">在电视 / 电脑端点了「手机扫码填写」后，在这里填好并发送，设备端会自动填入并保存。</p>
<label for="proto">协议</label><select id="proto"><option value="https">https://</option><option value="http">http://</option></select>
<label for="address">地址（只填 IP，或粘贴完整地址都可以）</label><input id="address" placeholder="192.168.100.5 或 http://192.168.100.5" autocomplete="off">
<label for="path">路径（文件夹）</label><input id="path" placeholder="/dav/tvbox-backup/" autocomplete="off">
<label for="username">用户名</label><input id="username" autocomplete="username">
<label for="password">密码 / 应用密码</label><input id="password" type="password" autocomplete="current-password">
<div id="preview" class="preview"></div>
<button id="send">发送到设备</button><div id="msg"></div>
<script>
(function(){
var ID=''' + pid + ''';
var $=function(x){return document.getElementById(x)};
function makeUrl(){
  var a=$('address').value.trim(); if(!a) throw new Error('请填写地址');
  var proto=$('proto').value, m=a.match(/^(https?):\\/\\/(.*)$/i);
  if(m){ proto=m[1].toLowerCase(); a=m[2]; }
  a=a.replace(/\\/+$/,''); if(!a) throw new Error('地址不能为空');
  var p=$('path').value.trim().replace(/^\\/+|\\/+$/g,'');
  return proto+'://'+a+(p?'/'+p:'')+'/';
}
function show(){ try{ $('preview').textContent='最终地址：'+makeUrl(); }catch(e){ $('preview').textContent=''; } }
['address','path','proto'].forEach(function(id){ $(id).addEventListener('input',show); $(id).addEventListener('change',show); });
show();
$('send').onclick=async function(){
  var msg=$('msg'); msg.className=''; msg.textContent='正在发送…';
  try{
    var u=makeUrl();
    var r=await fetch(location.pathname,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:ID,protocol:$('proto').value,address:$('address').value,path:$('path').value,username:$('username').value,password:$('password').value})});
    var j=await r.json();
    if(!r.ok||!j.ok) throw new Error(j.error||('HTTP '+r.status));
    msg.className='ok'; msg.textContent='✅ 已发送到设备：'+j.url+'\n请回到电视 / 电脑上的 TVBox-LAN 页面查看。';
    $('send').disabled=true;
  }catch(e){ msg.className='err'; msg.textContent='发送失败：'+e.message; }
};
})();
</script></main></body></html>'''
        return self.send_text(html, "text/html; charset=utf-8")
    def api_import_pair(self, body):
        action = str(body.get("action") or "").lower()
        nowt = time.time()
        with IMPORT_PAIR_LOCK:
            for k in list(IMPORT_PAIRS):
                if nowt - float(IMPORT_PAIRS[k].get("ts") or 0) > 900:
                    IMPORT_PAIRS.pop(k, None)
            if action == "start":
                token = os.urandom(18).hex()
                kind = "file" if str(body.get("kind") or "text").lower() == "file" else "text"
                IMPORT_PAIRS[token] = {"ts": nowt, "done": False, "delivered": False, "kind": kind, "text": "", "files": []}
        if action == "start":
            base = self.admin_base()
            host = urlparse(base).hostname or ""
            if host in ("localhost", "127.0.0.1", "::1"):
                try:
                    import socket as _sock
                    sk = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
                    sk.connect(("223.5.5.5", 80)); ip = sk.getsockname()[0]; sk.close()
                    if ip and not ip.startswith("127."):
                        port = os.environ.get("ADMIN_PORT") or os.environ.get("PORT") or "18090"
                        base = "http://%s:%s" % (ip, port)
                except Exception:
                    pass
            suffix = "/import-upload?id=" if kind == "file" else "/import-pair?id="
            return self.send_json({"ok": True, "id": token, "kind": kind, "url": base.rstrip("/") + suffix + token, "ttl": 900})
        if action == "status":
            pid = str(body.get("id") or "")
            with IMPORT_PAIR_LOCK:
                e = IMPORT_PAIRS.get(pid)
                if not e:
                    return self.send_json({"ok": True, "status": "expired"})
                if not e.get("done"):
                    return self.send_json({"ok": True, "status": "pending"})
                if e.get("delivered"):
                    return self.send_json({"ok": True, "status": "delivered"})
                e["delivered"] = True
                kind = e.get("kind") or "text"
                text = e.get("text") or ""
                files = list(e.get("files") or [])
            out = {"ok": True, "status": "done", "kind": kind}
            if kind == "file":
                out["files"] = files
            else:
                out["text"] = text
            return self.send_json(out)
        return self.send_json({"ok": False, "error": "未知扫码输入动作"}, 400)

    def import_pair_submit(self, body):
        pid = str(body.get("id") or "")
        with IMPORT_PAIR_LOCK:
            e = IMPORT_PAIRS.get(pid)
        if not e or e.get("done") or time.time() - float(e.get("ts") or 0) > 900:
            return self.send_json({"ok": False, "error": "二维码已过期或已使用，请在设备端重新生成"}, 400)
        if (e.get("kind") or "text") != "text":
            return self.send_json({"ok": False, "error": "这是文件上传二维码，请用手机上传页提交文件"}, 400)
        text = str(body.get("text") or "").strip()
        if not text:
            return self.send_json({"ok": False, "error": "请填写至少一个源地址"}, 400)
        if len(text) > 200000:
            return self.send_json({"ok": False, "error": "内容过长（最多 200000 字符）"}, 400)
        with IMPORT_PAIR_LOCK:
            e["done"] = True; e["delivered"] = False; e["text"] = text
        audit("import-pair", "%d chars" % len(text))
        return self.send_json({"ok": True, "chars": len(text)})

    def import_pair_form(self, query):
        qs = {k: v[0] for k, v in parse_qs(query).items()}
        pid = str(qs.get("id") or "")
        with IMPORT_PAIR_LOCK:
            e = IMPORT_PAIRS.get(pid)
        if not e or e.get("done") or time.time() - float(e.get("ts") or 0) > 900:
            return self.send_text("<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><body style='font-family:sans-serif;padding:24px'><h2>二维码已过期</h2><p>请回到 TVBox-LAN 导入源页面，重新点“手机扫码填写”。</p></body>", "text/html; charset=utf-8", 404)
        html = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>手机填写源地址 · TVBox-LAN</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:#0f172a;color:#e6edf9}main{max-width:620px;margin:0 auto;padding:20px}
h1{font-size:22px;margin:16px 0 8px}.muted{color:#9fb0cc;font-size:13px;line-height:1.6}
label{display:block;margin:14px 0 5px;font-size:13px;color:#c7d6ec}textarea{width:100%;min-height:190px;padding:11px 12px;border-radius:10px;border:1px solid #34445e;background:#17233a;color:#e6edf9;font-size:16px;line-height:1.5}
button{width:100%;padding:13px;border:0;border-radius:10px;background:#3d8bfd;color:white;font-size:16px;font-weight:600}#msg{margin-top:14px;line-height:1.6;white-space:pre-wrap}#msg.ok{color:#9bebc0}#msg.err{color:#ffb3ae}
</style></head><body><main>
<h1>📱 手机填写源地址</h1>
<p class="muted">在 TV / 电脑端的导入源页面点了“手机扫码填写”后，在这里粘贴源地址（每行一个），点发送。TV 页面会自动填入。</p>
<label for="text">源地址（TVBox JSON / 订阅 / CMS / m3u / .js / index.js.md5）</label>
<textarea id="text" autocomplete="off" placeholder="https://example.com/tvbox.json&#10;https://example.com/index.js.md5"></textarea>
<button id="send" type="button">发送到设备</button><div id="msg"></div>
<script>
(function(){
  var ID = new URLSearchParams(location.search).get('id') || '';
  var $=function(x){return document.getElementById(x)};
  $('send').onclick = async function(){
    var msg=$('msg'); msg.className=''; msg.textContent='正在发送…';
    var text=$('text').value.trim();
    if(!text){ msg.className='err'; msg.textContent='请填写至少一个源地址'; return; }
    try{
      var r=await fetch('/import-pair',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:ID,text:text})});
      var j=await r.json();
      if(!r.ok||!j.ok) throw new Error(j.error||('HTTP '+r.status));
      msg.className='ok'; msg.textContent='✅ 已发送到设备（共 '+j.chars+' 个字符）。请回到 TV / 电脑上的 TVBox-LAN 页面确认。';
      $('send').disabled=true;
    }catch(e){ msg.className='err'; msg.textContent='发送失败：'+e.message; }
  };
})();
</script></main></body></html>"""
        return self.send_text(html, "text/html; charset=utf-8")


    def import_upload_submit(self, body):
        pid = str(body.get("id") or "")
        with IMPORT_PAIR_LOCK:
            e = IMPORT_PAIRS.get(pid)
        if not e or e.get("done") or time.time() - float(e.get("ts") or 0) > 900:
            return self.send_json({"ok": False, "error": "二维码已过期或已使用，请在设备端重新生成"}, 400)
        if (e.get("kind") or "text") != "file":
            return self.send_json({"ok": False, "error": "这是文本填写二维码，请用手机填写页提交"}, 400)
        files = body.get("files") or []
        if not isinstance(files, list) or not files:
            return self.send_json({"ok": False, "error": "请选择至少一个源文件"}, 400)
        if len(files) > 10:
            return self.send_json({"ok": False, "error": "一次最多上传 10 个文件"}, 400)
        prepared = []
        total = 0
        for it in files:
            if not isinstance(it, dict):
                return self.send_json({"ok": False, "error": "文件参数无效"}, 400)
            name = it.get("name")
            if not _valid_inbox_name(name, _PHONE_EXTENSIONS) or len(name.encode("utf-8", "replace")) > 200:
                return self.send_json({"ok": False, "error": "文件名或类型不支持，请检查名称和扩展名"}, 400)
            try:
                raw = base64.b64decode(str(it.get("b64") or ""), validate=True)
            except Exception:
                return self.send_json({"ok": False, "error": "文件内容解码失败：%s" % name[:80]}, 400)
            if not raw or len(raw) > 20 * 1024 * 1024:
                return self.send_json({"ok": False, "error": "文件为空或超过 20MB：%s" % name[:80]}, 400)
            total += len(raw)
            if total > 32 * 1024 * 1024:
                return self.send_json({"ok": False, "error": "文件总大小超过 32MB，请分次上传"}, 400)
            prepared.append((name, raw))
        saved, digests = [], {}
        # Serialize with inbox import and recheck after decoding concurrent submissions.
        with LOCK, IMPORT_PAIR_LOCK:
            if IMPORT_PAIRS.get(pid) is not e or e["done"] or time.time() - e["ts"] > 900:
                return self.send_json({"ok": False, "error": "二维码已过期或已使用"}, 400)
            try:
                os.makedirs(INBOX, exist_ok=True)
                for name, raw in prepared:
                    # Never reuse a saved name: a late confirmation must not match a newer upload.
                    dest_name = os.urandom(8).hex() + "-" + name
                    with open(os.path.join(INBOX, dest_name), "xb") as fh:
                        fh.write(raw)
                    saved.append({"name": dest_name, "original": name, "size": len(raw)})
                    digests[dest_name] = hashlib.sha256(raw).digest()
            except OSError:
                return self.send_json({"ok": False, "error": "暂存未完成，请检查接收端收件箱后重试"}, 500)
            e.update(done=True, delivered=False, files=saved, digests=digests)
        audit("import-pair-upload", "%d 个源文件" % len(saved))
        return self.send_json({"ok": True, "count": len(saved), "files": saved})

    def import_upload_form(self, query):
        qs = {k: v[0] for k, v in parse_qs(query).items()}
        pid = str(qs.get("id") or "")
        with IMPORT_PAIR_LOCK:
            e = IMPORT_PAIRS.get(pid)
        if not e or e.get("done") or time.time() - float(e.get("ts") or 0) > 900:
            return self.send_text("<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><body style='font-family:sans-serif;padding:24px'><h2>二维码已过期</h2><p>请回到 TVBox-LAN 导入源页面，重新点“手机扫码上传本地源”。</p></body>", "text/html; charset=utf-8", 404)
        html = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>手机上传源文件 · TVBox-LAN</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:#0f172a;color:#e6edf9}main{max-width:620px;margin:0 auto;padding:20px}
h1{font-size:22px;margin:16px 0 8px}.muted{color:#9fb0cc;font-size:13px;line-height:1.6}
label{display:block;margin:14px 0 5px;font-size:13px;color:#c7d6ec}input[type=file]{width:100%;padding:14px 12px;border-radius:10px;border:1px solid #34445e;background:#17233a;color:#e6edf9;font-size:16px}
button{width:100%;padding:13px;border:0;border-radius:10px;background:#3d8bfd;color:white;font-size:16px;font-weight:600}#chosen{margin-top:10px;min-height:22px;word-break:break-all}#msg{margin-top:14px;line-height:1.6;white-space:pre-wrap}#msg.ok{color:#9bebc0}#msg.err{color:#ffb3ae}
</style></head><body><main>
<h1>📱 手机上传源文件</h1>
<p class="muted">选择手机上的源文件。上传后文件只会暂存到接收端收件箱，请回到电视或电脑核对本批文件并确认导入。</p>
<label for="src">选择源文件（支持 .py / .zip / .json / .m3u / .m3u8 / .txt）</label>
<input id="src" type="file" accept=".py,.zip,.json,.m3u,.m3u8,.txt" multiple>
<div id="chosen" class="muted">还没有选择文件</div>
<button id="send" type="button">上传到收件箱</button><div id="msg" role="status"></div>
<script>
(function(){
  var ID = new URLSearchParams(location.search).get('id') || '';
  var $=function(x){return document.getElementById(x)};
  var file=$('src');
  function names(){ return Array.from(file.files||[]).map(function(f){return f.name+' ('+Math.ceil(f.size/1024)+' KB)'}).join('、') || '还没有选择文件'; }
  file.addEventListener('change', function(){ $('chosen').textContent=names(); });
  function readB64(f){ return new Promise(function(res,rej){ var fr=new FileReader(); fr.onload=function(){res(String(fr.result).split(',')[1]||'')}; fr.onerror=rej; fr.readAsDataURL(f); }); }
  $('send').onclick=async function(){
    var msg=$('msg'); msg.className=''; msg.textContent='正在读取并上传…';
    var fs=Array.from(file.files||[]);
    if(!fs.length){ msg.className='err'; msg.textContent='请选择源文件'; return; }
    if(fs.length>10){ msg.className='err'; msg.textContent='一次最多 10 个文件'; return; }
    try{
      $('send').disabled=true;
      var files=[]; for(var i=0;i<fs.length;i++){ files.push({name:fs[i].name,b64:await readB64(fs[i])}); }
      var r=await fetch('/import-upload',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:ID,files:files})});
      var j=await r.json(); if(!r.ok||!j.ok) throw new Error(j.error||('HTTP '+r.status));
      msg.className='ok'; msg.textContent='已暂存 '+j.count+' 个文件，尚未导入。请回到接收端预览并确认导入。';
    }catch(e){ $('send').disabled=false; msg.className='err'; msg.textContent='上传失败：'+e.message; }
  };
})();
</script></main></body></html>"""
        return self.send_text(html, "text/html; charset=utf-8")


    def do_GET(self):
        if urlparse(self.path).path == "/backup-webdav-pair":
            return self.webdav_pair_form(urlparse(self.path).query)
        if urlparse(self.path).path == "/import-pair":
            return self.import_pair_form(urlparse(self.path).query)
        if urlparse(self.path).path == "/import-upload":
            return self.import_upload_form(urlparse(self.path).query)
        path = urlparse(self.path).path
        # Published subscription configs are public by design (nginx used to serve these
        # files statically). They stay readable when ADMIN_PASSWORD is set; the view
        # filter and subscription policy gates still run for these endpoints.
        if not self.authed() and path.lstrip("/") not in PUB_FILES and path != "/arcane.json":
            return self.need_auth()
        try:
            if path == "/api/sub/test":
                d = _read_json(SUB_TEST_FILE, {}) or {}
                return self.send_json({"ts": d.get("ts"), "url": d.get("url") or "",
                                       "counts": d.get("counts") or {}, "results": d.get("results") or []})
            if path == "/api/conflux/results":
                return self.send_json(load_conflux())
            if path == "/api/conflux/deep":
                return self.send_json(load_conflux_deep())
            if path == "/api/conflux/catalogs":
                return self.send_json({"items": CONFLUX_CATALOGS})
            if path == "/api/catpaw/status":
                return self.send_json(catpaw_status())
            if path == "/api/dedupe/preview":
                with LOCK:
                    _cfg = load_cfg()
                _api = api_dup_preview(_cfg)
                return self.send_json({"ok": True, "apiGroups": len(_api), "api": _api, "dropCount": sum(len(g.get("drop") or []) for g in _api)})
            if path == "/api/config/validate":
                return self.send_json(config_validate())
            if path == "/api/multinode":
                d = load_multinode()
                return self.send_json({"job": dict(MULTI), "ts": d.get("ts"), "items": d.get("items") or {}})
            if path == "/api/sub/baseline":
                return self.send_json(_read_json(BASELINE_FILE, {}) or {})
            if path == "/api/jar/probe":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                return self.send_json(jar_probe(qs.get("url") or ""))
            if path.startswith("/py/") or path.startswith("/js/") or path.startswith("/catpaw/"):
                rel = path.lstrip("/")
                www_root = os.path.join(ROOT, "www")
                target = os.path.normpath(os.path.join(www_root, rel))
                if not target.startswith(www_root) or not os.path.isfile(target):
                    return self.send_json({"error": "not found"}, 404)
                ext = os.path.splitext(target)[1].lower()
                ctype = {".py": "text/plain; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                         ".json": "application/json; charset=utf-8"}.get(ext, "application/octet-stream")
                with open(target, "rb") as fh:
                    return self.send_text(fh.read(), ctype)
            if path.startswith("/assets/"):
                rel = path[len("/assets/"):]
                assets_root = os.path.join(ADMIN_DIR, "assets")
                target = os.path.normpath(os.path.join(assets_root, rel))
                if not target.startswith(assets_root) or not os.path.isfile(target):
                    return self.send_json({"error": "not found"}, 404)
                ext = os.path.splitext(target)[1].lower()
                ctype = {".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                         ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
                         ".png": "image/png", ".html": "text/html; charset=utf-8"}.get(ext, "application/octet-stream")
                with open(target, "rb") as fh:
                    data = fh.read()
                return self.send_text(data, ctype)
            if path == "/api/data-location":
                return self.send_json(data_location_view())
            if path == "/api/settings":
                return self.send_json(settings_view())
            if path == "/api/tasks":
                return self.send_json({"items": tasks_view(), "ts": int(time.time())})
            if path == "/api/cfg/pack":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                client = (qs.get("client") or "ok").strip()
                if client == "multi":
                    return self.send_json(pack_multi())
                mode = (qs.get("mode") or "published").strip()
                doc = pack_config(client, mode)
                if doc is None:
                    return self.send_json({"error": "未知客户端"}, 400)
                doc["_mode"] = mode
                return self.send_json(doc)
            if path == "/api/cfg/check":
                return self.send_json(pack_check())
            if path == "/api/js/batch":
                d = _read_json(JS_BATCH_FILE, {}) or {}
                return self.send_json({"ts": d.get("ts"), "counts": d.get("counts") or {},
                                       "results": d.get("results") or []})
            if path == "/api/js/summary":
                return self.send_json(js_summary())
            if path == "/api/js/results":
                d = _read_json(JS_TEST_FILE, {}) or {}
                return self.send_json({"ts": d.get("ts"), "results": d.get("results") or [],
                                       "sources": js_sources()})
            if path == "/api/health/summary":
                return self.send_json(health_summary())
            if path == "/api/health/trend":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                return self.send_json(api_health_trend(qs))
            if path == "/api/source-catalog":
                return self.send_json({"presets": source_catalog.PRESETS})
            if path == "/api/service/status":
                return self.api_service_status()
            if path == "/api/device-connections":
                return self.api_device_connections("list", {})
            if path == "/api/player-clients":
                return self.api_player_clients("scan", {})
            if path == "/api/sync/status":
                return self.send_json({"ok": True, **service_sync.public_status(ROOT)})
            if path == "/api/sync/backups":
                items = []
                try:
                    for name in os.listdir(BACKUPS):
                        full = service_sync.rollback_backup_path(BACKUPS, name)
                        if full: items.append({"name": name, "size": os.path.getsize(full), "mtime": int(os.path.getmtime(full))})
                except OSError:
                    pass
                items.sort(key=lambda x: x["mtime"], reverse=True)
                return self.send_json({"ok": True, "items": items[:12]})
            if path == "/api/sync/backup":
                qs = parse_qs(urlparse(self.path).query)
                name = (qs.get("name") or [""])[0]
                full = service_sync.rollback_backup_path(BACKUPS, name)
                if not full: return self.send_json({"error": "回滚备份不存在"}, 404)
                with open(full, "rb") as fh: data = fh.read()
                return self.send_file(data, name, "application/zip")
            if path == "/api/service/preferences":
                return self.send_json({"ok": True, **service_policy.service_settings()})
            if path == "/api/source-monitor":
                return self.api_source_monitor({})
            if path == "/api/emulator/ctl":
                qs2 = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                act = str(qs2.get("act") or "status")
                if act not in ("status", "start", "stop", "connect", "install", "landscape", "portrait", "arcane"):
                    return self.send_json({"error": "未知动作"}, 400)
                sub = ADB_AGENT + "/emulator/" + act
                apk = str(qs2.get("apk") or "").strip()
                if apk:
                    sub += "?apk=" + quote(apk, safe="")
                if act == "arcane":
                    _u = str(qs2.get("url") or "").strip()
                    if _u:
                        sub += "?url=" + quote(_u, safe="")
                    sub += ("&" if _u else "?") + "name=" + quote(str(qs2.get("name") or "TVBox-LAN"), safe="")
                try:
                    with urlopen(Request(sub,
                                         headers={"User-Agent": "tvbox-admin"}), timeout=620) as r:
                        return self.send_json(json.loads(r.read()))
                except Exception as e:
                    return self.send_json({"ok": False, "error": str(e)[:160]})
            if path == "/api/emulator/status":
                try:
                    tvcfg2 = load_settings().get("tv") or {}
                except Exception:
                    tvcfg2 = {}
                host2 = str(tvcfg2.get("host") or "")
                if not host2:
                    return self.send_json({"ok": False, "error": "还没有配置电视/模拟器地址"})
                if ":" not in host2:
                    host2 += ":5555"
                out = {"ok": False, "host": host2}
                try:
                    with urlopen(Request(ADB_AGENT + "/connect?host=" + quote(host2, safe=""),
                                         headers={"User-Agent": "tvbox-admin"}), timeout=40) as r:
                        out["connect"] = json.loads(r.read())
                except Exception as e:
                    out["connect_error"] = str(e)[:120]
                try:
                    with urlopen(Request(ADB_AGENT + "/devices",
                                         headers={"User-Agent": "tvbox-admin"}), timeout=20) as r:
                        devs = json.loads(r.read())
                    out["devices"] = devs.get("devices") or []
                    out["ok"] = any(d.get("state") == "device" for d in out["devices"])
                except Exception as e:
                    out["devices_error"] = str(e)[:120]
                return self.send_json(out)
            if path == "/api/check/quick":
                return self.send_json({"state": dict(QUICK), "summary": health_summary()})
            if path.lstrip("/") in PUB_FILES:
                # Android's in-process HTTP server has no nginx in front of www/, so serve the
                # published client configs here and make their ./py, ./js refs absolute.
                _name = path.lstrip("/")
                _p = os.path.join(WWW, _name)
                if not os.path.isfile(_p):
                    return self.send_json({"error": "not found"}, 404)
                with open(_p, "r", encoding="utf-8") as fh:
                    txt = fh.read()
                _sv = subscription_view_from_path(self.path)
                _spol = load_subscription_policy()
                try:
                    _sdoc = json.loads(txt)
                except Exception:
                    _sdoc = None
                if isinstance(_sdoc, dict) and isinstance(_sdoc.get("sites"), list):
                    if _sv == "green":
                        txt = json.dumps(apply_subscription_view_doc(_sdoc, _sv, _spol), ensure_ascii=False)
                    else:
                        _reason = subscription_block_reason(_spol, _name[:-5], _sv, _sdoc["sites"])
                        if _reason:
                            return self.send_text(subscription_block_message(_reason), "text/plain; charset=utf-8", 403)
                try:
                    _up = urlparse("//" + ((self.headers.get("Host") or "").strip() or "127.0.0.1:18090"))
                    _hn = _up.hostname or "127.0.0.1"
                    _port = _up.port or 18090
                    _base = "http://%s:%d/" % (("[%s]" % _hn) if ":" in _hn else _hn, _port)
                    txt = txt.replace('"./py/', '"' + _base + "py/").replace('"./js/', '"' + _base + "js/")
                    txt = rewrite_local_service_hosts(txt, self.headers.get("Host"))
                except Exception:
                    pass
                return self.send_text(txt, "application/json; charset=utf-8")
            if path == "/arcane.json":
                p = os.path.join(WWW, "ok.json")
                if not os.path.exists(p):
                    p = os.path.join(WWW, "tvbox.json")
                with open(p, "r", encoding="utf-8") as fh:
                    txt = fh.read()
                _sv = subscription_view_from_path(self.path)
                _spol = load_subscription_policy()
                try:
                    _sdoc = json.loads(txt)
                    if isinstance(_sdoc, dict) and isinstance(_sdoc.get("sites"), list):
                        if _sv == "green":
                            txt = json.dumps(apply_subscription_view_doc(_sdoc, _sv, _spol), ensure_ascii=False)
                        else:
                            _reason = subscription_block_reason(_spol, "arcane", _sv, _sdoc["sites"])
                            if _reason:
                                return self.send_text(subscription_block_message(_reason), "text/plain; charset=utf-8", 403)
                except Exception:
                    pass
                # 把 ./py/、./js/ 转成绝对地址：客户端（ArcaneTV/猫源 JSON 订阅/FongMi）不一定按配置地址解析相对路径
                try:
                    _up = urlparse("//" + ((self.headers.get("Host") or "").strip() or "127.0.0.1:18090"))
                    _hn = _up.hostname or "127.0.0.1"
                    _host = ("[%s]" % _hn) if ":" in _hn else _hn
                    _base = "http://%s:18090/" % _host
                    txt = txt.replace('"./py/', '"' + _base + "py/").replace('"./js/', '"' + _base + "js/")
                    txt = rewrite_local_service_hosts(txt, self.headers.get("Host"))
                except Exception:
                    pass
                return self.send_text(txt, "application/json; charset=utf-8")
            if path == "/api/records":
                from urllib.parse import parse_qs as _pq
                qs = _pq(urlparse(self.path).query)
                kind = (qs.get("kind") or [""])[0]
                try:
                    limit = int((qs.get("limit") or ["100"])[0])
                except Exception:
                    limit = 100
                items = records_list(kind, limit)
                return self.send_json({"items": items, "total": len(items)})
            if path == "/app" or path.startswith("/app/"):
                return self.send_text(self.app_html(), "text/html; charset=utf-8")
            if path in ("/", "/index.html"):
                return self.send_text(self.app_html(), "text/html; charset=utf-8")
            if path in ("/legacy", "/legacy/"):
                return self.redirect("/app")
            if path.strip("/") in ("dash", "shell", "stage", "library", "clients", "web", "sites", "play", "import",
                                    "dedupe", "live", "backup", "settings", "app2"):
                # 旧版已下线：全部重定向到新版工作台
                return self.redirect("/app")
            if path == "/qrcode.js":
                p = os.path.join(ADMIN_DIR, "qrcode.js")
                if not os.path.exists(p):
                    return self.send_json({"error": "qrcode.js 未安装"}, 404)
                with open(p, "rb") as fh:
                    return self.send_text(fh.read(), "application/javascript; charset=utf-8")
            if path == "/hls.js":
                p = os.path.join(ADMIN_DIR, "hls.min.js")
                if not os.path.exists(p):
                    return self.send_json({"error": "hls.js 未安装"}, 404)
                with open(p, "rb") as f:
                    return self.send_text(f.read(), "application/javascript; charset=utf-8")
            if path == "/api/diagnostics":
                try:
                    return self.send_json(diagnostics_report())
                except Exception:
                    return self.send_json({"schemaVersion": 1, "summary": {"status": "error", "counts": {"ok": 0, "warn": 0, "info": 0, "error": 1}},
                                           "checks": [{"id": "report", "title": "诊断报告", "status": "error", "detail": "诊断报告生成失败"}],
                                           "text": "TVBox-LAN 诊断摘要\n诊断报告生成失败\n"})
            if path == "/api/js/diagnostics":
                return self.send_json(js_diagnostics())
            if path == "/api/runtime":
                runtime = update_runtime()
                runtime["capabilities"] = detection_capabilities(runtime)
                runtime["tvMode"] = os.environ.get("TVBOX_ANDROID_TV") == "1"
                return self.send_json(runtime)
            if path == "/api/update/check":
                _qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                return self.send_json(gh_update_check((_qs.get("asset") or "").strip() or None, _qs.get("force") == "1"))
            if path == "/api/update/download":
                return self.api_update_download(urlparse(self.path).query)
            if path == "/api/update/notice":
                ensure_update_notice_async()
                return self.send_json(update_notice_view())
            if path == "/api/update/backups":
                return self.send_json({"ok": True, "backups": list_update_backups()})
            if path == "/api/update/backup/download":
                return self.api_update_backup_download(urlparse(self.path).query)
            if path == "/api/backup/zip":
                return self.api_backup_zip_download(urlparse(self.path).query)
            if path == "/api/backup/groups":
                return self.send_json({"ok": True, "groups": [{"id": g, "name": portable_backup.GROUP_SPECS[g]["name"], "desc": portable_backup.GROUP_SPECS[g]["desc"]} for g in portable_backup.ALL_GROUPS_WITH_SECRETS], "core": portable_backup.ALL_GROUPS})
            if path == "/api/backup/webdav":
                c = _read_json(WEBDAV_FILE, {}) or {}
                return self.send_json({"ok": True, "config": {"url": c.get("url") or "", "username": c.get("username") or "", "password": c.get("password") or "", "dir": c.get("dir") or ""}})
            if path == "/api/state":
                with LOCK:
                    cfg = load_cfg()
                    base = self.client_base()
                    disabled = load_disabled()
                    with LIVE_LOCK:
                        live = {
                            "running": LIVE_STATE["running"],
                            "done": LIVE_STATE["done"],
                            "total": LIVE_STATE["total"],
                            "finished": LIVE_STATE["finished"],
                            "results": dict(LIVE_STATE["results"]),
                        }
                    split = load_split()
                    return self.send_json({
                        "stats": stats(cfg),
                        "sites": [site_view(s, split=split) for s in cfg["sites"]],
                        "split": {"ts": split.get("ts"), "source": split.get("source"),
                                  "count": len(split.get("domains") or {})},
                        "proxy": load_proxy(),
                        "webSources": load_web(),
                        "stage": stage_counts(cfg),
                        "l5": dict(load_l5(), count=len(load_l5().get("items") or {})),
                        "publish": dict(load_publish(), published=len(published_cfg(cfg)["sites"])),
                        "disabledSites": [dict(site_view(v), disabled=True) for v in disabled.values()],
                        "lives": cfg.get("lives") or [],
                        "upstream": UPSTREAM,
                        "base": base,
                        "configUrl": base + "/tvbox.json",
                        "shortUrl": base + "/",
                        "player": self.player_base(),
                        "shells": self.shell_rows(),
                        "liveness": live,
                        "auth": bool(PASSWORD),
                    })
            if path.startswith("/api/cfg/"):
                return self.api_cfg(path[len("/api/cfg/"):])
            if path == "/api/matrix":
                return self.send_json({"shells": self.shell_rows()})
            if path == "/api/split":
                split = load_split()
                return self.send_json({"ts": split.get("ts"), "source": split.get("source"),
                                       "count": len(split.get("domains") or {}),
                                       "domains": split.get("domains") or {}})
            if path == "/api/proxy":
                return self.send_json(load_proxy())
            if path == "/api/about":
                try:
                    return self.send_json(about_info(self))
                except Exception as e:
                    return self.send_json({"error": str(e)[:120]}, 500)
            if path == "/api/websrc":
                return self.send_json({"items": load_web()})
            if path == "/api/tvverify":
                with TVVERIFY_LOCK:
                    job = dict(TVVERIFY)
                return self.send_json({"job": job, "items": load_tvverify().get("items") or {}})
            if path == "/api/netprobe":
                return self.send_json(load_netprobe())
            if path == "/api/adb":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                act = qs.get("action") or "devices"
                host = qs.get("host") or ""
                sub = {"devices": "/devices", "connect": "/connect", "disconnect": "/disconnect",
                       "shell": "/shell", "logcat": "/logcat", "screencap": "/screencap",
                       "install": "/install", "launch": "/launch", "key": "/key",
                       "l5": "/l5"}.get(act, "/devices")
                url = ADB_AGENT + sub + "?host=" + quote(host, safe="")
                for k in ("cmd", "lines", "pkg", "code"):
                    if qs.get(k):
                        url += "&" + k + "=" + quote(qs[k], safe="")
                try:
                    with urlopen(Request(url, headers={"User-Agent": "tvbox-admin"}), timeout=120) as r:
                        data = json.loads(r.read())
                except Exception as e:
                    return self.send_json({"ok": False, "error": "adb agent 不可用: %s" % str(e)[:100]}, 502)
                if act == "screencap" and data.get("ok") and data.get("png"):
                    png = base64.b64decode(data["png"])
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(png)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return self.wfile.write(png)
                return self.send_json(data)
            if path == "/api/logs":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                items = audit_read(qs.get("limit", 200), qs.get("q", ""), qs.get("kind", ""))
                return self.send_json({"items": items, "total": len(items)})
            if path == "/api/logs/stream":
                return audit_tail_stream(self)
            if path == "/api/events":
                return self.stream_events()
            if path == "/api/governance":
                return self.send_json(governance_stats())
            if path == "/api/library":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                return self.send_json(api_library(qs))
            if path == "/api/bundles/list.json":
                items = list((load_bundles().get("items") or {}).values())
                return self.send_json({"generated": int(time.time()),
                                       "bundles": [{"name": b.get("name"), "url": mask_url(b.get("url")),
                                                    "js_url": mask_url(b.get("js_url")), "md5": b.get("md5"),
                                                    "size": b.get("size")} for b in items]})
            if path == "/api/bundles":
                _items = []
                for b in list((load_bundles().get("items") or {}).values()):
                    b = dict(b)
                    raw_url = str(b.get("url") or "")
                    b["auth"] = "@" in raw_url
                    b["url_masked"] = mask_url(raw_url)
                    b["js_url_masked"] = mask_url(b.get("js_url"))
                    _items.append(b)
                return self.send_json({"items": _items,
                                       "total": len(load_bundles().get("items") or {})})
            if path == "/api/views":
                vs = load_views().get("items") or {}
                return self.send_json({"builtin": builtin_views(), "custom": list(vs.values())})
            if path == "/api/health":
                h = load_health().get("items") or {}
                out = {}
                for k, it in h.items():
                    ok = int(it.get("ok") or 0)
                    bad = int(it.get("fail") or 0)
                    hres = health_score.evaluate(it)
                    out[k] = {"ok": ok, "fail": bad,
                              "rate": (round(ok * 100.0 / (ok + bad)) if (ok + bad) else None),
                              "last_ok": it.get("last_ok"), "last_fail": it.get("last_fail"),
                              "healthScore": hres["score"], "healthStatus": hres["status"],
                              "healthBreakdown": hres["breakdown"],
                              "dims": (it.get("dims") if isinstance(it.get("dims"), dict) else {})}
                return self.send_json({"items": out})
            if path == "/api/cms/scan":
                return self.send_json(cms_scan(body.get("keys") if isinstance(body.get("keys"), list) else None))
            if path == "/api/engine/scan":
                with ENGSCAN_LOCK:
                    job = dict(ENGSCAN)
                d = load_engine_raw()
                rs = d.get("results") or []
                return self.send_json({"job": job,
                                       "summary": {"total": len(rs),
                                                   "engine_ok": sum(1 for x in rs if x.get("engine_ok")),
                                                   "media_ok": sum(1 for x in rs if x.get("media_ok"))},
                                       "updated": d.get("ts")})
            if path == "/api/engine":
                return self.send_json(load_engine())
            if path == "/api/deepscan":
                d = load_deep()
                eng = load_engine().get("items") or {}
                items = d.get("items") or {}
                nm = name_map()
                for k, v in items.items():
                    if not v.get("name"):
                        v["name"] = nm.get(k) or ""
                    e = eng.get(k)
                    if e:
                        v["engine_ok"] = e["engine_ok"]
                        v["engine_media_ok"] = e.get("media_ok")
                        v["engine_direct"] = e["direct"]
                with DEEP_LOCK:
                    job = dict(DEEP)
                return self.send_json({"job": job, "summary": d.get("summary") or {},
                                       "items": items, "updated": d.get("updated"),
                                       "engine": {"total": len(eng), "ok": sum(1 for x in eng.values() if x.get("engine_ok"))}})
            if path == "/api/versions":
                return self.send_json({"current": current_version(), "items": list_versions(20)})
            if path == "/api/rollout":
                ro = load_rollout()
                samples = read_samples()
                with LOCK:
                    cfg = load_cfg()
                items = []
                for x in cfg["sites"]:
                    st = (x.get("stage") or "")
                    if st in ("candidate", "promoted"):
                        items.append({"key": x.get("key"), "name": x.get("name"), "stage": st,
                                      "auto": bool(x.get("auto")),
                                      "streak": streak_of(x.get("key"), ro["days"], ro["per_day"], samples)})
                return self.send_json({"config": ro, "items": items,
                                       "samples": len(samples)})
            if path == "/api/crawls":
                return self.send_json({"items": crawl_view(), "job": dict(CRAWL_JOB)})
            if path == "/api/retry":
                return self.send_json({"items": retry_view(), "total": len(retry_view())})
            if path == "/api/checkers":
                return self.send_json({"items": [
                    {"id": "engine", "name": "引擎检测", "desc": "走 KO 引擎跑首页/详情/播放，产出直链"},
                    {"id": "cms", "name": "CMS 检测", "desc": "直接验证苹果CMS ac=list/detail 与播放地址"},
                    {"id": "deep", "name": "深度扫描", "desc": "多线路/多集/双策略拉流"},
                ]})
            if path == "/api/extensions":
                items = list((load_extensions().get("items") or {}).values())
                return self.send_json({"items": items, "total": len(items)})
            if path == "/api/publish":
                st = load_publish()
                try:
                    with open(os.path.join(WWW, "tvbox.json"), "r", encoding="utf-8") as fh:
                        pub_n = len((json.load(fh) or {}).get("sites") or [])
                except Exception:
                    pub_n = 0
                with LOCK:
                    total_n = len(load_cfg().get("sites") or [])
                return self.send_json({"publish": st, "published": pub_n, "total": total_n})
            if path == "/api/creds":
                items = []
                try:
                    creds = load_creds()
                    with LOCK:
                        names = {x.get("key"): x.get("name") for x in load_cfg().get("sites") or []}
                    for k, v in creds.items():
                        items.append({"key": k, "name": names.get(k) or k,
                                      "has_cookie": bool((v or {}).get("cookie")),
                                      "updated": (v or {}).get("ts") or 0})
                except Exception:
                    items = []
                return self.send_json({"items": items})
            if path == "/api/subscription-policy":
                return self.send_json(subscription_policy_public())
            if path == "/api/guide":
                return self.send_json(guide_info(self))
            if path == "/api/github/sync":
                return self.send_json(gh_sync_status())
            if path == "/api/star":
                return self.send_json(gh_public())
            if path == "/api/stage":
                d = load_stage()
                _nm = name_map()
                _tv = load_tvverify().get("items") or {}
                for _k, _v in (d.get("items") or {}).items():
                    if isinstance(_v, dict) and not _v.get("name"):
                        _v["name"] = _nm.get(_k) or ""
                    if _k in _tv:
                        _v["tv"] = _tv[_k]
                with STAGE_LOCK:
                    job = dict(STAGE)
                return self.send_json({"items": d.get("items") or {}, "updated": d.get("updated"),
                                       "job": job,
                                       "counts": stage_counts(load_cfg())})
            if path == "/api/l5":
                return self.send_json(load_l5())
            if path == "/api/parsecheck":
                return self.send_json(load_parsecheck())
            if path == "/api/browser/status":
                status = browser_probe_status()
                if status.get("canSelftest") and not PASSWORD:
                    status["canSelftest"] = self.device_connection_allowed() and not any(
                        h in self.headers for h in ("Forwarded", "X-Forwarded-For", "X-Real-IP", "X-Forwarded-Proto"))
                return self.send_json(dict(status, ok=True))
            if path == "/api/checkcfg":
                return self.api_checkcfg()
            if path == "/api/qrlogin/qr":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                try:
                    with urlopen(LOGIN_INTERNAL + "/qr?key=" + quote(qs.get("key") or "", safe=""), timeout=8) as r:
                        data = r.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return self.wfile.write(data)
                except Exception:
                    return self.send_json({"error": "no qr"}, 404)
            if path == "/api/qrlogin/status":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                return self.send_json(self.bili_status(qs.get("key") or ""))
            if path == "/api/creds":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                c = load_creds().get(qs.get("key") or "") or {}
                return self.send_json({"key": qs.get("key") or "", "cookie": c.get("cookie") or "",
                                       "ua": c.get("ua") or "", "has": bool(c.get("cookie"))})
            if path == "/api/publish":
                return self.send_json(dict(load_publish(), published=len(published_cfg(load_cfg())["sites"]),
                                           total=len(load_cfg()["sites"])))
            if path == "/api/export":
                return self.api_export(urlparse(self.path).query)
            if path == "/api/backups":
                with LOCK:
                    items = []
                    for f in sorted(os.listdir(BACKUPS), reverse=True):
                        p = os.path.join(BACKUPS, f)
                        if f.endswith(".json"):
                            items.append({"name": f, "size": os.path.getsize(p),
                                          "time": datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M:%S")})
                    return self.send_json({"backups": items})
            if path == "/api/health":
                return self.send_json({"ok": True, "ts": now()})
            if path == "/api/liveness":
                with LIVE_LOCK:
                    return self.send_json({
                        "running": LIVE_STATE["running"],
                        "done": LIVE_STATE["done"],
                        "total": LIVE_STATE["total"],
                        "started": LIVE_STATE["started"],
                        "finished": LIVE_STATE["finished"],
                        "results": dict(LIVE_STATE["results"]),
                    })
            return self.send_json({"error": "not found"}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)

    # ---- POST
    def do_POST(self):
        _ppath = urlparse(self.path).path
        if _ppath == "/api/browser/lan-selftest":
            # No admin session is shared. This endpoint accepts only a one-shot
            # offline fixture grant and has no ability to inspect or edit sources.
            self.close_connection = True
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if (self.path != _ppath or self.headers.get_content_type() != "application/json"
                        or not 0 < length <= 128 or self.headers.get("Origin") is not None
                        or self.headers.get("Transfer-Encoding")):
                    raise ValueError()
                payload = self.body_json()
                result = LAN_OFFER.redeem(payload, lambda: lan_capability.run_local_fixture(BROWSER_PROBE, BROWSER_PROBE_TOKEN))
            except lan_capability.FixtureFailed:
                return self.send_json({"ok": False, "error": "离线自检未通过。"}, 503)
            except ValueError:
                return self.send_json({"ok": False, "error": "授权无效、已失效或自检未完成。"}, 403)
            return self.send_json(result)
        if _ppath == "/backup-webdav-pair":
            try:
                _pbody = self.body_json()
            except Exception:
                return self.send_json({"ok": False, "error": "请求体解析失败"}, 400)
            return self.webdav_pair_submit(_pbody)
        if _ppath == "/import-pair":
            try:
                _pbody = self.body_json()
            except Exception:
                return self.send_json({"ok": False, "error": "请求体解析失败"}, 400)
            return self.import_pair_submit(_pbody)
        if _ppath == "/import-upload":
            try:
                _pbody = self.body_json()
            except Exception:
                return self.send_json({"ok": False, "error": "请求体解析失败"}, 400)
            return self.import_upload_submit(_pbody)
        if not self.authed():
            return self.need_auth()
        path = urlparse(self.path).path
        try:
            body = self.body_json()
        except Exception as e:
            return self.send_json({"error": f"请求体解析失败: {e}"}, 400)
        # 数据目录迁移/切换期间拒绝其它写请求（先读完请求体，避免 keep-alive 流错位）
        if DATA_SWITCHED and path != "/api/data-location":
            return self.send_json({"ok": False, "error": "数据目录已切换，服务正在重启，请稍候…", "restarting": True}, 503)
        if DATA_MIGRATION.get("state") == "running" and path != "/api/data-location":
            return self.send_json({"ok": False, "error": "数据正在迁移，请稍候完成后再操作…", "migrating": True}, 503)

        try:
            if path == "/api/data-location":
                code, payload = api_data_location_start(body)
                return self.send_json(payload, code)
            if path == "/api/data-location/browse":
                code, payload = api_data_location_browse(body)
                return self.send_json(payload, code)
            if path == "/api/subscription-policy":
                return api_subscription_policy(self, body)
            if path == "/api/import":
                return self.api_import(body)
            if path == "/api/browser/selftest":
                if not lan_capability.offer_request(self.headers, self.client_address[0], bool(PASSWORD)):
                    return self.send_json({"ok": False, "error": "仅允许本机或已验证的私网管理台运行自检。"}, 403)
                if body != {"confirm": True} or body.get("confirm") is not True:
                    return self.send_json({"ok": False, "error": "仅允许明确确认的内置离线自检。"}, 400)
                try:
                    result = lan_capability.run_local_fixture(BROWSER_PROBE, BROWSER_PROBE_TOKEN)
                except ValueError as exc:
                    return self.send_json({"ok": False, "error": str(exc)}, 503)
                return self.send_json(result)
            if path == "/api/browser/lan-offer":
                if not lan_capability.offer_request(self.headers, self.client_address[0], bool(PASSWORD)):
                    return self.send_json({"ok": False, "error": "请在本机或已设置管理密码的私网工作台操作。"}, 403)
                try:
                    ready = lan_capability.supports_local_fixture(BROWSER_PROBE, BROWSER_PROBE_TOKEN)
                    return self.send_json(LAN_OFFER.manage(body, ready))
                except ValueError as exc:
                    return self.send_json({"ok": False, "error": str(exc)}, 400)
            if path == "/api/browser/lan-capability":
                if not lan_capability.local_request(self.headers, self.client_address[0]):
                    return self.send_json({"ok": False, "error": "只允许本机工作台管理协同授权。"}, 403)
                try:
                    if isinstance(body, dict) and body.get("action") == "selftest":
                        return self.send_json(lan_capability.request_fixture(body))
                    return self.send_json(LAN_CAPABILITY.apply(body))
                except ValueError as exc:
                    return self.send_json({"ok": False, "error": str(exc)}, 400)
            if path == "/api/import-pair":
                return self.api_import_pair(body)
            if path == "/api/split":
                return self.api_split(body)
            if path == "/api/proxy":
                return self.api_proxy(body)
            if path == "/api/publish":
                return self.api_publish(body)
            if path == "/api/creds":
                return self.api_creds(body)
            if path == "/api/qrlogin":
                return self.api_qrlogin(body)
            if path == "/api/qr":
                return self.api_qr(body)
            if path == "/api/websrc":
                return api_websrc(self, body)
            if path == "/api/versions":
                act = str(body.get("action") or "")
                if act == "rollback":
                    try:
                        files = rollback_version(body.get("id"))
                    except Exception as e:
                        return self.send_json({"ok": False, "error": str(e)}, 400)
                    audit("rollback", str(body.get("id")))
                    return self.send_json({"ok": True, "restored": files, "current": current_version()})
                return self.send_json({"error": "未知动作"}, 400)
            if path == "/api/rollout":
                cur = load_rollout()
                if "auto" in body:
                    cur["auto"] = bool(body.get("auto"))
                for k in ("days", "per_day", "interval", "min_gap", "jitter"):
                    if body.get(k):
                        cur[k] = max(1, int(body.get(k)))
                cur["min_samples"] = cur["days"] * cur["per_day"]
                save_rollout(cur)
                audit("rollout", "auto=%s days=%s perDay=%s" % (cur["auto"], cur["days"], cur["per_day"]))
                return self.send_json({"ok": True, "config": cur})
            if path == "/api/deepscan":
                if not runtime_checks.ready(PLAYER_INTERNAL, "tvbox-player"):
                    return self.send_json({"error": "试播服务未就绪，未运行深度复核"}, 503)
                keys = body.get("keys")
                keys = [str(k) for k in keys] if isinstance(keys, list) else None
                started = start_deepscan(keys, force=bool(body.get("force")))
                if started == "cooldown":
                    return self.send_json({"ok": False,
                                           "error": "10 分钟内刚扫过，避免限流；确需重扫请带 force=true"}, 429)
                with DEEP_LOCK:
                    total = DEEP["total"]
                return self.send_json({"ok": True, "started": started, "total": total})
            if path == "/api/monitor":
                n, changed = monitor_once()
                return self.send_json({"ok": True, "checked": n, "changed": bool(changed)})
            if path == "/api/github/sync":
                act = str(body.get("action") or "status")
                if act == "push":
                    return self.send_json(gh_sync_push(str(body.get("message") or "")))
                return self.send_json(gh_sync_status())
            if path == "/api/star":
                return api_star(self, body)
            if path == "/api/stage":
                return api_stage(self, body)
            if path == "/api/l5":
                return api_l5(self, body)
            if path == "/api/health/trend/snapshot":
                return self.send_json(api_health_trend_snapshot())
            if path == "/api/parsecheck":
                return api_parsecheck(self, body)
            if path == "/api/browser/sniff":
                return api_browser_sniff(self, body)
            if path == "/api/source-monitor":
                return self.api_source_monitor(body)
            if path == "/api/source-monitor/rollback":
                return self.api_source_monitor_rollback(body)
            if path == "/api/source-pack":
                return self.api_source_pack(body)
            if path == "/api/import-preset":
                return self.api_import_preset(body)
            if path == "/api/import-url":
                return self.api_import_url(body)
            if path == "/api/import-inbox":
                return self.api_import_inbox(body)
            if path == "/api/dedupe/merge":
                return self.api_dedupe_merge(body)
            if path == "/api/dedupe":
                return self.api_dedupe(body)
            if path == "/api/sites":
                return self.api_sites(body)
            if path == "/api/live-check":
                url = str(body.get("url") or "").strip()
                if not url.startswith("http"):
                    return self.send_json({"ok": False, "error": "地址必须是 http(s)"}, 400)
                t0 = time.time()
                try:
                    r = _fetch_head(url, {}, timeout=15)
                    ct = (r.get("ct") or "")[:60]
                    body_txt = (r.get("body") or b"")[:400].decode("utf-8", "replace")
                    return self.send_json({"ok": True, "status": r.get("status") or 0,
                                           "ms": int((time.time() - t0) * 1000), "ct": ct,
                                           "head": body_txt[:200]})
                except Exception as e:
                    return self.send_json({"ok": False, "ms": int((time.time() - t0) * 1000),
                                           "error": str(e)[:120]})
            if path == "/api/lives":
                return self.api_lives(body)
            if path == "/api/update/backup":
                res = create_update_backup(str(body.get("next") or body.get("latest") or "").strip(),
                                           force=bool(body.get("force")))
                return self.send_json(res, 200 if res.get("ok") else 400)
            if path == "/api/backup":
                with LOCK:
                    name = backup_cfg("manual")
                    audit("backup", name)
                    return self.send_json({"ok": True, "name": name})
            if path == "/api/restore":
                return self.api_restore(body)
            if path == "/api/backup/zip/inspect":
                return self.api_backup_zip_inspect(body)
            if path == "/api/backup/zip/restore":
                return self.api_backup_zip_restore(body)
            if path == "/api/backup/webdav":
                return self.api_backup_webdav(body)
            if path == "/api/backup/webdav/pair":
                return self.api_backup_webdav_pair(body)
            if path == "/api/check":
                with LOCK:
                    cfg = load_cfg()
                t0 = time.time()
                checks = http_check_all(cfg)
                return self.send_json({"checks": checks, "ms": int((time.time() - t0) * 1000)})
            if path == "/api/orphans":
                return self.api_orphans(body)
            if path == "/api/liveness/start":
                started, total = start_liveness()
                return self.send_json({"started": started, "total": total})
            if path == "/api/sites/bulk":
                return self.api_bulk(body)
            if path == "/api/prune":
                keys = body.get("keys")
                with LOCK:
                    cfg = load_cfg()
                    eng = load_engine().get("items") or {}
                    tv = load_tvverify().get("items") or {}
                    deep = load_deep().get("items") or {}
                if not isinstance(keys, list) or not keys:
                    dead = []
                    for x in cfg["sites"]:
                        k = x.get("key")
                        if is_pan_source(x.get("name")):
                            continue
                        e = eng.get(k) or {}
                        t = tv.get(k) or {}
                        d = deep.get(k) or {}
                        if (e.get("media_ok") or (t.get("verdict") == "ok")
                                or d.get("server_ok") or d.get("seg_ok") or d.get("direct_ok")):
                            continue
                        if int(x.get("engine_fails") or 0) < 2 and not e:
                            continue
                        dead.append({"key": k, "name": x.get("name")})
                    keys = [d["key"] for d in dead]
                else:
                    dead = [{"key": k, "name": ""} for k in keys]
                if not keys:
                    return self.send_json({"ok": True, "deleted": 0, "items": []})
                if not body.get("confirm"):
                    return self.send_json({"ok": True, "preview": True, "count": len(keys),
                                           "items": dead[:50]})
                before = len(cfg["sites"])
                deadset = set(keys)
                cfg["sites"] = [x for x in cfg["sites"] if x.get("key") not in deadset]
                save_cfg(cfg, "prune-dead")
                for path, field in ((os.path.join(ROOT, "data", "deepscan.json"), "items"),
                                    (ENGINE_FILE, "results"),
                                    (os.path.join(ROOT, "data", "l5.json"), "items")):
                    try:
                        d = _read_json(path, {}) or {}
                        if field == "results":
                            d["results"] = [x for x in (d.get("results") or []) if x.get("key") not in deadset]
                        else:
                            for k in list((d.get(field) or {}).keys()):
                                if k in deadset:
                                    (d.get(field) or {}).pop(k, None)
                        atomic_write(path, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
                    except Exception:
                        pass
                audit("prune", "删除 %d 个彻底失效源" % (before - len(cfg["sites"])))
                return self.send_json({"ok": True, "deleted": before - len(cfg["sites"]), "items": dead})
            if path == "/api/engine/scan/stop":
                with ENGSCAN_LOCK:
                    ENGSCAN["stop"] = True
                return self.send_json({"ok": True})
            if path == "/api/catpaw/build":
                return self.send_json(catpaw_build())
            if path == "/api/multinode/test":
                return self.send_json(multinode_probe_url(str(body.get("url") or ""), str(body.get("method") or "GET")))
            if path == "/api/multinode/one":
                return self.send_json(multinode_probe_key(str(body.get("key") or "")))
            if path == "/api/multinode/scan":
                return self.send_json(multinode_scan(body.get("keys") if isinstance(body.get("keys"), list) else None))
            if path == "/api/cms/scan":
                return self.send_json(cms_scan(body.get("keys") if isinstance(body.get("keys"), list) else None))
            if path == "/api/engine/scan":
                keys = body.get("keys")
                if not isinstance(keys, list):
                    keys = None
                started = start_engine_scan(keys)
                with ENGSCAN_LOCK:
                    total = ENGSCAN["total"]
                return self.send_json({"ok": True, "started": started, "total": total})
            if path == "/api/tvverify/judge":
                key = str(body.get("key") or "").strip()
                host = str(body.get("host") or "192.168.100.158")
                host = host if ":" in host else host + ":5555"
                try:
                    url = ADB_AGENT + "/judge?host=" + quote(host, safe="")
                    if key:
                        url += "&key=" + quote(key, safe="")
                    with urlopen(Request(url, headers={"User-Agent": "tvbox-admin"}), timeout=160) as r:
                        data = json.loads(r.read())
                except Exception as e:
                    return self.send_json({"ok": False, "error": "判定失败: %s" % str(e)[:100]}, 502)
                res = data.get("result") or {}
                site_name = str(res.get("site") or "").strip()
                if not key:
                    with LOCK:
                        cfg = load_cfg()
                    hit = None
                    for x in cfg["sites"]:
                        n = str(x.get("name") or "")
                        if site_name and (n == site_name or n in site_name or site_name in n):
                            hit = x.get("key")
                            break
                    key = hit or ("auto:" + (site_name or "unknown"))
                    res["site"] = site_name
                item = apply_tv_verdict(key, res, host)
                return self.send_json({"ok": True, "item": item, "matched": key})
            if path == "/api/tvverify/site":
                host = str(body.get("host") or "192.168.100.158")
                host = host if ":" in host else host + ":5555"
                try:
                    with urlopen(Request(ADB_AGENT + "/site?host=" + quote(host, safe=""),
                                         headers={"User-Agent": "tvbox-admin"}), timeout=80) as r:
                        return self.send_json(json.loads(r.read()))
                except Exception as e:
                    return self.send_json({"ok": False, "error": str(e)[:100]}, 502)
            if path == "/api/tvverify":
                if update_runtime()["kind"] == "android" or not runtime_checks.ready(ADB_AGENT, "tvbox-adb"):
                    return self.send_json({"error": "外部电视控制服务未就绪"}, 503)
                host = str(body.get("host") or "192.168.100.158")
                keys = body.get("keys")
                if not isinstance(keys, list):
                    keys = [str(k) for k in (keys or [])]
                if not keys:
                    eng = load_engine().get("items") or {}
                    keys = [k for k, v in eng.items() if (v or {}).get("media_ok")]
                started = start_tvverify(host if ":" in host else host + ":5555", keys)
                return self.send_json({"ok": True, "started": started, "total": len(keys)})
            if path == "/api/netprobe":
                cur = load_netprobe()
                if body.get("mode"):
                    cur["mode"] = str(body["mode"])
                if "proxy" in body:
                    cur["proxy"] = str(body.get("proxy") or "")
                if "auth" in body:
                    cur["auth"] = bool(body.get("auth"))
                if "user" in body:
                    cur["user"] = str(body.get("user") or "")
                if "pass" in body:
                    cur["pass"] = str(body.get("pass") or "")
                if str(body.get("action")) == "check":
                    direct = _egress_ip("")
                    proxy = _egress_ip(net_proxy_url(cur)) if cur.get("proxy") else ""
                    cur["last"] = {"ts": int(time.time()), "direct": direct, "proxy": proxy,
                                   "same": bool(direct and proxy and direct == proxy)}
                save_netprobe(cur)
                return self.send_json({"ok": True, "config": cur})
            if path == "/api/views":
                act = str(body.get("action") or "create")
                d = load_views()
                items = d.get("items") or {}
                if act == "create":
                    name = str(body.get("name") or "").strip() or "自定义接口"
                    keys = [str(k) for k in (body.get("keys") or [])]
                    vid = "v_%d" % int(time.time())
                    items[vid] = {"id": vid, "name": name, "keys": keys,
                                  "created": int(time.time()), "base": str(body.get("base") or "ok")}
                    d["items"] = items
                    save_views(d)
                    return self.send_json({"ok": True, "id": vid, "item": items[vid]})
                if act == "rename":
                    vid = str(body.get("id") or "")
                    if vid not in items:
                        return self.send_json({"error": "不存在"}, 404)
                    items[vid]["name"] = str(body.get("name") or items[vid]["name"])
                    d["items"] = items
                    save_views(d)
                    return self.send_json({"ok": True, "item": items[vid]})
                if act == "delete":
                    vid = str(body.get("id") or "")
                    items.pop(vid, None)
                    d["items"] = items
                    save_views(d)
                    return self.send_json({"ok": True})
                return self.send_json({"error": "未知动作"}, 400)
            if path == "/api/cms-scan":
                keys = body.get("keys")
                if not isinstance(keys, list):
                    keys = None
                started = start_cms_scan(keys)
                return self.send_json({"ok": True, "started": started})
            if path == "/api/import-cms":
                return self.api_import_cms(body)
            if path == "/api/bundles":
                act = str(body.get("action") or "add")
                d = load_bundles()
                items = d.get("items") or {}
                if act == "add":
                    url = str(body.get("url") or "").strip()
                    if not url.startswith("http"):
                        return self.send_json({"error": "地址必须是 http(s)"}, 400)
                    bid = "b_%d" % int(time.time())
                    name = str(body.get("name") or "").strip() or url.rsplit("/", 1)[-1][:40]
                    res = bundle_harvest(bid, name, url)
                    if res.get("error"):
                        return self.send_json(res, 400)
                    items[bid] = res
                    d["items"] = items
                    save_bundles(d)
                    audit("bundle-add", name)
                    return self.send_json({"ok": True, "item": res})
                if act == "refresh":
                    bid = str(body.get("id") or "")
                    old = items.get(bid)
                    if not old:
                        return self.send_json({"error": "不存在"}, 404)
                    res = bundle_harvest(bid, old.get("name") or bid, old.get("url") or "")
                    if res.get("error"):
                        return self.send_json(res, 400)
                    items[bid] = res
                    d["items"] = items
                    save_bundles(d)
                    return self.send_json({"ok": True, "item": res})
                if act == "delete":
                    items.pop(str(body.get("id") or ""), None)
                    d["items"] = items
                    save_bundles(d)
                    return self.send_json({"ok": True})
                if act == "import_js":
                    bid = str(body.get("id") or "")
                    it = items.get(bid) or {}
                    raw_js = [u for u in (it.get("js") or []) if isinstance(u, str)]
                    js = [u for u in raw_js if js_looks_spider(u)][:40]
                    if not js:
                        return self.send_json({"error": "包里没有疑似爬虫 JS（只找到页面脚本）"}, 400)
                    return self.api_import_js({"urls": js})
                if act == "import_cms":
                    bid = str(body.get("id") or "")
                    it = items.get(bid) or {}
                    cms = it.get("cms") or []
                    if not cms:
                        return self.send_json({"error": "这个包里没有可导入的 CMS 接口"}, 400)
                    payload = {"items": [{"name": (it.get("name") or "bundle") + " #" + str(i + 1),
                                          "url": u, "type": 1} for i, u in enumerate(cms)]}
                    payload["scan"] = True
                    return self.api_import_cms(payload)
                return self.send_json({"error": "未知动作"}, 400)
            if path == "/api/tasks":
                act = str(body.get("action") or "")
                if act == "toggle":
                    tid = str(body.get("id") or "")
                    if tid not in ("engine", "monitor", "crawl", "jscheck"):
                        return self.send_json({"error": "未知任务"}, 400)
                    d = load_tasks()
                    d[tid]["enabled"] = bool(body.get("enabled"))
                    save_tasks(d)
                    audit("task-toggle", "%s=%s" % (tid, d[tid]["enabled"]))
                    return self.send_json({"ok": True, "items": tasks_view()})
                if act == "run":
                    tid = str(body.get("id") or "")
                    if tid == "engine":
                        def _run_direct():
                            try:
                                cms_scan()
                            except Exception:
                                pass
                            try:
                                conflux_scan()
                            except Exception:
                                pass
                        threading.Thread(target=_run_direct, daemon=True).start()
                        return self.send_json({"ok": True, "started": True})
                    if tid == "jscheck":
                        def _run_js():
                            try:
                                js_scan(promote=True, deep=True, demote_bad=True)
                            except Exception:
                                pass
                        threading.Thread(target=_run_js, daemon=True).start()
                        return self.send_json({"ok": True, "started": True})
                    if tid == "crawl":
                        r = run_crawls(scan=True)
                        return self.send_json({"ok": bool(r.get("started")), "started": bool(r.get("started")),
                                               "total": r.get("total"), "error": r.get("error") or ""})
                    if tid == "monitor":
                        threading.Thread(target=monitor_once, daemon=True).start()
                        return self.send_json({"ok": True, "started": True})
                    return self.send_json({"error": "未知任务"}, 400)
                return self.send_json({"error": "未知动作"}, 400)
            if path == "/api/settings":
                sec = str(body.get("section") or "")
                vals = body.get("values") or {}
                st = load_settings()
                if sec == "net":
                    st.setdefault("net", {})
                    v = str(vals.get("proxy_url") or "").strip()
                    if v:
                        st["net"]["proxy_url"] = v
                    else:
                        st["net"].pop("proxy_url", None)
                elif sec == "js":
                    if update_runtime()["kind"] == "android":
                        return self.send_json({"error": "Android 仅使用内置 Node，不支持配置远程 JS 执行器"}, 400)
                    st.setdefault("js", {})
                    dev_url = str(vals.get("dev_url") or "").strip().rstrip("/")
                    if dev_url and not (dev_url.startswith("http://") or dev_url.startswith("https://")):
                        return self.send_json({"error": "远程 JS 执行器地址需以 http:// 或 https:// 开头"}, 400)
                    st["js"]["dev_url"] = dev_url
                    st["js"]["token"] = str(vals.get("token") or "").strip()
                elif sec == "scan":
                    st.setdefault("scan", {})
                    try:
                        h = float(vals.get("auto_hours") or 0)
                    except Exception:
                        h = 0
                    st["scan"]["auto_hours"] = h if 0 < h <= 168 else None
                elif sec == "crawl":
                    st.setdefault("crawl", {})
                    try:
                        h = float(vals.get("interval_hours") or 12)
                    except Exception:
                        h = 12
                    st["crawl"]["interval_hours"] = min(168, max(1, h))
                    try:
                        every = int(vals.get("prune_every") or 0)
                    except Exception:
                        every = 0
                    st["crawl"]["prune_every"] = max(0, min(50, every))
                    try:
                        mf = int(vals.get("max_fails") or 5)
                    except Exception:
                        mf = 5
                    st["crawl"]["max_fails"] = max(0, min(20, mf))
                    try:
                        ar = float(vals.get("auto_resume_hours") or 24)
                    except Exception:
                        ar = 24
                    st["crawl"]["auto_resume_hours"] = min(720, max(0, ar))
                elif sec == "tv":
                    st.setdefault("tv", {})
                    st["tv"]["host"] = str(vals.get("host") or "").strip()
                    st["tv"]["auto_tv"] = bool(vals.get("auto_tv"))
                    st["tv"]["client"] = str(vals.get("client") or "fongmi")
                    try:
                        st["tv"]["max_tv"] = min(20, max(1, int(vals.get("max_tv") or 6)))
                    except Exception:
                        st["tv"]["max_tv"] = 6
                elif sec == "legacy":
                    st.setdefault("legacy", {})
                    m = str(vals.get("mode") or "on")
                    st["legacy"]["mode"] = m if m in ("on", "readonly", "off") else "on"
                elif sec == "tg":
                    st.setdefault("tg", {})
                    st["tg"]["enabled"] = bool(vals.get("enabled"))
                    st["tg"]["bot_token"] = str(vals.get("bot_token") or "").strip()
                    st["tg"]["chat_id"] = str(vals.get("chat_id") or "").strip()
                else:
                    return self.send_json({"error": "未知设置分区"}, 400)
                save_settings(st)
                audit("settings", "%s 已保存" % sec)
                return self.send_json({"ok": True, "settings": settings_view()})
            if path == "/api/conflux/deep":
                return self.send_json(conflux_deep(body.get("keys") if isinstance(body.get("keys"), list) else None))
            if path == "/api/conflux/promote":
                return self.send_json(conflux_promote(body.get("keys") if isinstance(body.get("keys"), list) else None,
                                                      str(body.get("mode") or "list")))
            if path == "/api/conflux/import":
                return self.send_json(conflux_import(str(body.get("url") or "") or "https://maxbo718.github.io/conflux-subscribe/catalog-mirror.json"))
            if path == "/api/conflux/scan":
                return self.send_json(conflux_scan(body.get("keys") if isinstance(body.get("keys"), list) else None))
            if path == "/api/conflux/test":
                return self.send_json(conflux_test(str(body.get("url") or ""),
                                                       str(body.get("extType") or ""),
                                                       str(body.get("extId") or ""),
                                                       body.get("input")))
            if path == "/api/sub/test":
                return self.send_json(sub_test(str(body.get("url") or "")))
            if path == "/api/sub/baseline":
                return self.send_json(libretv_baseline(str(body.get("url") or "") or "https://cdn.jsdelivr.net/gh/rss1126/libretv-sources@main/libretv-sources.json"))
            if path == "/api/jar/probe":
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                return self.send_json(jar_probe(qs.get("url") or ""))
            if path == "/api/sub/baseline":
                return self.send_json(_read_json(BASELINE_FILE, {}) or {})
            if path == "/api/subscribe":
                return self.send_json(subscribe_detect(body.get("url")))
            if path == "/api/extensions":
                act = str(body.get("action") or "")
                d = load_extensions()
                items = d.get("items") or {}
                if act == "save":
                    pkgs = body.get("packages") or []
                    src = str(body.get("source") or "")
                    for p in pkgs[:200]:
                        if not isinstance(p, dict) or not p.get("id"):
                            continue
                        items[p["id"]] = {"id": p["id"], "name": str(p.get("title") or p.get("name") or p["id"]),
                                          "version": str(p.get("version") or ""), "url": str(p.get("url") or ""),
                                          "md5": str(p.get("md5") or ""), "source": src,
                                          "ts": int(time.time())}
                    d["items"] = items
                    save_extensions(d)
                    audit("extensions", "%d 个扩展包" % len(items))
                    return self.send_json({"ok": True, "items": list(items.values())})
                if act == "delete":
                    items.pop(str(body.get("id") or ""), None)
                    d["items"] = items
                    save_extensions(d)
                    return self.send_json({"ok": True})
                return self.send_json({"items": list(items.values()), "total": len(items)})
            if path == "/api/retry":
                act = str(body.get("action") or "")
                if act == "run":
                    rows = retry_view(20)
                    keys = [r["key"] for r in rows]
                    if not keys:
                        return self.send_json({"ok": False, "error": "重试队列为空"})
                    started = start_engine_scan(keys)
                    return self.send_json({"ok": True, "started": bool(started), "keys": keys})
                if act == "clear":
                    save_retry({"items": {}})
                    return self.send_json({"ok": True})
                if act == "remove":
                    for k in (body.get("keys") or []):
                        retry_remove(str(k))
                    return self.send_json({"ok": True})
                return self.send_json({"error": "未知动作"}, 400)
            if path == "/api/check":
                checker = str(body.get("checker") or "engine")
                keys = body.get("keys")
                keys = [str(k) for k in keys] if isinstance(keys, list) else None
                if checker == "cms":
                    started = start_cms_scan(keys)
                elif checker == "deep":
                    started = start_deepscan(keys)
                else:
                    started = start_engine_scan(keys)
                return self.send_json({"ok": True, "started": bool(started), "checker": checker})
            if path == "/api/notify/test":
                r = tg_send("【TVBox-LAN】测试消息：Telegram 通知已连通 ✅")
                return self.send_json(r)
            if path == "/api/source/network":
                return self.api_source_network(body)
            if path.startswith("/api/device-connections/adb/"):
                return self.api_adb_console(path[len("/api/device-connections/adb/"):], body)
            if path == "/api/device-connections/save":
                return self.api_device_connections("save", body)
            if path == "/api/device-connections/test":
                return self.api_device_connections("test", body)
            if path == "/api/device-connections/delete":
                return self.api_device_connections("delete", body)
            if path == "/api/player-clients/scan":
                return self.api_player_clients("scan", body)
            if path == "/api/player-clients/bind":
                return self.api_player_clients("bind", body)
            if path == "/api/player-clients/autowake":
                return self.api_player_clients("autowake", body)
            if path == "/api/player-clients/unbind":
                return self.api_player_clients("unbind", body)
            if path == "/api/player-clients/source-context":
                return self.api_player_clients("source_context", body)
            if path == "/api/player-clients/test":
                return self.api_player_clients("test", body)
            if path == "/api/source-agent/diagnose":
                return self.api_source_agent_diagnose(body)
            if path == "/api/service/docker":
                return self.api_service_docker(body)
            if path == "/api/sync/check":
                return self.api_sync_check(body)
            if path == "/api/sync/apply":
                return self.api_sync_apply(body)

            if path == "/api/service/preferences":
                return self.api_service_preferences(body)

            if path in ("/api/js/scan", "/api/js/test", "/api/js/batch") and not js_available_for_execution():
                return self.send_json({"error": "Node 执行器未就绪，未执行 JS"}, 503)
            if path == "/api/import-js":
                return self.api_import_js(body)
            if path == "/api/check/quick":
                deep_scan = bool(body.get("deep", True))
                auto_promote = bool(body.get("auto_promote", True))
                tv_check = bool(body.get("tv", False))
                js_check = bool(body.get("js", True))
                js_deep = bool(body.get("js_deep", False))
                tv_host = str(body.get("tv_host") or "")
                ok = start_quick_check(deep_scan=deep_scan, auto_promote=auto_promote,
                                       tv_check=tv_check, tv_host=tv_host, js_check=js_check, js_deep=js_deep)
                return self.send_json({"started": bool(ok), "state": dict(QUICK),
                                       **({"error": "已有检测任务在运行"} if not ok else {})})
            if path == "/api/js/cancel":
                job_id = body.get("jobId")
                if not js_job_id(job_id):
                    return self.send_json({"ok": False, "error": "无效的 jobId"}, 400)
                try:
                    r = js_dev_cancel(job_id)
                except Exception:
                    return self.send_json({"ok": False, "error": "无法取消：执行器不可达或不支持取消"}, 502)
                return self.send_json(r, 200 if r.get("ok") else 404)
            if path == "/api/js/test":
                if "jobId" in body and not js_job_id(body["jobId"]):
                    return self.send_json({"ok": False, "error": "无效的 jobId"}, 400)
                key = str(body.get("key") or "").strip()
                url = str(body.get("url") or "").strip()
                script = body.get("script") or ""
                if key and not url:
                    site = next((x for x in js_sources() if x["key"] == key), None)
                    if not site:
                        return self.send_json({"error": "不是 JS 源"}, 400)
                    url = js_abs_url(site["api"])
                if not url and not script:
                    return self.send_json({"error": "需要 key / url / script"}, 400)
                try:
                    r = js_dev_call("/test", {"url": url, "script": script,
                                              "action": str(body.get("action") or "home"),
                                              "deep": bool(body.get("deep")),
                                              "proxy": str(body.get("proxy") or js_proxy()),
                                              **({"jobId": body["jobId"]} if "jobId" in body else {})})
                except Exception as e:
                    return self.send_json({"ok": False, "error": "JS 执行器不可用：%s" % str(e)[:120]}, 502)
                return self.send_json(r, js_job_status(r))
            if path == "/api/js/batch":
                urls = body.get("urls") or []
                if not isinstance(urls, list):
                    return self.send_json({"error": "urls 必须是数组"}, 400)
                r = js_batch(urls, deep=bool(body.get("deep")), proxy=body.get("proxy", None))
                return self.send_json(r, js_job_status(r))
            if path == "/api/js/scan":
                keys = body.get("keys")
                job_id = body.get("jobId")
                if "jobId" in body and (not js_job_id(job_id) or not isinstance(keys, list)
                                        or len(keys) != 1 or not isinstance(keys[0], str) or not keys[0]):
                    return self.send_json({"ok": False, "error": "可取消预检需要一个源和有效的 jobId"}, 400)
                r = js_scan(keys=keys if isinstance(keys, list) else None,
                            promote=bool(body.get("promote")),
                            deep=bool(body.get("deep")),
                            demote_bad=bool(body.get("demote_bad", True)), job_id=job_id)
                return self.send_json(r, js_job_status(r))
            if path == "/api/crawl":
                seed = str(body.get("url") or "").strip()
                if not seed.startswith("http"):
                    return self.send_json({"error": "地址必须是 http(s)"}, 400)
                try:
                    depth = int(body.get("depth") or 2)
                except Exception:
                    depth = 2
                stats = crawl_import(seed, depth=max(1, min(depth, 3)),
                                     max_urls=max(1, min(int(body.get("max") or 40), 80)),
                                     do_scan=bool(body.get("scan", True)))
                return self.send_json({"ok": True, "stats": stats})
            if path == "/api/crawls":
                act = str(body.get("action") or "list")
                d = load_crawls()
                items = d.get("items") or []
                if act == "add":
                    url = str(body.get("url") or "").strip()
                    if not url.startswith("http"):
                        return self.send_json({"error": "地址必须是 http(s)"}, 400)
                    tid = "c_" + hashlib.sha1(url.encode()).hexdigest()[:8]
                    if any(x.get("id") == tid for x in items):
                        return self.send_json({"error": "该地址已在爬取任务里"}, 409)
                    items.append({"id": tid, "name": str(body.get("name") or url)[:60], "url": url,
                                  "depth": int(body.get("depth") or 2), "max": int(body.get("max") or 40),
                                  "filter": str(body.get("filter") or "all"),
                                  "win_start": str(body.get("win_start") or ""),
                                  "win_end": str(body.get("win_end") or ""),
                                  "enabled": True, "added": int(time.time()), "added_total": 0,
                                  "fails": 0, "next_run": 0})
                    d["items"] = items
                    save_crawls(d)
                    audit("crawl-add", url[:80])
                    return self.send_json({"ok": True, "items": items})
                if act == "delete":
                    tid = str(body.get("id") or "")
                    d["items"] = [x for x in items if x.get("id") != tid]
                    save_crawls(d)
                    return self.send_json({"ok": True})
                if act == "revive_check":
                    n = revive_paused()
                    return self.send_json({"ok": True, "revived": n, "items": crawl_view()})
                if act == "clone":
                    tid = str(body.get("id") or "")
                    src = next((x for x in items if x.get("id") == tid), None)
                    if not src:
                        return self.send_json({"error": "任务不存在"}, 404)
                    nid = "c_" + hashlib.sha1((str(src.get("url")) + str(time.time())).encode()).hexdigest()[:8]
                    cp = dict(src)
                    cp.update({"id": nid, "name": str(body.get("name") or (src.get("name") + " 副本"))[:60],
                               "enabled": True, "history": [], "added_total": 0, "fails": 0,
                               "next_run": 0, "last_run": None, "last_stats": {}, "last_errors": [],
                               "run_count": 0, "added": int(time.time())})
                    cp.pop("paused_reason", None)
                    cp.pop("paused_at", None)
                    items.append(cp)
                    d["items"] = items
                    save_crawls(d)
                    return self.send_json({"ok": True, "id": nid})
                if act == "set_window":
                    tid = str(body.get("id") or "")
                    for x in items:
                        if x.get("id") == tid:
                            x["win_start"] = str(body.get("win_start") or "")
                            x["win_end"] = str(body.get("win_end") or "")
                    d["items"] = items
                    save_crawls(d)
                    return self.send_json({"ok": True})
                if act == "set_filter":
                    tid = str(body.get("id") or "")
                    for x in items:
                        if x.get("id") == tid:
                            x["filter"] = str(body.get("filter") or "all")
                    d["items"] = items
                    save_crawls(d)
                    return self.send_json({"ok": True})
                if act == "toggle":
                    tid = str(body.get("id") or "")
                    for x in items:
                        if x.get("id") == tid:
                            x["enabled"] = bool(body.get("enabled"))
                    d["items"] = items
                    save_crawls(d)
                    return self.send_json({"ok": True})
                if act == "run":
                    ids = body.get("ids") if isinstance(body.get("ids"), list) else None
                    return self.send_json(run_crawls(ids=ids, scan=True))
                return self.send_json({"error": "未知动作"}, 400)
            return self.send_json({"error": "not found"}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)

    def player_public(self):
        if PUBLIC_PLAYER:
            return PUBLIC_PLAYER
        return self.player_base()

    def admin_base(self):
        env = os.environ.get("PUBLIC_ADMIN", "").strip()
        if env:
            return env.rstrip("/")
        host, req_port = self.public_host_port()
        port = req_port or os.environ.get("ADMIN_PORT") or os.environ.get("PORT") or "18090"
        return "http://%s:%s" % (host, port)

    def shell_rows(self):
        base = self.client_base()
        pb = self.player_public()
        return [
            {"id": "tvbox", "label": "TVBox / 影视仓", "kind": "点播+直播", "fmt": "json",
             "desc": "通用 TVBox json（nginx 自动改写成绝对地址）", "url": base + "/tvbox.json"},
            {"id": "ok", "label": "OK影视", "kind": "点播+直播", "fmt": "json",
             "desc": "实测媒体响应平衡版（当前 19 个源）", "url": base + "/ok.json"},
            {"id": "ok-safe", "label": "OK影视安全版", "kind": "点播+直播", "fmt": "json",
             "desc": "最保守的低风险视图", "url": base + "/ok-safe.json"},
            {"id": "ok-engine", "label": "KO引擎验证版", "kind": "点播+直播", "fmt": "json",
             "desc": "KO影视原生引擎跑通且 direct 确认是媒体",
             "url": base + "/api/cfg/ok-engine"},
            {"id": "ok-deep", "label": "深度扫描版", "kind": "点播+直播", "fmt": "json",
             "desc": "多线路/多集/双策略拉流通过（直链或客户端 302）",
             "url": base + "/api/cfg/ok-deep"},
            {"id": "ok-android", "label": "Android 实机版", "kind": "点播+直播", "fmt": "json",
             "desc": "只放 L5 实机验证通过（结果为 ok）的源",
             "url": base + "/api/cfg/ok-android"},
            {"id": "ok-lab", "label": "OK影视全量实验版", "kind": "点播+直播", "fmt": "json",
             "desc": "全量 200 源，含未验证/需特定运行时源", "url": self.admin_base() + "/api/cfg/ok-lab"},
            {"id": "tgyy", "label": "天光云影", "kind": "点播+直播", "fmt": "json",
             "desc": "TVBox 系字段，py 绝对地址", "url": base + "/tgyy.json"},
            {"id": "catvod", "label": "猫影视 CatVod", "kind": "点播+直播", "fmt": "json",
             "desc": "走苹果CMS 桥，sites 为 type=1", "url": self.admin_base() + "/api/cfg/catvod"},
            {"id": "cms", "label": "苹果CMS 单源", "kind": "点播", "fmt": "url",
             "desc": "只认 CMS 的壳：把 url 里的 key 换成站点 key", "url": pb + "/cms?key=站点key"},
            {"id": "live-m3u", "label": "直播 m3u", "kind": "直播", "fmt": "m3u",
             "desc": "把 lives 里的 txt/m3u 合并成一份", "url": pb + "/live.m3u"},
            {"id": "live-txt", "label": "直播 txt", "kind": "直播", "fmt": "txt",
             "desc": "TVBox 频道 txt（名称,地址）", "url": pb + "/live.txt"},
        ]

    def send_file(self, data, filename, ctype="application/octet-stream"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def stream_events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        deadline = time.time() + 1800
        last_beat = 0
        try:
            while time.time() < deadline:
                with ENGSCAN_LOCK:
                    engine = dict(ENGSCAN)
                with DEEP_LOCK:
                    deep = dict(DEEP)
                with STAGE_LOCK:
                    stage = dict(STAGE)
                with TVVERIFY_LOCK:
                    tv = dict(TVVERIFY)
                payload = {"engine": {k: engine.get(k) for k in ("running", "done", "total", "current")},
                           "deep": {k: deep.get(k) for k in ("running", "done", "total")},
                           "stage": {k: stage.get(k) for k in ("running", "done", "total", "current")},
                           "tv": {k: tv.get(k) for k in ("running", "done", "total", "current")},
                           "ts": int(time.time())}
                self.wfile.write(("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.flush()
                last_beat += 1
                if last_beat >= 15:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_beat = 0
                time.sleep(1)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            return

    def api_import_cms(self, body):
        url = str(body.get("url") or "").strip()
        items = body.get("items")
        if not isinstance(items, list):
            items = []
        if url:
            try:
                req = Request(url, headers={"User-Agent": "tvbox-admin"})
                with urlopen(req, timeout=40) as r:
                    raw = r.read()
                doc = json.loads(raw.decode("utf-8", "replace"))
            except Exception as e:
                return self.send_json({"error": "抓取失败: %s" % str(e)[:120]}, 502)
            if isinstance(doc, dict) and isinstance(doc.get("sources"), list):
                for it in doc["sources"]:
                    if isinstance(it, dict) and it.get("url"):
                        items.append({"name": it.get("name") or "", "url": it.get("url"),
                                      "type": 1})
            elif isinstance(doc, dict) and isinstance(doc.get("sites"), list):
                for it in doc["sites"]:
                    api = str(it.get("api") or "")
                    if api.startswith("http") and str(it.get("type") or "") in ("1", "0", ""):
                        items.append({"name": it.get("name") or "", "url": api,
                                      "type": int(it.get("type") or 1)})
        if not items:
            return self.send_json({"error": "没有可导入的源"}, 400)
        origin = _import_origin(body, "CMS 导入")
        _src_url = str(body.get("sourceUrl") or body.get("url") or "").strip()
        _pu = _public_import_url(_src_url); _pn = _import_source_display(_pu)
        with LOCK:
            cfg = load_cfg()
            existing = set()
            for x in cfg["sites"]:
                existing.add(str(x.get("api") or "").rstrip("/"))
            added, skipped = [], []
            for it in items[:300]:
                api = str(it.get("url") or "").strip()
                if not api.startswith("http"):
                    skipped.append({"name": it.get("name"), "reason": "非绝对地址"})
                    continue
                if api.rstrip("/") in existing:
                    skipped.append({"name": it.get("name"), "reason": "已存在"})
                    continue
                typ = int(it.get("type") or 1)
                digest = hashlib.sha1(api.encode("utf-8")).hexdigest()[:10]
                prefix = "js_" if api.endswith(".js") else ("cms_" if typ == 1 else "api_")
                key = (prefix + digest)[:16]
                if any(x.get("key") == key for x in cfg["sites"]):
                    skipped.append({"name": it.get("name"), "reason": "key 重复"})
                    continue
                name = unique_name(cfg, str(it.get("name") or ("CMS " + digest[:6])))
                cfg["sites"].append({"key": key, "name": name, "type": typ,
                                     "api": api, "searchable": 1,
                                     "group": "JS" if api.endswith(".js") else "CMS",
                                     "stage": "plain"})
                existing.add(api.rstrip("/"))
                added.append({"key": key, "name": name})
            if added:
                _record_import_source(cfg, {a.get("key") for a in added}, _src_url, body.get("sourceName"))
                _stamp_imported(cfg, added, origin)
                save_cfg(cfg, "import-cms")
                audit("import-cms", "导入 %d 个 CMS 源" % len(added))
        scanned = False
        if added and body.get("scan"):
            try:
                scanned = start_cms_scan([a.get("key") for a in added if a.get("key")])
            except Exception:
                scanned = False
        return self.send_json({"ok": True, "added": added, "skipped": skipped,
                               "scan": scanned, "total": len(cfg["sites"])})

    def api_cfg(self, kind):
        kind = (kind or "").split("?")[0].strip("/")
        with LOCK:
            cfg = load_cfg()
        base = self.client_base()
        pb = self.player_public()
        published = published_cfg(cfg)
        if kind.startswith("view/"):
            vid = kind.split("/", 1)[1]
            v = (load_views().get("items") or {}).get(vid)
            if not v:
                return self.send_json({"error": "接口不存在: " + vid}, 404)
            want = set(v.get("keys") or [])
            sub = dict(cfg)
            sub["sites"] = [x for x in cfg["sites"] if x.get("key") in want]
            obj = shells.build_ok(sub, base=base, player_base=pb)
            obj["name"] = str(v.get("name") or vid)
            return self.send_json(obj)
        if kind == "ok-lab":
            return self.send_json(shells.build_ok(cfg, base=base, player_base=pb))
        cfg = published
        if kind in ("tvbox", "ok", "tgyy", "catvod"):
            fn = shells.BUILDERS[kind]
            obj = fn(cfg, base, pb)
            return self.send_json(obj)
        if kind == "ok-safe":
            return self.send_json(shells.build_ok_safe(cfg, base=base, player_base=pb))
        if kind == "one":
            qs = parse_qs(urlparse(self.path).query)
            want = (qs.get("key") or [""])[0]
            with LOCK:
                full = load_cfg()
            sub = dict(full)
            sub["sites"] = [x for x in full["sites"] if x.get("key") == want]
            if not sub["sites"]:
                return self.send_json({"error": "站点不存在: " + want}, 404)
            obj = shells.build_ok(sub, base=base, player_base=pb)
            obj["name"] = "单站验证·" + str(sub["sites"][0].get("name") or want)
            return self.send_json(obj)
        if kind == "ok-engine":
            eng = load_engine().get("items") or {}
            keep = {k for k, v in eng.items() if (v or {}).get("media_ok")}
            with LOCK:
                full = load_cfg()
            sub = dict(full)
            sub["sites"] = [x for x in full["sites"] if x.get("key") in keep
                            and (x.get("stage") or "") != "rejected"]
            obj = shells.build_ok(sub, base=base, player_base=pb)
            obj["name"] = "KO引擎验证版"
            return self.send_json(obj)
        if kind == "ok-deep":
            deep = load_deep().get("items") or {}
            keep = {k for k, v in deep.items()
                    if (v or {}).get("tier") in ("direct", "client")
                    and int((v or {}).get("score") or 0) >= 50
                    and (v or {}).get("probe_ok") is not False}
            with LOCK:
                full = load_cfg()
            sub = dict(full)
            sub["sites"] = [x for x in full["sites"] if x.get("key") in keep
                            and (x.get("stage") or "") not in ("rejected",)]
            obj = shells.build_ok(sub, base=base, player_base=pb)
            obj["name"] = "深度扫描版"
            return self.send_json(obj)
        if kind == "ok-android":
            l5 = load_l5().get("items") or {}
            keep = {k for k, v in l5.items() if (v or {}).get("status") == "ok"}
            with LOCK:
                full = load_cfg()
            sub = dict(full)
            sub["sites"] = [x for x in full["sites"] if x.get("key") in keep]
            return self.send_json(shells.build_ok(sub, base=base, player_base=pb))
        if kind in ("live.m3u", "live", "live.m3u8"):
            return self.send_text(shells.build_live_m3u(cfg, base), "application/vnd.apple.mpegurl")
        if kind == "live.txt":
            return self.send_text(shells.build_live_txt(cfg, base), "text/plain; charset=utf-8")
        return self.send_json({"error": "未知配置类型"}, 404)

    def merged_live(self, want_m3u=True):
        path = "/live.m3u" if want_m3u else "/live.txt"
        try:
            return fetch_url(PLAYER_INTERNAL + path, timeout=45).decode("utf-8", "replace")
        except Exception:
            with LOCK:
                cfg = load_cfg()
            base = self.client_base()
            return shells.build_live_m3u(cfg, base) if want_m3u else shells.build_live_txt(cfg, base)

    def api_export(self, query):
        qs = {k: v[0] for k, v in parse_qs(query).items()}
        fmt = (qs.get("fmt") or "zip").lower()
        only_tag = str(qs.get("tag") or "").strip()
        base = self.client_base()
        pb = self.player_public()
        with LOCK:
            cfg_full = load_cfg()
        base = self.client_base()
        pb = self.player_public()
        with LOCK:
            cfg = published_cfg(cfg_full)
        if only_tag:
            sub = dict(cfg_full)
            sub["sites"] = [x for x in cfg_full["sites"] if str(x.get("crawl_tag") or "") == only_tag]
            if not sub["sites"]:
                return self.send_json({"error": "该来源没有源"}, 404)
            if fmt in ("zip",):
                fmt = "tvbox"
            if fmt in ("tvbox", "ok", "tgyy", "catvod"):
                fn = shells.BUILDERS.get(fmt)
                obj = fn(sub, base, pb)
                return self.send_file(shells.dumps(obj).encode("utf-8"), "%s-%s.json" % (fmt, only_tag),
                                      "application/json; charset=utf-8")
            if fmt in ("arcane", "arcanev"):
                obj = shells.build_ok(sub, base=base, player_base=pb)
                return self.send_file(shells.dumps(obj).encode("utf-8"), "arcane-%s.json" % only_tag,
                                      "application/json; charset=utf-8")
            if fmt == "m3u":
                return self.send_file(shells.build_live_m3u(sub, base).encode("utf-8"),
                                      "live-%s.m3u" % only_tag, "application/vnd.apple.mpegurl")
            if fmt in ("txt", "live"):
                return self.send_file(shells.build_live_txt(sub, base).encode("utf-8"),
                                      "live-%s.txt" % only_tag, "text/plain; charset=utf-8")
        stamp = now()
        if fmt == "zip":
            readme = ("TVBox-LAN 导出包 %s\n\n"
                      "tvbox.json  → TVBox / 影视仓 / OK影视\n"
                      "ok.json     → OK影视（补 parses/flags）\n"
                      "tgyy.json   → 天光云影\n"
                      "catvod.json → 猫影视（需 18091 试播服务在跑）\n"
                      "live.m3u / live.txt → 直播\n"
                      "py/         → 全部 Python 源\n" % stamp)
            live = {"live.m3u": self.merged_live(True), "live.txt": self.merged_live(False)}
            keep = set()
            for s in cfg["sites"]:
                p = py_path_of(s)
                if p:
                    keep.add(os.path.basename(p))
            data = shells.export_zip(cfg, base, pb, PYDIR, readme, live, py_keep=keep)
            return self.send_file(data, "tvbox-lan-%s.zip" % stamp)
        if fmt in ("tvbox", "ok", "tgyy", "catvod"):
            fn = shells.BUILDERS[fmt]
            obj = fn(cfg, base, pb)
            return self.send_file(shells.dumps(obj).encode("utf-8"), "%s.json" % fmt,
                                  "application/json; charset=utf-8")
        if fmt == "ok-android":
            l5 = load_l5().get("items") or {}
            keep = {k for k, v in l5.items() if (v or {}).get("status") == "ok"}
            full = load_cfg()
            sub = dict(full)
            sub["sites"] = [x for x in full["sites"] if x.get("key") in keep]
            obj = shells.build_ok(sub, base=base, player_base=pb)
            return self.send_file(shells.dumps(obj).encode("utf-8"), "ok-android.json",
                                  "application/json; charset=utf-8")
        if fmt == "ok-safe":
            obj = shells.build_ok_safe(cfg, base=base, player_base=pb)
            return self.send_file(shells.dumps(obj).encode("utf-8"), "ok-safe.json",
                                  "application/json; charset=utf-8")
        if fmt == "ok-lab":
            obj = shells.build_ok(cfg, base=base, player_base=pb)
            return self.send_file(shells.dumps(obj).encode("utf-8"), "ok-lab.json",
                                  "application/json; charset=utf-8")
        if fmt in ("m3u", "m3u8"):
            return self.send_file(shells.build_live_m3u(cfg, base).encode("utf-8"), "live.m3u",
                                  "application/vnd.apple.mpegurl")
        if fmt in ("txt", "live"):
            return self.send_file(shells.build_live_txt(cfg, base).encode("utf-8"), "live.txt",
                                  "text/plain; charset=utf-8")
        return self.send_json({"error": "未知导出格式"}, 400)

    def api_split(self, body):
        domains = body.get("domains")
        if isinstance(domains, list):
            d = {}
            for it in domains:
                if isinstance(it, dict) and it.get("domain"):
                    d[str(it["domain"]).lower()] = {"status": it.get("status") or "proxy",
                                                    "code": it.get("code"), "ms": it.get("ms")}
                elif isinstance(it, (list, tuple)) and len(it) >= 2:
                    code, dom = it[0], it[1]
                    d[str(dom).lower()] = {"status": "direct" if str(code).startswith(("2", "3")) else "proxy",
                                           "code": code}
            domains = d
        if not isinstance(domains, dict) or not domains:
            return self.send_json({"error": "domains 必须是非空对象或数组"}, 400)
        clean = {}
        for k, v in list(domains.items())[:3000]:
            key = str(k).strip().lower()
            if not key:
                continue
            if isinstance(v, dict):
                st = str(v.get("status") or "").lower()
                if st not in ("direct", "proxy"):
                    st = "direct" if str(v.get("code") or "").startswith(("2", "3")) else "proxy"
                clean[key] = {"status": st, "code": v.get("code"), "ms": v.get("ms")}
            else:
                st = str(v).lower()
                clean[key] = {"status": st if st in ("direct", "proxy") else "proxy"}
        data = {"ts": int(time.time()), "source": str(body.get("source") or "router"), "domains": clean}
        with LOCK:
            save_split(data)
        audit("split", "%d 个域名" % len(clean))
        cnt = {"direct": 0, "proxy": 0}
        for v in clean.values():
            cnt[v["status"]] = cnt.get(v["status"], 0) + 1
        return self.send_json({"ok": True, "count": len(clean), "stats": cnt})

    def test_proxy(self, url, target):
        proxy = {"http": url, "https": url} if url else None
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        handlers = [HTTPSHandler(context=ctx)]
        if proxy:
            handlers.insert(0, ProxyHandler(proxy))
        opener = build_opener(*handlers)
        t0 = time.time()
        try:
            req = Request(target, headers={"User-Agent": UA_PROBE})
            with opener.open(req, timeout=12) as r:
                return {"ok": True, "status": r.status, "ms": int((time.time() - t0) * 1000),
                        "target": target, "via": url or "direct"}
        except Exception as e:
            return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120]),
                    "ms": int((time.time() - t0) * 1000), "target": target, "via": url or "direct"}

    def api_proxy(self, body):
        if body.get("action") == "test":
            return self.send_json(self.test_proxy(str(body.get("url") or "").strip(),
                                                  str(body.get("target") or "https://www.baidu.com/").strip()))
        cur = load_proxy()
        url = str(body.get("url", cur["url"]) or "").strip()
        enabled = bool(body.get("enabled", True))
        if url and not re.match(r"^(https?|socks5h?)://", url, re.I):
            return self.send_json({"error": "代理地址需要以 http:// https:// socks5:// socks5h:// 开头"}, 400)
        d = {"enabled": bool(url) and enabled, "url": url, "ts": int(time.time())}
        with LOCK:
            save_proxy(d)
        audit("proxy", json.dumps(d, ensure_ascii=False))
        return self.send_json({"ok": True, "proxy": d})

    def api_publish(self, body):
        st = load_publish()
        if "mode" in body:
            mode = str(body.get("mode") or "all")
            if mode not in ("all", "healthy", "playable"):
                return self.send_json({"error": "mode 只能是 all / healthy / playable"}, 400)
            st["mode"] = mode
        if "dropDead" in body:
            st["dropDead"] = bool(body.get("dropDead"))
        if "dropUnplayable" in body:
            st["dropUnplayable"] = bool(body.get("dropUnplayable"))
        if "dropWeak" in body:
            st["dropWeak"] = bool(body.get("dropWeak"))
        if "dropRisky" in body:
            st["dropRisky"] = bool(body.get("dropRisky"))
        with LOCK:
            save_publish(st)
            cfg = load_cfg()
            pub = publish(cfg)
        audit("publish", json.dumps(st, ensure_ascii=False))
        return self.send_json({"ok": True, "publish": dict(st, published=len(pub["sites"]), total=len(cfg["sites"]))})

    def api_checkcfg(self):
        """按客户端视角自检各个接口：能不能拉到、源是不是绝对地址、py 能不能打开"""
        out = []
        base = self.client_base()
        pb = self.player_public()
        for cid, label, path in (("tvbox", "TVBox / 影视仓", "/tvbox.json"),
                                 ("ok", "OK影视", "/ok.json"),
                                 ("tgyy", "天光云影", "/tgyy.json")):
            url = UPSTREAM + path
            item = {"id": cid, "label": label, "url": base + path, "ok": False, "issues": []}
            try:
                req = Request(url, headers={"User-Agent": "tvbox-selfcheck"})
                with urlopen(req, timeout=10) as r:
                    raw = r.read()
                d = json.loads(raw)
                sites = d.get("sites") or []
                item["sites"] = len(sites)
                if not sites:
                    item["issues"].append("sites 为空")
                rel = [s for s in sites if str(s.get("api") or "").startswith("./")]
                if rel:
                    item["issues"].append("%d 个源仍是相对路径 ./py/（壳解析不了）" % len(rel))
                if cid == "ok" and any(not str(p.get("url") or "").strip() for p in (d.get("parses") or [])):
                    item["issues"].append("parses 里有空 url（OK影视 会整份判无效）")
                # 全量检查所有 py 文件是否静态可达，避免只抽样 3 个漏掉坏点
                bad = 0
                checked = 0
                rel_py = [s for s in sites if "/py/" in str(s.get("api") or "")]
                for s in rel_py:
                    api = str(s.get("api") or "")
                    if not api.startswith("http"):
                        continue
                    checked += 1
                    try:
                        with urlopen(Request(api, headers={"User-Agent": "tvbox-selfcheck"}), timeout=8) as r2:
                            if r2.status != 200:
                                bad += 1
                    except Exception:
                        bad += 1
                item["py_checked"] = checked
                if bad:
                    item["issues"].append("全量 %d/%d 个 py 打不开" % (bad, checked))
                item["ok"] = not item["issues"]
            except Exception as e:
                item["issues"].append("拉取失败：%s" % str(e)[:90])
            out.append(item)

        with LOCK:
            cfg = published_cfg(load_cfg())
        try:
            cv = shells.build_catvod(cfg, base, pb)
            item = {"id": "catvod", "label": "猫影视 CatVod", "url": self.admin_base() + "/api/cfg/catvod",
                    "ok": bool(cv["sites"]), "sites": len(cv["sites"]), "issues": []}
            if cv["sites"] and not str(cv["sites"][0].get("api") or "").startswith("http"):
                item["issues"].append("sites 的 api 不是绝对地址")
                item["ok"] = False
            out.append(item)
        except Exception as e:
            out.append({"id": "catvod", "label": "猫影视 CatVod", "url": self.admin_base() + "/api/cfg/catvod",
                        "ok": False, "issues": ["构建失败：%s" % str(e)[:80]]})

        try:
            with urlopen(Request(PLAYER_INTERNAL + "/health", headers={"User-Agent": "tvbox-selfcheck"}),
                         timeout=6) as r:
                ph = json.loads(r.read())
            out.append({"id": "player", "label": "试播 / CMS 桥", "url": pb + "/cms?key=站点key",
                        "ok": bool(ph.get("ok")), "issues": [] if ph.get("ok") else ["player 未就绪"]})
        except Exception as e:
            out.append({"id": "player", "label": "试播 / CMS 桥", "url": pb + "/cms?key=站点key",
                        "ok": False, "issues": ["连不上试播服务：%s" % str(e)[:80]]})
        return self.send_json({"results": out, "ts": int(time.time())})

    def api_creds(self, body):
        key = str(body.get("key") or "").strip()
        if not key:
            return self.send_json({"error": "缺少 key"}, 400)
        action = str(body.get("action") or "")
        if action == "clear":
            with LOCK:
                creds = load_creds()
                creds.pop(key, None)
                save_creds(creds)
            audit("creds", "clear " + key)
            return self.send_json({"ok": True, "cleared": True})
        if action == "test":
            payload = json.dumps({"key": key}).encode()
            try:
                req = Request(PLAYER_INTERNAL + "/api/home", data=payload,
                              headers={"Content-Type": "application/json", "User-Agent": "tvbox-creds-test"})
                with urlopen(req, timeout=90) as r:
                    d = json.loads(r.read())
                return self.send_json({"ok": bool(d.get("ok")), "classes": len(d.get("classes") or []),
                                       "list": len(d.get("list") or []), "ms": int(d.get("ms") or 0),
                                       "error": d.get("error") or ""})
            except Exception as e:
                return self.send_json({"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120])})
        cookie = str(body.get("cookie") or "").strip()
        ua = str(body.get("ua") or "").strip()
        with LOCK:
            creds = load_creds()
            if cookie or ua:
                item = creds.get(key) or {}
                item["cookie"] = cookie
                item["ua"] = ua
                item["ts"] = int(time.time())
                creds[key] = item
            else:
                creds.pop(key, None)
            save_creds(creds)
        audit("creds", "save " + key)
        return self.send_json({"ok": True, "has": bool(cookie)})

    def api_qr(self, body):
        """扫码登录助手把二维码图片推过来，存到 www/qr/ 下，网页直接看"""
        key = str(body.get("key") or "").strip()
        b64 = str(body.get("b64") or "")
        if not key or not b64:
            return self.send_json({"error": "缺少 key 或 b64"}, 400)
        safe = re.sub(r"[^0-9A-Za-z_.-]", "", key)[:64] or "qr"
        try:
            raw = base64.b64decode(b64.split(",")[-1])
        except Exception as e:
            return self.send_json({"error": "base64 解码失败: %s" % e}, 400)
        os.makedirs(QRDIR, exist_ok=True)
        path = os.path.join(QRDIR, safe + ".png")
        with open(path, "wb") as f:
            f.write(raw)
        return self.send_json({"ok": True, "url": self.client_base() + "/qr/" + safe + ".png?ts=" + str(int(time.time()))})

    def bili_poll(self, qrcode_key):
        url = ("https://passport.bilibili.com/x/passport-login/web/qrcode/poll?qrcode_key="
               + quote(qrcode_key, safe=""))
        req = Request(url, headers={"User-Agent": BILI_UA, "Referer": "https://www.bilibili.com/"})
        with urlopen(req, timeout=12) as r:
            raw = r.read()
            setc = []
            try:
                setc = r.headers.get_all("Set-Cookie") or []
            except Exception:
                setc = []
        return json.loads(raw), setc

    def bili_status(self, key):
        s = BILI_SESS.get(key)
        if not s:
            return {"running": False, "state": "idle", "message": ""}
        try:
            d, setc = self.bili_poll(s["qrcode_key"])
        except Exception as e:
            return {"running": True, "state": "waiting", "message": "轮询失败：%s" % str(e)[:60]}
        data = d.get("data") or {}
        code = data.get("code")
        if d.get("code") != 0:
            return {"running": True, "state": "error", "message": str(d.get("message") or "")[:80]}
        if code == 0:
            jar = {}
            # 1) 有的版本只在 Set-Cookie 里下发
            for line in (setc or []):
                head = line.split(";")[0]
                if "=" in head:
                    k, v = head.split("=", 1)
                    jar[k.strip()] = v.strip()
            # 2) 也有版本把 Cookie 拼在 data.url 的查询串里
            q = parse_qs(urlparse(data.get("url") or "").query)
            for k, v in q.items():
                jar.setdefault(k, v[0])
            parts = []
            for n in ("SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5", "sid"):
                if jar.get(n):
                    parts.append("%s=%s" % (n, jar[n]))
            cookie = "; ".join(parts)
            if not cookie:
                keys = ",".join(sorted(jar.keys()))[:120]
                return {"running": False, "state": "error",
                        "message": "登录成功但没解析到 Cookie（拿到: %s）" % (keys or "空")}
            if cookie:
                with LOCK:
                    creds = load_creds()
                    item = creds.get(key) or {}
                    item["cookie"] = cookie
                    item["ua"] = BILI_UA
                    item["ts"] = int(time.time())
                    creds[key] = item
                    save_creds(creds)
                audit("creds", "qr-login " + key)
                BILI_SESS.pop(key, None)
                return {"running": False, "state": "ok", "message": "登录成功，已保存 %d 个 Cookie" % len(parts)}
            return {"running": False, "state": "error", "message": "登录成功但没解析到 Cookie"}
        if code == 86101:
            return {"running": True, "state": "waiting", "message": "等待扫码"}
        if code == 86090:
            return {"running": True, "state": "confirmed", "message": "已扫码，请在手机上确认"}
        if code == 86038:
            BILI_SESS.pop(key, None)
            return {"running": False, "state": "expired", "message": "二维码已过期，重新点扫码登录"}
        return {"running": True, "state": "waiting", "message": str(data.get("message") or "")[:60]}

    def api_qrlogin(self, body):
        key = str(body.get("key") or "").strip()
        act = str(body.get("action") or "start")
        if not key:
            return self.send_json({"error": "缺少 key"}, 400)
        if act == "stop":
            BILI_SESS.pop(key, None)
            return self.send_json({"ok": True})
        try:
            req = Request("https://passport.bilibili.com/x/passport-login/web/qrcode/generate",
                          headers={"User-Agent": BILI_UA, "Referer": "https://www.bilibili.com/"})
            with urlopen(req, timeout=12) as r:
                d = json.loads(r.read())
            if d.get("code") != 0:
                raise RuntimeError(d.get("message") or "generate failed")
            data = d.get("data") or {}
            BILI_SESS[key] = {"qrcode_key": data.get("qrcode_key"), "ts": time.time()}
            return self.send_json({"ok": True, "mode": "bili", "url": data.get("url")})
        except Exception as e:
            return self.send_json({"ok": False, "error": "生成二维码失败：%s" % str(e)[:100]}, 502)


    def device_connection_allowed(self):
        try: host = str(self.client_address[0])
        except Exception: return False
        return host in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def api_adb_console(self, action, body):
        # Screen pixels and installs stay on the local console, not LAN clients,
        # reverse proxies or cross-site form submissions to a local port.
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin", "").lower()
        if (not self.device_connection_allowed()
                or not re.fullmatch(r"(?:127[.]0[.]0[.]1|localhost|\[::1\])(?::[0-9]{1,5})?", host)
                or origin not in ("http://" + host, "https://" + host)
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                or any(h in self.headers for h in ("Forwarded", "X-Forwarded-For", "X-Real-IP"))):
            return self.send_json({"ok": False, "error": "设备画面和推送仅允许本机管理台同源访问。"}, 403)
        if self.headers.get_content_type() != "application/json" or not isinstance(body, dict):
            return self.send_json({"ok": False, "error": "请求格式错误"}, 400)
        try:
            if action == "list":
                return self.send_json({"ok": True, "devices": adb_console.devices()})
            if action == "info":
                return self.send_json({"ok": True, "device": adb_console.info(body)})
            if action == "screen":
                png = adb_console.screen(body)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.send_header("Cache-Control", "no-store, private")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.end_headers()
                self.wfile.write(png)
                return
            if action == "plan":
                latest = lambda: _up_try_latest(UPDATE_MIRRORS[0])
                return self.send_json({"ok": True, "plan": adb_console.plan(body, latest)})
            if action == "install":
                return self.send_json(adb_console.install(body))
            return self.send_json({"ok": False, "error": "未知设备操作"}, 404)
        except adb_console.DeviceError as e:
            return self.send_json({"ok": False, "error": str(e)}, e.status)
        except ValueError as e:
            return self.send_json({"ok": False, "error": str(e)}, 400)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return  # Switched device or left the page.
        except Exception:
            return self.send_json({"ok": False, "error": "操作未完成，请检查 ADB、设备授权及安装包来源。"}, 502)

    def api_device_connections(self, action, body):
        if not self.device_connection_allowed():
            return self.send_json({"ok": False, "error": "设备连接页只允许在本机访问"}, 403)
        if action == "list":
            return self.send_json({"ok": True, **device_links.list_public(ROOT)})
        body = body if isinstance(body, dict) else {}
        if action == "save":
            try: profile = device_links.save_profile(ROOT, body)
            except ValueError as e: return self.send_json({"ok": False, "error": str(e)}, 400)
            except Exception as e: return self.send_json({"ok": False, "error": "保存连接失败：%s" % str(e)[:120]}, 500)
            return self.send_json({"ok": True, "profile": profile})
        if action == "delete":
            if not device_links.delete_profile(ROOT, body.get("id")):
                return self.send_json({"ok": False, "error": "连接不存在"}, 404)
            return self.send_json({"ok": True})
        if action == "test":
            result = device_links.run_test(ROOT, body.get("id"), trust_host_key=body.get("trustHostKey") is True)
            if result is None: return self.send_json({"ok": False, "error": "连接不存在"}, 404)
            return self.send_json({"ok": bool(result.get("ok")), "message": result.get("message", ""), "details": result.get("details") or {}, "testedAt": result.get("testedAt"), "hostKeyMismatch": bool(result.get("hostKeyMismatch"))})
        return self.send_json({"ok": False, "error": "未知连接操作"}, 400)

    def api_player_clients(self, action, body):
        if not self.device_connection_allowed():
            return self.send_json({"ok": False, "error": "客户端回环验证只允许在运行客户端 API 的本机访问"}, 403)
        body = body if isinstance(body, dict) else {}
        if action == "scan":
            clients = player_clients.scan()
            saved = player_clients.load_binding(PLAYER_CLIENT_FILE)
            if saved:
                saved = dict(saved)
                saved["online"] = any(c.get("uuid") == saved.get("uuid") for c in clients)
            return self.send_json({"ok": True, "clients": clients, "saved": saved})
        if action == "bind":
            try: port = int(body.get("port") or 0)
            except Exception: port = 0
            if not (player_clients.PORT_FIRST <= port <= player_clients.PORT_LAST):
                return self.send_json({"ok": False, "error": "客户端端口必须在 9978-9998 之间"}, 400)
            client = player_clients.probe(port, timeout=0.8)
            if not client:
                return self.send_json({"ok": False, "error": "该端口不是在线的 FongMi 系客户端本地 API，无法绑定"}, 404)
            want_uuid = str(body.get("uuid") or "").strip()
            if want_uuid and want_uuid != str(client.get("uuid") or ""):
                return self.send_json({"ok": False, "error": "客户端 UUID 已变化，请重新扫描后绑定"}, 409)
            prev = player_clients.load_binding(PLAYER_CLIENT_FILE) or {}
            same = str(prev.get("uuid") or "") == str(client.get("uuid") or "")
            pkg = str(body.get("packageName") or "").strip()
            if not pkg and same: pkg = str(prev.get("packageName") or "")
            auto = body.get("autoWake")
            if auto is None: auto = bool(prev.get("autoWake", True)) if same else True
            now = int(time.time())
            rec = dict(client)
            rec.update({"packageName": pkg, "autoWake": bool(auto),
                        "boundAt": int(prev.get("boundAt") or now) if same else now, "lastSeenAt": now})
            saved = player_clients.save_binding(PLAYER_CLIENT_FILE, rec)
            if not saved:
                return self.send_json({"ok": False, "error": "客户端绑定信息无效"}, 400)
            saved = dict(saved); saved["online"] = True
            return self.send_json({"ok": True, "saved": saved})
        if action == "autowake":
            saved = player_clients.load_binding(PLAYER_CLIENT_FILE)
            if not saved:
                return self.send_json({"ok": False, "error": "尚未绑定本机客户端"}, 404)
            saved = dict(saved); saved["autoWake"] = body.get("autoWake") is not False
            saved = player_clients.save_binding(PLAYER_CLIENT_FILE, saved)
            return self.send_json({"ok": True, "saved": saved})
        if action == "unbind":
            player_clients.clear_binding(PLAYER_CLIENT_FILE)
            return self.send_json({"ok": True, "saved": None})
        if action == "source_context":
            key = str(body.get("key") or "").strip()
            with LOCK:
                cfg = load_cfg()
            if not any(x.get("key") == key for x in cfg.get("sites") or []):
                return self.send_json({"ok": False, "error": "源不存在"}, 404)
            e = (load_engine().get("items") or {}).get(key) or {}
            d = (load_deep().get("items") or {}).get(key) or {}
            url = _playback_candidate(e, d)
            if not url:
                return self.send_json({"ok": False, "error": "这个源还没有可用的最终播放地址；先做检测或深度复核后再试"}, 409)
            clients = player_clients.scan()
            if not clients:
                return self.send_json({"ok": False, "error": "本机未发现 FongMi 系客户端 API。请先在本机打开支持本地服务的 FongMi / OK影视。"}, 409)
            return self.send_json({"ok": True, "key": key, "url": url, "clients": clients})
        if action == "test":
            try: port = int(body.get("port") or 0)
            except Exception: port = 0
            if not (player_clients.PORT_FIRST <= port <= player_clients.PORT_LAST):
                return self.send_json({"ok": False, "verdict": "invalid", "error": "客户端端口必须在 9978-9998 之间"}, 400)
            if not player_clients.probe(port, timeout=0.8):
                return self.send_json({"ok": False, "verdict": "invalid", "error": "该端口不是 FongMi 系客户端本地 API（/device 校验失败）"}, 404)
            source_key = str(body.get("sourceKey") or "").strip()
            if source_key:
                with LOCK:
                    cfg = load_cfg()
                if not any(x.get("key") == source_key for x in cfg.get("sites") or []):
                    return self.send_json({"ok": False, "verdict": "invalid", "error": "sourceKey 不存在"}, 400)
            try: timeout = float(body.get("timeout") or 15)
            except Exception: timeout = 15.0
            timeout = max(3.0, min(30.0, timeout))
            try: delay_ms = float(body.get("handoffDelayMs") or 0)
            except Exception: delay_ms = 0.0
            delay_ms = max(0.0, min(3000.0, delay_ms))
            result = player_clients.test_playback(port, str(body.get("url") or ""), timeout=timeout, poll=0.5,
                                                   allow_interrupt=body.get("allowInterrupt") is True,
                                                   start_delay=delay_ms / 1000.0)
            result["handoffDelayMs"] = int(delay_ms)
            if source_key:
                ev = validation_evidence.record_playback(ROOT, source_key, result, str(body.get("url") or ""), port)
                result["sourceKey"] = source_key
                if ev:
                    result["evidence"] = validation_evidence.public_for(ev)
                    # Timeouts remain visible as attempts but must not penalize the source.
                    if ev.get("ok") is True:
                        try:
                            health_record(source_key, "play", True, ts=ev["checkedAt"])
                        except Exception:
                            pass
            return self.send_json(result)
        return self.send_json({"ok": False, "error": "未知客户端探测操作"}, 400)

    def api_source_agent_diagnose(self, body):
        key = str((body or {}).get("key") or "")
        item = next((x for x in health_summary().get("items") or [] if x.get("key") == key), None)
        if item is None:
            return self.send_json({"ok": False, "error": "源不存在"}, 404)
        res = source_agent.diagnose(item)
        res["key"] = key
        return self.send_json(res)

    def api_service_status(self, body=None):
        runtime = update_runtime()
        actions = service_policy.service_actions(runtime)
        svc = service_policy.service_status({"runtime": {"kind": runtime["kind"], "label": runtime["label"]}, "actions": actions})
        svc["state"] = "running" if runtime["kind"] != "docker" else "container"
        svc["health"] = {"admin": True, "player": bool(runtime_checks.ready(PLAYER_INTERNAL, "tvbox-player"))}
        svc["dockerControl"] = service_policy.docker_control_available()
        sdk = int(getattr(sys, "getandroidapilevel", lambda: 0)()) if hasattr(sys, "getandroidapilevel") else 34
        svc["androidFgs"] = service_policy.android_fgs_policy(sdk)
        return self.send_json({"ok": True, **svc})

    def api_service_preferences(self, body):
        clean = service_policy.validate_service_settings(body)
        if clean is None: return self.send_json({"error": "服务设置参数无效"}, 400)
        return self.send_json({"ok": True, **service_policy.save_service_settings(clean)})

    def api_service_docker(self, body):
        action = str(body.get("action") or "status")
        cmd = service_policy.docker_command(action)
        if not cmd: return self.send_json({"error": "Docker 服务控制未开启或动作不在白名单"}, 403)
        import subprocess
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            ok = result.returncode == 0
            detail = (result.stdout or "").strip()[:800]
            err = "" if ok else ((result.stderr or "").strip()[:240] or "docker 返回非零状态")
            return self.send_json({"ok": ok, "action": action, "returncode": result.returncode, "detail": detail, "error": err})
        except Exception as e: return self.send_json({"ok": False, "error": "Docker 操作失败：%s" % str(e)[:120]}, 502)

    def api_sync_check(self, body):
        raw_url = str(body.get("url") or "").strip()
        if "@" in raw_url:
            return self.send_json({"error": "同步地址不得包含账号密码，只允许 http(s)"}, 400)
        peer = service_sync.normalize_peer(raw_url)
        if not peer: return self.send_json({"error": "同步地址需为 http(s) 且不含凭据"}, 400)
        scope = str(body.get("scope") or "settings")
        if scope not in service_sync.SYNC_SCOPES: return self.send_json({"error": "同步范围无效"}, 400)
        password = str(body.get("password") or "")
        if len(password) > 512: return self.send_json({"error": "管理密码过长"}, 400)
        try: raw, info = service_sync.pull_backup(peer, username=str(body.get("username") or ""), password=password, scope=scope)
        except Exception as e: return self.send_json({"error": "同步检查失败：%s" % str(e)[:100]}, 502)
        compare = service_sync.compare_digests(service_sync.manifest_digests(info.get("manifest")), ROOT, groups=(info.get("manifest") or {}).get("groups"))
        return self.send_json({"ok": True, "peer": peer, "scope": scope, "preview": info, "hash": service_sync.fingerprint(raw), "compare": compare})

    def api_sync_apply(self, body):
        if not isinstance(body, dict) or body.get("confirm") is not True:
            return self.send_json({"error": "应用同步需要 confirm=true，并先检查差异"}, 400)
        raw_url = str(body.get("url") or "").strip()
        if "@" in raw_url:
            return self.send_json({"error": "同步地址不得包含账号密码，只允许 http(s)"}, 400)
        peer = service_sync.normalize_peer(raw_url)
        if not peer: return self.send_json({"error": "同步地址需为 http(s) 且不含凭据"}, 400)
        expected = str(body.get("hash") or "")
        if not re.fullmatch(r"[a-f0-9]{64}", expected):
            return self.send_json({"error": "请先检查同步源并提交预览哈希"}, 409)
        scope = str(body.get("scope") or "settings")
        if scope not in service_sync.SYNC_SCOPES: return self.send_json({"error": "同步范围无效"}, 400)
        password = str(body.get("password") or "")
        if len(password) > 512: return self.send_json({"error": "管理密码过长"}, 400)
        try:
            raw, info = service_sync.pull_backup(peer, username=str(body.get("username") or ""), password=password, scope=scope)
            compare = service_sync.compare_digests(service_sync.manifest_digests(info.get("manifest")), ROOT, groups=(info.get("manifest") or {}).get("groups"))
        except Exception as e: return self.send_json({"error": "同步读取失败：%s" % str(e)[:100]}, 502)
        if service_sync.fingerprint(raw) != expected:
            return self.send_json({"error": "远端备份已变化，请重新检查同步源"}, 409)
        if compare.get("conflict") and body.get("force") is not True:
            return self.send_json({"error": "检测到本机差异，需先备份并 force=true", "compare": compare}, 409)
        mode = str(body.get("mode") or "merge").lower()
        if mode not in ("merge", "overwrite"): return self.send_json({"error": "同步恢复模式无效"}, 400)
        try:
            pre_sync_backup = ""
            with LOCK:
                groups = service_sync.scope_groups(scope)
                if portable_backup.select_files(ROOT, groups=groups):
                    snapshot, _sname, _smanifest = portable_backup.build_backup(ROOT, RELEASE_VERSION, groups=groups)
                    os.makedirs(BACKUPS, exist_ok=True)
                    stem = "sync-before-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), scope.replace("+", "-"))
                    pre_sync_backup = stem + ".zip"
                    suffix = 1
                    while os.path.exists(os.path.join(BACKUPS, pre_sync_backup)):
                        pre_sync_backup = stem + "-%d.zip" % suffix; suffix += 1
                    snapshot_path = os.path.join(BACKUPS, pre_sync_backup)
                    with open(snapshot_path + ".tmp", "wb") as fh: fh.write(snapshot)
                    os.replace(snapshot_path + ".tmp", snapshot_path)
                backup_cfg("before-sync-apply")
                result = portable_backup.restore_backup(raw, ROOT, mode=mode)
                try: publish(load_cfg())
                except Exception: pass
            service_sync.record(ROOT, peer, service_sync.fingerprint(raw), result.get("restored", 0), "ok")
            audit("sync-apply", "%s (%s)" % (peer, mode))
            return self.send_json({"ok": True, "mode": mode, "scope": scope, "result": result, "compare": compare, "preSyncBackup": pre_sync_backup})
        except Exception as e:
            service_sync.record(ROOT, peer, "", 0, "error")
            return self.send_json({"error": "同步应用失败：%s" % str(e)[:160]}, 500)

    def api_source_network(self, body):
        if (not isinstance(body, dict) or set(body) != {"key"} or
                not isinstance(body["key"], str) or not body["key"].strip()):
            return self.send_json({"error": "请选择一个已登记的源"}, 400)
        with LOCK:
            site = next((s for s in load_cfg()["sites"] if s.get("key") == body["key"]), None)
        if not site:
            return self.send_json({"error": "源已删除或不存在"}, 404)
        if not _NETWORK_SLOTS.acquire(blocking=False):
            return self.send_json({"error": "网络检查繁忙，请稍后重试"}, 429)
        try:
            result = source_network.check_site(site, ROOT)
            runtime = update_runtime()
            result["runtime"] = {k: runtime[k] for k in ("kind", "label")}
            return self.send_json(result)
        finally:
            _NETWORK_SLOTS.release()

    def api_import_js(self, body):
        """导入 JS 爬虫源：远程 .js 直接登记；index.js.md5 先验 MD5 再下载 JS；本地文件存到 www/js/ 后登记。"""
        import hashlib as _h
        origin = _import_origin(body, "JS 爬虫源")
        urls = body.get("urls") or []
        files = body.get("files") or []
        items = []
        if isinstance(urls, str):
            urls = [urls]
        for u in urls[:50]:
            u = str(u or "").strip()
            _path, _sep, _qs = u.partition("?")
            _is_md5 = u.startswith(("http://", "https://")) and _path.lower().endswith(".md5")
            if not u.startswith("http") or not (_path.lower().endswith(".js") or _is_md5):
                reason = "不是 http(s) 的 .js 或 index.js.md5 地址"
                if u.lower().split("?")[0].endswith((".json", ".txt")):
                    reason = "这是订阅配置，请到「订阅识别」页点「识别并导入/爬取并导入」，或在「文件/地址」导入"
                items.append({"file": u, "status": "invalid", "reason": reason})
                continue
            if _is_md5:
                # CatVodOpen/猫影视 node 接口：url 返回 32 位 MD5；实际 JS 是去掉 .md5 后缀的同路径。
                try:
                    mraw = fetch_url(u, timeout=20, limit=4096)
                    mm = re.search(r"[0-9a-fA-F]{32}", mraw.decode("utf-8", "replace"))
                    if not mm:
                        raise ValueError(".md5 文件里没有找到 32 位 MD5")
                    expect = mm.group(0).lower()
                    js_url = _path[:-4] + ((_sep + _qs) if _sep else "")
                    _jlimit = 64 * 1024 * 1024
                    jraw = fetch_url(js_url, timeout=120, limit=_jlimit)
                    if len(jraw) >= _jlimit:
                        raise ValueError("JS 超过 64MB 上限或下载被截断（MD5 不可信）")
                    got = _h.md5(jraw).hexdigest()
                    if got != expect:
                        raise ValueError("MD5 校验失败（期望 %s，实际 %s）" % (expect, got))
                    jtext = jraw.decode("utf-8", "replace")
                    if jtext[:40].startswith(("ENC1:", "ENC2:")):
                        items.append({"file": u, "status": "skipped", "reason": "加密扩展包（非标准 JS 爬虫）"})
                        continue
                    jlow = jtext.lower()
                    if not any(sig.lower() in jlow for sig in JS_SPIDER_SIGNS):
                        items.append({"file": u, "status": "skipped", "reason": "MD5 校验通过，但 JS 中没有发现爬虫接口签名"})
                        continue
                    os.makedirs(JSDIR, exist_ok=True)
                    digest = _h.sha1(jraw).hexdigest()[:10]
                    with open(os.path.join(JSDIR, digest + ".js"), "wb") as fh:
                        fh.write(jraw)
                    stem = os.path.splitext(os.path.basename(_path[:-4]))[0] or "index"
                    items.append({"file": u, "status": "local", "url": "./js/" + digest + ".js",
                                  "probe": {"kind": "spider", "size": len(jraw), "md5": got, "md5_ok": True},
                                  "name": ("猫影视Node " + stem)[:40]})
                except Exception as e:
                    _emsg = str(e)[:120]
                    if getattr(e, "code", None) == 401:
                        _emsg = "需要 Basic 认证(401)，可把地址写成 https://用户名:密码@主机/... 再试"
                    items.append({"file": u, "status": "invalid", "reason": "index.js.md5 导入失败: %s" % _emsg})
                continue
            probe = probe_js(u)
            if probe.get("kind") == "spider":
                items.append({"file": u, "status": "remote", "url": u, "probe": probe,
                              "name": u.rsplit("/", 1)[-1].split("?")[0][:40]})
            else:
                items.append({"file": u, "status": "skipped", "probe": probe,
                              "reason": "不是 JS 爬虫（识别为 %s）" % probe.get("kind")})
        for it in files[:50]:
            fname = str(it.get("name") or "spider.js")
            try:
                raw = base64.b64decode(it.get("b64") or "")
            except Exception:
                items.append({"file": fname, "status": "invalid", "reason": "base64 解码失败"})
                continue
            if len(raw) > 8 * 1024 * 1024:
                items.append({"file": fname, "status": "invalid", "reason": "文件过大"})
                continue
            try:
                text = raw.decode("utf-8", "replace")
            except Exception:
                text = ""
            if text[:40].startswith("ENC1:") or text[:40].startswith("ENC2:"):
                items.append({"file": fname, "status": "skipped", "reason": "加密扩展包（非标准 JS 爬虫）"})
                continue
            low = text.lower()
            if not any(sig.lower() in low for sig in JS_SPIDER_SIGNS):
                items.append({"file": fname, "status": "skipped", "reason": "未发现爬虫接口签名（homeContent 等）"})
                continue
            os.makedirs(JSDIR, exist_ok=True)
            digest = _h.sha1(raw).hexdigest()[:10]
            dst = os.path.join(JSDIR, digest + ".js")
            with open(dst, "wb") as fh:
                fh.write(raw)
            items.append({"file": fname, "status": "local", "url": "./js/" + digest + ".js",
                          "name": os.path.splitext(fname)[0][:40]})
        added = []
        with LOCK:
            cfg = load_cfg()
            def _canon(u):
                try:
                    from urllib.parse import urlparse as _up, parse_qsl as _pq, urlencode as _ue
                    p = _up(str(u))
                    q = [(k, v) for (k, v) in _pq(p.query) if k not in ("t", "ts", "timestamp", "_")]
                    return (p.scheme + "://" + (p.netloc or "").lower() + p.path
                            + (("?" + _ue(q)) if q else ""))
                except Exception:
                    return str(u)
            metadata_changed = False
            have = {_canon(x.get("api")) for x in cfg["sites"]}
            for it in items:
                if it.get("status") not in ("remote", "local") or not it.get("url"):
                    continue
                api = it["url"]
                if _canon(api) in have:
                    it["status"] = "duplicate"
                    _existing = {x.get("key") for x in cfg["sites"] if _canon(x.get("api")) == _canon(api)}
                    metadata_changed = _record_import_source(cfg, _existing, it.get("file"), body.get("sourceName")) or metadata_changed
                    continue
                key = "js_" + _h.sha1(api.encode()).hexdigest()[:10]
                site = {"key": key, "name": it.get("name") or key, "type": 3,
                        "api": api, "searchable": 1, "group": "JS",
                        "stage": "promoted", "stage_view": "ok-js",
                        "promoted_at": int(time.time())}
                cfg["sites"].append(site)
                _record_import_source(cfg, {key}, it.get("file"), body.get("sourceName"))
                have.add(_canon(api))
                added.append({"key": key, "name": site["name"], "api": api})
            if metadata_changed and not added:
                save_cfg(cfg, "import-js-metadata")
            if added:
                _stamp_imported(cfg, added, origin)
                save_cfg(cfg, "import-js")
                audit("import-js", "%d 个 JS 源" % len(added))
                if body.get("precheck", True) and update_runtime()["kind"] != "android":
                    new_keys = [a.get("key") for a in added]

                    def _precheck():
                        try:
                            js_scan(keys=new_keys, promote=False, deep=False, demote_bad=False)
                        except Exception:
                            pass
                    threading.Thread(target=_precheck, daemon=True).start()
        return self.send_json({"ok": True, "added": added, "items": items,
                               "total": len(cfg["sites"])})

    # ---- APIs
    def api_import(self, body):
        files = body.get("files") or []
        replace_same = bool(body.get("replaceSameName"))
        origin = _import_origin(body, "上传文件")
        base = self.client_base()
        results = []
        changed = False
        with LOCK:
            cfg = load_cfg()
            for item in files:
                fname = str(item.get("name") or "upload.bin")
                try:
                    raw = base64.b64decode(item.get("b64") or "")
                except Exception:
                    results.append({"file": fname, "status": "invalid", "reason": "base64 解码失败"})
                    continue
                try:
                    res = import_any(cfg, fname, raw, replace_same, base)
                except Exception as e:
                    res = [{"file": fname, "status": "invalid", "reason": "%s: %s" % (type(e).__name__, e)}]
                results.extend(res)
                changed = changed or any(r.get("status") in ("imported", "replaced") for r in res)
            if body.get("candidate"):
                for r in results:
                    if r.get("status") in ("imported", "replaced") and r.get("key"):
                        for site in cfg["sites"]:
                            if site.get("key") == r["key"]:
                                site["stage"] = "candidate"
            if changed:
                _stamp_imported(cfg, results, origin)
                save_cfg(cfg, "import")
            return self.send_json({"results": results, "stats": stats(cfg), "stage": stage_counts(cfg)})

    def _monitor_history(self):
        try:
            d=json.load(open(MONITOR_MIGRATIONS_FILE,"r",encoding="utf-8"))
            return d if isinstance(d,list) else (d.get("items") or [])
        except Exception:
            return []

    def _save_monitor_history(self, items):
        atomic_write(MONITOR_MIGRATIONS_FILE,json.dumps({"items":items[-30:]},ensure_ascii=False,indent=2)+chr(10))

    def api_source_monitor_rollback(self, body):
        with LOCK:
            hist=self._monitor_history()
            mid=str(body.get("id") or "")
            rec=next((x for x in reversed(hist) if (not mid or x.get("id")==mid) and not x.get("rolledBack")),None)
            if not rec:
                return self.send_json({"ok":False,"error":"没有可回滚的域名替换"},400)
            cfg=load_cfg(); by={x.get("key"):x for x in cfg.get("sites") or []}; restored=0
            for it in rec.get("items") or []:
                f=it.get("field")
                if f=="script":
                    try:
                        fp=os.path.normpath(os.path.join(ROOT,it.get("scriptFile") or ""))
                        bk=os.path.normpath(os.path.join(BACKUPS,os.path.basename(it.get("backupFile") or "")))
                        if not fp.startswith(os.path.join(ROOT,"www")+os.sep) or not bk.startswith(BACKUPS+os.sep) or not os.path.isfile(bk): continue
                        raw=open(bk,"rb").read()
                        if hashlib.sha256(open(fp,"rb").read()).hexdigest()!=it.get("newFileHash"): continue
                        tmp=fp+".monitor-rollback.tmp"
                        with open(tmp,"wb") as fh: fh.write(raw)
                        os.replace(tmp,fp); restored+=1
                    except Exception: continue
                    continue
                site=by.get(it.get("key")); f=it.get("field")
                if not site or f not in ("api","ext"): continue
                if str(site.get(f) or "") != str(it.get("newValue") or ""): continue
                site[f]=it.get("oldValue") or ""; restored+=1
            if not restored:
                return self.send_json({"ok":False,"error":"替换后的字段已再次变化，不能自动回滚"},409)
            backup_cfg("before-monitor-rollback"); save_cfg(cfg,"monitor-rollback")
            rec["rolledBack"]=True; rec["rolledAt"]=int(time.time())
            self._save_monitor_history(hist)
            audit("monitor-rollback","恢复 %d 个字段（%s）" % (restored,rec.get("id")))
            return self.send_json({"ok":True,"restored":restored,"id":rec.get("id")})

    def api_source_monitor(self, body):
        url = str(body.get("url") or "https://pan-site-monitor.douer.me/api/data").strip()
        try:
            data=json.loads(fetch_url(url,timeout=30,limit=5*1024*1024).decode("utf-8","replace"))
        except Exception as e: return self.send_json({"ok":False,"error":"监测数据读取失败: "+str(e)[:120]},502)
        with LOCK:
            cfg=load_cfg(); candidates=source_catalog.monitor_candidates(cfg,data,ROOT)
            last=next((x for x in reversed(self._monitor_history()) if not x.get("rolledBack")),None)
            if str(body.get("action") or "preview") != "apply":
                return self.send_json({"ok":True,"candidates":candidates,"timestamp":data.get("timestamp"),"summary":data.get("summary") or {}, "counts":{"total":len(candidates),"replaceable":sum(bool(x.get("canApply")) for x in candidates),"manual":sum(not x.get("canApply") for x in candidates)}, "lastMigration":last})
            if body.get("confirm") is not True:
                return self.send_json({"ok":False,"error":"应用监测替换需要 confirm=true"},400)
            keys=set(str(k) for k in (body.get("keys") or []))
            if not keys: return self.send_json({"ok":False,"error":"请先选择可替换的候选"},400)
            cfg_applies=[]; script_applies=[]
            for item in candidates:
                if item.get("key") not in keys or not item.get("canApply"): continue
                site=next((x for x in cfg.get("sites") or [] if x.get("key")==item["key"]),None)
                if not site: continue
                field=item.get("field")
                if field in ("api","ext"):
                    if str(site.get(field) or "") == str(item.get("oldValue") or ""): cfg_applies.append((site,item,field))
                elif field=="script":
                    try:
                        fp=os.path.normpath(os.path.join(ROOT,item.get("scriptFile") or ""))
                        if not fp.startswith(os.path.join(ROOT,"www")+os.sep) or not os.path.isfile(fp): continue
                        raw=open(fp,"rb").read()
                        if hashlib.sha256(raw).hexdigest()!=item.get("fileHash"): continue
                        text=raw.decode("utf-8")
                        for rep in item.get("replacements") or []:
                            text=text.replace(rep["old"],rep["new"])
                        newraw=text.encode("utf-8")
                        if newraw!=raw: script_applies.append((fp,item,raw,newraw))
                    except Exception: continue
            if not cfg_applies and not script_applies: return self.send_json({"ok":False,"error":"选中项没有可安全应用的字段变化"},400)
            mid="mm_%d"%int(time.time()*1000)
            backup_name=backup_cfg("before-monitor-replace")
            for site,item,field in cfg_applies: site[field]=item["newValue"]
            if cfg_applies: save_cfg(cfg,"monitor-replace")
            recitems=[]
            for site,item,field in cfg_applies: recitems.append({"key":item["key"],"name":item["name"],"field":field,"oldValue":item["oldValue"],"newValue":item["newValue"],"monitor":item["monitor"]})
            for fp,item,raw,newraw in script_applies:
                bname="source-%s-%s"%(mid,os.path.basename(fp))
                shutil.copy2(fp,os.path.join(BACKUPS,bname))
                tmp=fp+".monitor-replace.tmp"
                with open(tmp,"wb") as fh: fh.write(newraw)
                os.replace(tmp,fp)
                recitems.append({"key":item["key"],"name":item["name"],"field":"script","scriptFile":item["scriptFile"],"oldValue":item["oldValue"],"newValue":item["newValue"],"monitor":item["monitor"],"backupFile":bname,"oldFileHash":hashlib.sha256(raw).hexdigest(),"newFileHash":hashlib.sha256(newraw).hexdigest()})
            hist=self._monitor_history(); rec={"id":mid,"ts":int(time.time()),"backup":backup_name,"items":recitems}
            hist.append(rec); self._save_monitor_history(hist)
            audit("monitor-replace","应用 %d 个字段替换（%s）" % (len(recitems),mid))
            return self.send_json({"ok":True,"changed":len(recitems),"keys":[x["key"] for x in recitems],"applied":recitems,"migration":rec})

    def api_source_pack(self, body):
        action = str(body.get("action") or "preview").lower()
        if action == "export":
            keys = [str(x) for x in (body.get("keys") or [])]
            with LOCK:
                cfg = load_cfg()
                data, manifest = source_catalog.pack_bytes(cfg, ROOT, keys, bool(body.get("includeFiles")), RELEASE_VERSION)
            return self.send_file(data, "tvbox-lan-source-pack.zip", "application/zip")
        try:
            raw = base64.b64decode(str(body.get("data") or ""))
            pack = source_catalog.inspect_pack(raw)
        except Exception as e:
            return self.send_json({"ok":False,"error":str(e)},400)
        with LOCK:
            cfg=load_cfg(); preview=source_catalog.merge_preview(cfg, pack["sites"])
            if action != "apply": return self.send_json({"ok":True,"preview":preview,"manifest":pack["manifest"]})
            if body.get("confirm") is not True: return self.send_json({"ok":False,"error":"应用源包需要 confirm=true"},400)
            backup_cfg("before-source-pack")
            existing={str(x.get("api") or "").rstrip("/"):x for x in cfg.get("sites") or []}; added=0
            for site in preview["add"]:
                x=dict(site); x.setdefault("stage","candidate"); cfg["sites"].append(x); added+=1
            save_cfg(cfg,"source-pack")
            audit("source-pack", "导入 %d 个源，重复 %d，冲突 %d" % (added,len(preview["duplicate"]),len(preview["conflict"])))
            return self.send_json({"ok":True,"added":added,"preview":preview})
    def api_import_preset(self, body):
        preset_id = str(body.get("id") or "").strip()
        origin = _import_origin(body, "内置预设")
        try:
            _row, sites = source_catalog.load_bundled_preset(preset_id, ADMIN_DIR)
        except ValueError as e:
            return self.send_json({"error": "内置预设读取失败: %s" % e}, 400)
        replace_same = bool(body.get("replaceSameName"))
        base = self.client_base()
        results = []
        changed = False
        with LOCK:
            cfg = load_cfg()
            for site in sites:
                try:
                    res = _import_bundled_preset_site(cfg, site, replace_same, base)
                except Exception as e:
                    res = [{"file": str(site.get("name") or site.get("key") or "preset"),
                            "status": "invalid", "reason": "%s: %s" % (type(e).__name__, e)}]
                results.extend(res)
                changed = changed or any(r.get("status") in ("imported", "replaced") for r in res)
            if changed:
                _stamp_imported(cfg, results, origin)
                save_cfg(cfg, "import-preset")
            return self.send_json({"results": results, "stats": stats(cfg), "stage": stage_counts(cfg)})

    def api_import_url(self, body):
        urls = body.get("urls")
        if isinstance(urls, str):
            urls = [urls]
        urls = [u for u in (urls or []) if str(u).strip()][:20]
        if not urls:
            return self.send_json({"error": "请填写配置地址"}, 400)
        replace_same = bool(body.get("replaceSameName"))
        origin = _import_origin(body, "从地址导入")
        base = self.client_base()
        results = []
        changed = False
        with LOCK:
            cfg = load_cfg()
            for u in urls:
                u = str(u).strip()
                if not u.startswith(("http://", "https://")):
                    results.append({"file": u, "status": "invalid", "reason": "只支持 http(s) 地址"})
                    continue
                try:
                    raw = fetch_url(u)
                except Exception as e:
                    results.append({"file": u, "status": "invalid", "reason": "下载失败: %s" % e})
                    continue
                name = os.path.basename(urlparse(u).path) or "remote.json"
                if not os.path.splitext(name)[1]:
                    name += ".json"
                try:
                    res = import_any(cfg, name, raw, replace_same, base, source_url=u)
                except Exception as e:
                    res = [{"file": u, "status": "invalid", "reason": "%s: %s" % (type(e).__name__, e)}]
                results.extend(res)
                _src_keys = {r.get("key") for r in res if r.get("status") in ("imported", "replaced", "duplicate") and r.get("key")}
                changed = _record_import_source(cfg, _src_keys, u, body.get("sourceName")) or changed
                changed = changed or any(r.get("status") in ("imported", "replaced") for r in res)
            if body.get("candidate"):
                for r in results:
                    if r.get("status") in ("imported", "replaced") and r.get("key"):
                        for site in cfg["sites"]:
                            if site.get("key") == r["key"]:
                                site["stage"] = "candidate"
            if changed:
                _stamp_imported(cfg, results, origin)
                save_cfg(cfg, "import-url")
            return self.send_json({"results": results, "stats": stats(cfg), "stage": stage_counts(cfg)})

    def api_import_inbox(self, body):
        if not isinstance(body, dict):
            return self.send_json({"error": "收件箱参数无效"}, 400)
        origin = _import_origin(body, "收件箱")
        phone = origin == "手机扫码上传"
        only = body.get("only")
        if phone or "only" in body:
            if (not isinstance(only, list) or not only or (phone and len(only) > 10)
                    or not all(_valid_inbox_name(n, _INBOX_EXTENSIONS) for n in only)
                    or len(set(only)) != len(only)):
                return self.send_json({"error": "文件清单无效，未导入任何文件"}, 400)
        results, archive = [], []
        with LOCK:
            try:
                names = sorted(os.listdir(INBOX))
                if only is not None:
                    if not set(only).issubset(names) or any(
                            not os.path.isfile(os.path.join(INBOX, n)) or os.path.islink(os.path.join(INBOX, n))
                            for n in only):
                        return self.send_json({"error": "文件缺失或已处理，请重新核对收件箱"}, 409)
                    names = only
                preview = _phone_preview(names) if phone else None
                if phone and not preview:
                    return self.send_json({"error": "本批文件已过期、已处理或已变更，请重新核对收件箱"}, 409)
            except OSError:
                return self.send_json({"error": "收件箱暂不可读，未导入任何文件"}, 409)
            cfg = load_cfg()
            base = self.client_base()
            done_dir = os.path.join(INBOX, "done")
            os.makedirs(done_dir, exist_ok=True)
            for fn in names:
                p = os.path.join(INBOX, fn)
                if not os.path.isfile(p) or fn.startswith(".") or not fn.lower().endswith(_INBOX_EXTENSIONS):
                    continue
                if preview:
                    original, raw = preview[fn]
                else:
                    original = fn
                    with open(p, "rb") as fh:
                        raw = fh.read()
                try:
                    if phone:
                        cfg, res = _import_phone_file(cfg, original, raw, base)
                    else:
                        res = import_any(cfg, original, raw, False, base)
                except _PhoneDependencyConflict:
                    res = [{"file": original, "status": "invalid",
                            "reason": "文件的全局依赖缺失或与现有源冲突，需单独确认。文件已保留在收件箱。"}]
                except Exception as e:
                    reason = "文件导入失败，请检查内容后重试" if phone else "%s: %s" % (type(e).__name__, e)
                    res = [{"file": fn, "status": "invalid", "reason": reason}]
                results.extend(res)
                if not phone or (res and all(r.get("status") in ("imported", "replaced", "duplicate") for r in res)):
                    archive.append(fn)
            if any(r.get("status") in ("imported", "replaced") for r in results):
                _stamp_imported(cfg, results, origin)
                save_cfg(cfg, "inbox")
            for fn in archive:
                try:
                    shutil.move(os.path.join(INBOX, fn), os.path.join(done_dir, f"{now()}-{fn}"))
                except OSError:
                    pass
            return self.send_json({"results": results, "stats": stats(cfg)})

    def api_dedupe(self, body):
        with LOCK:
            cfg = load_cfg()
            content, names = dup_groups(cfg)
            apply = bool(body.get("apply"))
            preview = {
                "api": api_dup_preview(cfg),
                "content": [{
                    "keep": {"key": g[0]["key"], "name": g[0]["name"], "file": os.path.basename(py_path_of(g[0]) or "")},
                    "drop": [{"key": s["key"], "name": s["name"], "file": os.path.basename(py_path_of(s) or "")} for s in g[1:]],
                } for g in content],
                "name": [],
            }
            for g in names:
                sized = []
                for s in g:
                    p = py_path_of(s)
                    sz = os.path.getsize(p) if p and os.path.exists(p) else 0
                    sized.append((sz, s, p))
                sized.sort(key=lambda x: -x[0])
                keep_sz, keep, keep_p = sized[0]
                keep_sha = sha_file(keep_p) if keep_p and os.path.exists(keep_p) else None
                entry = {
                    "keep": {"key": keep["key"], "name": keep["name"],
                             "file": os.path.basename(keep_p) if keep_p else "", "size": keep_sz},
                    "drop": [],
                }
                for sz, s, p in sized[1:]:
                    if p and os.path.exists(p) and keep_sha and sha_file(p) == keep_sha:
                        continue  # 内容相同，已由内容去重处理
                    entry["drop"].append({
                        "key": s["key"], "name": s["name"],
                        "file": os.path.basename(p) if p else "", "size": sz,
                    })
                if entry["drop"]:
                    preview["name"].append(entry)
            try:
                preview["similar"] = api_similar_candidates(cfg)
            except Exception:
                preview["similar"] = []
            preview["apiGroups"] = len(preview.get("api") or [])
            preview["dropCount"] = sum(len(g.get("drop") or []) for g in preview.get("api") or [])
            if not apply:
                return self.send_json(preview)

            api_disabled = 0
            api_groups = preview.get("api") or []
            if api_groups:
                store = load_disabled()
                merged_into = {}
                for g in api_groups:
                    keep = g.get("keep") or {}
                    for d in g.get("drop") or []:
                        dk = d.get("key")
                        if not dk or dk == keep.get("key"):
                            continue
                        site = next((x for x in cfg["sites"] if x.get("key") == dk), None)
                        if not site:
                            continue
                        merged_into[dk] = keep.get("key")
                        d.setdefault("note", "duplicate api -> " + str(keep.get("key")))
                        store[dk] = site
                        cfg["sites"] = [x for x in cfg["sites"] if x.get("key") != dk]
                        api_disabled += 1
                if api_disabled:
                    save_disabled(store)
                    audit("dedupe-api", "%d 个重复接口已停用" % api_disabled)

            removed, freed = 0, 0
            seen = set()
            for g in content:
                for s in g[1:]:
                    p = py_path_of(s)
                    sz = os.path.getsize(p) if p and os.path.exists(p) else 0
                    remove_site(cfg, s, "dup")
                    removed += 1
                    freed += sz
                    seen.add(s.get("key"))
            for entry in preview["name"]:
                for d in entry["drop"]:
                    if d["key"] in seen:
                        continue
                    s = next((x for x in cfg["sites"] if x.get("key") == d["key"]), None)
                    if not s:
                        continue
                    remove_site(cfg, s, "dupname")
                    removed += 1
                    freed += d.get("size") or 0
            if removed or api_disabled:
                save_cfg(cfg, "dedupe")
                audit("dedupe", f"移除 {removed} 个重复站点，停用 {api_disabled} 个重复接口，释放 {freed} 字节")
                try:
                    publish(cfg)
                except Exception:
                    pass
            return self.send_json({"removed": removed, "freed": freed, "apiDisabled": api_disabled, "stats": stats(cfg)})

    def api_dedupe_merge(self, body):
        """手动确认合并：保留 keep，其余 drop 停用（可恢复），并重建发布。"""
        keep_key = str(body.get("keep") or "").strip()
        drops = [str(k).strip() for k in (body.get("drop") or []) if str(k).strip()]
        if not keep_key or not drops:
            return self.send_json({"ok": False, "error": "缺少 keep 或 drop"}, 400)
        with LOCK:
            cfg = load_cfg()
            store = load_disabled()
            kept = next((x for x in cfg["sites"] if x.get("key") == keep_key), None)
            if not kept:
                return self.send_json({"ok": False, "error": "保留源不存在"}, 404)
            moved = 0
            for k in drops:
                if k == keep_key:
                    continue
                site = next((x for x in cfg["sites"] if x.get("key") == k), None)
                if not site:
                    continue
                store[k] = site
                cfg["sites"] = [x for x in cfg["sites"] if x.get("key") != k]
                moved += 1
            if moved:
                save_disabled(store)
                save_cfg(cfg, "dedupe-merge")
                audit("dedupe-merge", "%s 合并 %d 个来源" % (keep_key, moved))
                try:
                    publish(cfg)
                except Exception:
                    pass
        return self.send_json({"ok": True, "moved": moved})

    def api_sites(self, body):
        action = body.get("action")
        key = body.get("key")
        with LOCK:
            cfg = load_cfg()
            site = next((s for s in cfg["sites"] if s.get("key") == key), None)

            if action == "update" and site:
                new_name = str(body.get("name") or "").strip()
                if new_name and new_name != site.get("name"):
                    site["name"] = unique_name({**cfg, "sites": [s for s in cfg["sites"] if s.get("key") != key]}, new_name)
                if "group" in body:
                    site["group"] = str(body.get("group") or "")
                if "searchable" in body:
                    try:
                        site["searchable"] = 1 if int(body.get("searchable")) else 0
                    except Exception:
                        pass
                save_cfg(cfg, "update")
                audit("update", "%s -> %s" % (key, site.get("name")))
                return self.send_json({"ok": True, "site": site_view(site)})

            if action == "rename" and site:
                new_name = str(body.get("name") or "").strip()
                if not new_name:
                    return self.send_json({"error": "名字不能为空"}, 400)
                site["name"] = unique_name({**cfg, "sites": [s for s in cfg["sites"] if s.get("key") != key]}, new_name)
                save_cfg(cfg, "rename")
                audit("rename", f"{key} -> {site['name']}")
                return self.send_json({"ok": True, "sites": [site_view(s) for s in cfg["sites"]]})

            if action == "disable" and site:
                store = {}
                if os.path.exists(DISABLED):
                    try:
                        store = json.load(open(DISABLED, "r", encoding="utf-8"))
                    except Exception:
                        store = {}
                store[key] = site
                atomic_write(DISABLED, json.dumps(store, ensure_ascii=False, indent=2))
                cfg["sites"] = [s for s in cfg["sites"] if s.get("key") != key]
                save_cfg(cfg, "disable")
                audit("disable", str(site.get("name")))
                return self.send_json({"ok": True})

            if action == "enable" and key:
                store = {}
                if os.path.exists(DISABLED):
                    try:
                        store = json.load(open(DISABLED, "r", encoding="utf-8"))
                    except Exception:
                        store = {}
                item = store.pop(key, None)
                if not item:
                    return self.send_json({"error": "该站点不在停用列表"}, 404)
                cfg["sites"].append(item)
                atomic_write(DISABLED, json.dumps(store, ensure_ascii=False, indent=2))
                save_cfg(cfg, "enable")
                audit("enable", str(item.get("name")))
                return self.send_json({"ok": True})

            if action == "delete" and site:
                remove_site(cfg, site, "manual")
                save_cfg(cfg, "delete")
                audit("delete", str(site.get("name")))
                return self.send_json({"ok": True})

            if action == "disabled-list":
                store = {}
                if os.path.exists(DISABLED):
                    try:
                        store = json.load(open(DISABLED, "r", encoding="utf-8"))
                    except Exception:
                        store = {}
                return self.send_json({"disabled": [{"key": k, "name": v.get("name")} for k, v in store.items()]})

            if action == "verdict_batch":
                verdict = str(body.get("verdict") or "").strip()
                op = str(body.get("op") or "").strip()
                if not verdict or op not in ("promote", "demote", "delete"):
                    return self.send_json({"error": "参数不对"}, 400)
                targets = [x for x in cfg["sites"] if str(x.get("js_verdict") or "") == verdict]
                keys = [x.get("key") for x in targets]
                if not keys:
                    return self.send_json({"ok": True, "count": 0})
                if op == "delete" and not body.get("confirm"):
                    return self.send_json({"ok": True, "preview": True, "count": len(keys)})
                changed = 0
                for x in targets:
                    if op == "promote":
                        if (x.get("stage") or "plain") != "promoted":
                            x["stage"] = "promoted"
                            x["stage_view"] = "ok-js"
                            x["promoted_at"] = int(time.time())
                            changed += 1
                    elif op == "demote":
                        if (x.get("stage") or "plain") == "promoted":
                            x["stage"] = "candidate"
                            x.pop("stage_view", None)
                            changed += 1
                if op == "delete":
                    deadset = set(keys)
                    cfg["sites"] = [x for x in cfg["sites"] if x.get("key") not in deadset]
                    changed = len(keys)
                save_cfg(cfg, "js-verdict-" + op)
                audit("js-verdict", "%s %s %d" % (verdict, op, changed))
                return self.send_json({"ok": True, "count": changed})
            if action == "tag_batch":
                tag = str(body.get("tag") or "").strip()
                op = str(body.get("op") or "").strip()
                if not tag or op not in ("check", "promote", "delete"):
                    return self.send_json({"error": "参数不对"}, 400)
                keys = [x.get("key") for x in cfg["sites"] if str(x.get("crawl_tag") or "") == tag]
                if not keys:
                    return self.send_json({"ok": True, "count": 0, "items": []})
                if op == "check":
                    started = start_stage_check(keys[:60])
                    return self.send_json({"ok": True, "count": len(keys[:60]), "started": bool(started)})
                if op == "promote":
                    for x in cfg["sites"]:
                        if str(x.get("crawl_tag") or "") == tag:
                            x["stage"] = "promoted"
                            x["stage_view"] = "ok-crawl"
                            x["promoted_at"] = int(time.time())
                    save_cfg(cfg, "tag-promote")
                    audit("tag-promote", "%s × %d" % (tag, len(keys)))
                    return self.send_json({"ok": True, "count": len(keys)})
                if op == "delete":
                    if not body.get("confirm"):
                        return self.send_json({"ok": True, "preview": True, "count": len(keys),
                                               "items": [{"key": k} for k in keys[:50]]})
                    deadset = set(keys)
                    for x in [y for y in cfg["sites"] if y.get("key") in deadset]:
                        remove_site(cfg, x, "tag-batch")
                    cfg["sites"] = [x for x in cfg["sites"] if x.get("key") not in deadset]
                    save_cfg(cfg, "tag-delete")
                    audit("tag-delete", "%s × %d" % (tag, len(keys)))
                    return self.send_json({"ok": True, "count": len(keys)})

            return self.send_json({"error": "未知操作"}, 400)

    def api_lives(self, body):
        lives = body.get("lives")
        if not isinstance(lives, list):
            return self.send_json({"error": "lives 必须是数组"}, 400)
        cleaned = []
        for it in lives:
            if not isinstance(it, dict):
                continue
            url = str(it.get("url") or "").strip()
            if not url:
                continue
            cleaned.append({
                "name": str(it.get("name") or "直播源").strip(),
                "type": int(it.get("type") or 0),
                "url": url,
                "playerType": int(it.get("playerType") if it.get("playerType") is not None else 1),
            })
        with LOCK:
            cfg = load_cfg()
            cfg["lives"] = cleaned
            save_cfg(cfg, "lives")
            audit("lives", f"{len(cleaned)} 个直播源")
        return self.send_json({"ok": True, "lives": cleaned})

    def api_restore(self, body):
        name = os.path.basename(str(body.get("name") or ""))
        src = os.path.join(BACKUPS, name)
        if not os.path.exists(src):
            return self.send_json({"error": "备份不存在"}, 404)
        with LOCK:
            backup_cfg("before-restore")
            shutil.copy2(src, CFG)
            audit("restore", name)
            cfg = load_cfg()
            publish(cfg)
        return self.send_json({"ok": True, "stats": stats(cfg)})

    def api_bulk(self, body):
        action = str(body.get("action") or "")
        with LOCK:
            cfg = load_cfg()
            store = load_disabled()

            if action == "delete":
                keys = [str(k) for k in (body.get("keys") or []) if k]
                if not keys:
                    return self.send_json({"ok": True, "deleted": 0})
                if not body.get("confirm"):
                    names = [x.get("name") for x in cfg["sites"] if x.get("key") in set(keys)]
                    return self.send_json({"ok": True, "preview": True, "count": len(names), "names": names[:10]})
                deadset = set(keys)
                before = len(cfg["sites"])
                cfg["sites"] = [x for x in cfg["sites"] if x.get("key") not in deadset]
                deleted = before - len(cfg["sites"])
                if deleted:
                    save_cfg(cfg, "bulk-delete")
                    audit("bulk-delete", "%d 个站点" % deleted)
                return self.send_json({"ok": True, "deleted": deleted})

            if action == "disable":
                if body.get("target") == "dead":
                    with LIVE_LOCK:
                        res = dict(LIVE_STATE["results"])
                    keys = [k for k, v in res.items() if v.get("status") == "dead"]
                else:
                    keys = [str(k) for k in (body.get("keys") or [])]
                moved = 0
                for k in keys:
                    site = next((s for s in cfg["sites"] if s.get("key") == k), None)
                    if not site:
                        continue
                    store[k] = site
                    cfg["sites"] = [s for s in cfg["sites"] if s.get("key") != k]
                    moved += 1
                if moved:
                    save_disabled(store)
                    save_cfg(cfg, "bulk-disable")
                    audit("bulk-disable", f"{moved} 个站点")
                    with LIVE_LOCK:
                        for k in keys:
                            LIVE_STATE["results"].pop(k, None)
                return self.send_json({"moved": moved, "stats": stats(cfg)})

            if action == "enable":
                keys = [str(k) for k in (body.get("keys") or [])]
                if body.get("target") == "all":
                    keys = list(store.keys())
                moved = 0
                for k in keys:
                    item = store.pop(k, None)
                    if not item:
                        continue
                    cfg["sites"].append(item)
                    moved += 1
                if moved:
                    save_disabled(store)
                    save_cfg(cfg, "bulk-enable")
                    audit("bulk-enable", f"{moved} 个站点")
                return self.send_json({"moved": moved, "stats": stats(cfg)})

            if action == "delete":
                keys = [str(k) for k in (body.get("keys") or [])]
                moved = 0
                for k in keys:
                    site = next((s for s in cfg["sites"] if s.get("key") == k), None)
                    if site:
                        remove_site(cfg, site, "bulk")
                        moved += 1
                        continue
                    d = store.pop(k, None)
                    if not d:
                        continue
                    p = py_path_of(d)
                    if p and os.path.exists(p):
                        dst = os.path.join(DELETED, now()[:8], "manual")
                        os.makedirs(dst, exist_ok=True)
                        try:
                            shutil.move(p, os.path.join(dst, os.path.basename(p)))
                        except OSError:
                            pass
                    moved += 1
                if moved:
                    save_disabled(store)
                    save_cfg(cfg, "bulk-delete")
                    audit("bulk-delete", f"{moved} 个站点")
                return self.send_json({"moved": moved, "stats": stats(cfg)})

            return self.send_json({"error": "未知操作"}, 400)

    def api_orphans(self, body):
        with LOCK:
            cfg = load_cfg()
            referenced = set()
            for s in cfg["sites"]:
                p = py_path_of(s)
                if p:
                    referenced.add(os.path.basename(p))
            orphans = [f for f in os.listdir(PYDIR) if f.lower().endswith(".py") and f not in referenced]
            if body.get("apply"):
                dst = os.path.join(DELETED, now()[:8], "orphan")
                os.makedirs(dst, exist_ok=True)
                moved = 0
                for f in orphans:
                    try:
                        shutil.move(os.path.join(PYDIR, f), os.path.join(dst, f))
                        moved += 1
                    except OSError:
                        pass
                audit("orphans", f"清理 {moved} 个孤立 py")
                return self.send_json({"moved": moved, "files": orphans})
            return self.send_json({"files": orphans})



# ---------------------------------------------------------------- GitHub star
GH_REPO = "liwei9745/tvbox-lan"


def load_gh():
    try:
        with open(GH_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_gh(d):
    atomic_write(GH_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    try:
        os.chmod(GH_FILE, 0o600)
    except Exception:
        pass


def gh_request(path, token="", method="GET", body=None, timeout=15):
    url = "https://api.github.com" + path
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "tvbox-lan",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except HTTPError as e:
        raw = b""
        try:
            raw = e.read()
        except Exception:
            pass
        try:
            js = json.loads(raw) if raw else {}
        except Exception:
            js = {"message": raw.decode("utf-8", "replace")[:200]}
        return e.code, js


GH_PREFIXES = ("admin/", "tools/jsdev/", "tools/catpaw/", "docs/")
GH_SKIP_RE = re.compile(r"(^|/)(node_modules|__pycache__|\.git|\.store\.json|\.tmp|dist)(/|$)|\.(pyc|tmp|bak)$")


def _git_blob_sha(raw):
    import hashlib as _h
    return _h.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def gh_local_files():
    """扫描工作台托管目录（admin/ tools/jsdev/ docs/），返回 {相对路径: bytes}。"""
    root = os.path.dirname(ADMIN_DIR) if False else ROOT
    out = {}
    for pre in GH_PREFIXES:
        base = os.path.join(ROOT, pre.rstrip("/"))
        if not os.path.isdir(base):
            continue
        for dp, dns, fns in os.walk(base):
            dns[:] = [d for d in dns if d not in ("node_modules", "__pycache__", ".git", "dist")]
            for fn in fns:
                full = os.path.join(dp, fn)
                rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
                if GH_SKIP_RE.search(rel):
                    continue
                if fn == "ui.html":
                    continue
                # NAS 未部署的说明文档不参与工作台同步（避免把远端较新文档回退）
                if rel in ("tools/jsdev/README.md", "tools/jsdev/.gitignore"):
                    continue
                try:
                    raw = open(full, "rb").read()
                    if rel.lower().endswith((".py", ".js", ".mjs", ".md", ".html", ".css", ".json", ".txt", ".yml", ".yaml", ".sh", ".service", ".list", ".tsv")):
                        raw = raw.replace(b"\r\n", b"\n")
                    out[rel] = raw
                except Exception:
                    pass
    return out


def _gh_token():
    return str(load_gh().get("token") or "")


def gh_remote_tree():
    """读取远端 main 的 head 与 tree（只取托管目录内的 blob）。"""
    token = _gh_token()
    code, ref = gh_request("/repos/" + GH_REPO + "/git/ref/heads/main", token)
    if code != 200:
        return None, "读取分支失败（%s）: %s" % (code, str(ref.get("message") or "")[:100])
    head_sha = (ref.get("object") or {}).get("sha") or ""
    code, commit = gh_request("/repos/" + GH_REPO + "/git/commits/" + head_sha, token)
    if code != 200:
        return None, "读取提交失败（%s）" % code
    tree_sha = (commit.get("tree") or {}).get("sha") or ""
    code, tree = gh_request("/repos/" + GH_REPO + "/git/trees/" + tree_sha + "?recursive=1", token)
    if code != 200:
        return None, "读取文件树失败（%s）" % code
    files = {}
    for e in tree.get("tree") or []:
        if e.get("type") != "blob":
            continue
        p = str(e.get("path") or "")
        if any(p.startswith(pre) for pre in GH_PREFIXES):
            files[p] = e.get("sha") or ""
    return {"head": head_sha, "tree": tree_sha,
            "message": (commit.get("message") or "").strip(),
            "date": ((commit.get("author") or {}).get("date") or ""),
            "files": files}, ""


def gh_sync_status():
    remote, err = gh_remote_tree()
    if err:
        return {"ok": False, "error": err, "repo": GH_REPO}
    local = gh_local_files()
    lmap = {p: _git_blob_sha(raw) for p, raw in local.items()}
    rmap = remote["files"]
    added = sorted([p for p in lmap if p not in rmap])
    modified = sorted([p for p in lmap if p in rmap and rmap[p] != lmap[p]])
    # 只读远端独有的文件（NAS 未部署的 docs/旧文件等），不删除、不参与提交
    remote_only = sorted([p for p in rmap if p not in lmap])
    out = {"ok": True, "repo": GH_REPO, "branch": "main", "head": remote["head"],
           "message": remote["message"][:200], "date": remote["date"],
           "token": bool(_gh_token()), "login": load_gh().get("login") or "",
           "added": added, "modified": modified, "deleted": [], "remote_only": remote_only,
           "count": len(added) + len(modified)}
    return out


def gh_sync_push(message):
    token = _gh_token()
    if not token:
        return {"ok": False, "error": "还没有配置 GitHub Token（需要 repo 写权限）"}
    msg = str(message or "").strip() or "chore: 从工作台同步更新"
    remote, err = gh_remote_tree()
    if err:
        return {"ok": False, "error": err}
    local = gh_local_files()
    lmap = {p: _git_blob_sha(raw) for p, raw in local.items()}
    rmap = remote["files"]
    added = [p for p in lmap if p not in rmap]
    modified = [p for p in lmap if p in rmap and rmap[p] != lmap[p]]
    deleted = []
    if not (added or modified):
        return {"ok": True, "pushed": False, "note": "没有变更，无需提交", "head": remote["head"]}
    from urllib.parse import quote as _q
    entries = []
    import base64 as _b64
    for p in added + modified:
        code, blob = gh_request("/repos/" + GH_REPO + "/git/blobs", token, method="POST",
                                body={"content": _b64.b64encode(local[p]).decode(), "encoding": "base64"})
        if code not in (200, 201):
            return {"ok": False, "error": "上传 %s 失败（%s）: %s" % (p, code, str(blob.get("message") or "")[:80])}
        entries.append({"path": p, "mode": "100644", "type": "blob", "sha": blob.get("sha")})
    for p in deleted:
        entries.append({"path": p, "mode": "100644", "type": "blob", "sha": None})
    code, tree = gh_request("/repos/" + GH_REPO + "/git/trees", token, method="POST",
                            body={"base_tree": remote["tree"], "tree": entries})
    if code not in (200, 201):
        return {"ok": False, "error": "创建 tree 失败（%s）: %s" % (code, str(tree.get("message") or "")[:100])}
    code, commit = gh_request("/repos/" + GH_REPO + "/git/commits", token, method="POST",
                              body={"message": msg, "tree": tree.get("sha"), "parents": [remote["head"]]})
    if code not in (200, 201):
        return {"ok": False, "error": "创建提交失败（%s）: %s" % (code, str(commit.get("message") or "")[:100])}
    csha = commit.get("sha")
    code, ref = gh_request("/repos/" + GH_REPO + "/git/refs/heads/main", token, method="PATCH", body={"sha": csha})
    if code not in (200, 201):
        return {"ok": False, "error": "更新分支失败（%s）: %s" % (code, str(ref.get("message") or "")[:100])}
    try:
        audit("github", "推送 %d 个文件: %s" % (len(entries), msg[:60]))
    except Exception:
        pass
    return {"ok": True, "pushed": True, "commit": csha,
            "url": "https://github.com/" + GH_REPO + "/commit/" + str(csha),
            "files": len(entries), "added": len(added), "modified": len(modified), "deleted": len(deleted)}

def gh_public():
    d = load_gh()
    token = str(d.get("token") or "")
    out = {"repo": GH_REPO, "configured": bool(token), "login": d.get("login") or "",
           "starred": None, "count": d.get("count"), "checked": d.get("checked"), "error": ""}
    now = int(time.time())
    if not out["count"] or now - int(d.get("checked") or 0) > 300:
        code, js = gh_request("/repos/" + GH_REPO)
        if code == 200:
            out["count"] = int(js.get("stargazers_count") or 0)
            d["count"] = out["count"]
            d["checked"] = now
            save_gh(d)
        else:
            out["error"] = "计数获取失败: %s" % str(js.get("message") or code)[:80]
    if token:
        code, js = gh_request("/user", token)
        if code == 200:
            out["login"] = js.get("login") or ""
            d["login"] = out["login"]
            save_gh(d)
        elif code == 401:
            out["error"] = "Token 无效或已过期"
            out["configured"] = False
        code2, _ = gh_request("/user/starred/" + GH_REPO, token)
        if code2 == 204:
            out["starred"] = True
        elif code2 == 404:
            out["starred"] = False
        elif code2 == 401:
            out["error"] = "Token 无权访问（需要 public_repo 权限）"
    return out


def api_star(self, body):
    act = str(body.get("action") or "status")
    d = load_gh()
    if act == "token":
        token = str(body.get("token") or "").strip()
        if not token:
            return self.send_json({"ok": False, "error": "Token 为空"}, 400)
        code, js = gh_request("/user", token)
        if code != 200:
            return self.send_json({"ok": False, "error": "Token 校验失败（%s）: %s"
                                   % (code, str(js.get("message") or "")[:80])}, 400)
        d["token"] = token
        d["login"] = js.get("login") or ""
        save_gh(d)
        audit("star", "保存 token")
        return self.send_json({"ok": True, "login": d["login"]})
    if act == "forget":
        d.pop("token", None)
        d.pop("login", None)
        save_gh(d)
        return self.send_json({"ok": True})
    token = str(d.get("token") or "")
    if not token:
        return self.send_json({"ok": False, "error": "还没有配置 GitHub Token"}, 400)
    if act == "star":
        code, js = gh_request("/user/starred/" + GH_REPO, token, method="PUT", body={})
        if code in (204, 200):
            audit("star", "已 star")
            return self.send_json({"ok": True, "starred": True})
        return self.send_json({"ok": False, "error": "Star 失败（%s）: %s"
                               % (code, str(js.get("message") or "")[:100])}, 400)
    if act == "unstar":
        code, js = gh_request("/user/starred/" + GH_REPO, token, method="DELETE")
        if code in (204, 200):
            return self.send_json({"ok": True, "starred": False})
        return self.send_json({"ok": False, "error": "取消 Star 失败（%s）" % code}, 400)
    return self.send_json(gh_public())


# ---------------------------------------------------------------- 发布快照 / 回滚
def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return default if default is not None else {}


def _write_bytes(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def current_version():
    return _read_json(CURRENT_V, {}) or {}


def list_versions(limit=20):
    out = []
    if not os.path.isdir(VERSIONS):
        return out
    for name in sorted(os.listdir(VERSIONS), reverse=True)[:limit]:
        d = os.path.join(VERSIONS, name)
        if not os.path.isdir(d):
            continue
        meta = _read_json(os.path.join(d, "manifest.json"), {}) or {}
        out.append({"id": name, "tag": meta.get("tag") or "", "ts": meta.get("ts") or 0,
                    "counts": meta.get("counts") or {}, "size": sum((meta.get("files") or {}).values())})
    return out


def snapshot_publish(tag="edit"):
    """把当前 www/ 里的发布文件冻结成一个不可变版本（Capistrano 式 release + 指针）。"""
    try:
        os.makedirs(VERSIONS, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        vid, n = stamp, 1
        while os.path.exists(os.path.join(VERSIONS, vid)):
            vid = "%s-%d" % (stamp, n)
            n += 1
        d = os.path.join(VERSIONS, vid)
        os.makedirs(d)
        meta = {"id": vid, "tag": tag, "ts": int(time.time()), "files": {}, "counts": {}, "sha": ""}
        for fn in PUB_FILES:
            src = os.path.join(WWW, fn)
            if not os.path.exists(src):
                continue
            data = open(src, "rb").read()
            _write_bytes(os.path.join(d, fn), data)
            meta["files"][fn] = len(data)
            try:
                meta["counts"][fn] = len((json.loads(data.decode("utf-8-sig")) or {}).get("sites") or [])
            except Exception:
                pass
        h = hashlib.sha256()
        for fn in PUB_FILES:
            p = os.path.join(d, fn)
            if os.path.exists(p):
                h.update(open(p, "rb").read())
        meta["sha"] = h.hexdigest()[:16]
        cur = current_version()
        if cur.get("sha") == meta["sha"]:
            shutil.rmtree(d, ignore_errors=True)
            return None
        atomic_write(os.path.join(d, "manifest.json"), json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
        atomic_write(CURRENT_V, json.dumps({"id": vid, "ts": meta["ts"], "tag": tag, "sha": meta["sha"]}, ensure_ascii=False) + "\n")
        # 只留最近 60 个版本
        vers = sorted(os.listdir(VERSIONS))
        for old in vers[:-60]:
            shutil.rmtree(os.path.join(VERSIONS, old), ignore_errors=True)
        return meta
    except Exception:
        return None


def rollback_version(vid):
    d = os.path.join(VERSIONS, str(vid))
    if not os.path.isdir(d):
        raise RuntimeError("版本不存在")
    restored = []
    for fn in PUB_FILES:
        src = os.path.join(d, fn)
        if os.path.exists(src):
            _write_bytes(os.path.join(WWW, fn), open(src, "rb").read())
            restored.append(fn)
    meta = _read_json(os.path.join(d, "manifest.json"), {}) or {}
    atomic_write(CURRENT_V, json.dumps({"id": vid, "ts": int(time.time()),
                                        "tag": "rollback:" + str(meta.get("tag") or "")},
                                       ensure_ascii=False) + "\n")
    return restored


# ---------------------------------------------------------------- 连续采样 / 自动转正
def load_rollout():
    d = _read_json(ROLLOUT, {}) or {}
    out = {"auto": bool(d.get("auto")), "days": int(d.get("days") or 7),
           "per_day": int(d.get("per_day") or 3), "interval": int(d.get("interval") or 1800),
           "min_gap": int(d.get("min_gap") or 1800), "jitter": int(d.get("jitter") or 300),
           "last_run": int(d.get("last_run") or 0), "min_samples": int(d.get("min_samples") or 0)}
    if not out["min_samples"]:
        out["min_samples"] = out["days"] * out["per_day"]
    return out


def save_rollout(d):
    atomic_write(ROLLOUT, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def append_samples(rows):
    try:
        os.makedirs(os.path.dirname(SAMPLES), exist_ok=True)
        with open(SAMPLES, "a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    except Exception:
        pass


def read_samples(limit=6000):
    out = []
    try:
        with open(SAMPLES, "r", encoding="utf-8") as fh:
            for line in fh.readlines()[-limit:]:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    except Exception:
        pass
    return out


def streak_of(key, days, per_day, samples=None):
    """返回最近 N 天里"每天至少 per_day 次且全通过"的达标情况。"""
    samples = samples if samples is not None else read_samples()
    import datetime as _dt
    today = _dt.date.today()
    want = [(today - _dt.timedelta(days=i)).isoformat() for i in range(days)]
    days_map = {d: {"n": 0, "ok": 0, "fail": 0} for d in want}
    for rec in samples:
        if rec.get("key") != key:
            continue
        try:
            d = _dt.date.fromtimestamp(int(rec.get("ts") or 0)).isoformat()
        except Exception:
            continue
        if d not in days_map:
            continue
        days_map[d]["n"] += 1
        if rec.get("ok"):
            days_map[d]["ok"] += 1
        else:
            days_map[d]["fail"] += 1
    ok_days = 0
    for d in want:
        st = days_map[d]
        if st["n"] >= per_day and st["fail"] == 0:
            ok_days += 1
        else:
            break
    total = sum(v["n"] for v in days_map.values())
    fails = sum(v["fail"] for v in days_map.values())
    return {"days_ok": ok_days, "days_need": days, "samples": total,
            "min_samples": days * per_day, "fails": fails,
            "qualified": ok_days >= days and fails == 0, "today": days_map[today.isoformat()]}


def last_sample_ts(samples=None):
    out = {}
    for rec in (samples if samples is not None else read_samples()):
        k = rec.get("key")
        ts = int(rec.get("ts") or 0)
        if k and ts > out.get(k, 0):
            out[k] = ts
    return out


def monitor_once(limit=30):
    """采样一轮：已转正的 + 候选区的，写 samples.jsonl，并按规则自动升降。"""
    ro = load_rollout()
    with LOCK:
        cfg = load_cfg()
    all_targets = [x for x in cfg["sites"] if (x.get("stage") or "") in ("promoted", "candidate")]
    # 限速：同一源两次采样间隔 >= min_gap（带 ±jitter 抖动），避免集体踩同一个 CDN
    last = last_sample_ts()
    now_ts = int(time.time())
    due = []
    for x in all_targets:
        k = x.get("key")
        gap = ro["min_gap"] + random.randint(0, max(0, ro["jitter"]))
        if now_ts - int(last.get(k, 0)) >= gap:
            due.append(x)
    random.shuffle(due)
    targets = due[:limit]
    rows = []
    for site in targets:
        res = _stage_check_one(site.get("key"))
        rows.append({"ts": int(time.time()), "key": site.get("key"), "verdict": res.get("verdict"),
                     "server_ok": res.get("server_ok"), "direct_ok": res.get("direct_ok"),
                     "seg_ok": res.get("seg_ok"),
                     "ok": res.get("verdict") in ("dual", "client302", "server")})
    append_samples(rows)
    changed = False
    if ro["auto"]:
        samples = read_samples()
        now = int(time.time())
        for site in targets:
            k = site.get("key")
            st = streak_of(k, ro["days"], ro["per_day"], samples)
            stage = (site.get("stage") or "")
            if stage == "candidate" and st["qualified"]:
                site["stage"] = "promoted"
                site["stage_view"] = "ok"
                site["promoted_at"] = now
                site["auto"] = True
                changed = True
                audit("auto-promote", k)
            elif stage == "promoted" and st["fails"] > 0 and site.get("auto"):
                site["stage"] = "candidate"
                site["auto"] = False
                changed = True
                audit("auto-demote", k)
    ro["last_run"] = int(time.time())
    save_rollout(ro)
    if changed:
        with LOCK:
            save_cfg(cfg, "auto-rollout")
    return len(rows), changed


def monitor_loop(stop):
    while not stop.is_set():
        try:
            interval = max(300, load_rollout()["interval"])
            if stop.wait(interval):
                return
            if not task_enabled("monitor"):
                continue
            monitor_once()
        except Exception:
            if stop.wait(300):
                return


# ---------------------------------------------------------------- 深度扫描（多线路/多集/多策略）
DEEP = {"running": False, "done": 0, "total": 0, "started": None, "finished": None, "summary": {}}
DEEP_LOCK = threading.Lock()


def load_deep():
    d = _read_json(DEEP_FILE, {})
    if not isinstance(d, dict) or "items" not in d:
        return {"items": {}, "updated": None, "summary": {}}
    return d


def save_deep(d):
    d["updated"] = int(time.time())
    atomic_write(DEEP_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def _tier_of(res):
    if res.get("local"):
        return "local"
    if res.get("parse"):
        return "parse"
    srv, cli, hls, seg = res.get("server_ok"), res.get("direct_ok"), res.get("hls"), res.get("seg_ok")
    if srv and cli and (seg or not hls):
        return "direct"
    if srv and not cli:
        return "proxy"
    if cli and not srv:
        return "client"
    if srv or cli:
        return "weak"
    return "dead"


def _probe_media(url, headers=None, timeout=30):
    """调用宿主 ffprobe 服务，判断能不能真正解码"""
    try:
        q = "?url=" + quote(url, safe="")
        if headers:
            q += "&h=" + quote(base64.b64encode(json.dumps(headers).encode()).decode(), safe="")
        with urlopen(MEDIA_PROBE + "/probe" + q, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception as e:
        return {"ok": None, "error": "%s: %s" % (type(e).__name__, str(e)[:80]),
                "error_code": "PROBE_UNAVAILABLE"}


_MEDIA_HARD_FAIL_CODES = frozenset({
    "FFMPEG_INVALID_DATA", "NO_STREAMS", "HTTP_UNAUTHORIZED", "HTTP_FORBIDDEN",
    "HTTP_NOT_FOUND", "HTTP_4XX", "HTTP_5XX",
})
_MEDIA_PROBE_ENV_CODES = frozenset({
    "FFPROBE_NOT_FOUND", "PROBE_UNAVAILABLE", "FFMPEG_TIMEOUT", "NETWORK",
})


def _should_downgrade_probe(probe, hls):
    """Only hard media failures downgrade a tier; probe/environment failures do not.

    Mirrors the old behaviour for legacy probe responses that have no error_code:
    non-HLS unknown failures downgrade, HLS unknown failures stay unless the error
    text names codec/invalid-data problems.
    """
    if not isinstance(probe, dict) or probe.get("ok") is not False:
        return False
    code = str(probe.get("error_code") or "").upper()
    if code in _MEDIA_HARD_FAIL_CODES:
        return True
    if code in _MEDIA_PROBE_ENV_CODES:
        return False
    err = str(probe.get("error") or "").lower()
    if any(m in err for m in ("invalid data", "no streams", "could not find codec",
                              "server returned 4", "server returned 5",
                              "http error 4", "http error 5", "codec")):
        return True
    return not bool(hls)


def _deep_check_one(key, max_lines=2, max_eps=2):
    out = {"key": key, "tier": "dead", "score": 0, "l1": False, "l2": False, "l3": False,
           "server_ok": False, "direct_ok": False, "seg_ok": False, "hls": False,
           "codec": "", "url": "", "fail": "", "tried": 0, "checked": int(time.time()),
           "attempts": []}
    try:
        h = _pj(PLAYER_INTERNAL + "/api/home", {"key": key}, 60)
        lst = h.get("list") or []
        if not lst:
            c = _pj(PLAYER_INTERNAL + "/api/category", {"key": key, "tid": "", "pg": "1"}, 60)
            lst = c.get("list") or []
        if not lst:
            out["fail"] = "L1 首页/分类无内容"
            return out
        out["l1"] = True
        d = _pj(PLAYER_INTERNAL + "/api/detail", {"key": key, "id": str(lst[0].get("vod_id") or "")}, 60)
        lines = ((d.get("vod") or {}).get("lines") or [])
        if not lines:
            out["fail"] = "L2 无线路"
            return out
        out["l2"] = True
        best = None
        for line in lines[:max_lines]:
            eps = (line.get("episodes") or [])[:max_eps]
            for ep in eps:
                out["tried"] += 1
                p = _pj(PLAYER_INTERNAL + "/api/play",
                        {"key": key, "flag": line.get("name") or "", "id": ep.get("url") or ""}, 90)
                url = str(p.get("url") or "")
                mode = str(p.get("mode") or "")
                at = {"line": line.get("name") or "", "url": url, "mode": mode, "headers": None,
                      "server": False, "client": False, "seg": False, "hls": False,
                      "codec": "", "ct": "", "err": ""}
                if not url:
                    at["err"] = "播放地址为空"
                    out["attempts"].append(at)
                    continue
                if _is_private_host(url):
                    out["local"] = True
                    at["err"] = "内网地址"
                    out["attempts"].append(at)
                    continue
                if mode == "parse":
                    out["parse"] = True
                    at["err"] = "需解析"
                    out["attempts"].append(at)
                    continue
                hdr = p.get("header") or {}
                if isinstance(hdr, str):
                    try:
                        hdr = json.loads(hdr)
                    except Exception:
                        hdr = {}
                at["headers"] = hdr if isinstance(hdr, dict) else {}
                srv = _fetch_head(url, hdr if isinstance(hdr, dict) else {})
                cli = _fetch_head(url, {})
                at["server"] = bool(srv["ok"] and _media_like(srv))
                at["client"] = bool(cli["ok"] and _media_like(cli))
                at["ct"] = cli["ct"] or srv["ct"]
                body = cli["body"] or srv["body"] or b""
                at["hls"] = ("mpegurl" in (at["ct"] or "").lower()) or (".m3u8" in url.lower()) \
                            or body[:7].upper() == b"#EXTM3U"
                if at["hls"]:
                    at["codec"] = _hls_codec(body)
                    seg = _hls_first_seg(cli["final"] or url, body, hdr if isinstance(hdr, dict) else {})
                    if seg:
                        sg = _fetch_head(seg, {}, rng="bytes=0-2047")
                        at["seg"] = bool(sg["ok"] and len(sg["body"] or b"") > 0)
                at["score"] = (20 if at["server"] else 0) + (30 if at["client"] else 0) + \
                              (20 if (at["seg"] or not at["hls"]) else 0) + \
                              (10 if at["codec"] in ("", "h264") else 0)
                out["attempts"].append(at)
                if best is None or at["score"] > best["score"]:
                    best = at
                if best and best["score"] >= 70:
                    break
            if best and best["score"] >= 70:
                break
        if best:
            out["l3"] = True
            out.update(server_ok=best["server"], direct_ok=best["client"],
                       seg_ok=best["seg"], hls=best["hls"], codec=best["codec"],
                       url=best["url"], score=best["score"])
            out["tier"] = _tier_of(out)
            try:
                pr = _probe_media(best["url"], best.get("headers") or {})
                out["probe_ok"] = pr.get("ok")
                out["probe_error_code"] = str(pr.get("error_code") or "")
                out["probe"] = {k: pr.get(k) for k in ("video", "audio", "width", "height", "fps",
                                                        "bit_rate", "format", "duration", "error",
                                                        "error_code", "elapsed_ms")
                                if pr.get(k) not in (None, "")}
                if "error" in out["probe"]:
                    out["probe"]["error"] = _redact_urls(out["probe"]["error"])[:300]
                if out["tier"] in ("direct", "client") and _should_downgrade_probe(pr, out.get("hls")):
                    err = _redact_urls(str(pr.get("error") or "") or str(pr.get("error_code") or ""))
                    out["tier"] = "weak"
                    out["fail"] = "能拉到但解不了码：" + err[-90:]
                    out["score"] = max(0, int(out.get("score") or 0) - 20)
            except Exception:
                pass
            if out["tier"] == "weak" and out.get("fail"):
                pass  # keep the concrete ffprobe/probe error for diagnosis
            elif out["tier"] in ("dead", "weak"):
                out["fail"] = "拉不到媒体（%d 次尝试）" % out["tried"]
        else:
            out["tier"] = "parse" if out.get("parse") else ("local" if out.get("local") else "dead")
            out["fail"] = out["fail"] or "所有线路都没拿到可播地址"
    except Exception as e:
        out["fail"] = "%s: %s" % (type(e).__name__, str(e)[:90])
    return out


def _player_site(site):
    return source_kind_of(site) == "py" and _source_location(site) == "local"


def start_deepscan(keys=None, workers=4, force=False):
    d0 = load_deep()
    if not force and not keys and d0.get("updated") and time.time() - int(d0["updated"]) < 600:
        return "cooldown"
    with LOCK:
        cfg = load_cfg()
    allkeys = [x.get("key") for x in cfg["sites"] if x.get("key") and _player_site(x)]
    targets = [k for k in keys if k in allkeys] if keys else allkeys
    if not targets:
        return False
    with DEEP_LOCK:
        if DEEP["running"]:
            return False
        DEEP.update(running=True, done=0, total=len(targets), started=now(), finished=None, summary={})
    audit("deepscan", "%d 个源" % len(targets))

    def worker():
        from concurrent.futures import ThreadPoolExecutor
        try:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(_deep_check_one, k): k for k in targets}
                for fut in as_completed(futs):
                    k = futs[fut]
                    try:
                        res = fut.result()
                    except Exception as e:
                        res = {"key": k, "tier": "dead", "fail": str(e)[:80], "checked": int(time.time())}
                    with LOCK:
                        d = load_deep()
                        items = d.get("items") or {}
                        items[k] = res
                        d["items"] = items
                        summ = {}
                        for v in items.values():
                            summ[v.get("tier") or "dead"] = summ.get(v.get("tier") or "dead", 0) + 1
                        d["summary"] = summ
                        save_deep(d)
                    with DEEP_LOCK:
                        DEEP["done"] += 1
                        DEEP["summary"] = summ
        finally:
            with DEEP_LOCK:
                DEEP["running"] = False
                DEEP["finished"] = now()
            try:
                with LOCK:
                    d = load_deep()
                    rs = [v for v in (d.get("items") or {}).values() if isinstance(v, dict)]
                got = sum(1 for v in rs if v.get("tier") in ("direct", "client"))
                record_add("deep", "深度扫描", len(rs), got, len(rs) - got)
            except Exception:
                pass
    threading.Thread(target=worker, daemon=True).start()
    return True


def _deep_count():
    d = load_deep().get("items") or {}
    return sum(1 for v in d.values()
               if (v or {}).get("tier") in ("direct", "client")
               and int((v or {}).get("score") or 0) >= 50)


def load_tvverify():
    d = _read_json(TVVERIFY_FILE, {}) or {}
    return d if isinstance(d, dict) and "items" in d else {"items": {}, "updated": None}


def save_tvverify(d):
    d["updated"] = int(time.time())
    atomic_write(TVVERIFY_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def load_netprobe():
    d = _read_json(NETPROBE_FILE, {}) or {}
    return {"mode": d.get("mode") or "direct",
            "proxy": d.get("proxy") or "http://192.168.100.2:7890",
            "auth": bool(d.get("auth")),
            "user": d.get("user") or "",
            "pass": d.get("pass") or "",
            "last": d.get("last") or {}}


def _settings_proxy():
    try:
        v = (load_settings().get("net") or {}).get("proxy_url")
        return str(v).strip() if v is not None else None
    except Exception:
        return None


def net_proxy_url(cfg=None):
    cfg = cfg or load_netprobe()
    ov = _settings_proxy()
    if ov is not None and ov != "":
        return ov
    if ov == "":
        return ""
    base = cfg.get("proxy") or ""
    if not base:
        return ""
    if "@" in base.split("://")[-1]:
        return base
    if cfg.get("auth") and cfg.get("user"):
        u = urlparse(base)
        return "%s://%s:%s@%s" % (u.scheme, quote(str(cfg["user"]), safe=""),
                                  quote(str(cfg["pass"] or ""), safe=""), u.netloc)
    return base


def save_netprobe(d):
    atomic_write(NETPROBE_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def _egress_ip(proxy=None, timeout=8):
    try:
        headers = {"User-Agent": "curl/8"}
        use_proxy = {}
        if proxy:
            u = urlparse(proxy)
            if u.username:
                tok = base64.b64encode(("%s:%s" % (unquote(u.username), unquote(u.password or ""))).encode()).decode()
                headers["Proxy-Authorization"] = "Basic " + tok
                hostport = "%s://%s:%s" % (u.scheme, u.hostname, u.port)
                use_proxy = {"http": hostport, "https": hostport}
            else:
                use_proxy = {"http": proxy, "https": proxy}
        opener = build_opener(ProxyHandler(use_proxy), HTTPSHandler(context=_SSL))
        req = Request("http://ip.3322.net/", headers=headers)
        with opener.open(req, timeout=timeout) as r:
            return (r.read(64) or b"").decode("utf-8", "replace").strip()
    except Exception:
        return ""

def tv_client_pkg():
    try:
        tvcfg = load_settings().get("tv") or {}
        return str(tvcfg.get("client") or "fongmi")
    except Exception:
        return "fongmi"


def start_tvverify(host, keys, client=None):
    client = client or tv_client_pkg()
    pkg = "com.arcanetv.app" if client in ("arcane", "arcanetv") else "com.fongmi.android.tv"
    with LOCK:
        cfg = load_cfg()
    names = {x.get("key"): x.get("name") for x in cfg["sites"]}
    keys = [k for k in keys if k and k in names][:40]
    if not keys:
        return False
    with TVVERIFY_LOCK:
        if TVVERIFY["running"]:
            return False
        TVVERIFY.update(running=True, done=0, total=len(keys), host=host, started=now(), current="")
    audit("tvverify", "%s 共 %d 站" % (host, len(keys)))

    def worker():
        try:
            for k in keys:
                with TVVERIFY_LOCK:
                    TVVERIFY["current"] = names.get(k) or k
                try:
                    url = (ADB_AGENT + "/tvverify?host=" + quote(host, safe="")
                           + "&site=" + quote(names.get(k) or "", safe="") + "&key=" + quote(k, safe="")
                           + "&pkg=" + quote(pkg, safe=""))
                    with urlopen(Request(url, headers={"User-Agent": "tvbox-admin"}), timeout=260) as r:
                        data = json.loads(r.read())
                    res = data.get("result") or {}
                except Exception as e:
                    res = {"verdict": "error", "error": str(e)[:120]}
                with LOCK:
                    d = load_tvverify()
                    items = d.get("items") or {}
                    items[k] = {"verdict": res.get("verdict") or "error",
                                "frames": res.get("frames") or 0,
                                "fatal": (res.get("fatal") or [])[-3:],
                                "error": res.get("error") or "",
                                "ts": int(time.time()), "host": host,
                                "name": names.get(k) or k}
                    d["items"] = items
                    save_tvverify(d)
                    # 自动转正/禁用
                    cfg2 = load_cfg()
                    site = next((x for x in cfg2["sites"] if x.get("key") == k), None)
                    if site is not None:
                        v = items[k]["verdict"]
                        if v in ("ok", "fail"):
                            health_update(k, v == "ok")  # ADB/device "error" is infra, not playback
                        if v == "ok" and (site.get("stage") or "") != "promoted":
                            site["stage"] = "promoted"
                            site["stage_view"] = "ok-engine"
                            site["promoted_at"] = int(time.time())
                            save_cfg(cfg2, "tvverify-ok")
                        elif v == "fail":
                            site["tv_fails"] = int(site.get("tv_fails") or 0) + 1
                            if site["tv_fails"] >= 2 and (site.get("stage") or "") != "rejected":
                                site["stage"] = "rejected"
                                save_cfg(cfg2, "tvverify-reject")
                            else:
                                save_cfg(cfg2, "tvverify-fail")
                with TVVERIFY_LOCK:
                    TVVERIFY["done"] += 1
        finally:
            with TVVERIFY_LOCK:
                TVVERIFY["running"] = False
                TVVERIFY["current"] = ""
    threading.Thread(target=worker, daemon=True).start()
    return True


def name_map():
    m = {}
    try:
        with LOCK:
            cfg = load_cfg()
        for x in cfg.get("sites") or []:
            if x.get("key"):
                m[x["key"]] = x.get("name") or x["key"]
    except Exception:
        pass
    try:
        for fn in sorted(os.listdir(BACKUPS), reverse=True)[:40]:
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(BACKUPS, fn), "r", encoding="utf-8-sig") as fh:
                    d = json.load(fh)
                for x in (d.get("sites") or []):
                    k = x.get("key")
                    if k and k not in m:
                        m[k] = x.get("name") or k
            except Exception:
                continue
    except Exception:
        pass
    return m


def _engine_json(path, payload=None, timeout=25):
    data = None
    headers = {"User-Agent": "tvbox-admin"}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = Request(ENGINE_BASE + path, data=data, headers=headers)
    with urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


PAN_HINTS = ("夸克", "阿里云盘", "阿里", "UC", "115", "天翼", "百度网盘", "迅雷", "网盘", "玩偶")


URL_RE = re.compile(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+")
PAN_RE = re.compile(r"(quark|115|baidu|aliyundrive|alipan|guangyapan|drive\.uc|cloud\.189|pan\.)", re.I)
CMS_RE = re.compile(r"(provide/vod|/api\.php)", re.I)


def load_bundles():
    d = _read_json(BUNDLES_FILE, {}) or {}
    return d if isinstance(d, dict) and "items" in d else {"items": {}}


def save_bundles(d):
    atomic_write(BUNDLES_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def mask_url(u):
    try:
        p = urlparse(str(u or ""))
        if p.username:
            host = p.hostname or ""
            if p.port:
                host += ":" + str(p.port)
            return p.scheme + "://***:***@" + host + (p.path or "") + (("?" + p.query) if p.query else "")
    except Exception:
        pass
    return u


def _bundle_fetch(url, timeout=60, limit=40 * 1024 * 1024):
    """支持 URL 内嵌 basic auth（https://user:pass@host/…）；自动加 Authorization 头。"""
    from urllib.parse import unquote as _uq
    p = urlparse(str(url))
    headers = {"User-Agent": BARE_UA}
    clean = url
    if p.username is not None:
        tok = base64.b64encode(("%s:%s" % (_uq(p.username or ""), _uq(p.password or ""))).encode()).decode()
        headers["Authorization"] = "Basic " + tok
        host = p.hostname or ""
        if p.port:
            host += ":" + str(p.port)
        clean = p._replace(netloc=host).geturl()
    req = Request(clean, headers=headers)
    with urlopen(req, timeout=timeout) as r:
        raw = r.read(limit)
    return raw


JS_BAD_HOSTS = ("baomitu.com", "cdnjs.cloudflare.com", "unpkg.com", "jsdelivr.net", "googleapis.com",
                "gstatic.com", "bootcdn.net", "staticfile.org", "51.la", "hm.baidu.com", "cnzz.com")
JS_BAD_NAMES = ("antd", "axios", "dayjs", "jquery", "lodash", "vue", "react", "polyfill", "vendor",
                "chunk", "runtime", "main.", "app.", "index.", "bundle", "umd", "moment", "echarts")


JS_SPIDER_SIGNS = ("homeContent", "categoryContent", "detailContent", "playerContent", "searchContent",
                   "class Spider", "class MySpider", "var rule", "rule =", "__JS__", "js2Proxy",
                   "csp_", "catvod", "spider")


def probe_js(url, limit=300 * 1024):
    """抓取 JS 头部判断类型：spider / encrypted / lib / unknown。"""
    try:
        raw = _bundle_fetch(url, timeout=25, limit=limit)
    except Exception as e:
        return {"kind": "error", "error": str(e)[:80], "size": 0}
    text = raw.decode("utf-8", "replace")
    head = text[:2000]
    if head.startswith("ENC1:") or head.startswith("ENC2:") or "ENC1:" in head[:20]:
        return {"kind": "encrypted", "size": len(raw)}
    low = text.lower()
    if any(sig.lower() in low for sig in JS_SPIDER_SIGNS):
        return {"kind": "spider", "size": len(raw)}
    if len(raw) < 2048 and ("function" not in low):
        return {"kind": "unknown", "size": len(raw)}
    return {"kind": "lib", "size": len(raw)}


def js_looks_spider(u):
    low = str(u or "").lower().split("?")[0]
    if not low.endswith(".js"):
        return False
    host = ""
    try:
        host = (urlparse(u).hostname or "").lower()
    except Exception:
        host = ""
    if any(h in host for h in JS_BAD_HOSTS):
        return False
    base = low.rsplit("/", 1)[-1]
    if any(n in base for n in JS_BAD_NAMES):
        return False
    if any(k in low for k in ("spider", "crawler", "catvod", "tvbox", "/js/")):
        return True
    return host.startswith("js.") or host.startswith("api.")


def cms_looks_real(u):
    low = str(u or "").lower()
    if "example.com" in low:
        return False
    if "dsxt/api.php" in low:
        return False
    if "provide/vod" in low:
        return True
    if low.endswith("/api.php") or low.endswith("/api.php/"):
        return True
    return False


def bundle_harvest(bid, name, url):
    """下载 WebHome/CatVod JS 包 → 校验 md5 → 提取 URL 分类 → 返回统计。"""
    url = str(url or "").strip()
    if not url.startswith("http"):
        return {"error": "地址必须是 http(s)"}
    md5_expect = ""
    js_url = url
    if url.lower().endswith(".md5"):
        js_url = url[:-4]
        try:
            md5_expect = _bundle_fetch(url, timeout=30, limit=4096).decode("utf-8", "replace").strip().split()[0].lower()
        except Exception as e:
            return {"error": "md5 下载失败: %s" % str(e)[:60]}
    try:
        raw = _bundle_fetch(js_url)
    except Exception as e:
        return {"error": "JS 下载失败: %s" % str(e)[:60]}
    md5_real = hashlib.md5(raw).hexdigest()
    text = raw.decode("utf-8", "replace").replace("\\/", "/").replace('\\"', '"')
    webhome = ("websiteBundle" in text) or ("webhome" in text.lower() and "website" in text.lower())
    urls = sorted(set(m.group(0).rstrip(".,;)}]") for m in URL_RE.finditer(text)))
    stats = {"pan": 0, "cms": 0, "js": 0, "api": 0, "video": 0, "other": 0}
    cms, pan, js = [], [], []
    for u in urls:
        host = ""
        try:
            host = urlparse(u).hostname or ""
        except Exception:
            pass
        if CMS_RE.search(u) and not cms_looks_real(u):
            stats["other"] += 1
        elif CMS_RE.search(u):
            stats["cms"] += 1
            cms.append(u)
        elif u.split("?")[0].endswith(".js"):
            if js_looks_spider(u):
                stats["js"] += 1
                js.append(u)
            else:
                stats["other"] += 1
        elif PAN_RE.search(host) or PAN_RE.search(u[:120]):
            stats["pan"] += 1
            pan.append(u)
        elif host.startswith("api.") or host.startswith("webapi.") or host.startswith("v3-"):
            stats["api"] += 1
        elif re.search(r"(miguvideo|iqiyi|qq\.com|bilibili|ixigua|youku|mgtv|360kan|douyu)", host):
            stats["video"] += 1
        else:
            stats["other"] += 1
    return {"ok": True, "id": bid, "name": name, "url": url, "js_url": js_url,
            "size": len(raw), "md5": md5_real, "md5_expect": md5_expect,
            "md5_ok": (md5_real == md5_expect) if md5_expect else None,
            "urls": len(urls), "stats": stats,
            "cms": cms[:80], "pan": pan[:40], "js": js[:120],
            "webhome": bool(webhome), "kind": "webhome" if webhome else "config",
            "ts": int(time.time())}


def load_views():
    d = _read_json(VIEWS_FILE, {}) or {}
    return d if isinstance(d, dict) and "items" in d else {"items": {}}


def save_views(d):
    atomic_write(VIEWS_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def builtin_views():
    with LOCK:
        cfg = load_cfg()
    pub = published_cfg(cfg)
    eng = load_engine().get("items") or {}
    deep = load_deep().get("items") or {}
    l5 = load_l5().get("items") or {}
    ok_eng = [x for x in cfg["sites"] if (eng.get(x.get("key")) or {}).get("media_ok")]
    ok_deep = [x for x in cfg["sites"] if (deep.get(x.get("key")) or {}).get("tier") in ("direct", "client")
               and (x.get("stage") or "") != "rejected"]
    ok_and = [x for x in cfg["sites"] if (l5.get(x.get("key")) or {}).get("status") == "ok"]
    return [
        {"id": "ok", "name": "平衡版", "count": len(pub["sites"]), "desc": "当前对外正式源"},
        {"id": "ok-safe", "name": "保守版", "count": len([x for x in cfg["sites"] if (x.get("stage") or "") == "promoted"]), "desc": "只放已转正"},
        {"id": "ok-engine", "name": "引擎验证版", "count": len(ok_eng), "desc": "引擎实跑通过"},
        {"id": "ok-deep", "name": "深度扫描版", "count": len(ok_deep), "desc": "深度扫描直连/客户端"},
        {"id": "ok-android", "name": "真机验证版", "count": len(ok_and), "desc": "真机实测通过"},
        {"id": "ok-lab", "name": "全量实验版", "count": len(cfg["sites"]), "desc": "全部源，含未验证"},
    ]


def load_health():
    d = _read_json(HEALTH_FILE, {}) or {}
    return d if isinstance(d, dict) and "items" in d else {"items": {}}


HEALTH_DIMS = ("search", "detail", "play")


def _health_new_item():
    return {"ok": 0, "fail": 0, "last_ok": 0, "last_fail": 0,
            "dims": {d: {"ok": 0, "fail": 0, "last_ok": 0, "last_fail": 0,
                         "last_ms": 0, "last_count": 0} for d in HEALTH_DIMS}}


def _health_item(d, key):
    """Get/create one health item and backfill legacy counters into play dims."""
    items = d.setdefault("items", {})
    it = items.get(key)
    if not isinstance(it, dict):
        it = _health_new_item()
    if not isinstance(it.get("dims"), dict):
        it["dims"] = {}
    for dim in HEALTH_DIMS:
        if not isinstance(it["dims"].get(dim), dict):
            it["dims"][dim] = {"ok": 0, "fail": 0, "last_ok": 0, "last_fail": 0,
                               "last_ms": 0, "last_count": 0}
    play = it["dims"]["play"]
    legacy_play = int(it.get("ok") or 0) + int(it.get("fail") or 0)
    if (int(play.get("ok") or 0) + int(play.get("fail") or 0)) == 0 and legacy_play > 0:
        play["ok"] = int(it.get("ok") or 0)
        play["fail"] = int(it.get("fail") or 0)
        play["last_ok"] = int(it.get("last_ok") or 0)
        play["last_fail"] = int(it.get("last_fail") or 0)
    return it


def _health_touch(item, dim, ok, ts, latency_ms=None, count=None):
    d = item["dims"].setdefault(dim, {})
    if ok:
        d["ok"] = int(d.get("ok") or 0) + 1
        d["last_ok"] = int(ts)
    else:
        d["fail"] = int(d.get("fail") or 0) + 1
        d["last_fail"] = int(ts)
    if latency_ms is not None:
        try:
            d["last_ms"] = max(0, int(latency_ms))
        except (TypeError, ValueError):
            pass
    if count is not None:
        try:
            d["last_count"] = max(0, int(count))
        except (TypeError, ValueError):
            pass


def _health_save(d):
    atomic_write(HEALTH_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def health_update(key, ok):
    """Legacy availability/playback update: top-level ok/fail + play dim."""
    if not key:
        return
    ts = int(time.time())
    with HEALTH_LOCK:
        d = load_health()
        it = _health_item(d, key)
        _health_touch(it, "play", bool(ok), ts)
        if ok:
            it["ok"] = int(it.get("ok") or 0) + 1
            it["last_ok"] = ts
        else:
            it["fail"] = int(it.get("fail") or 0) + 1
            it["last_fail"] = ts
        it["updated"] = ts
        d["items"][key] = it
        _health_save(d)


def health_record_many(key, records):
    """Add one or more dimension outcomes in a single atomic write.

    records: iterable of {"dim": search|detail|play, "ok": bool,
                          "latency_ms": int?, "count": int?, "ts": int?}
    Only dims are changed; legacy top-level ok/fail stays untouched so the old
    /api/health rate keeps its historical meaning.
    """
    if not key or not records:
        return
    now_ts = int(time.time())
    valid = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        dim = str(rec.get("dim") or "")
        if dim not in HEALTH_DIMS:
            continue
        try:
            ts = int(rec.get("ts") or now_ts)
        except (TypeError, ValueError):
            ts = now_ts
        valid.append((dim, bool(rec.get("ok")), ts, rec.get("latency_ms"), rec.get("count")))
    if not valid:
        return
    with HEALTH_LOCK:
        d = load_health()
        it = _health_item(d, key)
        for dim, ok, ts, latency_ms, count in valid:
            _health_touch(it, dim, ok, ts, latency_ms, count)
        it["updated"] = now_ts
        d["items"][key] = it
        _health_save(d)


def health_record(key, dim, ok, latency_ms=None, count=None, ts=None):
    health_record_many(key, [{"dim": dim, "ok": ok, "latency_ms": latency_ms,
                             "count": count, "ts": ts}])


def _record_cms_health(key, res):
    """Persist search/detail dimensions from a cms_probe result (best-effort)."""
    if not key or not isinstance(res, dict):
        return
    recs = []
    if res.get("search_checked"):
        ss = str(res.get("search_state") or "")
        if ss == "ok":
            recs.append({"dim": "search", "ok": True,
                         "latency_ms": res.get("search_ms"),
                         "count": res.get("search_items")})
        elif ss in ("polluting", "unsearchable", "list_only"):
            recs.append({"dim": "search", "ok": False,
                         "latency_ms": res.get("search_ms"),
                         "count": res.get("search_items")})
    if res.get("detail_checked"):
        if res.get("detail_ok"):
            # A later successful detail must not be suppressed by an earlier transient failure.
            recs.append({"dim": "detail", "ok": True, "latency_ms": res.get("detail_ms")})
        elif not res.get("detail_transient"):
            recs.append({"dim": "detail", "ok": False, "latency_ms": res.get("detail_ms")})
    if recs:
        health_record_many(key, recs)


def health_rate(key):
    it = (load_health().get("items") or {}).get(key) or {}
    ok = int(it.get("ok") or 0)
    bad = int(it.get("fail") or 0)
    total = ok + bad
    return (round(ok * 100.0 / total) if total else None), it


def load_health_history():
    try:
        d = _read_json(HEALTH_HISTORY_FILE, {}) or {}
    except Exception:
        d = {}
    if not isinstance(d, dict) or not isinstance(d.get("days"), dict):
        return {"version": 1, "updated": 0, "days": {}}
    return d


def save_health_history(d):
    atomic_write(HEALTH_HISTORY_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def _health_history_names():
    with LOCK:
        cfg = load_cfg()
    return {s.get("key"): str(s.get("name") or s.get("key")) for s in cfg.get("sites") or [] if s.get("key")}


def health_history_snapshot():
    """Build + upsert today's compact health snapshot (best-effort by callers).

    health.json is read under HEALTH_LOCK: on Windows os.replace fails while a
    reader holds the file, and a swallowed read error would otherwise persist
    an all-unknown day over the real snapshot.  Unreadable data -> skip.
    """
    with LOCK:
        cfg = load_cfg()
    keys = [s.get("key") for s in cfg.get("sites") or [] if s.get("key")]
    with HEALTH_LOCK:
        # load_health() deliberately turns read errors into an empty collection for
        # display. For a snapshot that would overwrite valid evidence with unknowns.
        try:
            with open(HEALTH_FILE, "r", encoding="utf-8-sig") as stream:
                health = json.load(stream)
        except (OSError, ValueError):
            return None
    if not isinstance(health, dict) or not isinstance(health.get("items"), dict):
        return None
    snap = health_history.snapshot_from_health(health["items"], keys)
    with HEALTH_HISTORY_LOCK:
        hist = load_health_history()
        new = health_history.upsert_day(hist, snap, HEALTH_HISTORY_DAYS)
        save_health_history(new)
    return snap


def ensure_health_history():
    """Ensure today's snapshot exists; returns the snapshot (without rewriting if present)."""
    today = health_history.today_str()
    with HEALTH_HISTORY_LOCK:
        hist = load_health_history()
        day = (hist.get("days") or {}).get(today)
    if isinstance(day, dict):
        return day
    return health_history_snapshot()


def api_health_trend(qs):
    qs = qs if isinstance(qs, dict) else {}
    try:
        days = int(qs.get("days") or 30)
    except (TypeError, ValueError):
        days = 30
    days = max(7, min(90, days))
    key = str(qs.get("key") or "").strip()
    try:
        ensure_health_history()
    except Exception:
        pass
    with HEALTH_HISTORY_LOCK:
        hist = load_health_history()
    names = _health_history_names()
    if key:
        res = health_history.for_key(hist, key, days, names.get(key) or key)
        res["ok"] = True
        return res
    res = health_history.overall(hist, days, names)
    res["review"] = health_history.review(hist, names)
    res["ok"] = True
    return res


def api_health_trend_snapshot():
    snap = health_history_snapshot()
    if snap is None:
        return {"ok": False, "error": "健康数据暂不可读，未生成今日快照。"}
    return {"ok": True, "date": snap.get("date") or health_history.today_str(),
            "total": snap.get("total") or 0, "summary": snap.get("summary") or {},
            "updated": snap.get("ts") or int(time.time())}


def is_pan_source(name):
    n = str(name or "")
    return any(h in n for h in PAN_HINTS)


def engine_probe_one(key):
    try:
        d = _engine_json("/probe?key=" + quote(key, safe=""), timeout=120)
        res = d.get("result") or {}
    except Exception as e:
        err = "%s: %s" % (type(e).__name__, str(e)[:80])
        infra = is_net_failure(err) and "9978" in str(ENGINE_BASE) or "connection refused" in err.lower() or "urlopen error" in err.lower()
        res = {"key": key, "engine_ok": False, "media_ok": False, "error": err,
               "engine_infra": bool(infra)}
        if infra:
            res["error"] = "检测引擎未运行（KO 引擎 9978 不可用），本次不判定失效"
    if not res.get("engine_ok"):
        api, typ = "", 0
        try:
            with LOCK:
                cfg = load_cfg()
            site = next((x for x in cfg["sites"] if x.get("key") == key), None) or {}
            api = str(site.get("api") or "")
            typ = int(site.get("type") or 0)
        except Exception:
            api, typ = "", 0
        if api.startswith("http://") or api.startswith("https://"):
            low = api.lower()
            if typ == 1 or "/api.php" in low or "provide/vod" in low or "json.php" in low:
                try:
                    p = cms_probe(api, timeout=15)
                except Exception:
                    p = {}
                if p.get("engine_ok"):
                    res.update({"engine_ok": True, "media_ok": bool(p.get("media_ok")),
                                "plays": int(p.get("plays") or 0), "direct": p.get("direct") or "",
                                "source": "cms-fallback", "error": "",
                                "note": "播放器 L1 空，CMS 接口直连通过" + ("（走代理）" if p.get("via_proxy") else "")})
                elif p.get("net"):
                    res.update({"error": "服务端网络不可达（需客户端/代理验证）", "net_unreachable": True})
    return res


def start_engine_scan(keys=None):
    with LOCK:
        cfg = load_cfg()
    names = {x.get("key"): x.get("name") for x in cfg["sites"]}
    try:
        probe = _engine_json("/sites", timeout=12)
    except Exception as e:
        audit("enginescan", "引擎服务不可用，跳过扫描: %s" % str(e)[:80])
        return False
    if isinstance(probe, dict) and probe.get("ok") is False:
        audit("enginescan", "引擎服务不可用，跳过扫描: %s" % str(probe.get("error") or "")[:80])
        return False
    try:
        sites = probe.get("sites") or []
        eng_keys = [x.get("key") for x in sites if x.get("key")]
    except Exception:
        eng_keys = []
    if not eng_keys:
        eng_keys = [x.get("key") for x in cfg["sites"]]
    targets = [k for k in (keys or eng_keys) if k in names]
    if not targets:
        return False
    with ENGSCAN_LOCK:
        if ENGSCAN["running"]:
            return False
        ENGSCAN.update(running=True, done=0, total=len(targets), started=now(), current="", stop=False)
    audit("enginescan", "%d 站" % len(targets))

    def worker():
        results = []
        try:
            for k in targets:
                if ENGSCAN.get("stop"):
                    break
                with ENGSCAN_LOCK:
                    ENGSCAN["current"] = names.get(k) or k
                res = engine_probe_one(k)
                if is_pan_source(names.get(k) or ""):
                    res["pan"] = True
                if not res.get("media_ok"):
                    time.sleep(2)
                    res2 = engine_probe_one(k)
                    if res2.get("media_ok"):
                        res2["retried"] = True
                        res = res2
                time.sleep(1.2)
                res["name"] = names.get(k) or k
                if is_pan_source(res["name"]):
                    res["pan"] = True
                res["ts"] = int(time.time())
                results.append(res)
                with LOCK:
                    d = load_engine_raw()
                    items = {x.get("key"): x for x in d.get("results") or [] if x.get("key")}
                    items[k] = res
                    d["results"] = list(items.values())
                    d["ts"] = int(time.time())
                    atomic_write(ENGINE_FILE, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
                    cfg2 = load_cfg()
                    site = next((x for x in cfg2["sites"] if x.get("key") == k), None)
                    if site is not None:
                        if res["media_ok"]:
                            site["engine_fails"] = 0
                            retry_remove(k)
                            health_update(k, True)
                            if (site.get("stage") or "") != "promoted":
                                site["stage"] = "promoted"
                                site["stage_view"] = "ok-engine"
                                site["promoted_at"] = int(time.time())
                                save_cfg(cfg2, "engine-ok")
                        elif res["engine_ok"]:
                            pass
                        elif res.get("pan"):
                            save_cfg(cfg2, "engine-pan")
                        else:
                            site["engine_fails"] = int(site.get("engine_fails") or 0) + 1
                            if not res.get("pan"):
                                retry_add(k, "engine", res.get("error") or "")
                            if not res.get("engine_infra"):
                                health_update(k, False)  # engine infra outage is not a source fail
                            save_cfg(cfg2, "engine-fail")
                with ENGSCAN_LOCK:
                    ENGSCAN["done"] += 1
        finally:
            try:
                with LOCK:
                    d = load_engine_raw()
                    rs = d.get("results") or []
                    okn = sum(1 for r in rs if r.get("media_ok"))
                    failn = sum(1 for r in rs if not r.get("media_ok") and not r.get("pan"))
                record_add("engine", "引擎扫描", len(rs), okn, failn,
                           note="共 %d 个源" % len(rs))
            except Exception:
                pass
            try:
                health_history_snapshot()
            except Exception:
                pass
            with ENGSCAN_LOCK:
                ENGSCAN["running"] = False
                ENGSCAN["current"] = ""
    threading.Thread(target=worker, daemon=True).start()
    return True


def engine_loop(stop):
    """定时引擎扫描（默认每 6 小时），失败不影响主流程"""
    while not stop.is_set():
        try:
            try:
                hrs = float((load_settings().get("scan") or {}).get("auto_hours") or ENGINE_AUTO_HOURS)
            except Exception:
                hrs = ENGINE_AUTO_HOURS
            if stop.wait(max(1800, int(hrs * 3600))):
                return
            if not task_enabled("engine"):
                continue
            try:
                cms_scan()
            except Exception:
                pass
            if stop.is_set():
                return
            try:
                conflux_scan(start_embedded=False)
            except Exception:
                pass
        except Exception:
            if stop.wait(600):
                return



# ============ 统一健康状态 / 一键检测 ============
QUICK = {"running": False, "phase": "", "done": 0, "total": 0, "started": None,
         "finished": None, "result": {}, "stop": False}


def unified_status(site, eng=None, deep=None, tv=None):
    """把多种检测结果收敛成 5 种用户状态：ok / client / pan / dead / untested。"""
    eng = eng or {}
    deep = deep or {}
    tv = tv or {}
    name = str(site.get("name") or "")
    if is_pan_source(name) or eng.get("pan"):
        return "pan", "网盘源需客户端解析"
    ss = str(eng.get("search_state") or "")
    if ss == "polluting":
        return "searchbad", "搜索污染：不存在的词仍返回 %d 条" % int(eng.get("pollution_items") or 0)
    if ss == "unsearchable":
        return "searchbad", "搜索不可用：连源自己列表里的标题也搜不到"
    if ss == "list_only":
        return "searchbad", "搜索接口不可用（列表正常）"
    if eng.get("transient") is True or ss == "unknown":
        return "unknown", "超时/限流或搜索验证未完成，待复测（不判失效）"
    if eng.get("media_ok") or tv.get("verdict") == "ok" or deep.get("direct_ok") or deep.get("seg_ok"):
        return "ok", "可直接播放"
    if eng.get("engine_ok") or deep.get("tier") in ("proxy", "parse", "client", "weak", "server"):
        return "client", "需客户端解析播放"
    if eng.get("engine_infra"):
        return "untested", "检测引擎未运行，需恢复引擎或在客户端验证"
    if eng.get("net_unreachable") or is_net_failure(eng.get("error")) or is_net_failure(deep.get("fail")):
        return "client", "服务端不可达，需客户端/代理验证"
    if eng.get("error") or int(site.get("engine_fails") or 0) >= 1 or deep.get("tier") == "dead":
        return "dead", (eng.get("error") or deep.get("fail") or "检测失败")[:80]
    return "untested", "还没有检测过"


def _public_import_url(u):
    """导入来源 URL 的公开版：去掉 user:pass@，避免导出/页面泄露账号密码。"""
    try:
        p = urlparse(str(u or "").strip())
        if p.scheme not in ("http", "https") or not p.netloc:
            return ""
        host = p.hostname or ""
        if ":" in host and not host.startswith("["):
            host = "[" + host + "]"
        if p.port:
            host += ":" + str(p.port)
        return p._replace(netloc=host, query="", fragment="").geturl()
    except Exception:
        return ""


def _import_source_display(u):
    s = str(u or "").strip()
    if not s:
        return ""
    try:
        p = urlparse(s); host = (p.hostname or "").lower(); path = (p.path or "").strip("/")
        if p.port:
            host += ":" + str(p.port)
        if host.endswith("jsdelivr.net") and path.startswith("gh/"):
            return path[3:][:70]
        if host == "raw.githubusercontent.com":
            ps = path.split("/")
            if len(ps) > 3:
                return (host + "/" + ps[0] + "/" + ps[1] + "/" + ps[-1])[:70]
        return (host + ("/" + path if path else ""))[:70] or s[:70]
    except Exception:
        return s[:70]

def _record_import_source(cfg, keys, url, name=""):
    """Keep many-to-many provenance; credentials and query values never enter display metadata."""
    public = _public_import_url(url)
    if not keys or not public:
        return False
    p = urlparse(str(url))
    identity = p._replace(netloc=p.netloc.rsplit("@", 1)[-1].lower(), fragment="").geturl()
    sid = hashlib.sha256(identity.encode()).hexdigest()[:24]
    entry = {"id": sid, "url": public, "name": str(name or "").strip()[:80] or _import_source_display(public)}
    changed = False
    for site in cfg.get("sites") or []:
        if site.get("key") not in keys:
            continue
        entries = site.setdefault("import_sources", [])
        old = next((x for x in entries if x.get("id") == sid), None)
        if old is None:
            entries.append(dict(entry)); changed = True
        elif name and old != entry:
            old.update(entry); changed = True
        if not site.get("import_url"):
            site["import_url"] = public; site["import_name"] = entry["name"]; changed = True
    return changed


def _source_location(site):
    api = str(site.get("api") or "")
    if api.startswith(("./", "file://", "clan://", "assets://")):
        return "local"
    if api.startswith(("http://", "https://")):
        return "remote"
    return "client"


def _import_origin(body, default):
    try:
        v = str((body or {}).get("origin") or "").strip()
    except Exception:
        v = ""
    return (v or default)[:50]


def _stamp_imported(cfg, results, origin):
    keys = set()
    for r in results or []:
        if r.get("key") and (not r.get("status") or r.get("status") in ("imported", "replaced")):
            keys.add(r["key"])
    if not keys:
        return
    ts = int(time.time())
    for site in cfg.get("sites") or []:
        if site.get("key") in keys:
            site.setdefault("imported_at", ts)
            site.setdefault("import_from", origin)


def import_interface_label(site):
    v = str(site.get("import_from") or "").strip()
    if v:
        return v
    g = str(site.get("group") or "").strip()
    tag = str(site.get("crawl_tag") or "").strip()
    if tag == "订阅":
        return "订阅识别"
    if g == "CatVod/G-box":
        return "猫影视 / G-box /open"
    if g == "客户端csp":
        return "TVBox csp 类"
    if g == "JS":
        return "JS 爬虫源"
    if g == "CMS":
        return "CMS 订阅"
    if g == "Conflux":
        return "Conflux 扩展"
    if g == "JAR":
        return "JAR 客户端"
    if g == "爬取":
        return "订阅爬取"
    if g == "听书":
        return "听书"
    if tag:
        return tag
    return "历史未记录"


def source_kind_of(site):
    api = str(site.get("api") or "").strip()
    low = api.lower().split("?")[0]
    group = str(site.get("group") or "")
    if group == "Conflux":
        return "conflux"
    if group == "JAR" or site.get("spider"):
        return "jar"
    if low.endswith(".py"):
        return "py"
    if api.startswith("csp_"):
        return "jar"
    if low.endswith(".js"):
        return "js"
    if str(site.get("type") or "") == "1" or "/api.php" in low or "provide/vod" in low:
        return "cms"
    return "other"

def _playback_candidate(e, d):
    """Choose an already-discovered final media URL for a source-level real-playback test."""
    e = e if isinstance(e, dict) else {}
    d = d if isinstance(d, dict) else {}
    for candidate in (e.get("direct"), d.get("url")):
        u = str(candidate or "").strip()
        if u.startswith(("http://", "https://")):
            return u
    for at in reversed(d.get("attempts") or []):
        if isinstance(at, dict):
            u = str(at.get("url") or "").strip()
            if u.startswith(("http://", "https://")):
                return u
    return ""


def health_summary():
    with LOCK:
        cfg = load_cfg()
    eng = load_engine().get("items") or {}
    deep = load_deep().get("items") or {}
    tv = load_tvverify().get("items") or {}
    cfx = load_conflux().get("items") or {}
    mn = load_multinode().get("items") or {}
    pbe_all = validation_evidence.load(ROOT).get("items") or {}
    hl = load_health().get("items") or {}
    items = []
    counts = {"ok": 0, "client": 0, "pan": 0, "dead": 0, "untested": 0, "searchbad": 0, "unknown": 0}
    hcounts = {"good": 0, "warn": 0, "bad": 0, "unknown": 0}
    for x in cfg["sites"]:
        k = x.get("key")
        e = eng.get(k)
        c = cfx.get(k)
        if c and not (e or {}).get("engine_ok"):
            e = {"engine_ok": bool(c.get("ok")), "media_ok": False,
                 "error": "" if c.get("ok") else (c.get("error") or "扩展无返回"),
                 "conflux": True, "items": c.get("items")}
        st, reason = unified_status(x, e, deep.get(k), tv.get(k))
        if c and c.get("ok") and st == "client":
            reason = "扩展可用（%d 条），需客户端播放" % int(c.get("items") or 0)
        m = mn.get(k)
        if m and not (e or {}).get("engine_ok"):
            if m.get("ok", 0) > 0:
                st = "client"
                reason = "外部节点可达 %d/%d（本机不可达，地区/网络限制）" % (m.get("ok", 0), m.get("total", 0))
            elif m.get("total"):
                st = "dead"
                reason = "外部节点也不可达（%d 个节点全失败）" % m.get("total", 0)
        counts[st] += 1
        hres = health_score.evaluate(hl.get(k) or {})
        hcounts[hres["status"]] += 1
        _imp_ts = int(x.get("imported_at") or 0)
        _imp_date = ""
        _imp_est = False
        if not _imp_ts:
            # 旧源没有导入时间：本地文件用 mtime 估算；外部依赖用首次转正时间估算
            _api = str(x.get("api") or "")
            if _api.startswith("./"):
                try:
                    _fp = os.path.normpath(os.path.join(WWW, _api[2:].split("?")[0]))
                    if _fp.startswith(WWW + os.sep) and os.path.isfile(_fp):
                        _imp_ts = int(os.path.getmtime(_fp)); _imp_est = True
                except Exception:
                    pass
            if not _imp_ts and x.get("promoted_at"):
                try:
                    _imp_ts = int(x.get("promoted_at") or 0); _imp_est = True
                except Exception:
                    pass
        if _imp_ts:
            try:
                _imp_date = datetime.fromtimestamp(_imp_ts).strftime("%Y-%m-%d")
            except Exception:
                _imp_date = ""
        playback = validation_evidence.public_for(pbe_all.get(k))
        items.append({"key": k, "name": x.get("name") or k, "status": st, "reason": reason,
                      "stage": x.get("stage") or "plain", "tag": x.get("crawl_tag") or "",
                      "importedAt": _imp_ts, "importDate": _imp_date, "importDateEst": _imp_est,
                      "importFrom": import_interface_label(x),
                      "importUrl": _public_import_url(x.get("import_url") or ""),
                      "importName": x.get("import_name") or _import_source_display(x.get("import_url") or ""),
                      "sourceType": source_kind_of(x), "sourceLocation": _source_location(x),
                      "importSources": x.get("import_sources") or [],
                      "engine_ok": bool((eng.get(k) or {}).get("engine_ok")),
                      "media_ok": bool((eng.get(k) or {}).get("media_ok")),
                      "tier": (deep.get(k) or {}).get("tier") or "",
                      "tv": (tv.get(k) or {}).get("verdict") or "",
                      "plays": (eng.get(k) or {}).get("plays") or 0,
                      "type": x.get("type"),
                      "searchState": str((eng.get(k) or {}).get("search_state") or ""),
                      "searchSelfOk": (eng.get(k) or {}).get("search_self_ok"),
                      "searchKeyword": str((eng.get(k) or {}).get("search_keyword") or "")[:60],
                      "searchChecked": bool((eng.get(k) or {}).get("search_checked")),
                      "searchItems": int((eng.get(k) or {}).get("search_items") or 0),
                      "pollutionItems": int((eng.get(k) or {}).get("pollution_items") or 0),
                      "searchError": str((eng.get(k) or {}).get("search_error") or "")[:160],
                      "mediaError": str((eng.get(k) or {}).get("media_error") or "")[:120],
                      "viaDoh": bool((eng.get(k) or {}).get("via_doh")),
                      "playback": playback, "playbackOk": bool(playback and playback["ok"]),
                      "playbackAt": playback["checkedAt"] if playback else 0,
                      "healthScore": hres["score"], "healthStatus": hres["status"],
                      "healthBreakdown": hres["breakdown"],
                      "hasPlaybackCandidate": bool(_playback_candidate(eng.get(k) or {}, deep.get(k) or {}))})
    return {"total": len(items), "counts": counts, "health_counts": hcounts, "items": items,
            "playback_ok_count": sum(1 for it in items if it.get("playbackOk")),
            "engine_ts": load_engine().get("ts"), "deep_ts": load_deep().get("updated")}


def start_quick_check(deep_scan=True, auto_promote=True, tv_check=False, tv_host="", js_check=True, js_deep=False):
    if QUICK.get("running"):
        return False
    with LOCK:
        cfg = load_cfg()
    total = len(cfg["sites"])
    try:
        tvcfg = load_settings().get("tv") or {}
    except Exception:
        tvcfg = {}
    if not tv_host:
        tv_host = str(tvcfg.get("host") or "")
    if tv_check and not tv_host:
        try:
            _adb_targets = device_links.online_adb_targets()
        except Exception:
            _adb_targets = []
        if _adb_targets:
            tv_host = str(_adb_targets[0])
    if tv_check and tv_host and ":" not in tv_host:
        tv_host += ":5555"
    caps = detection_capabilities(update_runtime(), tv_host)
    skipped = []
    if js_check and not (caps["nodeRunner"] or (caps.get("jsEngine") or {}).get("canStart")):
        skipped.append("JS 与 Conflux：Node 执行器未就绪")
        js_check = False
    if tv_check and not caps["devicePlaybackTest"]:
        skipped.append("真机实测：未发现已连接的 ADB 设备或本机 FongMi API")
        tv_check = False
    if tv_check and not tv_host:
        skipped.append("真机实测：本机 FongMi API 批测请从检测中心勾选后由前端执行；当前请求没有 ADB 主机")
        tv_check = False
    if tv_check and not caps.get("adbControl"):
        skipped.append("真机实测：本机未发现 FongMi API，ADB 真机控制服务也未就绪")
        tv_check = False
    if deep_scan and not caps["pythonRuntime"]:
        skipped.append("深度复核：试播服务未就绪")
        deep_scan = False
    with LOCK:
        if QUICK.get("running"):
            return False
        QUICK.update(running=True, phase="cms-scan", done=0, total=total, started=now(),
                     finished=None, result={}, skipped=skipped, stop=False)

    def worker():
        summary = {}
        try:
            # 1) CMS 直连检测（KO 引擎已停用，CMS 直连为权威来源）
            QUICK["phase"] = "cms-scan"
            QUICK["done"] = 0
            QUICK["total"] = total
            try:
                cb = cms_scan(progress=True)
                summary["cms_total"] = cb.get("total", 0)
                summary["cms_ok"] = cb.get("okCount", 0)
                summary["cms_media"] = cb.get("mediaCount", 0)
            except Exception:
                pass
            eng_res = load_engine().get("items") or {}
            # 2) 深度复核（仅引擎没通过的）
            if deep_scan:
                with LOCK:
                    cfg2 = load_cfg()
                need = [x.get("key") for x in cfg2["sites"]
                        if _player_site(x) and not (eng_res.get(x.get("key")) or {}).get("media_ok")]
                need = [k for k in need if k][:200]
                if need:
                    QUICK["phase"] = "deep"
                    QUICK["done"] = 0
                    QUICK["total"] = len(need)
                    r = start_deepscan(need, workers=6, force=True)
                    if r in (False,) or r == "cooldown":
                        pass
                    while DEEP.get("running"):
                        QUICK["done"] = int(DEEP.get("done") or 0)
                        QUICK["total"] = int(DEEP.get("total") or len(need))
                        time.sleep(1.5)
            # 3) ADB 真机实测（可选，仅测未转正且可用的源，数量受限）
            tv_fail = set()
            if tv_check and tv_host:
                QUICK["phase"] = "tv"
                try:
                    max_tv = int(tvcfg.get("max_tv") or 6)
                except Exception:
                    max_tv = 6
                with LOCK:
                    cfg_tv = load_cfg()
                eng_tv = load_engine().get("items") or {}
                deep_tv = load_deep().get("items") or {}
                tv_prev = load_tvverify().get("items") or {}
                fresh, anyok = [], []
                for x in cfg_tv["sites"]:
                    k = x.get("key")
                    stv, _ = unified_status(x, eng_tv.get(k), deep_tv.get(k), tv_prev.get(k))
                    if stv != "ok":
                        continue
                    anyok.append(k)
                    if (x.get("stage") or "plain") != "promoted":
                        fresh.append(k)
                cand = (fresh or anyok)[:max(1, max_tv)]
                if cand:
                    QUICK["done"] = 0
                    QUICK["total"] = len(cand)
                    try:
                        start_tvverify(tv_host, cand)
                    except Exception:
                        pass
                    while TVVERIFY.get("running"):
                        QUICK["done"] = int(TVVERIFY.get("done") or 0)
                        QUICK["total"] = int(TVVERIFY.get("total") or len(cand))
                        time.sleep(1.5)
                    tv_now = load_tvverify().get("items") or {}
                    for k in cand:
                        if str((tv_now.get(k) or {}).get("verdict") or "") == "fail":
                            tv_fail.add(k)
                summary["tv_checked"] = len(cand)
                summary["tv_failed"] = len(tv_fail)
            # 3.5) JS 源预检（Node 执行器，ESM 自动打包）
            if js_check:
                QUICK["phase"] = "js"
                try:
                    jr = js_scan(promote=bool(auto_promote and js_deep), deep=js_deep, demote_bad=False)
                    if not jr.get("ok"):
                        summary["js_error"] = "JS 预检未完成"
                    summary["js_total"] = jr.get("total", 0)
                    summary["js_ok"] = jr.get("okCount", 0)
                except Exception as e:
                    summary["js_error"] = str(e)[:120]
            if js_check:
                # 3.8) Conflux 扩展检测
                try:
                    cf = conflux_scan()
                    summary["conflux_total"] = cf.get("total", 0)
                    summary["conflux_ok"] = cf.get("okCount", 0)
                except Exception:
                    pass
            # 4) 自动转正可用源
            if auto_promote:
                QUICK["phase"] = "promote"
                promoted = 0
                with LOCK:
                    cfg3 = load_cfg()
                eng3 = load_engine().get("items") or {}
                deep3 = load_deep().get("items") or {}
                tv3 = load_tvverify().get("items") or {}
                for site in cfg3["sites"]:
                    k = site.get("key")
                    st, _ = unified_status(site, eng3.get(k), deep3.get(k), tv3.get(k))
                    if st == "ok" and (site.get("stage") or "plain") not in ("promoted", "rejected") and k not in tv_fail:
                        site["stage"] = "promoted"
                        site["stage_view"] = "ok-quick"
                        site["promoted_at"] = int(time.time())
                        promoted += 1
                if promoted:
                    with LOCK:
                        save_cfg(cfg3, "quick-promote")
                    audit("quick", "自动转正 %d" % promoted)
                summary["promoted"] = promoted
            summary.update(health_summary())
        except Exception as e:
            summary["error"] = str(e)[:160]
        finally:
            # 检测完成后重建发布文件（避免 /arcane.json 等仍是旧快照）
            try:
                with LOCK:
                    publish(load_cfg())
                audit("quick", "检测完成，已重建发布文件")
            except Exception:
                pass
            QUICK.update(running=False, phase="done", finished=now(), result=summary)

    threading.Thread(target=worker, daemon=True).start()
    return True


def js_dev_remote_config():
    """Read the saved override; callers must only use it outside Android."""
    try:
        js = (load_settings() or {}).get("js") or {}
    except Exception:
        js = {}
    return str(js.get("dev_url") or "").strip().rstrip("/"), str(js.get("token") or "").strip()


def js_dev_config():
    """Return the configured (base URL, token), ignoring overrides on Android."""
    if update_runtime()["kind"] == "android":
        return _JS_DEV_EMBEDDED_URL, ""
    url, token = js_dev_remote_config()
    return (url, token) if url else (JS_DEV, JS_DEV_TOKEN)


_JS_DEV_ACTIVE_CACHE = {}
_JS_DEV_CACHE_LOCK = threading.Lock()
_JS_DEV_EMBEDDED_LOCK = threading.Lock()
_JS_DEV_EMBEDDED_ATTEMPT = None
_JS_DEV_EMBEDDED_URL = "http://127.0.0.1:18097"


def js_embedded_startup_mode():
    # Boot installs the callback only in on-demand builds. It remains available
    # after startup, so the startup strategy is independent of worker health.
    return "on-demand" if callable(JSDEV_STARTER) else "eager"


def js_embedded_starter(local_base):
    if (local_base == _JS_DEV_EMBEDDED_URL and callable(JSDEV_STARTER)
            and update_runtime()["kind"] == "android"):
        return JSDEV_STARTER
    return None


def js_embedded_status(starter=None):
    default = "starting"
    if starter is not None:
        attempt = _JS_DEV_EMBEDDED_ATTEMPT
        default = attempt[1] if attempt is not None and attempt[0] is starter else "dormant"
    try:
        status = _read_json(os.path.join(ROOT, "node_executor.json"), {}) or {}
        # Files survive process restarts. Only the current Android server owns this status.
        if starter is not None and (status.get("pid") != os.getpid() or status.get("state") == "dormant"):
            status = {}
        state = str(status.get("state") or default)
        if default == "failed" and state == "starting":
            state = "failed"
        error = str(status.get("message") or "")
    except Exception:
        state, error = default, ""
    return ("unresponsive" if state == "running" else state), error


def js_dev_invalidate():
    with _JS_DEV_CACHE_LOCK:
        cache = _JS_DEV_ACTIVE_CACHE
        cache["generation"] = cache.get("generation", 0) + 1
        cache.pop("entry", None)


def js_dev_probe(url, token, local_base, local_token, starter, force=False):
    key = (url, token, local_base, local_token, starter)
    now = time.monotonic()
    with _JS_DEV_CACHE_LOCK:
        cache = _JS_DEV_ACTIVE_CACHE
        generation = cache.get("generation", 0)
        entry = cache.get("entry")
        if not force and entry and entry[0] == key and now - entry[1] < 2.0:
            return entry[2]

    h = runtime_checks.service_json(url, "/health") if url else {}
    remote_ok = h.get("service") == "tvbox-jsdev"
    if remote_ok:
        out = {"base": url, "token": token, "healthy": True, "health": h, "configured_remote": True,
               "using_remote": True, "fallback": False, "fallback_error": ""}
    else:
        lh = runtime_checks.service_json(local_base, "/health") if local_base and local_base != url else {}
        local_ok = lh.get("service") == "tvbox-jsdev"
        fallback = bool(url and local_ok)
        select_local = local_ok or not url or starter is not None
        out = {"base": local_base if select_local else url, "token": local_token if select_local else token,
               "healthy": local_ok, "health": lh if local_ok else {}, "configured_remote": bool(url),
               "using_remote": False, "fallback": fallback,
               "fallback_error": ("远程 JS 执行器未连通，已回退内置/本机 Node" if fallback else
                                  "远程 JS 执行器未连通" if url else "")}
        if starter is not None:
            out["embedded_selected"] = True
    with _JS_DEV_CACHE_LOCK:
        entry = cache.get("entry")
        if generation == cache.get("generation", 0) and (not entry or entry[1] <= now):
            cache["entry"] = (key, now, out)
    return out


def js_dev_active(force=False, *, start_embedded=False):
    """Android uses built-in Node; other runtimes prefer a healthy saved remote."""
    global _JS_DEV_EMBEDDED_ATTEMPT
    if update_runtime()["kind"] == "android":
        url, token = "", ""
        local_base, local_token = _JS_DEV_EMBEDDED_URL, ""
    else:
        url, token = js_dev_remote_config()
        local_base, local_token = str(JS_DEV or "").strip().rstrip("/"), JS_DEV_TOKEN
    starter = js_embedded_starter(local_base)
    args = (url, token, local_base, local_token, starter)
    out = js_dev_probe(*args, force=force)
    if not start_embedded or out["healthy"] or not out.get("embedded_selected"):
        return out

    # Do not let concurrent first requests launch repeatedly or use a cached negative probe.
    # Passive status reads never wait for this lock.
    with _JS_DEV_EMBEDDED_LOCK:
        out = js_dev_probe(*args, force=True)
        if out["healthy"]:
            return out
        attempt = _JS_DEV_EMBEDDED_ATTEMPT
        if ((attempt is not None and attempt[0] is starter)
                or js_embedded_status(starter)[0] not in ("dormant", "starting")):
            return out
        _JS_DEV_EMBEDDED_ATTEMPT = (starter, "starting")
        js_dev_invalidate()
        try:
            started = bool(starter())
        except Exception:
            started = False
        _JS_DEV_EMBEDDED_ATTEMPT = (starter, "starting" if started else "failed")
        js_dev_invalidate()
        return js_dev_probe(*args, force=True)


def js_engine_mode(active, kind):
    if kind == "android":
        return "embedded"
    if active.get("configured_remote") and not active.get("fallback") and not active.get("embedded_selected"):
        return "remote"
    return "local"


def js_embedded_pending(active):
    """Return lifecycle state, error and whether this build can start the selected worker."""
    starter = js_embedded_starter(active.get("base")) if active.get("embedded_selected") else None
    state, error = js_embedded_status(starter)
    return state, error, starter is not None and state in ("dormant", "starting")


def js_diagnostics():
    """Fresh diagnostic export, strictly allowlisted even for remote executors."""
    runtime = update_runtime()
    kind = runtime["kind"]
    arch = runtime.get("arch", "").lower()
    arch = arch if arch in ("aarch64", "arm64", "armv7l", "armv8l", "x86_64", "amd64", "i686") else "unknown"
    abi = None
    if kind == "android":
        if arch in ("aarch64", "arm64", "armv7l", "armv8l"):
            abi = "arm64-v8a" if sys.maxsize > 2**32 else "armeabi-v7a"
        elif arch in ("x86_64", "amd64", "i686"):
            abi = "x86_64" if sys.maxsize > 2**32 else "x86"
    active = js_dev_active(force=True)
    health = active.get("health") or {}
    mode = js_engine_mode(active, kind)
    engine = {"mode": mode, "online": bool(active.get("healthy")), "fallback": bool(active.get("fallback"))}
    if mode == "embedded":
        engine.update(startupMode=js_embedded_startup_mode(), state="ready" if engine["online"] else "unavailable")
    if mode == "embedded" and not engine["online"]:
        state, _, can_start = js_embedded_pending(active)
        if state in ("dormant", "starting", "unresponsive", "failed", "exited"):
            engine["state"] = state
        if can_start:
            engine.update(canStart=True, jobCancellation=True)
    version = health.get("node")
    if isinstance(version, str) and re.fullmatch(r"v?[0-9]{1,4}[.][0-9]{1,4}[.][0-9]{1,4}", version):
        engine["version"] = version
    def metrics(obj, keys):
        return {k: obj[k] for k in keys if type(obj.get(k)) is int and 0 <= obj[k] < 2**53}
    engine.update(metrics(health, ("active", "queued", "limit", "queueLimit", "queueTimeoutMs",
                                   "uptimeSec", "startedAt", "rssMb", "heapUsedMb")))
    jobs = health.get("jobs")
    if isinstance(jobs, dict):
        engine["jobs"] = metrics(jobs, ("total", "succeeded", "failed", "cancelled", "lastMs", "lastAt"))
    history = health.get("recentJobs")
    if isinstance(history, list):
        recent = []
        for item in history[-20:]:
            if not isinstance(item, dict):
                continue
            task_kind, outcome = item.get("kind"), item.get("outcome")
            if task_kind not in ("test", "scan", "conflux") or outcome not in (
                "succeeded", "failed", "partial", "cancelled", "execution_timeout", "queue_full", "queue_timeout"
            ):
                continue
            summary = metrics(item, ("finishedAt", "waitMs", "runMs"))
            if not {"finishedAt", "waitMs"}.issubset(summary):
                continue
            summary.update(kind=task_kind, outcome=outcome)
            summary.setdefault("runMs", None)
            recent.append(summary)
        engine["recentJobs"] = recent
    return {"schemaVersion": 2, "generatedAt": int(time.time() * 1000), "appVersion": RELEASE_VERSION,
            "runtime": {"kind": kind, "arch": arch, "abi": abi}, "jsEngine": engine}


_JS_JOB_ROUTES = {}
_JS_JOB_LOCK = threading.Lock()
_JS_BUSY_CODES = {"queue_full", "queue_timeout"}


def _android_node_check():
    """Observe the embedded worker only; never probe, start or expose worker output."""
    unknown = ("info", "内置执行器未验证；本次诊断不会启动或连接 Node")
    starter = JSDEV_STARTER if callable(JSDEV_STARTER) else None
    attempt = _JS_DEV_EMBEDDED_ATTEMPT
    state = attempt[1] if starter and attempt and attempt[0] is starter else None
    try:
        status = _read_json(os.path.join(ROOT, "node_executor.json"), {})
        if isinstance(status, dict) and status.get("pid") == os.getpid():
            current = status.get("state")
            if current in ("running", "failed", "exited", "unresponsive") or not state:
                state = current
    except OSError:
        return unknown
    if state in ("failed", "exited", "unresponsive"):
        return "warn", "内置执行器启动失败、已退出或无响应；不代表源失效"
    if state == "starting":
        return "info", "内置执行器启动中，尚未确认就绪"
    if state != "running":
        return unknown
    # A lifecycle file alone is not a health check. Reuse only a fresh local
    # observation from this process and starter, with the same TTL as js_dev_probe.
    with _JS_DEV_CACHE_LOCK:
        entry = _JS_DEV_ACTIVE_CACHE.get("entry")
    key = ("", "", _JS_DEV_EMBEDDED_URL, "", starter)
    if entry and entry[0] == key and 0 <= time.monotonic() - entry[1] < 2.0:
        active = entry[2]
        health = active.get("health") or {}
        if (active.get("base") == _JS_DEV_EMBEDDED_URL and active.get("using_remote") is False
                and active.get("healthy") is True and health.get("service") == "tvbox-jsdev"
                and health.get("ok") is True):
            return "ok", "内置执行器最近一次本机健康检查已就绪；未验证媒体播放"
    return unknown


def diagnostics_report():
    """Local summary; only check the configured player, never sources or optional services."""
    runtime_error = False
    try:
        runtime = update_runtime()
    except Exception:
        runtime_error = True
        runtime = {"kind": "unknown", "label": "运行端信息不可读"}
    android = _ANDROID or runtime.get("kind") == "android"
    edition = abi = ""
    if android and not runtime_error:
        if runtime.get("androidEdition") in ("tv", "mobile"):
            edition = runtime["androidEdition"]
        if runtime.get("androidAbi") in ("arm64-v8a", "armeabi-v7a", "x86_64", "universal"):
            abi = runtime["androidAbi"]
        runtime = {"kind": "android", "label": {"tv": "Android TV", "mobile": "Android 手机 / 平板"}.get(edition, "Android")}
    checks = []

    def add(check_id, title, status, detail):
        checks.append({"id": check_id, "title": title, "status": status, "detail": str(detail)[:200]})

    add("runtime", "运行端", "warn" if runtime_error else "ok", "基础运行信息暂不可读" if runtime_error else "运行端与版本信息可读")

    data_writable = os.path.isdir(DATA) and os.access(DATA, os.W_OK)
    free_bytes = None
    try:
        free_bytes = int(shutil.disk_usage(DATA).free)
    except Exception:
        pass
    if not data_writable:
        add("data", "数据目录", "error", "当前运行用户无法写入数据目录")
    elif free_bytes is not None and free_bytes < 200 * 1024 * 1024:
        add("data", "数据目录", "warn", "磁盘余量不足 200 MiB")
    elif free_bytes is not None:
        add("data", "数据目录", "ok", "目录可写，磁盘余量约 %d MiB" % (free_bytes // 1048576))
    else:
        add("data", "数据目录", "ok", "目录可写，磁盘余量暂不可读")

    cfg = None
    try:
        with LOCK:
            cfg = load_cfg()
    except Exception:
        cfg = None
    sources = {"total": 0, "missingApi": 0, "duplicateKeys": 0, "emptyKeys": 0, "invalidEntries": 0}
    if not isinstance(cfg, dict):
        add("sources", "源配置", "error", "配置暂时无法读取")
    else:
        raw_sites = cfg.get("sites")
        invalid_entries = 0
        if raw_sites is not None and not isinstance(raw_sites, list):
            invalid_entries = 1
            raw_sites = []
        raw_sites = raw_sites or []
        sites = [s for s in raw_sites if isinstance(s, dict)]
        invalid_entries += len(raw_sites) - len(sites)
        keys = [str(s.get("key") or "").strip() for s in sites]
        sources["total"] = len(sites)
        sources["missingApi"] = sum(1 for s in sites if not str(s.get("api") or "").strip())
        nonempty = [k for k in keys if k]
        sources["duplicateKeys"] = len(nonempty) - len(set(nonempty))
        sources["emptyKeys"] = len(keys) - len(nonempty)
        sources["invalidEntries"] = invalid_entries
        if not sites and not invalid_entries:
            add("sources", "源配置", "warn", "配置中还没有源")
        elif sources["missingApi"] or sources["duplicateKeys"] or sources["emptyKeys"] or invalid_entries:
            add("sources", "源配置", "warn", "发现缺失 API %d 个、重复 key %d 个、空 key %d 个、异常条目 %d 个" % (sources["missingApi"], sources["duplicateKeys"], sources["emptyKeys"], invalid_entries))
        else:
            add("sources", "源配置", "ok", "%d 个源均具备 key 与 API" % len(sites))

    try:
        # Android embeds its player. Ignore a Docker default or stale remote override.
        local = re.fullmatch(r"https?://(?:127[.]0[.]0[.]1|localhost|\[::1\])(?::[0-9]{1,5})?", PLAYER_INTERNAL)
        player_ready = (not android or local is not None) and runtime_checks.ready(PLAYER_INTERNAL, "tvbox-player") is True
    except Exception:
        player_ready = False
    add("player", "本机播放端", "ok" if player_ready else "warn",
        "本机播放与解析服务可连接" if player_ready else "本机播放端暂不可连接，播放/解析检测可能不可用")

    if android:
        add("node", "本机 JS 执行器", *_android_node_check())

    parse_running, parse_results = False, 0
    try:
        pc = load_parsecheck()
        parse_running = pc.get("running") is True
        parse_results = len(pc.get("results") or {})
        if parse_running:
            add("parse", "解析检测", "info", "检测进行中（%s / %s）" % (int(pc.get("done") or 0), int(pc.get("total") or 0)))
        elif pc.get("error"):
            add("parse", "解析检测", "warn", "最近一次解析检测存在错误记录")
        elif parse_results:
            add("parse", "解析检测", "info", "已有 %d 条解析检测记录" % parse_results)
        else:
            add("parse", "解析检测", "info", "尚未运行解析检测")
    except Exception:
        add("parse", "解析检测", "warn", "解析检测记录暂不可读")

    add("browser", "浏览器探针", "info",
        "已配置外部探针（本报告不发起联网检查）" if BROWSER_PROBE else "未配置外部探针；本报告不检查在线能力")

    counts = {key: sum(1 for c in checks if c["status"] == key) for key in ("ok", "warn", "info", "error")}
    overall = "error" if counts["error"] else ("warn" if counts["warn"] else "ok")
    generated_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    label = {"ok": "正常", "warn": "需关注", "info": "提示", "error": "异常"}
    version = APP_VERSION if re.fullmatch(r"[0-9]+(?:[.][0-9]+){1,3}", APP_VERSION) else "unknown"
    lines = ["TVBox-LAN 诊断摘要", "生成时间：%s" % generated_text,
             "运行端：%s（%s）" % (runtime.get("label") or "unknown", runtime.get("kind") or ""),
             "版本：%s / 服务 %s" % (RELEASE_VERSION, version),
             "范围：仅本机状态；未访问真实源或外部探针。",
             "配置、解析发现和离线自检均不能证明真实媒体解码或实播成功。"]
    lines += ["[%s] %s：%s" % (label[c["status"]], c["title"], c["detail"]) for c in checks]
    return {"schemaVersion": 1, "generatedAt": int(time.time() * 1000), "generatedText": generated_text,
            "appVersion": RELEASE_VERSION, "serviceVersion": version,
            "runtime": {"kind": str(runtime.get("kind") or ""), "label": str(runtime.get("label") or ""),
                        "edition": edition, "abi": abi,
                        "python": sys.version.split()[0], "platform": sys.platform},
            "summary": {"status": overall, "counts": counts}, "sources": sources,
            "data": {"writable": bool(data_writable), "freeBytes": free_bytes},
            "parse": {"running": parse_running, "results": parse_results},
            "browserProbe": {"configured": bool(BROWSER_PROBE)}, "checks": checks,
            "text": "\n".join(lines) + "\n"}

def js_job_status(result):
    code = result.get("code")
    return 503 if code in _JS_BUSY_CODES else 409 if code == "job_exists" else 200


def js_job_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{16,80}", value) is not None


def js_dev_post(st, path, payload, timeout):
    headers = {"Content-Type": "application/json", "User-Agent": "tvbox-admin"}
    if st["token"]:
        headers["X-JSDev-Token"] = st["token"]
    req = Request(st["base"] + path, data=json.dumps(payload).encode("utf-8"), headers=headers)
    try:
        with urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except HTTPError as e:
        if (e.code == 503 or (path == "/cancel" and e.code == 404)):
            try:
                obj = json.loads(e.read(4096))
                allowed = {"job_not_found"} if path == "/cancel" else _JS_BUSY_CODES
                if isinstance(obj, dict) and obj.get("code") in allowed and obj.get("ok") is False:
                    return obj
            except (ValueError, TypeError):
                pass
        raise


def js_dev_cancel(job_id):
    with _JS_JOB_LOCK:
        route = _JS_JOB_ROUTES.get(job_id)
        if route is None:
            return {"ok": False, "code": "job_not_found", "error": "任务未找到或已结束"}
        st = route["executor"]
        if st is None:
            # Startup/probing may block; an accepted cancellation must prevent dispatch.
            route["cancelled"] = True
            return {"ok": True}
    return js_dev_post(st, "/cancel", {"jobId": job_id}, timeout=5)


def js_dev_call(path, payload, timeout=185, *, start_embedded=True):
    job_id = payload.get("jobId")
    if job_id is not None:
        if not js_job_id(job_id):
            return {"ok": False, "code": "invalid_job_id", "error": "无效的 jobId"}
        with _JS_JOB_LOCK:
            if job_id in _JS_JOB_ROUTES:
                return {"ok": False, "code": "job_exists", "error": "任务编号已存在"}
            route = {"executor": None, "cancelled": False}
            _JS_JOB_ROUTES[job_id] = route
        try:
            st = js_dev_active(start_embedded=start_embedded)
            with _JS_JOB_LOCK:
                if route["cancelled"]:
                    return {"ok": False, "code": "cancelled"}
                route["executor"] = st
            # Do not replay cancellable work when remote completion is unknown.
            try:
                return js_dev_post(st, path, payload, timeout)
            except HTTPError:
                raise
            except Exception:
                if st.get("using_remote"):
                    js_dev_invalidate()
                raise
        finally:
            with _JS_JOB_LOCK:
                _JS_JOB_ROUTES.pop(job_id, None)
    st = js_dev_active(start_embedded=start_embedded)
    try:
        return js_dev_post(st, path, payload, timeout)
    except HTTPError:
        raise
    except Exception:
        if st.get("using_remote") and JS_DEV and str(JS_DEV).rstrip("/") != st["base"]:
            st2 = js_dev_active(force=True, start_embedded=start_embedded)
            if st2.get("fallback") and st2.get("base") != st["base"]:
                return js_dev_post(st2, path, payload, timeout)
        raise


def js_canon(u):
    try:
        from urllib.parse import urlparse as _up, parse_qsl as _pq, urlencode as _ue
        p = _up(str(u))
        q = [(k, v) for (k, v) in _pq(p.query) if k not in ("t", "ts", "timestamp", "_")]
        return (p.scheme + "://" + (p.netloc or "").lower() + p.path + (("?" + _ue(q)) if q else ""))
    except Exception:
        return str(u)


def js_proxy():
    try:
        st = load_settings()
        return str((st.get("net") or {}).get("proxy_url") or "").strip()
    except Exception:
        return ""


def js_sources():
    with LOCK:
        cfg = load_cfg()
    out = []
    for x in cfg["sites"]:
        api = str(x.get("api") or "")
        if api.split("?")[0].endswith(".js"):
            out.append({"key": x.get("key"), "name": x.get("name") or "",
                        "api": api, "stage": x.get("stage") or "plain",
                        "js_verdict": x.get("js_verdict") or ""})
    return out


def js_abs_url(api):
    if api.startswith("http"):
        return api
    if api.startswith("./"):
        return self_base_for_js() + api[1:]
    return api


def self_base_for_js():
    try:
        d = _read_json(BASES_FILE, {}) or {}
        b = str(d.get("base") or "").rstrip("/")
        if b:
            return b
    except Exception:
        pass
    try:
        return "http://%s:18080" % (os.environ.get("LAN_IP") or "192.168.100.5")
    except Exception:
        return ""


def js_batch(urls, deep=False, proxy=None):
    """批量测试任意 JS 源 URL（不导入），结果落 data/js_batch.json。"""
    items = []
    for u in (urls or [])[:40]:
        u = str(u or "").strip()
        if not u.startswith("http"):
            continue
        name = u.split("?")[0].rstrip("/").split("/")[-1] or u
        items.append({"url": u, "name": name})
    if not items:
        return {"ok": False, "error": "没有有效 URL"}
    proxy = js_proxy() if proxy is None else str(proxy or "")
    try:
        r = js_dev_call("/scan", {"urls": [x["url"] for x in items], "action": "home",
                                    "deep": bool(deep), "proxy": proxy}, timeout=1800)
    except Exception as e:
        return {"ok": False, "error": "JS 执行器不可用：%s" % str(e)[:120]}
    if r.get("ok") is False:
        return r
    results = []
    for i, item in enumerate(r.get("results") or []):
        src = items[i] if i < len(items) else {}
        item["name"] = src.get("name") or item.get("name")
        item["source"] = "batch"
        if not item.get("ok"):
            item["verdict"] = "timeout" if (item.get("timeout") or "超时" in str(item.get("error") or "")) else "not_spider"
        elif item.get("catpaw"):
            item["verdict"] = "catpaw_ok"
        elif item.get("passed"):
            item["verdict"] = "ok_full"
        elif (item.get("l2") or {}).get("hint"):
            item["verdict"] = "needs_proxy"
        else:
            item["verdict"] = "home_only"
        results.append(item)
    counts = {}
    for x in results:
        counts[x["verdict"]] = counts.get(x["verdict"], 0) + 1
    payload = {"ts": int(time.time()), "deep": bool(deep), "proxy": bool(proxy),
               "counts": counts, "results": results}
    try:
        atomic_write(JS_BATCH_FILE, json.dumps(payload, ensure_ascii=False, indent=2) + chr(10))
    except Exception:
        pass
    try:
        record_add("js", "JS 源批量测试", len(results), counts.get("ok_full", 0) + counts.get("catpaw_ok", 0), 0, note="batch")
    except Exception:
        pass
    return {"ok": True, "total": len(results), "counts": counts, "results": results}

def js_scan(keys=None, promote=False, action="home", deep=False, proxy=None, demote_bad=True, job_id=None,
            *, start_embedded=True):
    """执行器里批量测试 JS 源；返回 total/okCount/promoted/results。"""
    if not js_available_for_execution(start_embedded=start_embedded):
        return {"ok": False, "error": "Node 执行器未就绪", "skipped": True}
    sites = js_sources()
    if isinstance(keys, list) and keys:
        want = set(keys)
        sites = [x for x in sites if x.get("key") in want]
    if not sites:
        return {"ok": True, "total": 0, "okCount": 0, "promoted": 0, "results": [], "note": "配置里没有 JS 源"}
    # 规范化去重（忽略 t/ts 等易变参数），保证结果与源一一对应
    seen = set()
    uniq = []
    dup = 0
    dup_keys = []
    for _x in sites:
        _c = js_canon(_x.get("api") or "")
        if _c in seen:
            dup += 1
            dup_keys.append(_x.get("key"))
            continue
        seen.add(_c)
        uniq.append(_x)
    sites = uniq[:60]
    if not sites:
        return {"ok": True, "total": 0, "okCount": 0, "promoted": 0, "results": [],
                "note": "没有需要测试的 JS 源", "duplicates": dup}
    proxy = js_proxy() if proxy is None else str(proxy or "")
    urls = [js_abs_url(x["api"]) for x in sites]
    try:
        r = js_dev_call("/scan", {"urls": urls, "action": action, "deep": bool(deep),
                                      "proxy": proxy, **({"jobId": job_id} if job_id else {})}, timeout=1800,
                        start_embedded=start_embedded)
    except Exception as e:
        return {"ok": False, "error": "JS 执行器不可用：%s" % str(e)[:120]}
    if r.get("ok") is False:
        return r
    results = []
    for i, item in enumerate(r.get("results") or []):
        site = sites[i] if i < len(sites) else {}
        item["key"] = site.get("key")
        item["siteName"] = site.get("name")
        results.append(item)
    payload = {"ts": int(time.time()), "results": results}
    try:
        atomic_write(JS_TEST_FILE, json.dumps(payload, ensure_ascii=False, indent=2) + chr(10))
    except Exception:
        pass
    # 判定级别：ok_full（home+分类都过） / catpaw_ok（CatPaw 服务启动并返回 /config） / home_only（仅首页） / needs_proxy（分类空） / not_spider
    for x in results:
        l2 = x.get("l2") or {}
        if not x.get("ok"):
            x["verdict"] = "timeout" if (x.get("timeout") or "超时" in str(x.get("error") or "")) else "not_spider"
        elif x.get("catpaw"):
            x["verdict"] = "catpaw_ok"
        elif deep and l2.get("category"):
            x["verdict"] = "ok_full"
        elif (x.get("l2") or {}).get("hint"):
            x["verdict"] = "needs_proxy"
        else:
            x["verdict"] = "home_only"
    verdict_by_key = {x.get("key"): x.get("verdict") for x in results if x.get("key")}
    ok_full = [k for k, v in verdict_by_key.items() if v == "ok_full"]
    catpaw_ok = [k for k, v in verdict_by_key.items() if v == "catpaw_ok"]
    ok_keys = ok_full + catpaw_ok
    promoted = 0
    with LOCK:
        cfg = load_cfg()
        changed = False
        for site in cfg["sites"]:
            k = site.get("key")
            if k not in verdict_by_key:
                continue
            site["js_verdict"] = verdict_by_key[k]
            changed = True
            if promote and k in ok_keys and (site.get("stage") or "plain") != "promoted":
                site["stage"] = "promoted"
                site["stage_view"] = "ok-js"
                site["promoted_at"] = int(time.time())
                promoted += 1
            elif demote_bad and verdict_by_key[k] not in ("ok_full", "catpaw_ok") and (site.get("stage") or "plain") == "promoted":
                site["stage"] = "candidate"
                site.pop("stage_view", None)
                changed = True
        for _k in dup_keys:
            _site = next((y for y in cfg["sites"] if y.get("key") == _k), None)
            if _site is not None:
                _site["js_verdict"] = "duplicate"
                if (_site.get("stage") or "plain") == "promoted":
                    _site["stage"] = "candidate"
                    _site.pop("stage_view", None)
                changed = True
        # 兜底：任何 JS 源只要不是 ok_full / catpaw_ok 就不能处于已转正状态（含未参与本次测试的重复条目）
        for site in cfg["sites"]:
            api = str(site.get("api") or "")
            if api.split("?")[0].endswith(".js") and (site.get("stage") or "plain") == "promoted" \
                    and str(site.get("js_verdict") or "") not in ("ok_full", "catpaw_ok"):
                site["stage"] = "candidate"
                site.pop("stage_view", None)
                changed = True
        if changed:
            save_cfg(cfg, "js-scan-verdict")
    try:
        record_add("js", "JS 源本地测试", len(results), len(ok_keys), 0, note="Node 执行器")
    except Exception:
        pass
    verdict_counts = {}
    for x in results:
        v = x.get("verdict") or "unknown"
        verdict_counts[v] = verdict_counts.get(v, 0) + 1
    return {"ok": True, "total": len(results), "okCount": len(ok_keys),
            "verdicts": verdict_counts,
            "promoted": promoted, "duplicates": dup, "proxy": bool(proxy),
            "results": results}


def js_summary():
    """JS 源判定汇总：每个 JS 源的 verdict/原因/发布状态。"""
    d = _read_json(JS_TEST_FILE, {}) or {}
    last = {x.get("key"): x for x in (d.get("results") or []) if x.get("key")}
    out = []
    for site in js_sources():
        k = site.get("key")
        r = last.get(k) or {}
        verdict = site.get("js_verdict") or r.get("verdict") or "unknown"
        l2 = r.get("l2") or {}
        reason = r.get("error") or l2.get("hint") or l2.get("error") or ""
        out.append({"key": k, "name": site.get("name"), "api": site.get("api"),
                    "stage": site.get("stage") or "plain", "verdict": verdict,
                    "reason": str(reason)[:160],
                    "published": (site.get("stage") or "") == "promoted" and verdict in ("ok_full", "catpaw_ok")})
    counts = {}
    for x in out:
        counts[x["verdict"]] = counts.get(x["verdict"], 0) + 1
    return {"ts": d.get("ts"), "total": len(out), "counts": counts, "items": out}

def sub_test(url, cap=120):
    "订阅地址检测：type1 CMS 逐站跑 cms_probe；type3（jar/JS）标记需客户端。"
    url = str(url or "").strip()
    if not url.startswith("http"):
        return {"ok": False, "error": "地址必须是 http(s)"}
    try:
        doc = _fetch_json(url, timeout=30)
    except Exception as e:
        return {"ok": False, "error": "下载/解析失败：%s" % str(e)[:120]}
    sites = doc.get("sites") or (doc if isinstance(doc, list) else [])
    if not isinstance(sites, list) or not sites:
        return {"ok": False, "error": "没有站点（sites 为空或格式不符）"}
    cms, jars, other = [], [], []
    for it in sites[:cap]:
        if not isinstance(it, dict):
            continue
        typ = int(it.get("type") or 0)
        name = str(it.get("name") or it.get("key") or "")
        api = str(it.get("api") or "")
        rec = {"name": name, "api": api, "type": typ}
        if typ == 1 or "/api.php" in api or "provide/vod" in api or api.endswith("json.php"):
            cms.append(rec)
        elif typ == 3:
            jars.append(rec)
        else:
            other.append(rec)
    from concurrent.futures import ThreadPoolExecutor
    def one(rec):
        try:
            p = cms_probe(rec["api"], timeout=15)
        except Exception as e:
            p = {"engine_ok": False, "media_ok": False, "error": str(e)[:80], "plays": 0}
        rec = dict(rec)
        rec.update({"engine_ok": bool(p.get("engine_ok")), "media_ok": bool(p.get("media_ok")),
                    "plays": int(p.get("plays") or 0), "error": str(p.get("error") or "")[:100],
                    "kind": "cms"})
        return rec
    results = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(one, cms))
    for rec in jars:
        rec = dict(rec)
        rec.update({"engine_ok": False, "media_ok": False, "plays": 0, "kind": "jar",
                    "error": "jar/JS 客户端蜘蛛（加固 jar + 网盘登录），服务端无法直接检测"})
        results.append(rec)
    for rec in other:
        rec = dict(rec)
        rec.update({"engine_ok": False, "media_ok": False, "plays": 0, "kind": "other",
                    "error": "未知类型，需客户端验证"})
        results.append(rec)
    cms_ok = sum(1 for r in results if r.get("kind") == "cms" and r.get("engine_ok"))
    media_ok = sum(1 for r in results if r.get("media_ok"))
    counts = {"total": len(results), "cms": len(cms), "cms_ok": cms_ok, "media_ok": media_ok,
              "jar": len(jars), "other": len(other)}
    payload = {"ts": int(time.time()), "url": url, "counts": counts, "results": results}
    try:
        atomic_write(SUB_TEST_FILE, json.dumps(payload, ensure_ascii=False, indent=2) + chr(10))
    except Exception:
        pass
    try:
        record_add("sub", "订阅检测", len(results), cms_ok, 0, note=url[:80])
    except Exception:
        pass
    return {"ok": True, "counts": counts, "results": results}

BASELINE_FILE = os.path.join(ROOT, "data", "libretv_baseline.json")


def libretv_baseline(url="https://cdn.jsdelivr.net/gh/rss1126/libretv-sources@main/libretv-sources.json"):
    """用 libretv-sources（人工验证过 ac=list）当基准，逐个 cms_probe 输出检测器通过率。"""
    try:
        doc = _fetch_json(url, timeout=40)
    except Exception as e:
        try:
            doc = fetch_json_proxy(url, timeout=40)
        except Exception:
            return {"ok": False, "error": "下载失败：%s" % str(e)[:100]}
    items = doc.get("sources") or doc.get("sites") or []
    if not isinstance(items, list) or not items:
        return {"ok": False, "error": "没有点播源（sources 为空）"}
    added = 0
    targets = []
    with LOCK:
        cfg = load_cfg()
        have = {str(x.get("api") or "") for x in cfg["sites"]}
        for it in items:
            if not isinstance(it, dict):
                continue
            api = str(it.get("url") or it.get("api") or "").strip()
            name = str(it.get("name") or api)[:40]
            if not api.startswith("http"):
                continue
            k = None
            for x in cfg["sites"]:
                if str(x.get("api") or "") == api:
                    k = x.get("key")
                    break
            if not k:
                k = _crawl_add_cms(cfg, name, api, have, tag="libretv基线")
                if k:
                    added += 1
            targets.append({"key": k, "name": name, "api": api})
        if added:
            save_cfg(cfg, "libretv-baseline")
    from concurrent.futures import ThreadPoolExecutor
    def one(t):
        r = cms_probe(t["api"], timeout=15)
        return {"key": t["key"], "name": t["name"], "api": t["api"],
                "ok": bool(r.get("engine_ok")), "media_ok": bool(r.get("media_ok")),
                "plays": int(r.get("plays") or 0), "error": str(r.get("error") or "")[:100],
                "via_proxy": bool(r.get("via_proxy"))}
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(one, targets))
    ok = sum(1 for r in results if r["ok"])
    media = sum(1 for r in results if r["media_ok"])
    payload = {"ts": int(time.time()), "url": url, "added": added,
               "total": len(results), "ok": ok, "media_ok": media,
               "rate": round(ok * 100.0 / max(1, len(results)), 1), "items": results}
    try:
        atomic_write(BASELINE_FILE, json.dumps(payload, ensure_ascii=False, indent=2) + chr(10))
    except Exception:
        pass
    try:
        record_add("sub", "libretv 基线测试", len(results), ok, 0, note="基线")
    except Exception:
        pass
    return {"ok": True, "added": added, "total": len(results), "okCount": ok,
            "mediaOk": media, "rate": payload["rate"], "items": results}


def conflux_test(url, ext_type="", ext_id="", input_data=None):
    """用 Conflux 扩展运行时测试扩展（list/search/detail/playback）。"""
    url = str(url or "").strip()
    if not url.startswith("http"):
        return {"ok": False, "error": "扩展地址必须是 http(s)"}
    payload = {"url": url, "extType": str(ext_type or ""), "extId": str(ext_id or ""),
               "input": input_data, "proxy": js_proxy()}
    try:
        return js_dev_call("/conflux", payload, timeout=215)
    except Exception as e:
        return {"ok": False, "error": "Conflux 运行时不可用：%s" % str(e)[:120]}

CONFLUX_FILE = os.path.join(ROOT, "data", "conflux_probe.json")


def conflux_import(catalog_url="https://maxbo718.github.io/conflux-subscribe/catalog-mirror.json"):
    """从 Conflux catalog 导入扩展并登记为扩展源（type3 + conflux 元数据）。"""
    catalog_url = str(catalog_url or "").strip()
    if not catalog_url.startswith("http"):
        return {"ok": False, "error": "目录地址必须是 http(s)"}
    try:
        doc = _fetch_json(catalog_url, timeout=40)
    except Exception as e:
        try:
            doc = fetch_json_proxy(catalog_url, timeout=40)
        except Exception:
            return {"ok": False, "error": "目录下载失败：%s" % str(e)[:100]}
    pkgs = doc.get("packages") or []
    if not isinstance(pkgs, list) or not pkgs:
        return {"ok": False, "error": "目录里没有 packages"}
    added = 0
    total = 0
    with LOCK:
        cfg = load_cfg()
        have_api = {str(x.get("api") or "") for x in cfg["sites"]}
        have_key = {x.get("key") for x in cfg["sites"]}
        for p in pkgs:
            if not isinstance(p, dict):
                continue
            url = str(p.get("url") or "").strip()
            pid = str(p.get("id") or "").strip()
            title = str(p.get("title") or pid or url)[:40]
            if not url.startswith("http"):
                continue
            total += 1
            slug = re.sub(r"[^0-9a-zA-Z_.-]", "", pid or hashlib.sha1(url.encode()).hexdigest()[:10])
            key = "cfx_" + slug
            if key in have_key or url in have_api:
                continue
            site = {"key": key, "name": title, "type": 3, "api": url,
                    "searchable": 0, "group": "Conflux", "stage": "candidate",
                    "crawl_tag": "conflux扩展",
                    "conflux": {"id": pid, "version": p.get("version") or "",
                                "md5": p.get("md5") or "", "types": p.get("types") or [],
                                "title": title, "updated": p.get("updated") or ""}}
            cfg["sites"].append(site)
            have_key.add(key)
            have_api.add(url)
            added += 1
        if added:
            save_cfg(cfg, "conflux-import")
    try:
        record_add("conflux", "Conflux 扩展导入", total, added, 0, note=catalog_url[:80])
    except Exception:
        pass
    return {"ok": True, "total": total, "added": added}


def conflux_scan(keys=None, *, start_embedded=True):
    """对扩展源跑 list 入口检测，结果写 data/conflux_probe.json。"""
    if not js_available_for_execution(start_embedded=start_embedded):
        return {"ok": False, "error": "Node 执行器未就绪", "skipped": True}
    with LOCK:
        cfg = load_cfg()
    targets = [x for x in cfg["sites"] if x.get("conflux") or str(x.get("crawl_tag") or "") == "conflux扩展"]
    if keys:
        want = set(keys)
        targets = [x for x in targets if x.get("key") in want]
    if not targets:
        return {"ok": True, "total": 0, "okCount": 0, "items": []}
    from concurrent.futures import ThreadPoolExecutor
    def one(x):
        url = str((x.get("conflux") or {}).get("url") or x.get("api") or "")
        payload = {"url": url, "extType": "list", "extId": "", "input": {"params": {}, "page": 1}, "proxy": js_proxy()}
        try:
            r = js_dev_call("/conflux", payload, timeout=215, start_embedded=start_embedded)
        except Exception as e:
            r = {"ok": False, "error": "运行时不可用：%s" % str(e)[:80]}
        items = ((r.get("result") or {}).get("items") or [])
        ok = bool(r.get("ok")) and len(items) > 0
        title = ""
        if items:
            title = str(items[0].get("title") or "")
        return {"key": x.get("key"), "name": x.get("name"), "url": url,
                "ok": ok, "items": len(items), "sample": [str(i.get("title") or "")[:30] for i in items[:3]],
                "error": "" if ok else str(r.get("error") or "没有返回条目")[:120]}
    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(one, targets))
    ok = sum(1 for r in results if r["ok"])
    payload = {"ts": int(time.time()), "total": len(results), "ok": ok, "items": results}
    try:
        atomic_write(CONFLUX_FILE, json.dumps(payload, ensure_ascii=False, indent=2) + chr(10))
    except Exception:
        pass
    try:
        record_add("conflux", "Conflux 扩展检测", len(results), ok, 0, note="list")
    except Exception:
        pass
    return {"ok": True, "total": len(results), "okCount": ok, "items": results}


def load_conflux():
    d = _read_json(CONFLUX_FILE, {}) or {}
    items = {r.get("key"): r for r in (d.get("items") or []) if r.get("key")}
    return {"items": items, "ts": d.get("ts"), "total": d.get("total") or len(items), "ok": d.get("ok") or 0}

CONFLUX_DEEP_FILE = os.path.join(ROOT, "data", "conflux_deep.json")
CONFLUX_CATALOGS = [
    {"id": "official", "name": "官方扩展全集（镜像）",
     "url": "https://maxbo718.github.io/conflux-subscribe/catalog-mirror.json"},
    {"id": "community", "name": "社区自建扩展",
     "url": "https://maxbo718.github.io/conflux-subscribe/catalog.json"},
    {"id": "samples", "name": "官方示例仓库",
     "url": "https://raw.githubusercontent.com/ConfluxOne/ExtensionSamples/main/bangumi/catalog.json"},
]


def conflux_deep(keys=None):
    """对可用的扩展源做 list→detail→playback 深检，验证条目/选集/线路。"""
    with LOCK:
        cfg = load_cfg()
    last = load_conflux().get("items") or {}
    targets = [x for x in cfg["sites"] if x.get("conflux")]
    if keys:
        want = set(keys)
        targets = [x for x in targets if x.get("key") in want]
    if not targets:
        return {"ok": True, "total": 0, "okCount": 0, "items": []}
    def call(url, typ, eid, inp):
        payload = {"url": url, "extType": typ, "extId": eid, "input": inp, "proxy": js_proxy()}
        try:
            return js_dev_call("/conflux", payload, timeout=215)
        except Exception as e:
            return {"ok": False, "error": str(e)[:100]}
    from concurrent.futures import ThreadPoolExecutor
    def one(x):
        url = str(x.get("api") or "")
        r = {"key": x.get("key"), "name": x.get("name"), "list": 0, "detail": False,
             "episodes": 0, "playback": False, "sources": 0, "sample": "", "error": "", "tier": "none"}
        lr = call(url, "list", "", {"params": {}, "page": 1})
        items = ((lr.get("result") or {}).get("items") or [])
        r["list"] = len(items)
        if not items:
            r["error"] = str(lr.get("error") or "list 无数据")[:100]
            return r
        ref = items[0].get("ref") or {"source": "custom", "id": items[0].get("id") or ""}
        dr = call(url, "detail", "", {"ref": ref})
        d = dr.get("result")
        if isinstance(d, list):
            d = {"items": d}
        if not isinstance(d, dict):
            d = {}
        eps = d.get("episodes") or d.get("lines") or d.get("items") or []
        if isinstance(eps, dict):
            eps = list(eps.values())
        r["detail"] = bool(dr.get("ok"))
        r["episodes"] = len(eps) if isinstance(eps, list) else 0
        if not dr.get("ok"):
            r["error"] = ("detail: " + str(dr.get("error") or ""))[:100]
        pr = call(url, "playback", "", {"ref": ref})
        p = pr.get("result")
        if isinstance(p, list):
            srcs = p
        elif isinstance(p, dict):
            srcs = p.get("sources") or p.get("lines") or p.get("items") or []
        else:
            srcs = []
        r["playback"] = bool(pr.get("ok")) and bool(srcs)
        r["sources"] = len(srcs) if isinstance(srcs, list) else 0
        if r["playback"] and isinstance(srcs, list) and srcs:
            first = srcs[0] or {}
            r["sample"] = str(first.get("url") or first.get("playUrl") or "")[:120]
        if r["playback"]:
            r["tier"] = "playback"
        elif r["detail"]:
            r["tier"] = "detail"
        elif r["list"]:
            r["tier"] = "list"
        return r
    with ThreadPoolExecutor(max_workers=3) as ex:
        results = list(ex.map(one, targets))
    ok = sum(1 for r in results if r["tier"] in ("playback", "detail"))
    payload = {"ts": int(time.time()), "total": len(results), "ok": ok, "items": results}
    try:
        atomic_write(CONFLUX_DEEP_FILE, json.dumps(payload, ensure_ascii=False, indent=2) + chr(10))
    except Exception:
        pass
    return {"ok": True, "total": len(results), "okCount": ok, "items": results}


def load_conflux_deep():
    d = _read_json(CONFLUX_DEEP_FILE, {}) or {}
    items = {r.get("key"): r for r in (d.get("items") or []) if r.get("key")}
    return {"items": items, "ts": d.get("ts"), "total": d.get("total") or len(items), "ok": d.get("ok") or 0}


def conflux_promote(keys=None, mode="list"):
    """把可用的扩展源转正（默认按 list 检测结果）。"""
    last = load_conflux().get("items") or {}
    deep = load_conflux_deep().get("items") or {}
    promoted = 0
    with LOCK:
        cfg = load_cfg()
        for x in cfg["sites"]:
            if not x.get("conflux"):
                continue
            k = x.get("key")
            if keys and k not in set(keys):
                continue
            good = bool((last.get(k) or {}).get("ok"))
            if mode == "deep":
                good = good and (deep.get(k) or {}).get("tier") in ("playback", "detail")
            if good and (x.get("stage") or "plain") != "promoted":
                x["stage"] = "promoted"
                x["stage_view"] = "ok-extension"
                x["promoted_at"] = int(time.time())
                promoted += 1
        if promoted:
            save_cfg(cfg, "conflux-promote")
    if promoted:
        try:
            with LOCK:
                publish(load_cfg())
        except Exception:
            pass
    return {"ok": True, "promoted": promoted}

def cms_scan(keys=None, progress=False):
    """对全部 CMS 类源做直连检测（cms_probe），结果合并进 engine 数据供状态展示。"""
    with LOCK:
        cfg = load_cfg()
    targets = []
    for x in cfg["sites"]:
        api = str(x.get("api") or "")
        if not api.startswith("http"):
            continue
        if str(x.get("type") or "") == "1" or CMS_RE.search(api):
            targets.append(x)
    if keys:
        want = set(keys)
        targets = [x for x in targets if x.get("key") in want]
    if not targets:
        return {"ok": True, "total": 0, "okCount": 0, "mediaCount": 0}
    from concurrent.futures import ThreadPoolExecutor
    counter = [0]
    counter_lock = threading.Lock()
    def one(x):
        try:
            p = cms_probe(str(x.get("api") or ""), timeout=15)
        except Exception as e:
            p = {"engine_ok": False, "media_ok": False, "error": str(e)[:80], "plays": 0}
        with counter_lock:
            counter[0] += 1
            if progress and QUICK.get("running"):
                QUICK["done"] = counter[0]
                QUICK["total"] = len(targets)
        key = x.get("key")
        try:
            _record_cms_health(key, p)
        except Exception:
            pass
        # Mirror the async start_cms_scan health/play semantics for this path.
        try:
            ss = str(p.get("search_state") or "unchecked")
            sbad = ss in ("polluting", "unsearchable", "list_only")
            transient = bool(p.get("transient")) or bool(p.get("net")) or ss == "unknown"
            if p.get("media_ok") and not sbad and ss != "unknown":
                health_update(key, True)
            elif sbad or transient:
                pass
            else:
                health_update(key, False)
        except Exception:
            pass
        return {"key": key, "name": x.get("name"), "engine_ok": bool(p.get("engine_ok")),
                "media_ok": bool(p.get("media_ok")), "media_ct": p.get("media_ct") or "",
                "direct": p.get("direct") or "", "plays": int(p.get("plays") or 0),
                "error": str(p.get("error") or "")[:120], "source": "cms-scan",
                "via_proxy": bool(p.get("via_proxy")), "net": bool(p.get("net")), "pan": False,
                "transient": bool(p.get("transient")),
                "search_state": str(p.get("search_state") or "unchecked"),
                "search_checked": bool(p.get("search_checked")),
                "search_items": int(p.get("search_items") or 0),
                "pollution_items": int(p.get("pollution_items") or 0),
                "search_error": str(p.get("search_error") or "")[:120],
                "search_keyword": str(p.get("search_keyword") or "")[:40],
                "search_self_ok": p.get("search_self_ok"),
                "search_ms": int(p.get("search_ms") or 0),
                "detail_ok": bool(p.get("detail_ok")), "detail_checked": bool(p.get("detail_checked")),
                "detail_ms": int(p.get("detail_ms") or 0),
                "detail_transient": bool(p.get("detail_transient")),
                "media_error": str(p.get("media_error") or "")[:120],
                "via_doh": bool(p.get("via_doh")),
                "doh": p.get("doh") if isinstance(p.get("doh"), dict) else {}}
    with ThreadPoolExecutor(max_workers=8) as ex:
        new = list(ex.map(one, targets))
    ok = sum(1 for r in new if r["engine_ok"])
    media = sum(1 for r in new if r["media_ok"])
    with LOCK:
        d = load_engine_raw()
        cur = {r.get("key"): r for r in (d.get("results") or []) if r.get("key")}
        for r in new:
            cur[r["key"]] = r
        d["results"] = list(cur.values())
        d["ts"] = int(time.time())
        try:
            atomic_write(ENGINE_FILE, json.dumps(d, ensure_ascii=False, indent=2) + chr(10))
        except Exception:
            pass
    bad_new = {r.get("key") for r in new if str(r.get("search_state") or "") in ("polluting", "unsearchable", "list_only")}
    try:
        with LOCK:
            cfg2 = load_cfg()
            demoted = 0
            if bad_new:
                for site in cfg2.get("sites") or []:
                    if site.get("key") in bad_new and (site.get("stage") or "") == "promoted":
                        site["stage"] = "candidate"
                        site.pop("stage_view", None)
                        demoted += 1
                if demoted:
                    save_cfg(cfg2, "cms-search-quarantine")
            publish(load_cfg())
    except Exception:
        pass
    try:
        record_add("cms", "CMS 直连检测", len(new), ok, 0, note="cms_probe")
    except Exception:
        pass
    try:
        health_history_snapshot()
    except Exception:
        pass
    return {"ok": True, "total": len(new), "okCount": ok, "mediaCount": media,
            "searchBad": sum(1 for r in new if str(r.get("search_state") or "") in ("polluting", "unsearchable", "list_only")),
            "items": new}

MULTINODE_FILE = os.path.join(ROOT, "data", "multinode.json")
GLOBALPING_BASE = os.environ.get("GLOBALPING_BASE", "https://api.globalping.io").rstrip("/")
MULTI = {"running": False, "done": 0, "total": 0, "current": "", "started": None, "finished": None}


def _gp_parse_url(url):
    u = urlparse(str(url or "").strip())
    scheme = (u.scheme or "http").lower()
    host = u.hostname or ""
    path = u.path or "/"
    if u.query:
        path += "?" + u.query
    return scheme, host, u.port or (443 if scheme == "https" else 80), path


def gp_http(url, method="GET", timeout=45, locations=None):
    """用 Globalping 官方 API 从多节点发一次 HTTP 请求，返回各节点结果。"""
    scheme, host, port, path = _gp_parse_url(url)
    if not host:
        return {"ok": False, "error": "URL 解析失败"}
    locs = locations or [{"magic": "China"}, {"magic": "Hong Kong"}, {"magic": "Japan"}, {"magic": "US"}]
    req_opts = {"method": method, "path": path.split("?")[0]}
    if "?" in path:
        req_opts["query"] = path.split("?", 1)[1]
    body = {"type": "http", "target": host, "locations": locs,
            "measurementOptions": {"protocol": scheme.upper(), "port": port,
                                  "request": req_opts}}
    headers = {"Content-Type": "application/json", "User-Agent": "tvbox-lan-multinode"}
    try:
        req = Request(GLOBALPING_BASE + "/v1/measurements", data=json.dumps(body).encode(), headers=headers)
        with urlopen(req, timeout=25) as r:
            created = json.loads(r.read())
    except Exception as e:
        return {"ok": False, "error": "Globalping 创建失败：%s" % str(e)[:100]}
    mid = created.get("id")
    if not mid:
        return {"ok": False, "error": "Globalping 无返回 id：%s" % str(created)[:100]}
    t0 = time.time()
    data = None
    while time.time() - t0 < timeout:
        time.sleep(2.5)
        try:
            with urlopen(GLOBALPING_BASE + "/v1/measurements/" + mid, timeout=20) as r:
                data = json.loads(r.read())
        except Exception:
            continue
        if data.get("status") != "in-progress":
            break
    if not data or data.get("status") == "in-progress":
        return {"ok": False, "error": "Globalping 超时未完成"}
    nodes = []
    for res in data.get("results") or []:
        pr = res.get("probe") or {}
        rr = res.get("result") or {}
        code = rr.get("statusCode")
        finished = rr.get("status") == "finished"
        nodes.append({"country": pr.get("country") or "", "city": pr.get("city") or "",
                      "network": pr.get("network") or "", "code": code,
                      "ms": int((rr.get("timings") or {}).get("total") or 0),
                      "ok": bool(finished and code and 200 <= int(code) < 400),
                      "error": str(rr.get("error") or "")[:80]})
    return {"ok": True, "measurement": mid, "nodes": nodes}


def _gp_summary(nodes):
    total = len(nodes)
    okn = sum(1 for n in nodes if n.get("ok"))
    cn = [n for n in nodes if n.get("country") == "CN"]
    foreign = [n for n in nodes if n.get("country") != "CN"]
    cn_ok = sum(1 for n in cn if n.get("ok"))
    f_ok = sum(1 for n in foreign if n.get("ok"))
    if total and okn == total:
        verdict = "all_ok"
    elif okn > 0:
        verdict = "partial"
    else:
        verdict = "all_fail"
    return {"total": total, "ok": okn, "china_total": len(cn), "china_ok": cn_ok,
            "foreign_total": len(foreign), "foreign_ok": f_ok, "verdict": verdict}


def multinode_probe_url(url, method="GET", locations=None):
    r = gp_http(url, method=method, locations=locations)
    if not r.get("ok"):
        return {"url": url, "ok": False, "error": r.get("error") or "失败"}
    nodes = r.get("nodes") or []
    out = {"url": url, "ok": True, "nodes": nodes, "ts": int(time.time())}
    out.update(_gp_summary(nodes))
    return out


def _mn_tag(m):
    if not m or not m.get("total"):
        return "", ""
    total = int(m.get("total") or 0)
    okn = int(m.get("ok") or 0)
    if okn >= total:
        return "外部全通", "ok"
    if okn > 0:
        if int(m.get("china_ok") or 0) == 0:
            return "仅海外可达", "overseas"
        return "部分可达", "partial"
    return "外部全挂", "fail"


def multinode_probe_key(key):
    """对单个源做多节点拨测并保存。"""
    with LOCK:
        cfg = load_cfg()
    site = next((x for x in cfg["sites"] if x.get("key") == key), None)
    if not site:
        return {"ok": False, "error": "源不存在"}
    api = str(site.get("api") or "")
    if not api.startswith(("http://", "https://")):
        return {"ok": False, "error": "该源不是 http 接口，无法拨测"}
    url = api
    if str(site.get("type") or "") == "1" or CMS_RE.search(api):
        sep = "&" if "?" in api else "?"
        url = api + sep + "ac=list&pg=1"
    r = multinode_probe_url(url)
    r["key"] = key
    r["name"] = site.get("name")
    r["api"] = api
    with LOCK:
        d = load_multinode()
        items = d.get("items") or {}
        items[key] = r
        d["items"] = items
        d["ts"] = int(time.time())
        try:
            atomic_write(MULTINODE_FILE, json.dumps(d, ensure_ascii=False, indent=2) + chr(10))
        except Exception:
            pass
    return r

def load_multinode():
    return _read_json(MULTINODE_FILE, {}) or {}


def multinode_scan(keys=None, cap=10):
    """对故障/网络受限的 CMS 源做多节点拨测，结果写 data/multinode.json。"""
    with LOCK:
        cfg = load_cfg()
    eng = load_engine().get("items") or {}
    targets = []
    for x in cfg["sites"]:
        api = str(x.get("api") or "")
        if not (api.startswith("http://") or api.startswith("https://")):
            continue
        if not (str(x.get("type") or "") == "1" or CMS_RE.search(api)):
            continue
        e = eng.get(x.get("key")) or {}
        bad = (not e.get("engine_ok")) or e.get("net") or e.get("error")
        if keys:
            if x.get("key") in set(keys):
                targets.append(x)
        elif bad:
            targets.append(x)
    targets = targets[:cap]
    if not targets:
        return {"ok": True, "started": False, "total": 0, "note": "没有需要拨测的源"}
    if MULTI.get("running"):
        return {"ok": False, "error": "拨测已在运行"}
    MULTI.update(running=True, done=0, total=len(targets), current="",
                 started=now(), finished=None)
    def worker():
        items = {}
        try:
            for x in targets:
                key = x.get("key")
                api = str(x.get("api") or "")
                MULTI["current"] = x.get("name") or key
                sep = "&" if "?" in api else "?"
                url = api + sep + "ac=list&pg=1"
                r = multinode_probe_url(url)
                r["key"] = key
                r["name"] = x.get("name")
                r["api"] = api
                items[key] = r
                MULTI["done"] = MULTI.get("done", 0) + 1
                time.sleep(1.0)
        except Exception as e:
            items["_error"] = {"error": str(e)[:120]}
        finally:
            with LOCK:
                d = load_multinode()
                old = d.get("items") or {}
                old.update(items)
                d["items"] = old
                d["ts"] = int(time.time())
                try:
                    atomic_write(MULTINODE_FILE, json.dumps(d, ensure_ascii=False, indent=2) + chr(10))
                except Exception:
                    pass
            MULTI.update(running=False, finished=now())
    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True, "started": True, "total": len(targets)}

CATPAW_DIR = os.path.join(ROOT, "www", "catpaw")
CATPAW_TEMPLATE = os.path.join(RES_DIR, "tools", "catpaw", "template.js")
if not os.path.isfile(CATPAW_TEMPLATE):
    CATPAW_TEMPLATE = os.path.join(ROOT, "tools", "catpaw", "template.js")


def catpaw_sources():
    """猫源使用的片源：已发布配置里的 CMS 源（type=1 或 CMS 接口）。"""
    with LOCK:
        cfg = load_cfg()
    try:
        pub = published_cfg(cfg)
    except Exception:
        pub = cfg
    out = []
    for x in pub.get("sites") or []:
        api = str(x.get("api") or "")
        if not api.startswith(("http://", "https://")):
            continue
        if not (str(x.get("type") or "") == "1" or CMS_RE.search(api)):
            continue
        out.append({"key": x.get("key"), "name": x.get("name") or x.get("key"),
                    "group": x.get("group") or "", "api": api})
    return out


def catpaw_build():
    """生成猫源包（index.js + index.config.js + md5），供猫源客户端站源订阅。"""
    tpl_path = CATPAW_TEMPLATE
    if not os.path.isfile(tpl_path):
        return {"ok": False, "error": "缺少模板 tools/catpaw/template.js"}
    srcs = catpaw_sources()
    tpl = open(tpl_path, "r", encoding="utf-8").read()
    host = (os.environ.get("PUBLIC_HOST") or "192.168.100.5").strip()
    js = tpl.replace("/*__SOURCES__*/[]", json.dumps(srcs, ensure_ascii=False))
    js = js.replace("/*__WORKBENCH__*/{ host: '192.168.100.5' }", json.dumps({"host": host}, ensure_ascii=False))
    import hashlib as _h
    os.makedirs(CATPAW_DIR, exist_ok=True)
    def _w(name, text):
        p = os.path.join(CATPAW_DIR, name)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, p)
    _w("index.js", js)
    cfgjs = "module.exports = {};\n"
    _w("index.config.js", cfgjs)
    md5 = _h.md5(js.encode("utf-8")).hexdigest()
    cfg_md5 = _h.md5(cfgjs.encode("utf-8")).hexdigest()
    _w("index.js.md5", md5)
    _w("index.config.js.md5", cfg_md5)
    zip_name = "catpaw.zip"
    try:
        import zipfile as _zf
        zp = os.path.join(CATPAW_DIR, zip_name)
        with _zf.ZipFile(zp + ".tmp", "w", _zf.ZIP_DEFLATED) as zf:
            zf.writestr("index.js", js)
            zf.writestr("index.config.js", cfgjs)
            zf.writestr("index.js.md5", md5)
            zf.writestr("index.config.js.md5", cfg_md5)
        os.replace(zp + ".tmp", zp)
    except Exception:
        zip_name = ""
    meta = {"ok": True, "built_at": int(time.time()), "sources": len(srcs), "md5": md5,
            "cfg_md5": cfg_md5, "bytes": len(js.encode("utf-8")),
            "url": "http://%s:18090/catpaw/index.js.md5" % host,
            "zip": ("http://%s:18090/catpaw/%s" % (host, zip_name) if zip_name else ""),
            "links": ["http://%s:18090/catpaw/index.js" % host, "http://%s:18090/catpaw/index.config.js" % host]}
    try:
        atomic_write(os.path.join(CATPAW_DIR, "meta.json"), json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    except Exception:
        pass
    return meta


def catpaw_status():
    meta = _read_json(os.path.join(CATPAW_DIR, "meta.json"), {}) or {}
    if not meta or not os.path.isfile(os.path.join(CATPAW_DIR, "index.js.md5")):
        try:
            meta = catpaw_build()
        except Exception as e:
            return {"ok": False, "error": str(e)[:120]}
    meta = dict(meta)
    meta["ok"] = True
    meta.setdefault("url", "http://%s:18090/catpaw/index.js.md5" % (os.environ.get("PUBLIC_HOST") or "192.168.100.5"))
    return meta


def config_validate():
    """自检各客户端发布文件：可解析、字段完整、api 可达/本地存在、无扩展/jar 混入。"""
    out = []
    for cid, meta in PACK_CLIENTS.items():
        fn = os.path.join(WWW, meta["file"])
        item = {"client": cid, "label": meta["label"], "file": meta["file"], "ok": False,
                "sites": 0, "kinds": {}, "issues": [], "warnings": []}
        try:
            doc = json.load(open(fn, "r", encoding="utf-8"))
        except Exception as e:
            item["issues"].append("读取失败: %s" % str(e)[:80])
            out.append(item)
            continue
        sites = doc.get("sites") or []
        item["sites"] = len(sites)
        kinds = {}
        keys = set()
        for s in sites:
            k = str(s.get("key") or "")
            api = str(s.get("api") or "")
            if not k or not s.get("name") or not api:
                item["issues"].append("存在缺少 key/name/api 的站点")
                break
            if k in keys:
                item["issues"].append("重复 key: " + k)
            keys.add(k)
            if k.startswith("cfx_"):
                item["issues"].append("混入 Conflux 扩展源: " + k)
            if k.startswith("jar_"):
                item["issues"].append("混入 jar 蜘蛛源（缺全局 spider）: " + k)
            if api.startswith("./py/") or api.startswith("./js/"):
                rel = api.split("?")[0][2:]
                if not os.path.isfile(os.path.join(WWW, rel)):
                    item["issues"].append("本地文件不存在: " + rel)
                kind = "py" if rel.endswith(".py") else "js"
            elif api.split("?")[0].endswith(".js"):
                kind = "js"
            elif api.split("?")[0].endswith(".py"):
                kind = "py"
            elif k.startswith("cms_") or "/api.php" in api or "provide/vod" in api:
                kind = "cms"
            else:
                kind = "other"
            kinds[kind] = kinds.get(kind, 0) + 1
        item["kinds"] = kinds
        if not sites:
            item["issues"].append("没有任何站点")
        if not doc.get("parses"):
            item["warnings"].append("未配置 parses（parse=1 的源可能播不了）")
        item["ok"] = not item["issues"]
        out.append(item)
    return {"ok": all(x["ok"] for x in out), "files": out, "ts": int(time.time())}

def load_engine_raw():
    return _read_json(ENGINE_FILE, {}) or {}


def load_engine():
    d = _read_json(ENGINE_FILE, {}) or {}
    items = {}
    for r in d.get("results") or []:
        k = r.get("key")
        if k:
            items[k] = {"engine_ok": bool(r.get("engine_ok")), "media_ok": bool(r.get("media_ok")),
                        "media_ct": r.get("media_ct") or "", "direct": r.get("direct") or "",
                        "plays": r.get("plays") or 0, "error": r.get("error") or "",
                        "source": r.get("source") or "", "name": r.get("name") or "",
                        "pan": bool(r.get("pan")), "via": r.get("via") or "",
                        "retried": bool(r.get("retried")),
                        "transient": bool(r.get("transient")),
                        "search_state": r.get("search_state") or "",
                        "search_checked": bool(r.get("search_checked")),
                        "search_items": int(r.get("search_items") or 0),
                        "pollution_items": int(r.get("pollution_items") or 0),
                        "search_error": r.get("search_error") or "",
                        "search_keyword": r.get("search_keyword") or "",
                        "search_self_ok": r.get("search_self_ok"),
                        "search_ms": int(r.get("search_ms") or 0),
                        "detail_ok": bool(r.get("detail_ok")),
                        "detail_checked": bool(r.get("detail_checked")),
                        "detail_ms": int(r.get("detail_ms") or 0),
                        "detail_transient": bool(r.get("detail_transient")),
                        "media_error": r.get("media_error") or "",
                        "via_doh": bool(r.get("via_doh")),
                        "doh": r.get("doh") if isinstance(r.get("doh"), dict) else {},
                        "via_proxy": bool(r.get("via_proxy")), "net": bool(r.get("net"))}
    ok = sum(1 for v in items.values() if v.get("engine_ok"))
    media = sum(1 for v in items.values() if v.get("media_ok"))
    return {"items": items, "ts": d.get("ts"), "total": len(items), "ok": ok, "media": media}


def api_subscription_policy(self, body):
    action = str((body or {}).get("action") or "").strip()
    try:
        with SUBSCRIPTION_POLICY_LOCK:
            p = load_subscription_policy()
            if action in ("adult_master", "adult-master"):
                v = body.get("enabled")
                if not isinstance(v, bool):
                    return self.send_json({"ok": False, "error": "enabled 必须是布尔值"}, 400)
                p["adult_master_enabled"] = v
            elif action == "link":
                lid = str(body.get("id") or "").strip()
                if lid not in SUBSCRIPTION_GUIDE_LINK_IDS:
                    return self.send_json({"ok": False, "error": "未知订阅链接: " + lid}, 400)
                v = body.get("enabled")
                if not isinstance(v, bool):
                    return self.send_json({"ok": False, "error": "enabled 必须是布尔值"}, 400)
                p.setdefault("links", {})[lid] = v
            elif action == "rating":
                key = str(body.get("key") or "").strip()
                v = str(body.get("rating") or "").strip().lower()
                if not key:
                    return self.send_json({"ok": False, "error": "缺少源 key"}, 400)
                if v not in subscription_policy.VALID_RATINGS:
                    return self.send_json({"ok": False, "error": "rating 只能是 green / adult / unknown"}, 400)
                p.setdefault("ratings", {})[key] = v
            else:
                return self.send_json({"ok": False, "error": "未知操作"}, 400)
            save_subscription_policy(p)
            return self.send_json({"ok": True, "adult_master_enabled": p["adult_master_enabled"],
                                   "links": p["links"], "ratings": p["ratings"]})
    except Exception as e:
        return self.send_json({"ok": False, "error": "订阅策略保存失败: " + str(e)[:120]}, 500)


def guide_info(self):
    base = self.client_base()
    admin = self.admin_base()
    pb = self.player_public()
    l5 = load_l5().get("items") or {}
    with LOCK:
        cfg = load_cfg()
    pub = published_cfg(cfg)
    policy = load_subscription_policy()
    ratings = policy.get("ratings") or {}
    lives = len(cfg.get("lives") or [])
    pub_sites = pub.get("sites") or []
    deep = load_deep().get("items") or {}
    deep_sites = [x for x in (cfg.get("sites") or [])
                  if (deep.get(x.get("key")) or {}).get("tier") in ("direct", "client")
                  and int((deep.get(x.get("key")) or {}).get("score") or 0) >= 50
                  and (deep.get(x.get("key")) or {}).get("probe_ok") is not False
                  and (x.get("stage") or "") != "rejected"]
    l5_sites = [x for x in (cfg.get("sites") or [])
                if (l5.get(x.get("key")) or {}).get("status") == "ok"]

    def _sites_from_file(name):
        try:
            with open(os.path.join(WWW, name), "r", encoding="utf-8-sig") as fh:
                return json.load(fh).get("sites") or []
        except Exception:
            return []

    safe_sites = _sites_from_file("ok-safe.json")
    catvod_sites = _sites_from_file("catvod.json") or pub_sites

    def _row(app, link_id, url, sites, note, primary=False):
        c = subscription_policy.summarize(sites, ratings)
        sep = "&" if "?" in url else "?"
        return {"id": link_id, "app": app, "url": url,
                "full_url": url + sep + "view=full", "green_url": url + sep + "view=green",
                "primary": primary, "sites": c["total"], "green_sites": c["green"],
                "adult_sites": c["adult"], "unknown_sites": c["unknown"],
                "adult": c["adult"] > 0, "enabled": subscription_link_enabled(policy, link_id),
                "note": note}

    rows = [
        _row("TVBox / FongMi", "tvbox", base + "/tvbox.json", pub_sites,
             "通用客户端填这个；已按发布策略过滤", True),
        _row("OK影视", "ok", base + "/ok.json", pub_sites,
             "补了 parses/flags，推荐先用这个", True),
        _row("OK影视 · 保守版", "ok-safe", base + "/ok-safe.json", safe_sites,
             "再排掉 parse/本地服务/Java 风险"),
        _row("OK影视 · 深度扫描版", "ok-deep", admin + "/api/cfg/ok-deep", deep_sites,
             "多线路/多集/双策略拉流通过，比 ok.json 宽"),
        _row("OK影视 · 实机版", "ok-android", admin + "/api/cfg/ok-android", l5_sites,
             "只放 L5 实机验证通过的源，可能为空"),
        _row("天光云影", "tgyy", base + "/tgyy.json", pub_sites,
             "抖音/网页嗅探更宽容，优先试高危源"),
        _row("ArcaneTV", "arcane", admin + "/arcane.json", pub_sites,
             "插件接口填这个；内置 Python 运行库，py/CMS 源可直接用"),
        _row("猫影视 / CatVod", "catvod", base + "/catvod.json", catvod_sites,
             "CMS 桥 + py 混合结构"),
        _row("全量实验", "ok-lab", admin + "/api/cfg/ok-lab", cfg.get("sites") or [],
             "200 个全量，含未验证/Android 依赖源，仅供调试"),
        {"id": "live-m3u", "app": "直播（m3u）", "url": pb + "/live.m3u", "sites": lives,
         "note": "电视直播列表，可直接给 IPTV 播放器", "adult": False, "enabled": True,
         "green_url": "", "full_url": "", "green_sites": 0, "adult_sites": 0, "unknown_sites": 0},
        {"id": "live-txt", "app": "直播（txt）", "url": pb + "/live.txt", "sites": lives,
         "note": "部分老壳只认 txt 格式", "adult": False, "enabled": True,
         "green_url": "", "full_url": "", "green_sites": 0, "adult_sites": 0, "unknown_sites": 0},
    ]
    return {
        "base": base, "admin": admin, "player": pb,
        "rows": rows,
        "adult_master_enabled": bool(policy.get("adult_master_enabled", True)),
        "tips": [
            "填地址时不要带多余空格；同一局域网直连 NAS IP 即可，不需要域名。",
            "🌿 绿色只保留非成人源；🔞 全面含成人源。每条客户端链接可分别复制绿色/全面地址。",
            "顶部的成人订阅总闸只影响含成人源的「全面」链接；绿色链接不受影响。",
            "OK影视若提示“配置格式错误”，先换 ok-safe.json 试；仍失败看接口页的自检。",
            "电视端播不了但 NAS 能播，多半是编码（H.265）或需要专用解析，去候选区看“结论”列。",
        ],
    }

def stage_counts(cfg):
    out = {"candidate": 0, "promoted": 0, "rejected": 0, "plain": 0}
    for x in cfg.get("sites") or []:
        st = (x.get("stage") or "").strip()
        if st in out:
            out[st] += 1
        else:
            out["plain"] += 1
    return out


def api_stage(self, body):
    act = str(body.get("action") or "check")
    keys = body.get("keys")
    if isinstance(keys, str):
        keys = [keys]
    if not isinstance(keys, list):
        keys = []
    keys = [str(k) for k in keys][:60]
    with LOCK:
        cfg = load_cfg()
    by_key = {x.get("key"): x for x in cfg["sites"]}
    if act == "check":
        if not runtime_checks.ready(PLAYER_INTERNAL, "tvbox-player"):
            return self.send_json({"error": "试播服务未就绪，未运行源检测"}, 503)
        started = start_stage_check(keys)
        with STAGE_LOCK:
            total = STAGE["total"]
        return self.send_json({"ok": True, "started": started, "total": total})
    if act == "stop":
        with STAGE_LOCK:
            STAGE["stop"] = True
        return self.send_json({"ok": True})
    if act in ("promote", "reject", "reset", "candidate"):
        changed = 0
        for k in keys:
            site = by_key.get(k)
            if not site:
                continue
            if act == "promote":
                site["stage"] = "promoted"
                site["stage_view"] = str(body.get("view") or "ok")
                site["promoted_at"] = int(time.time())
            elif act == "reject":
                site["stage"] = "rejected"
            elif act == "candidate":
                site["stage"] = "candidate"
            else:
                site.pop("stage", None)
                site.pop("stage_view", None)
            changed += 1
        if changed:
            with LOCK:
                save_cfg(cfg, "stage-" + act)
            audit("stage", "%s %d 个" % (act, changed))
        return self.send_json({"ok": True, "changed": changed, "counts": stage_counts(cfg)})
    return self.send_json({"error": "未知动作"}, 400)


def _count_sites(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return len(json.load(fh).get("sites") or [])
    except Exception:
        return 0


def about_info(self):
    with LOCK:
        cfg = load_cfg()
        pub = published_cfg(cfg)
    ok_n = _count_sites(os.path.join(WWW, "ok.json"))
    safe_n = _count_sites(os.path.join(WWW, "ok-safe.json"))
    lab_n = len(cfg["sites"])
    try:
        with open(os.path.join(DATA, "playback_verified.json"), "r", encoding="utf-8") as fh:
            verified = json.load(fh)
        l4 = int(verified.get("count") or len(verified.get("items") or verified.get("results") or []))
    except Exception:
        l4 = 0
    try:
        with open(os.path.join(DATA, "usability.json"), "r", encoding="utf-8") as fh:
            probe = json.load(fh).get("results") or {}
    except Exception:
        probe = {}
    probe_ok = sum(1 for v in probe.values() if v.get("status") == "ok")
    base = self.client_base()
    pb = self.player_public()
    bridge = "disabled"
    if PARSE_BRIDGE:
        try:
            with urlopen(Request(PARSE_BRIDGE + "/health", headers={"User-Agent": "tvbox-about"}), timeout=3) as r:
                bridge = "up" if r.status == 200 else "err"
        except Exception:
            bridge = "unknown"
    return {
        "name": "TVBox-LAN",
        "version": APP_VERSION,
        "repo": REPO_URL,
        "license": "MIT",
        "base": base,
        "player": pb,
        "views": [
            {"id": "ok", "label": "平衡版 ok.json", "url": base + "/ok.json", "sites": ok_n,
             "desc": "NAS 侧媒体响应（L4）已确认 + 未判 dead"},
            {"id": "ok-safe", "label": "保守版 ok-safe.json", "url": base + "/ok-safe.json", "sites": safe_n,
             "desc": "L4 中再排除 parse/本地服务等风险"},
            {"id": "ok-lab", "label": "全量实验版", "url": self.admin_base() + "/api/cfg/ok-lab", "sites": lab_n,
             "desc": "全部源，含未验证与 Android 运行时依赖"},
        ],
        "evidence": {
            "l4": l4,
            "probe_ok": probe_ok,
            "sites": len(cfg["sites"]),
            "l5_ok": sum(1 for v in (load_l5().get("items") or {}).values()
                         if (v or {}).get("status") == "ok"),
            "l5_total": len(load_l5().get("items") or {}),
            "web": len(load_web()),
        },
        "services": {"player": bool(pb), "parse_bridge": bridge},
        "docs": [],
    }



def api_websrc(self, body):
    act = str(body.get("action") or "add")
    items = load_web()
    if act == "delete":
        url = str(body.get("url") or "")
        items = [x for x in items if x.get("url") != url]
        with LOCK:
            save_web(items)
        return self.send_json({"ok": True, "items": items})
    if act in ("check", "all"):
        targets = items if act == "all" else [x for x in items if x.get("url") == str(body.get("url") or "")]
        for it in targets:
            web_check(it)
        with LOCK:
            save_web(items)
        return self.send_json({"ok": True, "checked": len(targets), "items": items})
    url = str(body.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return self.send_json({"error": "只支持 http(s) 地址"}, 400)
    for it in items:
        if it.get("url") == url:
            web_check(it)
            with LOCK:
                save_web(items)
            return self.send_json({"ok": True, "exists": True, "item": it})
    item = {"url": url, "name": str(body.get("name") or ""), "added": int(time.time())}
    item["id"] = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
    web_check(item)
    items.append(item)
    with LOCK:
        save_web(items)
    audit("websrc", url)
    return self.send_json({"ok": True, "item": item, "items": items})

def api_l5(self, body):
    key = str(body.get("key") or "").strip()
    if not key:
        return self.send_json({"error": "缺少 key"}, 400)
    d = load_l5()
    items = d.get("items") or {}
    if str(body.get("action")) == "clear":
        items.pop(key, None)
    else:
        status = str(body.get("status") or "").strip()
        if status not in ("ok", "black", "nodep", "parse", "net"):
            return self.send_json({"error": "status 只能是 ok/black/nodep/parse/net"}, 400)
        items[key] = {"status": status, "note": str(body.get("note") or "")[:300],
                      "device": str(body.get("device") or "")[:80],
                      "ts": int(time.time())}
    d["items"] = items
    with LOCK:
        save_l5(d)
    audit("l5", "%s %s" % (key, body.get("status") or "clear"))
    ok = sum(1 for v in items.values() if (v or {}).get("status") == "ok")
    return self.send_json({"ok": True, "items": items, "okCount": ok})

def api_browser_sniff(self, body):
    if not isinstance(body, dict):
        body = {}
    url = str(body.get("url") or "").strip()[:2048]
    if not _valid_browser_url(url):
        return self.send_json({"ok": False, "error_code": "INVALID_URL",
                               "error": "只允许 http/https 播放页地址"}, 400)
    try:
        timeout = int(body.get("timeout") or 20)
    except (TypeError, ValueError):
        timeout = 20
    timeout = max(5, min(60, timeout))
    try:
        wait = int(body.get("wait") if body.get("wait") is not None else 8)
    except (TypeError, ValueError):
        wait = 8
    wait = max(0, min(40, wait))
    res = _browser_sniff(url, timeout=timeout, wait=wait)
    return self.send_json(res)


def api_parsecheck(self, body):
    if isinstance(body, dict) and str(body.get("action") or "") == "cancel":
        with PARSECHECK_LOCK:
            running = bool(PARSECHECK.get("running"))
            if running:
                PARSECHECK["cancelled"] = True
        if running:
            save_parsecheck()
        return self.send_json({"ok": True, "cancelled": running})
    keys = body.get("keys") if isinstance(body, dict) else None
    if not isinstance(keys, list):
        keys = []
    keys = [str(k) for k in keys][:12]
    scope = str((body or {}).get("scope") or "auto") if isinstance(body, dict) else "auto"
    started = start_parsecheck(keys, scope=scope)
    with PARSECHECK_LOCK:
        total = int(PARSECHECK.get("total") or 0)
        info = {"total": total, "scope": PARSECHECK.get("scope") or "",
                "selectedBy": PARSECHECK.get("selected_by") or "",
                "running": bool(PARSECHECK.get("running")),
                "error": PARSECHECK.get("error") or ""}
    err = "" if started else ("已有解析检查在运行，请稍候" if info["running"] else (info["error"] or "没有可检测的源"))
    return self.send_json({"ok": True, "started": started, "total": total,
                           "scope": info["scope"], "selectedBy": info["selectedBy"],
                           "running": info["running"], "error": err})


# ===== 更新检查：GitHub 直连 + 镜像质量测试 =====

RELEASE_VERSION = "0.6.0"
WEBDAV_FILE = os.path.join(DATA, "webdav.json")
WEBDAV_PAIR_LOCK = threading.Lock()
WEBDAV_PAIRS = {}
IMPORT_PAIR_LOCK = threading.Lock()
IMPORT_PAIRS = {}
UPDATE_REPO = "liwei9745/tvbox-lan"
UPDATE_API_URL = "https://api.github.com/repos/%s/releases/latest" % UPDATE_REPO
# 实测可用线路（2026-12）：直连 + 三个 GitHub 加速镜像。
# 定期检查：版本 API 可经镜像访问；下载时按 Range 实测延迟自动选最优，也允许手动指定。
UPDATE_MIRRORS = [
    ("direct", "GitHub 直连", ""),
    ("ghproxynet", "ghproxy.net", "https://ghproxy.net/"),
    ("ghproxyorg", "gh-proxy.org", "https://gh-proxy.org/"),
    ("ghproxycom", "gh-proxy.com", "https://gh-proxy.com/"),
]
_UPDATE_LOCK = threading.Lock()
_UPDATE_CACHE = {"latest_ts": 0.0, "latest": None, "probe": {}}


def _up_guess_assets(ver):
    """镜像只能给出 tag 时的候选资产名；与 unified release 的实际命名保持一致。"""
    apks = ["TVBox-LAN-%s-android-%s-%s.apk" % (ver, edition, abi)
            for edition in ("mobile", "tv")
            for abi in ("arm64-v8a", "armeabi-v7a", "x86_64", "universal")]
    return apks + [
        "TVBox-LAN-%s-win-x64.exe" % ver,
        "TVBox-LAN-%s-mac-arm64.dmg" % ver,
        "TVBox-LAN-%s-linux-x86_64.AppImage" % ver,
        "TVBox-LAN-%s-linux-amd64.deb" % ver,
        "TVBox-LAN-%s-server-windows-x64.zip" % ver,
        "TVBox-LAN-%s-server-macos-arm64.zip" % ver,
        "TVBox-LAN-%s-server-linux-x64.zip" % ver,
        # v0.3.48 及更早版本的旧命名，保留兼容
        "TVBox-LAN-%s-android.apk" % ver,
    ]


def _is_docker_env():
    try:
        if os.path.exists("/.dockerenv"):
            return True
        if os.path.exists("/proc/1/cgroup"):
            cg = open("/proc/1/cgroup", "r", encoding="utf-8", errors="ignore").read().lower()
            if ("docker" in cg) or ("kubepods" in cg) or ("containerd" in cg):
                return True
    except Exception:
        pass
    return False


_NETWORK_SLOTS = threading.BoundedSemaphore(3)


def detection_capabilities(runtime, host=""):
    if not host:
        host = str((load_settings().get("tv") or {}).get("host") or "").strip()
    js_act = js_dev_active()
    js_base = js_act["base"]
    caps = runtime_checks.detect(runtime["kind"], PLAYER_INTERNAL, js_base, ADB_AGENT, host)
    js_online = bool(js_act.get("healthy"))
    caps["nodeRunner"] = js_online
    caps["jsRuntime"] = js_online
    js_mode = js_engine_mode(js_act, runtime["kind"])
    js_health = js_act.get("health") or {}
    js_engine = {"mode": js_mode, "online": js_online, "state": "ready" if js_online else "",
                 "version": str(js_health.get("node") or ""), "error": ""}
    if js_mode == "embedded":
        js_engine["startupMode"] = js_embedded_startup_mode()
    if js_act.get("fallback"):
        js_engine["fallback"] = True
        js_engine["fallbackFrom"] = "remote"
        js_engine["error"] = str(js_act.get("fallback_error") or "远程 JS 执行器未连通，已回退内置/本机 Node")
    if js_online:
        for _k in ("active", "queued", "limit", "queueLimit", "queueTimeoutMs", "jobCancellation", "uptimeSec", "startedAt", "rssMb", "heapUsedMb", "jobs"):
            if _k in js_health:
                js_engine[_k] = js_health.get(_k)
    if not js_online:
        if js_mode == "embedded":
            state, error, can_start = js_embedded_pending(js_act)
            js_engine.update(state=state, error=error)
            if can_start:
                js_engine.update(canStart=True, jobCancellation=True)
        else:
            js_engine["state"] = "unreachable" if js_mode == "remote" else "unavailable"
            if js_act.get("configured_remote"):
                js_engine["error"] = str(js_act.get("fallback_error") or "")
    caps["jsEngine"] = js_engine
    caps["localPlaybackTest"] = runtime.get("kind") == "android"
    # 真机实测可用条件：ADB 在线设备或本机回环发现 FongMi API。
    try:
        local_clients = player_clients.scan(timeout=0.25)
    except Exception:
        local_clients = []
    try:
        adb_targets = device_links.online_adb_targets()
    except Exception:
        adb_targets = []
    try:
        saved_pc = player_clients.load_binding(PLAYER_CLIENT_FILE) or {}
    except Exception:
        saved_pc = {}
    had = bool(caps.get("devicePlaybackTest"))
    caps["localPlayerClients"] = len(local_clients)
    caps["localPlayerClientSaved"] = bool(saved_pc)
    caps["localPlayerAutoWake"] = bool(saved_pc and saved_pc.get("autoWake"))
    caps["adbConnected"] = bool(had or adb_targets)
    caps["devicePlaybackTest"] = bool(had or local_clients or adb_targets or saved_pc)
    sources = []
    if had: sources.append("agent")
    if adb_targets: sources.append("adb")
    if local_clients: sources.append("local")
    if saved_pc: sources.append("saved")
    caps["devicePlaybackSources"] = sources
    return caps


def node_ready():
    return bool(js_dev_active().get("healthy"))


def js_available_for_execution(*, start_embedded=True):
    active = js_dev_active()
    if active.get("healthy"):
        return True
    return bool(start_embedded and active.get("embedded_selected") and js_embedded_pending(active)[2])


def _android_abi():
    """Android 当前 ABI：优先用 Kotlin 传入的 Build.SUPPORTED_ABIS[0]，其次平台探测。"""
    try:
        import platform as _pl
        raw = str(os.environ.get("TVBOX_ANDROID_ABI") or _pl.machine() or "").strip().lower()
    except Exception:
        raw = str(os.environ.get("TVBOX_ANDROID_ABI") or "").strip().lower()
    table = {
        "arm64-v8a": "arm64-v8a", "aarch64": "arm64-v8a", "arm64": "arm64-v8a",
        "armeabi-v7a": "armeabi-v7a", "armv7l": "armeabi-v7a", "armv8l": "armeabi-v7a",
        "x86_64": "x86_64", "amd64": "x86_64", "x86": "x86_64",
        "universal": "universal",
    }
    return table.get(raw, "universal")


def update_runtime():
    """当前运行环境：给更新页自动选对平台资产，并给 Docker / 收件箱提示提供真实路径。"""
    try:
        import platform as _pl
        arch = _pl.machine()
    except Exception:
        arch = ""
    edition = abi = ""
    if _is_android_runtime():
        kind = "android"
        edition = "tv" if os.environ.get("TVBOX_ANDROID_TV") == "1" else "mobile"
        abi = _android_abi()
        suffix = "-android-%s-%s.apk" % (edition, abi)
        label = "Android TV" if edition == "tv" else "Android 手机 / 平板"
    elif os.environ.get("TVBOX_DESKTOP") == "1":
        if sys.platform.startswith("win"):
            kind = "desktop-windows"; label = "Windows 桌面版"; suffix = "-win-x64.exe"
        elif sys.platform == "darwin":
            kind = "desktop-macos"; label = "macOS 桌面版"; suffix = "-mac-arm64.dmg"
        else:
            kind = "desktop-linux"; label = "Linux 桌面版"; suffix = "-linux-x86_64.AppImage"
    elif _is_docker_env():
        kind = "docker"; label = "Docker 容器"; suffix = "-server-linux-x64.zip"
    elif sys.platform.startswith("win"):
        kind = "server-windows"; label = "Windows 独立服务端"; suffix = "-server-windows-x64.zip"
    elif sys.platform == "darwin":
        kind = "server-macos"; label = "macOS 独立服务端"; suffix = "-server-macos-arm64.zip"
    else:
        kind = "server-linux"; label = "Linux 独立服务端"; suffix = "-server-linux-x64.zip"
    out = {"kind": kind, "label": label, "assetSuffix": suffix, "arch": arch,
           "osFamily": "windows" if sys.platform.startswith("win") else ("macos" if sys.platform == "darwin" else ("android" if kind == "android" else "linux")),
           "cwd": os.getcwd(), "root": ROOT, "data": DATA, "inbox": INBOX,
           "dataRel": os.path.relpath(DATA, ROOT).replace(os.sep, "/"),
           "inboxRel": os.path.relpath(INBOX, ROOT).replace(os.sep, "/"),
           "isDocker": kind == "docker"}
    out["androidEdition"] = edition if kind == "android" else ""
    out["androidAbi"] = abi if kind == "android" else ""
    out["assetUniversal"] = ("-android-%s-universal.apk" % edition) if kind == "android" else ""
    if kind == "docker":
        out["dockerUpdate"] = {
            "cwd": os.getcwd(), "root": ROOT, "data": DATA,
            "composeHint": "宿主机进入 docker-compose.yml 所在目录（通常就是挂载到容器 /srv 的目录）",
            "enterCommands": ["cd <docker-compose.yml 所在目录>", "git pull   # 仅源码 bind-mount 方式需要；镜像方式可跳过"],
            "commands": ["# --- 停止与清理 ---", "docker compose down               # 停止并删除容器、网络（默认保留数据卷）", "# 1. 从远程仓库拉取 docker-compose.yml 中定义的所有最新镜像", "docker compose pull", "# 2. 拉取完成后，在后台重新启动服务（会自动使用刚拉取的新镜像）", "docker compose up -d"],
            "imageCommands": ["docker compose down", "docker compose pull", "docker compose up -d"],
            "note": "更新后刷新本页；容器内 /srv 对应的宿主机目录可通过 docker inspect 查看。",
        }
    return out


def _up_default_asset(assets):
    rt = update_runtime()
    suffix = rt.get("assetSuffix") or ""
    if rt.get("kind") == "android":
        # 优先精确匹配当前版本 × 当前 ABI，其次 universal、旧命名，最后同版本任意 ABI。
        for want in (suffix, rt.get("assetUniversal") or "", "-android.apk"):
            if not want:
                continue
            for a in assets:
                if a.endswith(want):
                    return a
        edition = rt.get("androidEdition") or ""
        marker = "-android-%s-" % edition if edition else ""
        for a in assets:
            if marker and marker in a and a.endswith(".apk"):
                return a
        return ""
    for a in assets:
        if suffix and a.endswith(suffix):
            return a
    for a in assets:
        if suffix and suffix in a:
            return a
    return ""


def _up_atom_from(prefix, mid, name, timeout=10):
    url = prefix + "https://github.com/" + UPDATE_REPO + "/releases.atom"
    req = Request(url, headers={"User-Agent": UA_FETCH})
    with urlopen(req, timeout=timeout) as r:
        final = r.geturl() or url
        text = r.read(600000).decode("utf-8", "replace")
    m = re.search(r"/releases/tag/(v?[0-9][0-9A-Za-z._-]*)", final + " " + text)
    if not m:
        return None
    tag = m.group(1)
    ver = tag[1:] if tag.lower().startswith("v") else tag
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]+){1,3}", ver):
        return None
    return {"ok": True, "version": ver, "tag": "v" + ver, "assets": _up_guess_assets(ver),
            "source": "直接 Atom" if mid == "direct" else "镜像 Atom " + name, "source_id": mid,
            "html_url": "https://github.com/" + UPDATE_REPO + "/releases/tag/" + tag,
            "published_at": None, "notes": ""}


def _up_atom_latest():
    try:
        return _up_atom_from("", "direct", "GitHub 直连", 8)
    except Exception:
        return None


def _up_try_latest(entry, timeout=10):
    """版本来源：API（直连或经镜像，带真实资产/摘要）→ releases.atom → 发布页。"""
    mid, name, prefix = entry
    # 1) Release API 可经镜像访问，能拿到真实资产名、大小与 SHA-256。
    try:
        req = Request(prefix + UPDATE_API_URL, headers={"User-Agent": UA_FETCH, "Accept": "application/vnd.github+json"})
        with urlopen(req, timeout=timeout) as r:
            j = json.loads(r.read(2000000).decode("utf-8", "replace"))
        tag = str(j.get("tag_name") or "").strip()
        ver = tag[1:] if tag.lower().startswith("v") else tag
        if re.fullmatch(r"[0-9]+(?:[.][0-9]+){1,3}", ver) and not j.get("prerelease") and not j.get("draft"):
            meta = {}
            for row in j.get("assets") or []:
                asset = str(row.get("name") or "")
                if not asset.startswith("TVBox-LAN-") or ".." in asset or "/" in asset:
                    continue
                sha = str(row.get("digest") or "").lower()
                meta[asset] = {"size": max(0, int(row.get("size") or 0)),
                               "sha256": sha[7:] if re.fullmatch("sha256:[a-f0-9]{64}", sha) else ""}
            return {"ok": True, "version": ver, "tag": tag if tag.startswith("v") else "v" + ver,
                    "assets": list(meta), "meta": meta,
                    "source": "直接 API" if mid == "direct" else "镜像 API " + name,
                    "source_id": mid, "html_url": j.get("html_url") or "",
                    "published_at": j.get("published_at"), "notes": (j.get("body") or "")[:1500]}
    except Exception:
        pass
    # 2) releases.atom：GitHub 直连与 gh-proxy.org / gh-proxy.com 可用。
    try:
        got = _up_atom_from(prefix, mid, name, timeout)
        if got:
            return got
    except Exception:
        pass
    # 3) 发布页重定向/HTML：ghproxy.net 等可用。
    try:
        url = prefix + "https://github.com/" + UPDATE_REPO + "/releases/latest"
        req = Request(url, headers={"User-Agent": UA_FETCH})
        with urlopen(req, timeout=timeout) as r:
            final = r.geturl() or url
            html = r.read(600000).decode("utf-8", "replace")
        m = re.search(r"/releases/tag/(v?[0-9][0-9A-Za-z._-]*)", final + " " + html)
        if not m:
            return None
        tag = m.group(1)
        ver = tag[1:] if tag.lower().startswith("v") else tag
        if not re.fullmatch(r"[0-9]+(?:[.][0-9]+){1,3}", ver):
            return None
        return {"ok": True, "version": ver, "tag": "v" + ver, "assets": _up_guess_assets(ver),
                "source": "镜像页面 " + name, "source_id": mid,
                "html_url": "https://github.com/" + UPDATE_REPO + "/releases/tag/" + tag,
                "published_at": None, "notes": ""}
    except Exception:
        return None


def _up_latest(force=False):
    with _UPDATE_LOCK:
        cached = _UPDATE_CACHE.get("latest")
        if not force and cached and time.time() - _UPDATE_CACHE["latest_ts"] < 600:
            return cached
    # A stale mirror must not win a race against the official release API.
    direct = _up_try_latest(UPDATE_MIRRORS[0])
    found = direct
    if not direct:
        with ThreadPoolExecutor(max_workers=len(UPDATE_MIRRORS)-1) as pool:
            results = pool.map(_up_try_latest, UPDATE_MIRRORS[1:])
            found = max((x for x in results if x), key=lambda x: _up_tuple(x["version"]), default=None)
    if not found:
        return {"ok": False, "error": "无法连接 GitHub 或备用线路"}
    with _UPDATE_LOCK:
        _UPDATE_CACHE.update(latest=found, latest_ts=time.time())
    return found


def _up_is_file(asset, data):
    if not data or data.lstrip().lower().startswith((b"<", b"{", b"[")):
        return False
    for suffix, magic in ((".apk", b"PK\x03\x04"), (".zip", b"PK\x03\x04"),
                          (".exe", b"MZ"), (".AppImage", b"\x7fELF"), (".deb", b"!<arch>")):
        if asset.endswith(suffix):
            return data.startswith(magic)
    return True


def _up_measure(url, timeout=10):
    t0 = time.time()
    try:
        req = Request(url, headers={"User-Agent": UA_FETCH, "Range": "bytes=0-2047"})
        with urlopen(req, timeout=timeout) as r:
            code = getattr(r, "status", None) or r.getcode()
            chunk = r.read(2048)
            ms = int((time.time() - t0) * 1000)
            low = chunk[:200].lower()
            html = (b"<html" in low or b"<!doctype" in low)
            ok = code in (200, 206) and not html and _up_is_file(urlparse(url).path, chunk)
            return {"ok": ok, "code": code, "ms": ms, "error": ("文件格式不匹配" if code in (200, 206) and not ok else ("" if ok else "HTTP %s" % code))}
    except Exception as e:
        return {"ok": False, "ms": int((time.time() - t0) * 1000), "error": str(e)[:160]}


def _up_tuple(v):
    a = [int(x) for x in re.findall(r"\d+", str(v or ""))][:4]
    return tuple(a + [0] * (4 - len(a)))


def gh_update_check(asset=None, force=False):
    if force:
        with _UPDATE_LOCK:
            _UPDATE_CACHE["latest_ts"] = 0.0
            _UPDATE_CACHE["probe"] = {}
    latest = _up_latest(force=force)
    if not latest or not latest.get("ok"):
        return {"ok": False, "current": RELEASE_VERSION, "error": (latest or {}).get("error") or "无法获取最新版本"}
    ver = str(latest.get("version") or "")
    assets = latest.get("assets", [])
    if not asset or asset not in assets:
        asset = _up_default_asset(assets)
    if not asset:
        return {"ok": False, "current": RELEASE_VERSION, "error": "该版本未提供当前平台的安装包"}
    meta = latest.get("meta", {}).get(asset, {})
    with _UPDATE_LOCK:
        c = _UPDATE_CACHE["probe"].get(asset)
    if c and time.time() - c.get("ts", 0) < 180:
        sources = c["sources"]
    else:
        futs = []
        with ThreadPoolExecutor(max_workers=len(UPDATE_MIRRORS)) as ex:
            for mid, name, prefix in UPDATE_MIRRORS:
                url = prefix + "https://github.com/" + UPDATE_REPO + "/releases/download/" + str(latest.get("tag") or ("v" + ver)) + "/" + quote(asset)
                futs.append((mid, name, url, ex.submit(_up_measure, url)))
            sources = []
            for mid, name, url, f in futs:
                try:
                    r = f.result()
                except Exception as e:
                    r = {"ok": False, "ms": 0, "error": str(e)[:160]}
                r = dict(r)
                r["id"] = mid; r["name"] = name; r["url"] = url
                sources.append(r)
        sources.sort(key=lambda x: (not x.get("ok"), x.get("ms", 99999)))
        with _UPDATE_LOCK:
            _UPDATE_CACHE["probe"][asset] = {"ts": time.time(), "sources": sources}
    best = next((s for s in sources if s.get("ok")), None)
    result = {"ok": True, "current": RELEASE_VERSION, "latest": ver, "tag": latest.get("tag") or ("v" + ver),
              "hasUpdate": _up_tuple(ver) > _up_tuple(RELEASE_VERSION), "assets": assets, "asset": asset,
              "assetSize": meta.get("size", 0), "assetSha256": meta.get("sha256", ""),
              "sources": sources, "best": best, "runtime": update_runtime(), "source": latest.get("source"), "source_id": latest.get("source_id"),
              "html_url": latest.get("html_url"), "notes": latest.get("notes") or "", "checkedAt": int(time.time())}
    _apply_update_notice(result)
    return result


# ===== 更新提醒（服务端定时检查 + 侧栏徽标）与更新前自动备份 =====

UPDATE_NOTICE_TTL = 300
PRE_UPDATE_KEEP = 3
PRE_UPDATE_REUSE_SECONDS = 1800
_UPDATE_NOTICE_LOCK = threading.Lock()
_UPDATE_NOTICE = {"ts": 0.0, "data": None, "running": False}
_UPDATE_BACKUP_LOCK = threading.Lock()


def _update_check_enabled():
    return os.environ.get("TVBOX_UPDATE_CHECK", "1") != "0"


def _update_check_delay():
    try:
        return max(5, int(os.environ.get("TVBOX_UPDATE_CHECK_DELAY", "60")))
    except Exception:
        return 60


def _update_check_interval():
    try:
        return max(300, int(os.environ.get("TVBOX_UPDATE_CHECK_INTERVAL", "21600")))
    except Exception:
        return 21600


def _apply_update_notice(result):
    now_ts = time.time()
    data = {"ok": bool(result.get("ok")), "current": RELEASE_VERSION,
            "latest": str(result.get("latest") or ""),
            "hasUpdate": bool(result.get("hasUpdate")),
            "tag": result.get("tag") or "", "html_url": result.get("html_url") or "",
            "checkedAt": int(result.get("checkedAt") or now_ts),
            "source": result.get("source") or "", "error": result.get("error") or ""}
    with _UPDATE_NOTICE_LOCK:
        prev = _UPDATE_NOTICE.get("data") or {}
        if not data["ok"] and prev:
            data["hasUpdate"] = bool(prev.get("hasUpdate"))
            data["latest"] = prev.get("latest") or data["latest"]
            data["tag"] = prev.get("tag") or data["tag"]
            data["html_url"] = prev.get("html_url") or data["html_url"]
            data["checkedAt"] = prev.get("checkedAt") or data["checkedAt"]
            data["stale"] = True
        else:
            data["stale"] = False
        _UPDATE_NOTICE["ts"] = now_ts
        _UPDATE_NOTICE["data"] = data
    return data


def refresh_update_notice(force=False):
    with _UPDATE_NOTICE_LOCK:
        if _UPDATE_NOTICE.get("running"):
            return _UPDATE_NOTICE.get("data")
        if (not force and _UPDATE_NOTICE.get("data") is not None
                and time.time() - _UPDATE_NOTICE.get("ts", 0) < UPDATE_NOTICE_TTL):
            return _UPDATE_NOTICE.get("data")
        _UPDATE_NOTICE["running"] = True
    try:
        latest = _up_latest(force=force)
        if not latest or not latest.get("ok"):
            return _apply_update_notice({"ok": False, "current": RELEASE_VERSION,
                                         "error": (latest or {}).get("error") or "无法获取最新版本"})
        ver = str(latest.get("version") or "")
        return _apply_update_notice({"ok": True, "current": RELEASE_VERSION, "latest": ver,
                                     "hasUpdate": _up_tuple(ver) > _up_tuple(RELEASE_VERSION),
                                     "tag": latest.get("tag") or ("v" + ver),
                                     "html_url": latest.get("html_url") or "",
                                     "source": latest.get("source") or "", "checkedAt": int(time.time())})
    except Exception as e:
        return _apply_update_notice({"ok": False, "current": RELEASE_VERSION, "error": str(e)[:160]})
    finally:
        with _UPDATE_NOTICE_LOCK:
            _UPDATE_NOTICE["running"] = False


def ensure_update_notice_async():
    if not _update_check_enabled():
        return
    with _UPDATE_NOTICE_LOCK:
        if _UPDATE_NOTICE.get("running"):
            return
        if _UPDATE_NOTICE.get("data") is not None and time.time() - _UPDATE_NOTICE.get("ts", 0) < UPDATE_NOTICE_TTL:
            return
    threading.Thread(target=refresh_update_notice, kwargs={"force": False}, daemon=True,
                     name="admin-update-notice").start()


def update_notice_view():
    with _UPDATE_NOTICE_LOCK:
        data = dict(_UPDATE_NOTICE.get("data") or {})
        running = bool(_UPDATE_NOTICE.get("running"))
    if not data:
        return {"ok": False, "current": RELEASE_VERSION, "latest": "", "hasUpdate": False,
                "pending": bool(running or _update_check_enabled()), "checkedAt": 0, "error": ""}
    data["pending"] = running
    data["enabled"] = _update_check_enabled()
    return data


def update_notice_loop(stop_event):
    """定时查询最新版本（不探测下载线路），供侧栏更新提醒使用。"""
    if stop_event.wait(_update_check_delay()):
        return
    while not stop_event.is_set():
        if _update_check_enabled():
            try:
                refresh_update_notice(force=False)
            except Exception:
                pass
        if stop_event.wait(_update_check_interval()):
            return


def _pre_update_backup_files():
    try:
        os.makedirs(BACKUPS, exist_ok=True)
        names = [f for f in os.listdir(BACKUPS) if f.startswith("pre-update-") and f.endswith(".zip")]
    except OSError:
        return []
    out = []
    for fname in names:
        path = os.path.join(BACKUPS, fname)
        try:
            st = os.stat(path)
        except OSError:
            continue
        out.append((st.st_mtime, fname, st.st_size))
    out.sort(reverse=True)
    return out


def _update_backup_view(name, size=0, mtime=None):
    return {"name": name, "size": int(size or 0), "createdAt": int(mtime or 0),
            "download": "/api/update/backup/download?name=" + quote(name)}


def list_update_backups(limit=5):
    return [_update_backup_view(fname, size, mtime) for mtime, fname, size in _pre_update_backup_files()[:limit]]


def create_update_backup(next_version="", force=False):
    """更新前自动备份：完整可移植 ZIP（不含密钥）+ 配置 JSON 快照，保留最近几份。"""
    ver = re.sub(r"[^0-9A-Za-z._-]", "", str(next_version or ""))[:32] or "next"
    with _UPDATE_BACKUP_LOCK:
        if not force:
            prefix = "pre-update-v%s-to-v%s-" % (RELEASE_VERSION, ver)
            for mtime, fname, size in _pre_update_backup_files():
                if fname.startswith(prefix) and time.time() - mtime < PRE_UPDATE_REUSE_SECONDS:
                    return dict(_update_backup_view(fname, size, mtime), ok=True, reused=True)
        try:
            data, _name, manifest = portable_backup.build_backup(ROOT, RELEASE_VERSION, "full", False)
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}
        stamp = time.strftime("%Y%m%d-%H%M%S") + "-%03d" % int((time.time() % 1) * 1000)
        fname = "pre-update-v%s-to-v%s-%s.zip" % (RELEASE_VERSION, ver, stamp)
        path = os.path.join(BACKUPS, fname)
        tmp = path + ".tmp"
        try:
            os.makedirs(BACKUPS, exist_ok=True)
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, path)
        except Exception as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return {"ok": False, "error": "写入备份失败：" + str(e)[:160]}
        try:
            backup_cfg("pre-update")
        except Exception:
            pass
        for _mtime, old, _size in _pre_update_backup_files()[PRE_UPDATE_KEEP:]:
            try:
                os.remove(os.path.join(BACKUPS, old))
            except OSError:
                pass
        summary = manifest.get("summary") or {}
        audit("update-backup", "%s (%d entries)" % (fname, int(summary.get("files") or 0)))
        return dict(_update_backup_view(fname, len(data)), ok=True, reused=False,
                    summary=summary, files=int(summary.get("files") or 0), bytes=int(summary.get("bytes") or 0))


class _AdminHTTPServer(ThreadingHTTPServer):
    def __init__(self, *args, **kwargs):
        self._stop_background = threading.Event()
        self._background_threads = []
        super().__init__(*args, **kwargs)

    def start_background(self):
        for name, loop in (("monitor", monitor_loop), ("engine", engine_loop),
                           ("crawl", crawl_loop), ("jscheck", jscheck_loop),
                           ("update", update_notice_loop)):
            thread = threading.Thread(target=loop, args=(self._stop_background,),
                                      daemon=True, name="admin-" + name)
            thread.start()
            self._background_threads.append(thread)

    def server_close(self):
        self._stop_background.set()
        try:
            super().server_close()
        finally:
            # Wake idle loops promptly. An in-flight job must finish its current work.
            deadline = time.monotonic() + 1
            for thread in self._background_threads:
                if thread is not threading.current_thread():
                    thread.join(max(0, deadline - time.monotonic()))


class _DualStackHTTPServer(_AdminHTTPServer):
    address_family = socket.AF_INET6

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except OSError:
            pass
        super().server_bind()


def make_http_server(host=None, port=None, handler=None):
    """Bind wildcard hosts dual-stack (IPv4+IPv6); fall back to IPv4-only if unavailable."""
    host = HOST if host is None else host
    port = PORT if port is None else port
    handler = handler or Handler
    if host in ("0.0.0.0", "", "::") and getattr(socket, "has_ipv6", False):
        try:
            return _DualStackHTTPServer(("::", port), handler)
        except OSError:
            pass
    return _AdminHTTPServer((host, port), handler)


def start_server():
    global _ADMIN_SERVER
    ensure_dirs()
    try:
        regen_configs(load_cfg())
    except Exception:
        pass
    load_liveness()
    srv = make_http_server()
    _ADMIN_SERVER = srv
    try:
        srv.start_background()
    except Exception:
        srv.server_close()
        raise
    print(f"tvbox-admin listening on {HOST}:{PORT}, upstream={UPSTREAM}, auth={'on' if PASSWORD else 'off'}", flush=True)
    return srv


def main():
    _configure_bundled_probe()
    if not (_BUNDLED_PROBE and BROWSER_PROBE_AUTOSTART and _browser_probe_local_base()):
        return _serve_admin()
    stop = threading.Event()
    worker = threading.Thread(target=_supervise_bundled_probe, args=(stop,), daemon=True)
    worker.start()
    try:
        return _serve_admin()
    finally:
        stop.set()
        worker.join()
        _shutdown_bundled_probe()


def _serve_admin():
    service_state.load_counter(ROOT)
    service_state.clear_failures()
    restarted = False
    while True:
        srv = None
        try:
            srv = start_server()
            service_state.mark_started("restart" if restarted else "start")
            service_state.save_counter(ROOT)
            service_state.clear_failures()
            restarted = True
            srv.serve_forever()
            service_state.mark_stopped("shutdown")
            return
        except KeyboardInterrupt:
            service_state.mark_stopped("manual")
            return
        except Exception as e:
            service_state.mark_error(e)
            settings = service_policy.service_settings()
            decision = service_state.record_failure(
                int(settings.get("max_retries", 3)),
                bool(settings.get("auto_recover", True)),
                error=str(e),
            )
            if decision != "retry":
                raise
            restarted = True
            failures = service_state.status().get("last_failures", 1)
            print("tvbox-admin 运行异常，已按策略重试：%s（第 %d 次）" % (e, failures), flush=True)
            try:
                time.sleep(service_state.wait_before_retry(failures))
            except KeyboardInterrupt:
                service_state.mark_stopped("manual")
                return
        finally:
            if srv is not None:
                try:
                    srv.server_close()
                except Exception:
                    pass


if __name__ == "__main__":
    main()

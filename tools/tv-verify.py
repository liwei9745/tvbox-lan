#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""电视端实测：通过 ADB 驱动 OK影视 切换站点并点播，抓截图与日志。

用法:
  python3 tv-verify.py --host 192.168.100.158 --site "影视·1234影视" --out /tmp/l5.json
"""
import argparse
import json
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = "/usr/bin/adb"
PKG = "com.fongmi.android.tv"


def adb(host, *args, timeout=40):
    cmd = [ADB, "-s", host] + list(args)
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout or b"").decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace")
    except Exception as e:
        return -1, "", str(e)[:120]


def dump(host):
    adb(host, "shell", "uiautomator", "dump", "/sdcard/ui.xml", timeout=30)
    rc, out, err = adb(host, "shell", "cat", "/sdcard/ui.xml", timeout=30)
    if "<hierarchy" not in out:
        return None
    try:
        return ET.fromstring(out[out.index("<?xml"):])
    except Exception:
        return None


def tap_text(host, root, wanted, exact=False):
    if root is None:
        return False
    for n in root.iter("node"):
        t = (n.get("text") or "") + "|" + (n.get("content-desc") or "")
        hit = (t.split("|")[0] == wanted) if exact else (wanted in t)
        if not hit:
            continue
        b = n.get("bounds") or ""
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", b)
        if not m:
            continue
        x = (int(m.group(1)) + int(m.group(3))) // 2
        y = (int(m.group(2)) + int(m.group(4))) // 2
        adb(host, "shell", "input", "tap", str(x), str(y))
        return True
    return False


def tap(host, x, y):
    adb(host, "shell", "input", "tap", str(x), str(y))


def shot(host, path):
    try:
        r = subprocess.run([ADB, "-s", host, "exec-out", "screencap", "-p"], capture_output=True, timeout=40)
        if r.returncode == 0 and r.stdout[:4] == b"\x89PNG":
            with open(path, "wb") as f:
                f.write(r.stdout)
            return True
    except Exception:
        pass
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.100.158:5555")
    ap.add_argument("--site", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--shots", default="/tmp")
    args = ap.parse_args()
    host = args.host if ":" in args.host else args.host + ":5555"
    res = {"host": host, "site": args.site, "steps": [], "ok": False, "error": ""}

    rc, out, _ = adb(host, "shell", "dumpsys", "activity", "activities", timeout=20)
    if PKG not in out:
        adb(host, "shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1", timeout=30)
        time.sleep(6)
    res["steps"].append("launched")

    root = dump(host)
    # 打开站点选择：点左上角站点名
    if args.site:
        if not tap_text(host, root, args.site, exact=False):
            tap(host, 130, 75)  # 站点名区域
            time.sleep(2)
            root = dump(host)
            if not tap_text(host, root, args.site, exact=True):
                res["error"] = "站点未找到: " + args.site
                return finish(res, args)
            res["steps"].append("site-selected")
            time.sleep(6)

    # 第一个内容卡片：直接点坐标（卡片网格首格）
    tap(host, 330, 800)
    res["steps"].append("open-item")
    time.sleep(5)

    root = dump(host)
    for label in ("播放", "第1集", "正片", "1080p"):
        if tap_text(host, root, label, exact=False):
            res["steps"].append("tap-" + label)
            break
    time.sleep(8)

    p = args.shots.rstrip("/") + "/tv-verify-%d.png" % int(time.time())
    shot(host, p)
    res["shot"] = p
    rc, pidout, _ = adb(host, "shell", "pidof", PKG, timeout=15)
    pid = (pidout or "").strip().split()[0] if (pidout or "").strip() else ""
    log = ""
    if pid:
        rc, log, _ = adb(host, "shell", "logcat", "-d", "--pid=" + pid, "-t", "600", timeout=40)
    hits = [ln for ln in (log or "").splitlines()
            if re.search(r"(ExoPlayer|MediaCodec|PlaybackException|ERROR_CODE|DecoderInit|HttpDataSource|UnrecognizedInputFormat)", ln, re.I)]
    res["hits"] = hits[-60:]
    res["ok"] = len(hits) == 0
    if not res["ok"]:
        res["error"] = "logcat 命中错误"
    return finish(res, args)


def finish(res, args):
    print(json.dumps({k: res[k] for k in ("host", "site", "ok", "steps", "error")}, ensure_ascii=False))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())

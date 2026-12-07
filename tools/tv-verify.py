#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""电视端实测 v2：ADB 驱动 OK影视，DPAD 点播，用 logcat 判定。

判定依据（电视视频层是硬件 overlay，截图/录屏拿不到画面）：
  - MediaCodec 输出帧（QIB / VideoFrameRelease）> 0  → 在解码渲染
  - PlaybackException / ERROR_CODE / Decoder init failed → 失败
  - 两者都没有 → 存疑
"""
import argparse
import json
import re
import subprocess
import sys
import time

ADB = "/usr/bin/adb"
PKG = "com.fongmi.android.tv"

FATAL = re.compile(r"(PlaybackException|ERROR_CODE_|Decoder init failed|UnrecognizedInputFormat"
                   r"|HttpDataSource\$HttpDataSourceException|Source error)", re.I)
FRAME = re.compile(r"(MediaCodec.*(QIB|render)|VideoFrameRelease|onOutputFormatChanged)", re.I)


def adb(host, *args, timeout=40, binary=False):
    try:
        r = subprocess.run([ADB, "-s", host] + list(args), capture_output=True, timeout=timeout)
        if binary:
            return r.returncode, r.stdout or b"", (r.stderr or b"").decode("utf-8", "replace")
        return r.returncode, (r.stdout or b"").decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace")
    except Exception as e:
        return -1, (b"" if binary else ""), str(e)[:120]


def key(host, code):
    adb(host, "shell", "input", "keyevent", str(code))


def logcat(host, pid, lines="800"):
    if not pid:
        return ""
    rc, out, _ = adb(host, "shell", "logcat", "-d", "--pid=" + pid, "-t", lines, timeout=45)
    return out or ""


def dump_xml(host):
    adb(host, "shell", "uiautomator", "dump", "/sdcard/ui.xml", timeout=30)
    rc, out, _ = adb(host, "shell", "cat", "/sdcard/ui.xml", timeout=30)
    return out or ""


def tap_node(host, xml, needle):
    for m in re.finditer(r'text="([^"]*)"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml or ""):
        if needle in (m.group(1) or ""):
            x = (int(m.group(2)) + int(m.group(4))) // 2
            y = (int(m.group(3)) + int(m.group(5))) // 2
            adb(host, "shell", "input", "tap", str(x), str(y))
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.100.158:5555")
    ap.add_argument("--site", default="")
    ap.add_argument("--downs", type=int, default=2)
    ap.add_argument("--wait", type=int, default=12)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    host = args.host if ":" in args.host else args.host + ":5555"
    res = {"host": host, "site": args.site, "ok": None, "verdict": "uncertain",
           "frames": 0, "fatal": [], "steps": [], "error": ""}

    adb(host, "shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1", timeout=30)
    time.sleep(6)
    res["steps"].append("launched")

    # 回到首页
    for _ in range(3):
        xml = dump_xml(host)
        if "首页" in xml:
            break
        key(host, 4)
        time.sleep(1.5)

    if args.site:
        key(host, 23)
        time.sleep(2)
        xml = dump_xml(host)
        if not tap_node(host, xml, args.site):
            key(host, 19); time.sleep(0.5); key(host, 19); time.sleep(0.5)
            key(host, 23); time.sleep(2)
            xml = dump_xml(host)
            tap_node(host, xml, args.site)
        res["steps"].append("site-select")
        time.sleep(7)

    for _ in range(max(1, args.downs)):
        key(host, 20)
        time.sleep(0.7)
    res["steps"].append("focus-content")
    key(host, 23)
    time.sleep(5)
    xml = dump_xml(host)
    res["steps"].append("detail" if ("站源" in xml or "简介" in xml) else "detail?")
    key(host, 23)
    res["steps"].append("play")

    rc, pidout, _ = adb(host, "shell", "pidof", PKG, timeout=15)
    pid = (pidout or "").strip().split()[0] if (pidout or "").strip() else ""
    if pid:
        adb(host, "shell", "logcat", "-c", timeout=20)
    key(host, 23)              # 播放第一集
    res["steps"].append("play")
    time.sleep(max(4, args.wait))

    log = logcat(host, pid)
    frames = len([ln for ln in log.splitlines() if FRAME.search(ln)])
    fatal = [ln for ln in log.splitlines() if FATAL.search(ln)]
    res["frames"] = frames
    res["fatal"] = fatal[-20:]
    if fatal:
        res["verdict"] = "fail"
        res["ok"] = False
    elif frames > 0:
        res["verdict"] = "ok"
        res["ok"] = True
    else:
        res["verdict"] = "uncertain"
        res["ok"] = None
    res["log_lines"] = len(log.splitlines())
    print(json.dumps({k: res[k] for k in ("host", "site", "verdict", "frames", "ok", "steps")}, ensure_ascii=False))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())

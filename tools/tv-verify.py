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
AUDIO = re.compile(r"(AudioTrack|AudioSink|MediaCodec.*audio|audio decoder|offload)", re.I)
AUDIO_HINT = ("听书", "音乐", "DJ", "有声", "广播", "相声", "评书", "FM")


def media_session_playing(host):
    rc, out, _ = adb(host, "shell", "dumpsys", "media_session", timeout=25)
    for ln in (out or "").splitlines():
        if "state=PlaybackState" in ln and "state=3" in ln:
            return True
    return False


def audio_route(host):
    rc, out, _ = adb(host, "shell", "dumpsys", "audio_flinger", timeout=25)
    txt = out or ""
    return txt.count("Track") > 0 and ("ACTIVE" in txt or "active" in txt)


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
    if pid:
        rc, out, _ = adb(host, "shell", "logcat", "-d", "--pid=" + pid, "-t", lines, timeout=45)
        if out and out.strip():
            return out
    rc, out, _ = adb(host, "shell", "logcat", "-d", "-t", lines, timeout=45)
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
    ap.add_argument("--mode", default="auto", choices=["auto", "audio", "video"])
    ap.add_argument("--judge-only", action="store_true", help="不操作 UI，只判定当前是否在播放")
    ap.add_argument("--pkg", default=PKG, help="客户端包名，如 com.fongmi.android.tv / com.arcanetv.app")
    args = ap.parse_args()
    global PKG
    PKG = args.pkg or PKG
    host = args.host if ":" in args.host else args.host + ":5555"
    res = {"host": host, "site": args.site, "ok": None, "verdict": "uncertain",
           "frames": 0, "fatal": [], "steps": [], "error": ""}

    if args.judge_only:
        return judge(host, res, args)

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
    vframes = len([ln for ln in log.splitlines() if FRAME.search(ln)])
    aframes = len([ln for ln in log.splitlines() if AUDIO.search(ln)])
    fatal = [ln for ln in log.splitlines() if FATAL.search(ln)]
    playing = media_session_playing(host)
    is_audio = args.mode == "audio" or (args.mode == "auto" and any(h in (args.site or "") for h in AUDIO_HINT))
    res["vframes"] = vframes
    res["aframes"] = aframes
    res["media_session"] = playing
    res["kind"] = "audio" if is_audio else "video"
    res["frames"] = aframes if is_audio else vframes
    res["fatal"] = fatal[-20:]
    if fatal:
        res["verdict"] = "fail"
        res["ok"] = False
    elif (aframes if is_audio else vframes) > 0 or playing:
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


def session_state(host):
    rc, out, _ = adb(host, "shell", "dumpsys", "media_session", timeout=25)
    playing, pos = False, 0
    for ln in (out or "").splitlines():
        if "state=PlaybackState" in ln:
            if "state=3" in ln:
                playing = True
            m = re.search(r"position=(\d+)", ln)
            if m:
                pos = max(pos, int(m.group(1)))
    return playing, pos


def judge(host, res, args):
    rc, pidout, _ = adb(host, "shell", "pidof", PKG, timeout=15)
    pid = (pidout or "").strip().split()[0] if (pidout or "").strip() else ""
    p0, pos0 = session_state(host)
    adb(host, "shell", "logcat", "-c", timeout=20)
    time.sleep(8)
    log = logcat(host, pid)
    p1, pos1 = session_state(host)
    vframes = len([ln for ln in log.splitlines() if FRAME.search(ln)])
    aframes = len([ln for ln in log.splitlines() if AUDIO.search(ln)])
    fatal = [ln for ln in log.splitlines() if FATAL.search(ln)]
    res.update({"vframes": vframes, "aframes": aframes, "playing": p1,
                "pos0": pos0, "pos1": pos1, "advanced": pos1 > pos0,
                "fatal": fatal[-10:], "steps": ["judge-only"]})
    if fatal:
        res["verdict"], res["ok"] = "fail", False
    elif vframes > 0 or pos1 > pos0:
        res["verdict"], res["ok"] = "ok", True
    elif p1 and not p0:
        res["verdict"], res["ok"] = "ok", True
    else:
        res["verdict"], res["ok"] = "uncertain", None
    print(json.dumps({k: res[k] for k in ("host", "verdict", "vframes", "aframes", "pos0", "pos1")}, ensure_ascii=False))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox-LAN ADB 代理：让后台通过 HTTP 操作电视端 adb。"""
import base64
import json
import os
import re
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = int(os.environ.get("PORT", "18099"))
EMU_NAME = os.environ.get("EMU_NAME", "tvbox-android")
EMU_IMAGE = os.environ.get("EMU_IMAGE", "budtmo/docker-android:emulator_11.0")
EMU_HOST = os.environ.get("EMU_HOST", "127.0.0.1:5556")
EMU_APK = os.environ.get("EMU_APK", "/vol1/1000/docker/tvbox-lan/data/apk/tvbox-leanback-arm64.apk")
EMU_PKG = "com.fongmi.android.tv"
ADB = "/usr/bin/adb"
DATA = "/vol1/1000/docker/tvbox-lan/data/l5_adb"
LAST_SITE = {}


def detect_site(host):
    rc, out, _ = run((["-s", host] if host else []) + ["shell", "uiautomator", "dump", "/sdcard/ui.xml"], 40)
    rc, xml, _ = run((["-s", host] if host else []) + ["shell", "cat", "/sdcard/ui.xml"], 40)
    names = []
    for m in re.finditer(r'text="([^"]*)"', xml or ""):
        t = m.group(1)
        if re.search(r"(影视|听书|音乐|短剧|直播|动漫|相声|有声|广播)·", t) and t not in names:
            names.append(t)
    if names:
        LAST_SITE[host] = names[0]
    return names


def clean_host(raw):
    h = (raw or "").strip()
    h = re.sub(r"^[a-zA-Z]+://", "", h)
    h = h.rstrip("/")
    h = h.split("/")[0].strip()
    if not h:
        return ""
    if not re.match(r"^[0-9A-Za-z_.-]+(:\d{1,5})?$", h):
        return ""
    if ":" not in h:
        h += ":5555"
    return h


def docker(args, timeout=120):
    try:
        r = subprocess.run(["docker"] + args, capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout or b"").decode("utf-8", "replace").strip(), (r.stderr or b"").decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        return -1, "", "docker 超时"
    except Exception as e:
        return -1, "", "%s: %s" % (type(e).__name__, str(e)[:120])


def emu_state():
    code, out, err = docker(["inspect", "-f", "{{.State.Status}}", EMU_NAME], 20)
    status = out if code == 0 else "missing"
    return status


def adb_has_device(host=None):
    host = host or EMU_HOST
    rc, out, _ = run(["devices"], 15)
    for ln in (out or "").splitlines()[1:]:
        parts = ln.split()
        if len(parts) >= 2 and parts[1] == "device" and parts[0] == host:
            return True
    return False


def rotate_to(host=None, rotation=1):
    """rotation: 0=竖屏, 1=横屏(顺时针90), 3=横屏(逆时针90)"""
    host = host or EMU_HOST
    run(["-s", host, "shell", "settings", "put", "system", "accelerometer_rotation", "0"], 20)
    run(["-s", host, "shell", "settings", "put", "system", "user_rotation", str(rotation)], 20)
    return True


def rotate_landscape(host=None):
    return rotate_to(host, 1)


def wait_device(host=None, timeout=240):
    host = host or EMU_HOST
    run(["connect", host], 20)
    end = time.time() + timeout
    while time.time() < end:
        if adb_has_device(host):
            return True
        run(["connect", host], 20)
        time.sleep(5)
    return False


def run(args, timeout=40):
    try:
        r = subprocess.run([ADB] + args, capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout or b"").decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return -1, "", "adb 超时"
    except Exception as e:
        return -1, "", "%s: %s" % (type(e).__name__, str(e)[:120])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path
        if p == "/health":
            return self._json(200, {"ok": True, "service": "tvbox-adb"})
        if p == "/devices":
            code, out, err = run(["devices", "-l"])
            devs = []
            for line in out.splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 2:
                    devs.append({"serial": parts[0], "state": parts[1]})
            return self._json(200, {"ok": True, "devices": devs, "raw": out, "error": err})
        if p == "/connect":
            host = clean_host(q.get("host") or "")
            if not host:
                return self._json(400, {"ok": False, "error": "地址格式不对，示例：192.168.100.158 或 192.168.100.158:5555"})
            code, out, err = run(["connect", host], 25)
            text = (out + err).strip()
            ok = ("connected to" in text) and ("cannot" not in text)
            return self._json(200, {"ok": ok, "host": host, "raw": text,
                                    "error": "" if ok else (text or "连接失败")})
        if p == "/disconnect":
            host = clean_host(q.get("host") or "")
            code, out, err = run(["disconnect", host], 20)
            return self._json(200, {"ok": True, "raw": (out + err).strip()})
        if p == "/shell":
            host = clean_host(q.get("host") or "")
            cmd = q.get("cmd") or ""
            args = (["-s", host] if host else []) + ["shell", cmd]
            code, out, err = run(args, 40)
            return self._json(200, {"ok": code == 0, "code": code, "out": out, "error": err})
        if p == "/screencap":
            host = clean_host(q.get("host") or "")
            args = (["-s", host] if host else []) + ["exec-out", "screencap", "-p"]
            try:
                r = subprocess.run([ADB] + args, capture_output=True, timeout=40)
                if r.returncode == 0 and r.stdout[:4] == b"\x89PNG":
                    return self._json(200, {"ok": True, "png": base64.b64encode(r.stdout).decode()})
                return self._json(200, {"ok": False, "error": (r.stderr or b"").decode("utf-8", "replace")[:200] or "截图失败"})
            except Exception as e:
                return self._json(200, {"ok": False, "error": str(e)[:120]})
        if p == "/logcat":
            host = clean_host(q.get("host") or "")
            lines = str(q.get("lines") or "200")
            args = (["-s", host] if host else []) + ["logcat", "-d", "-t", lines]
            code, out, err = run(args, 40)
            return self._json(200, {"ok": code == 0, "out": out, "error": err})
        if p == "/install":
            host = clean_host(q.get("host") or "")
            apk = q.get("apk") or "/vol1/1000/docker/tvbox-lan/android/OK影视Pro_5.2.1.apk"
            args = (["-s", host] if host else []) + ["install", "-r", "-g", apk]
            code, out, err = run(args, 300)
            text = (out + err).strip()
            return self._json(200, {"ok": "Success" in text, "out": text, "error": ""})
        if p == "/launch":
            host = clean_host(q.get("host") or "")
            pkg = q.get("pkg") or "com.fongmi.android.tv"
            code, out, err = run((["-s", host] if host else []) + ["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"], 30)
            text = (out + err).strip()
            ok = code == 0 and "No activities found" not in text
            return self._json(200, {"ok": ok, "out": text, "error": "" if ok else text[:200]})
        if p == "/key":
            host = clean_host(q.get("host") or "")
            code = str(q.get("code") or "23")
            rc, out, err = run((["-s", host] if host else []) + ["shell", "input", "keyevent", code], 20)
            return self._json(200, {"ok": rc == 0, "error": err.strip()})
        if p == "/site":
            host = clean_host(q.get("host") or "")
            rc, out, _ = run((["-s", host] if host else []) + ["shell", "uiautomator", "dump", "/sdcard/ui.xml"], 40)
            rc, xml, _ = run((["-s", host] if host else []) + ["shell", "cat", "/sdcard/ui.xml"], 40)
            names = detect_site(host)
            return self._json(200, {"ok": bool(names), "sites": names[:8],
                                    "site": names[0] if names else (LAST_SITE.get(host) or "")})
        if p == "/judge":
            host = clean_host(q.get("host") or "")
            key = q.get("key") or ""
            site_name = ""
            if not key:
                names = detect_site(host)
                site_name = names[0] if names else (LAST_SITE.get(host) or "")
                key = "auto"
            outdir = "/vol1/1000/docker/tvbox-lan/data/l5_tv"
            os.makedirs(outdir, exist_ok=True)
            out = os.path.join(outdir, "%d-%s.json" % (int(time.time()), key))
            cmd = ["python3", "/vol1/1000/docker/tvbox-lan/tools/tv-verify.py",
                   "--host", host, "--judge-only", "--out", out]
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=120)
                data = {}
                if os.path.exists(out):
                    with open(out, encoding="utf-8") as fh:
                        data = json.load(fh)
                if not data:
                    txt = (r.stdout or b"").decode("utf-8", "replace").strip().splitlines()
                    data = {"verdict": "uncertain", "raw": txt[-1:]}
                data["site"] = site_name
                return self._json(200, {"ok": data.get("verdict") == "ok", "result": data})
            except subprocess.TimeoutExpired:
                return self._json(200, {"ok": False, "error": "判定超时"})
            except Exception as e:
                return self._json(200, {"ok": False, "error": str(e)[:120]})
        if p == "/tvverify":
            host = clean_host(q.get("host") or "")
            site = q.get("site") or ""
            key = q.get("key") or "unknown"
            pkg = q.get("pkg") or "com.fongmi.android.tv"
            outdir = "/vol1/1000/docker/tvbox-lan/data/l5_tv"
            os.makedirs(outdir, exist_ok=True)
            out = os.path.join(outdir, "%d-%s.json" % (int(time.time()), key))
            cmd = ["python3", "/vol1/1000/docker/tvbox-lan/tools/tv-verify.py",
                   "--host", host, "--site", site, "--out", out, "--pkg", pkg]
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=240)
                text = (r.stdout or b"").decode("utf-8", "replace").strip().splitlines()
                data = {}
                try:
                    data = json.loads(text[-1]) if text else {}
                except Exception:
                    data = {"raw": text[-1:] or []}
                if os.path.exists(out):
                    try:
                        with open(out, encoding="utf-8") as fh:
                            data = json.load(fh)
                    except Exception:
                        pass
                return self._json(200, {"ok": data.get("verdict") == "ok", "result": data,
                                        "stderr": (r.stderr or b"").decode("utf-8", "replace")[-200:]})
            except subprocess.TimeoutExpired:
                return self._json(200, {"ok": False, "error": "实测超时"})
            except Exception as e:
                return self._json(200, {"ok": False, "error": str(e)[:120]})
        if p == "/l5":
            host = clean_host(q.get("host") or "")
            rc, out, err = run((["-s", host] if host else []) + ["logcat", "-d", "-t", "500"], 40)
            text = out or ""
            hits = [ln for ln in text.splitlines()
                    if re.search(r"(ExoPlayer|MediaCodec|PlaybackException|ERROR_CODE|DecoderInit|403|404)", ln, re.I)]
            rec = {"ts": int(time.time()), "host": host, "lines": len(text.splitlines()),
                   "hits": hits[-120:], "errors": err[-200:]}
            try:
                os.makedirs(DATA, exist_ok=True)
                with open(os.path.join(DATA, host.replace(":", "_") + "-%d.json" % int(time.time())), "w", encoding="utf-8") as f:
                    json.dump(rec, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
            return self._json(200, {"ok": rc == 0, "hits": rec["hits"], "count": len(rec["hits"])})
        if p == "/emulator/status":
            st = emu_state()
            dev = adb_has_device()
            pkg = False
            if dev:
                rc, out, _ = run(["-s", EMU_HOST, "shell", "pm", "list", "packages", EMU_PKG], 30)
                pkg = EMU_PKG in (out or "")
            code, out2, _ = docker(["ps", "--format", "{{.Ports}}", "-f", "name=" + EMU_NAME], 20)
            return self._json(200, {"ok": st == "running" and dev, "container": st, "adb": dev,
                                    "host": EMU_HOST, "pkg": pkg, "ports": out2, "image": EMU_IMAGE,
                                    "novnc": "http://%s:6081/vnc.html" % (os.environ.get("LAN_IP") or "192.168.100.5")})
        if p == "/emulator/start":
            st = emu_state()
            if st == "running":
                ok = wait_device(EMU_HOST, 30)
                return self._json(200, {"ok": ok, "container": "running", "adb": ok})
            if st == "missing":
                args = ["run", "-d", "--name", EMU_NAME, "--device", "/dev/kvm", "--privileged",
                        "-p", "5556:5555", "-p", "6081:6080",
                        "-e", "EMULATOR_DEVICE=Samsung Galaxy S10", "-e", "WEB_VNC=true",
                        "-e", "TZ=Asia/Shanghai", EMU_IMAGE]
                code, out, err = docker(args, 180)
                if code != 0:
                    return self._json(200, {"ok": False, "error": (err or out)[-300:]})
            else:
                code, out, err = docker(["start", EMU_NAME], 120)
                if code != 0:
                    return self._json(200, {"ok": False, "error": (err or out)[-300:]})
            ok = wait_device(EMU_HOST, 300)
            if ok:
                rotate_landscape(EMU_HOST)
            return self._json(200, {"ok": ok, "container": "running", "adb": ok,
                                    "error": "" if ok else "容器已启动，但 ADB 还没连上（首次开机较慢，稍后重试）"})
        if p == "/emulator/stop":
            code, out, err = docker(["stop", EMU_NAME], 120)
            run(["disconnect", EMU_HOST], 15)
            return self._json(200, {"ok": code == 0, "error": "" if code == 0 else (err or out)[-200:]})
        if p == "/emulator/connect":
            ok = wait_device(EMU_HOST, 60)
            if ok:
                rotate_landscape(EMU_HOST)
            return self._json(200, {"ok": ok, "host": EMU_HOST})
        if p in ("/emulator/landscape", "/emulator/portrait"):
            how = q.get("how") or ("portrait" if p.endswith("portrait") else "landscape")
            rot = 0 if how == "portrait" else 1
            ok = adb_has_device(EMU_HOST)
            if ok:
                rotate_to(EMU_HOST, rot)
            return self._json(200, {"ok": ok, "rotation": rot,
                                    "error": "" if ok else "ADB 未连接，先启动模拟器"})
        if p == "/emulator/install":
            if not adb_has_device():
                wait_device(EMU_HOST, 120)
            if not adb_has_device():
                return self._json(200, {"ok": False, "error": "ADB 未连接，先启动模拟器"})
            apk = q.get("apk") or EMU_APK
            if not os.path.exists(apk):
                return self._json(200, {"ok": False, "error": "APK 不存在：" + apk})
            rc, out, err = run(["-s", EMU_HOST, "install", "-r", "-g", apk], 600)
            text = (out + err).strip()
            return self._json(200, {"ok": "Success" in text, "out": text[-500:],
                                    "error": "" if "Success" in text else text[-300:]})
        return self._json(404, {"error": "not found"})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()

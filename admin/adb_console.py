"""Local workbench: read only the selected ADB transport and deploy TVBox-LAN."""
import os
import re
import struct
import subprocess
import threading
import time

import device_links

PACKAGES = {"tv": "com.liwei9745.tvboxlan", "mobile": "com.liwei9745.tvboxlan.mobile"}
_tickets = {}
_lock = threading.Lock()
_installing = set()
_frames = threading.BoundedSemaphore(2)
_MAX_FRAME = 32 * 1024 * 1024


class DeviceError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def _adb():
    exe = device_links._adb_path()
    if not exe:
        raise DeviceError("未找到 ADB，请安装 Android 平台工具或设置 TVBOX_ADB。", 503)
    return exe


def _query(args, timeout=8):
    rc, out = device_links._run(args, timeout)
    if rc:
        if rc == 124:
            raise DeviceError("设备响应超时，请检查连接。", 504)
        raise DeviceError("ADB 设备不可用，请解锁授权后重新连接。")
    return out.strip()


def devices():
    rows = []
    for line in _query([_adb(), "devices", "-l"]).splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] != "device":
            continue
        props = dict(f.split(":", 1) for f in fields[2:] if ":" in f)
        tid = props.get("transport_id", "")
        if not re.fullmatch(r"[1-9][0-9]{0,15}", tid):
            raise DeviceError("请更新 Android 平台工具，当前 ADB 无法区分设备连接。", 503)
        rows.append({"serial": fields[0], "transportId": tid, "model": props.get("model", "")})
    return rows


def _target(body):
    serial, tid = body.get("serial"), body.get("transportId")
    if not isinstance(serial, str) or not isinstance(tid, str) or not serial or not tid:
        raise DeviceError("请先选择一台已授权的设备。", 400)
    for row in devices():
        if (row["serial"], row["transportId"]) == (serial, tid):
            # A new USB connection or a reused network address gets a different transport.
            return [_adb(), "-t", tid]
    raise DeviceError("设备已断开或重新连接，请刷新并重新选择。")


def _edition(characteristics, features):
    kinds = set(characteristics.lower().split(","))
    if kinds & {"tv", "television"} or features & {
            "android.hardware.type.television", "android.software.leanback", "android.software.leanback_only"}:
        return "tv"
    if kinds & {"watch", "automotive", "embedded"}:
        return "unknown"
    if kinds & {"phone", "tablet"} or features & {"android.hardware.touchscreen", "android.hardware.telephony"}:
        return "mobile"
    return "unknown"


def info(body):
    target = _target(body)
    def prop(key):
        return _query(target + ["shell", "getprop", key])[:160]

    features = _query(target + ["shell", "pm", "list", "features"])
    edition = _edition(prop("ro.build.characteristics"), {line[8:].split("=")[0]
                       for line in features.splitlines() if line.startswith("feature:")})
    package = PACKAGES.get(edition, "")
    abis = prop("ro.product.cpu.abilist") or prop("ro.product.cpu.abi")
    sdk = prop("ro.build.version.sdk")
    result = {"serial": body["serial"], "transportId": body["transportId"],
              "model": prop("ro.product.model") or body["serial"], "android": prop("ro.build.version.release"),
              "sdk": int(sdk) if sdk.isdecimal() else 0, "edition": edition,
              "abis": [a.strip() for a in abis.split(",") if a.strip()], "packageName": package,
              "installed": False, "versionName": "", "versionCode": 0}
    if not package:
        return result
    packages = _query(target + ["shell", "pm", "list", "packages", package])
    if packages and not all(s.startswith("package:") for s in packages.splitlines()):
        raise DeviceError("无法确认应用是否已安装，请检查设备授权。")
    if "package:" + package not in packages.splitlines():
        return result
    data = _query(target + ["shell", "dumpsys", "package", package])
    version = re.search(r"(?m)^\s*versionName=([^\s]+)", data)
    code = re.search(r"(?m)^\s*versionCode=(\d+)", data)
    result.update(installed=True, versionName=version.group(1)[:64] if version else "",
                  versionCode=int(code.group(1)) if code else 0)
    return result


def screen(body):
    if not _frames.acquire(blocking=False):
        raise DeviceError("设备画面忙，请稍后重试。", 429)
    try:
        cmd = _target(body) + ["exec-out", "screencap", "-p"]
        try:
            cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12)
        except subprocess.TimeoutExpired:
            raise DeviceError("获取画面超时，请检查设备连接。", 504) from None
        png = cp.stdout
        if (cp.returncode or not 45 <= len(png) <= _MAX_FRAME or not png.startswith(b"\x89PNG\r\n\x1a\n")
                or png[12:16] != b"IHDR" or not png.endswith(b"IEND\xaeB`\x82")):
            raise DeviceError("未获取到完整 PNG 画面，请检查连接或设备截屏限制。", 502)
        width, height = struct.unpack(">II", png[16:24])
        if not width or not height or width * height > 40_000_000:
            raise DeviceError("设备截图尺寸异常。", 502)
        return png
    finally:
        _frames.release()


def _version(value):
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]+){1,3}", value):
        raise DeviceError("版本信息不完整，已停止推送以避免降级。")
    return tuple(int(n) for n in value.split(".")) + (0,) * (3 - value.count("."))


def _action(device, apk):
    if not device["installed"]:
        return "install"
    old, new = _version(device["versionName"]), _version(apk["version"])
    local_code = device["versionCode"]
    target_code = apk.get("versionCode") or 0
    if old > new or (local_code and target_code and local_code > target_code):
        return "newer"
    if old == new and not (local_code and target_code > local_code):
        return "current"
    return "update"


def plan(body, latest):
    import adb_packages
    device = info(body)
    if not device["packageName"]:
        raise DeviceError("无法确定是电视还是手机，已禁用自动安装。")
    if device["sdk"] < 24:
        raise DeviceError("需要 Android 7.0 或更高版本。")
    apk = adb_packages.choose_package(device, latest)
    action = _action(device, apk)
    # Never expose the server-side source path, download URL or install arguments.
    result = {**device, **{k: apk[k] for k in ("asset", "abi", "version", "source", "size", "sha256")},
              "action": action, "ticket": ""}
    if action in ("install", "update"):
        ticket = os.urandom(24).hex()
        now = time.monotonic()
        with _lock:
            for key in list(_tickets):
                if _tickets[key][0] <= now:
                    del _tickets[key]
            if len(_tickets) >= 64:
                del _tickets[next(iter(_tickets))]
            _tickets[ticket] = (now + 300, device, apk)
        result["ticket"] = ticket
    return result


def _perform_install(body, device, apk):
    import adb_packages
    with adb_packages.materialize(apk) as local_file:
        # Recheck after the download: a different device or a changed local version
        # must never inherit confirmation from a stale plan.
        if info(body) != device:
            raise DeviceError("设备或已装版本发生变化，请重新检查安装包。")
        command = _target(body) + ["install"]
        if device["installed"]:
            command.append("-r")
        rc, text = device_links._run(command + [str(local_file)], 180)
        if rc == 124:
            raise DeviceError("安装等待超时，结果未确认。请刷新版本，勿重复推送。", 504)
        if rc or "Success" not in text.splitlines():
            messages = {
                "INSTALL_FAILED_UPDATE_INCOMPATIBLE": "应用签名不一致，不能覆盖更新。已保留原应用。",
                "INSTALL_FAILED_VERSION_DOWNGRADE": "设备版本更高，已拒绝降级。",
                "INSTALL_FAILED_INSUFFICIENT_STORAGE": "设备存储空间不足。",
                "INSTALL_FAILED_USER_RESTRICTED": "设备未允许安装，请检查设备上的确认提示。",
                "INSTALL_FAILED_NO_MATCHING_ABIS": "安装包架构与设备不兼容。",
            }
            for code, reason in messages.items():
                if code in text:
                    raise DeviceError(reason)
            raise DeviceError("ADB 未确认安装成功，请查看设备提示后刷新版本。", 502)
    after = info(body)
    if not after["installed"] or after["versionName"] != apk["version"]:
        raise DeviceError("安装已返回，但未能核实目标版本，请刷新设备信息。", 502)
    if apk.get("versionCode") and after["versionCode"] != apk["versionCode"]:
        raise DeviceError("安装后版本号不匹配，请刷新设备信息。", 502)
    return after


def install(body):
    serial = body.get("serial")
    ticket = body.get("ticket")
    if body.get("confirm") is not True or not isinstance(ticket, str) or not ticket:
        raise DeviceError("请先核对设备和版本并确认安装。", 400)
    with _lock:
        entry = _tickets.get(ticket)
        if not entry or entry[0] <= time.monotonic():
            raise DeviceError("确认已过期或已使用，请重新检查安装包。")
        _, device, apk = entry
        if serial != device["serial"] or body.get("transportId") != device["transportId"]:
            raise DeviceError("目标设备已变化，请重新检查安装包。")
        if serial in _installing:
            raise DeviceError("此设备正在安装中，请勿重复提交。")
        _installing.add(serial)
        del _tickets[ticket]
    try:
        updated = _perform_install(body, device, apk)
        label = "更新" if device["installed"] else "安装"
        return {"ok": True, "device": updated, "message": label + "成功，已核实版本 " + updated["versionName"]}
    finally:
        with _lock:
            _installing.discard(serial)

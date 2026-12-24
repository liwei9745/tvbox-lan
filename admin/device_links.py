"""Local-only SSH/ADB device connection profiles and read-only diagnostics.

Secrets live only in ROOT/.private/device-connections.json.  The API never returns
secrets, and this file is outside the portable backup data/www trees.
"""
import base64
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid

_LOCK = threading.Lock()
_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,251}[A-Za-z0-9])?$")
_USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


def _store(root):
    return os.path.join(root, ".private", "device-connections.json")


def _empty():
    return {"version": 1, "profiles": []}


def _load_raw(root):
    try:
        with open(_store(root), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and isinstance(data.get("profiles"), list):
            return data
    except Exception:
        pass
    return _empty()


def _save_raw(root, data):
    path = _store(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, path)


def normalize_host(value):
    host = str(value or "").strip()
    if not host:
        return ""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    return host.lower() if _HOST_RE.fullmatch(host) else ""


def _port(value, default):
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValueError("端口无效")
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise ValueError("端口无效")
    if not 1 <= port <= 65535:
        raise ValueError("端口必须在 1-65535 之间")
    return port


def imported_key_dir(root):
    return os.path.join(root, ".private", "keys")


def public_profile(p):
    return {
        "id": p.get("id"), "kind": p.get("kind"), "name": p.get("name"),
        "host": p.get("host"), "port": p.get("port"), "username": p.get("username", ""),
        "hasPassword": bool(p.get("password")), "hasPassphrase": bool(p.get("passphrase")),
        "keyPath": p.get("keyPath", ""), "pairPort": p.get("pairPort"),
        "hasPairCode": bool(p.get("pairCode")), "lastTest": p.get("lastTest"),
        "updatedAt": p.get("updatedAt"),
    }


def list_public(root):
    d = _load_raw(root)
    return {"profiles": [public_profile(p) for p in d.get("profiles", [])]}


def save_profile(root, payload):
    if not isinstance(payload, dict):
        raise ValueError("参数无效")
    kind = str(payload.get("kind") or "")
    if kind not in ("adb", "ssh"):
        raise ValueError("连接类型必须是 adb 或 ssh")
    host = normalize_host(payload.get("host"))
    if not host:
        raise ValueError("主机地址格式无效（只填 IP 或域名，不要带端口/协议）")
    default_port = 5555 if kind == "adb" else 22
    port = _port(payload.get("port"), default_port)
    name = str(payload.get("name") or "").strip()[:60] or ("%s %s" % (kind, host))
    with _LOCK:
        d = _load_raw(root)
        pid = str(payload.get("id") or "").strip()
        old = next((x for x in d["profiles"] if x.get("id") == pid), None) if pid else None
        item = dict(old) if old else {"id": uuid.uuid4().hex[:12], "createdAt": int(time.time())}
        item.update(kind=kind, name=name, host=host, port=port, updatedAt=int(time.time()))
        if payload.get("clearSecrets"):
            old_key = item.get("keyPath")
            for key in ("password", "passphrase", "pairCode", "pairPort", "keyPath"):
                item.pop(key, None)
            if old_key and os.path.dirname(os.path.abspath(old_key)) == os.path.abspath(imported_key_dir(root)):
                try: os.remove(old_key)
                except OSError: pass
        if kind == "ssh":
            username = str(payload.get("username") or "").strip()
            if username and not _USER_RE.fullmatch(username):
                raise ValueError("SSH 用户名格式无效")
            if username:
                item["username"] = username
            item["keyPath"] = str(payload.get("keyPath") or "").strip()[:500]
            key_data = payload.get("keyData")
            if key_data is not None:
                key_text = str(key_data)
                if len(key_text.encode("utf-8")) > 65536:
                    raise ValueError("私钥文件过大（最大 64 KB）")
                if key_text.strip():
                    kdir = imported_key_dir(root)
                    os.makedirs(kdir, exist_ok=True)
                    safe_id = re.sub(r"[^A-Za-z0-9_-]", "", str(item.get("id") or "")) or uuid.uuid4().hex[:12]
                    dest = os.path.join(kdir, safe_id + ".key")
                    tmp_key = dest + ".tmp"
                    with open(tmp_key, "w", encoding="utf-8", newline="\n") as kh: kh.write(key_text)
                    try: os.chmod(tmp_key, 0o600)
                    except Exception: pass
                    os.replace(tmp_key, dest)
                    item["keyPath"] = dest
            for key, limit in (("password", 512), ("passphrase", 512)):
                if key in payload:
                    value = str(payload.get(key) or "")
                    if len(value) > limit:
                        raise ValueError("%s 过长" % key)
                    if value or old is None:
                        if value or item.get(key) is not None:
                            item[key] = value
            if not item.get("username"):
                item["username"] = "root"
            if not item.get("keyPath") and not item.get("password"):
                raise ValueError("SSH 需要填写密码或私钥文件路径")
            item.pop("pairCode", None); item.pop("pairPort", None)
        else:
            pair_port = payload.get("pairPort")
            if pair_port not in (None, ""):
                item["pairPort"] = _port(pair_port, 0)
            pair_code = str(payload.get("pairCode") or "").strip()
            if pair_code:
                if not re.fullmatch(r"[0-9]{4,12}", pair_code):
                    raise ValueError("ADB 配对码应为 4-12 位数字")
                item["pairCode"] = pair_code
            if item.get("pairCode") and not item.get("pairPort"):
                raise ValueError("填写配对码时也要填写配对端口")
            item.pop("password", None); item.pop("passphrase", None); item.pop("keyPath", None); item.pop("username", None)
        if old:
            for i, existing in enumerate(d["profiles"]):
                if existing.get("id") == item["id"]:
                    d["profiles"][i] = item; break
        else:
            d["profiles"].append(item)
        _save_raw(root, d)
        return public_profile(item)


def delete_profile(root, profile_id):
    with _LOCK:
        d = _load_raw(root)
        target = next((p for p in d["profiles"] if p.get("id") == str(profile_id or "")), None)
        if target is None:
            return False
        key_path = target.get("keyPath")
        d["profiles"] = [p for p in d["profiles"] if p.get("id") != str(profile_id or "")]
        _save_raw(root, d)
        if key_path and os.path.dirname(os.path.abspath(key_path)) == os.path.abspath(imported_key_dir(root)):
            try: os.remove(key_path)
            except OSError: pass
        return True


def _run(cmd, timeout):
    try:
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                            encoding="utf-8", errors="replace")
        return cp.returncode, (cp.stdout or "") + (("\n" + cp.stderr) if cp.stderr else "")
    except subprocess.TimeoutExpired:
        return 124, "命令超时"
    except FileNotFoundError:
        return 127, "找不到命令"


def _adb_path():
    for candidate in (os.environ.get("TVBOX_ADB"), shutil.which("adb"), r"C:\platform-tools\adb.exe"):
        if candidate and os.path.isfile(candidate):
            return candidate
    return ""


def _endpoint(host, port):
    return ("[" + host + "]" if ":" in host else host) + ":" + str(port)


def _fail(message, **details):
    return {"ok": False, "message": message, "details": details}


def _adb_failure(rc, out):
    return _fail("ADB 操作失败：%s" % ((out or "退出码 %s" % rc).strip()[:240]))


def test_adb(p):
    adb = _adb_path()
    if not adb:
        return _fail("未找到 adb.exe，请安装 platform-tools 或设置 TVBOX_ADB")
    host = normalize_host(p.get("host"))
    if not host:
        return _fail("ADB 主机地址格式无效")
    target = _endpoint(host, int(p.get("port") or 5555))
    if p.get("pairCode") and p.get("pairPort"):
        rc, out = _run([adb, "pair", _endpoint(host, int(p["pairPort"])), str(p["pairCode"])], 30)
        if rc != 0 or "successfully paired" not in out.lower():
            return _adb_failure(rc, out)
    rc, out = _run([adb, "connect", target], 20)
    if rc != 0:
        return _adb_failure(rc, out)
    rc, devs = _run([adb, "devices"], 15)
    online = False
    for line in devs.splitlines():
        cols = line.split()
        if len(cols) >= 2 and cols[0] == target and cols[1] == "device":
            online = True; break
    if not online:
        lower = (out + "\n" + devs).lower()
        if "unauthorized" in lower:
            return _fail("ADB 设备未授权，请在手机/电视上确认允许调试")
        if "offline" in lower:
            return _fail("ADB 设备处于 offline 状态")
        return _fail("ADB connect 未得到在线设备：" + (out or devs).strip()[:240])
    details = {"target": target}
    for key, prop in (("model", "ro.product.model"), ("android", "ro.build.version.release"), ("sdk", "ro.build.version.sdk")):
        _, val = _run([adb, "-s", target, "shell", "getprop", prop], 10)
        details[key] = val.strip()[:120]
    return {"ok": True, "message": "ADB 已连接：" + (details.get("model") or target) + (" / Android %s (SDK %s)" % (details.get("android") or "?", details.get("sdk") or "?")), "details": details}


def online_adb_targets():
    """Return adb serials currently in 'device' state (from the local adb binary)."""
    adb = _adb_path()
    if not adb:
        return []
    rc, out = _run([adb, "devices"], 15)
    if rc != 0:
        return []
    out_list = []
    for line in out.splitlines():
        cols = line.strip().split()
        if len(cols) >= 2 and cols[1] == "device" and cols[0] not in out_list:
            out_list.append(cols[0])
    return out_list


SSH_COMMAND = "uname -srm; echo ---OS---; (grep '^PRETTY_NAME=' /etc/os-release 2>/dev/null | head -1); echo ---DOCKER---; (docker --version 2>&1 | head -1); echo ---COMPOSE---; (docker compose version 2>&1 | head -1)"


def _host_key_details(key):
    if not key:
        return {}
    return {"hostKeyType": key.get_name(), "hostKeySha256": hashlib.sha256(key.asbytes()).hexdigest(),
            "hostKeyB64": base64.b64encode(key.asbytes()).decode("ascii")}


def test_ssh(p, trust_host_key=False):
    try:
        import paramiko
    except Exception:
        return _fail("未安装 Paramiko，无法从管理台测试 SSH（可改用系统 ssh 手工验证）")
    host = normalize_host(p.get("host"))
    if not host:
        return _fail("SSH 主机地址格式无效")
    port = int(p.get("port") or 22)
    username = str(p.get("username") or "root")
    password = str(p.get("password") or "")
    key_path = str(p.get("keyPath") or "")
    if not password and not key_path:
        return _fail("SSH 需要密码或私钥文件路径")
    client = paramiko.SSHClient()
    try:
        pinned = p.get("hostKeyB64") and p.get("hostKeyType") and not trust_host_key
        if pinned:
            key = paramiko.PKey.from_type_string(str(p.get("hostKeyType")), base64.b64decode(str(p.get("hostKeyB64"))))
            known_name = host if port == 22 else "[%s]:%d" % (host, port)
            client.get_host_keys().add(known_name, str(p.get("hostKeyType")), key)
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
        else:
            if not trust_host_key:
                client.load_system_host_keys()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = dict(hostname=host, port=port, username=username,
                      timeout=10, banner_timeout=10, auth_timeout=10)
        if password:
            kwargs["password"] = password
        if key_path:
            kwargs["key_filename"] = os.path.expanduser(key_path)
            kwargs["passphrase"] = str(p.get("passphrase") or "") or None
        kwargs["look_for_keys"] = not password
        kwargs["allow_agent"] = not password
        client.connect(**kwargs)
        _, stdout, _ = client.exec_command(SSH_COMMAND, timeout=15)
        text = stdout.read(12000).decode("utf-8", "replace").strip()
        parts = text.split("---OS---")
        kernel = parts[0].strip().splitlines()[0] if parts and parts[0].strip() else ""
        rest = parts[1] if len(parts) > 1 else ""
        os_parts = rest.split("---DOCKER---")
        os_name = os_parts[0].strip().replace("PRETTY_NAME=", "").strip('"')[:160]
        docker_parts = os_parts[1].split("---COMPOSE---") if len(os_parts) > 1 else [""]
        docker = docker_parts[0].strip().splitlines()[0] if docker_parts[0].strip() else ""
        compose = docker_parts[1].strip().splitlines()[0] if len(docker_parts) > 1 and docker_parts[1].strip() else ""
        key = client.get_transport().get_remote_server_key() if client.get_transport() else None
        details = {"kernel": kernel, "os": os_name, "docker": docker[:220], "compose": compose[:220]}
        details.update(_host_key_details(key))
        return {"ok": True, "message": "SSH 已连接：" + (os_name or username + "@" + host) + (" / " + docker if docker else ""), "details": details}
    except paramiko.BadHostKeyException as e:
        got = getattr(e, "key", None) or getattr(e, "got_key", None)
        exp = getattr(e, "expected_key", None)
        return {"ok": False, "hostKeyMismatch": True,
                "message": "SSH 主机密钥不匹配。如确认是你的设备重装或 IP 变动，请点“确认更新主机密钥并重试”。",
                "details": {"hostKeyType": got.get_name() if got else "", "hostKeySha256": hashlib.sha256(got.asbytes()).hexdigest() if got else "",
                            "expectedHostKeySha256": hashlib.sha256(exp.asbytes()).hexdigest() if exp else ""}}
    except Exception as e:
        msg = str(e)[:160]
        return _fail("SSH 连接失败：" + msg)
    finally:
        try: client.close()
        except Exception: pass


def run_test(root, profile_id, trust_host_key=False):
    with _LOCK:
        d = _load_raw(root)
        p = next((dict(x) for x in d["profiles"] if x.get("id") == str(profile_id or "")), None)
    if not p:
        return None
    try:
        result = test_adb(p) if p.get("kind") == "adb" else test_ssh(p, trust_host_key=trust_host_key)
    except Exception as e:
        result = _fail("设备测试异常：%s" % str(e)[:160])
    result["testedAt"] = int(time.time())
    with _LOCK:
        d = _load_raw(root)
        q = next((x for x in d["profiles"] if x.get("id") == p.get("id")), None)
        if q is not None:
            q["lastTest"] = {"ok": bool(result.get("ok")), "message": str(result.get("message") or "")[:240],
                             "ts": result["testedAt"], "details": result.get("details") or {},
                             "hostKeyMismatch": bool(result.get("hostKeyMismatch"))}
            if result.get("ok") and p.get("kind") == "ssh":
                det = result.get("details") or {}
                if det.get("hostKeyB64"):
                    q["hostKeyType"] = det.get("hostKeyType", "")
                    q["hostKeySha256"] = det.get("hostKeySha256", "")
                    q["hostKeyB64"] = det.get("hostKeyB64", "")
            if result.get("ok") and p.get("kind") == "adb" and q.get("pairCode"):
                q.pop("pairCode", None)
            _save_raw(root, d)
    return result

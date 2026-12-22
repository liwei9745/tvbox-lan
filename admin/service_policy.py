"""Service center status, bounded recovery and backend preference helpers."""
import os, time, threading, json
import service_state

SERVICE_SETTINGS_DEFAULT = {"auto_recover": True, "max_retries": 3, "start_at_boot": False}

def service_settings():
    try:
        with open(os.path.join(os.environ.get("ROOT", "/srv"), "data", "service.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {**SERVICE_SETTINGS_DEFAULT, **{k: data[k] for k in SERVICE_SETTINGS_DEFAULT if k in data}}
    except Exception:
        pass
    return dict(SERVICE_SETTINGS_DEFAULT)

def save_service_settings(data):
    current = service_settings()
    for key in current:
        if key in data: current[key] = data[key]
    os.makedirs(os.path.join(os.environ.get("ROOT", "/srv"), "data"), exist_ok=True)
    path = os.path.join(os.environ.get("ROOT", "/srv"), "data", "service.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh: json.dump(current, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return current

def service_status(extra=None):
    data = service_state.status()
    data.update(service_settings())
    if extra: data.update(extra)
    return data

def docker_control_available():
    return os.environ.get("TVBOX_DOCKER_CONTROL") == "1" and os.path.exists("/var/run/docker.sock")

def service_actions(runtime):
    if runtime.get("kind") == "docker":
        enabled = docker_control_available()
        reason = "Docker 白名单控制已开启，可管理 tvbox-admin / tvbox-player" if enabled else "Docker 控制未开启；需宿主机提供 /var/run/docker.sock 并设置 TVBOX_DOCKER_CONTROL=1"
        return {"canStart": False, "canStop": False, "canRestart": False, "canBoot": False, "dockerControl": enabled, "reason": reason}
    if runtime.get("kind") == "android":
        sdk = int(getattr(__import__("sys"), "getandroidapilevel", lambda: 34)())
        can_boot = sdk < 35
        reason = "Android 由原生前台服务管理；Android 15+ 不允许从开机广播启动 dataSync 前台服务" if not can_boot else "Android 由原生前台服务管理，开机自启受系统限制"
        return {"canStart": True, "canStop": True, "canRestart": True, "canBoot": can_boot, "dockerControl": False, "reason": reason}
    return {"canStart": True, "canStop": True, "canRestart": True, "canBoot": True, "dockerControl": False, "reason": "由桌面或独立服务进程管理"}


def validate_service_settings(data):
    if not isinstance(data, dict): return None
    out = {}
    for key in ("auto_recover", "start_at_boot"):
        if key in data:
            if not isinstance(data[key], bool): return None
            out[key] = data[key]
    if "max_retries" in data:
        value = data["max_retries"]
        if isinstance(value, bool) or not isinstance(value, int) or not (0 <= value <= 5): return None
        out["max_retries"] = value
    return out

DOCKER_ACTIONS = {"status": ["docker", "inspect", "--format", "{{.Name}} {{.State.Status}}", "tvbox-admin", "tvbox-player"], "start": ["docker", "start", "tvbox-admin", "tvbox-player"], "stop": ["docker", "stop", "tvbox-admin", "tvbox-player"], "restart": ["docker", "restart", "tvbox-admin", "tvbox-player"]}


def docker_command(action):
    if action not in DOCKER_ACTIONS or not docker_control_available():
        return None
    return DOCKER_ACTIONS[action]


def android_fgs_policy(sdk):
    return {"limited": sdk >= 35, "windowHours": 24, "limitHours": 6 if sdk >= 35 else None, "onTimeoutAction": "stop-and-require-user-start", "bootAutostartSupported": sdk < 35}

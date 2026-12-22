"""Thread-safe runtime diagnostics for the local TVBox services."""
import json
import os
import threading
import time

_LOCK = threading.Lock()
_STATE = {
    "started_at": None, "stopped_at": None, "restarts": 0, "last_failures": 0,
    "last_error": "", "last_action": "", "stopped_by_user": False,
}

def mark_started(action="start", error=""):
    with _LOCK:
        _STATE.update(started_at=time.time(), stopped_at=None,
                      restarts=_STATE.get("restarts", 0) + (1 if action == "restart" else 0),
                      last_error=error, last_action=action, stopped_by_user=False)

def mark_stopped(reason="shutdown"):
    with _LOCK:
        _STATE.update(started_at=None, stopped_at=time.time(),
                      last_action="stop", last_error="", stopped_by_user=reason == "manual")

def mark_error(error):
    with _LOCK:
        _STATE.update(last_error=str(error)[:160])

def status():
    with _LOCK:
        data = dict(_STATE)
    started = data.get("started_at")
    data["uptime_ms"] = max(0, int((time.time() - started) * 1000)) if started else 0
    return data

def recovery_decision(restarts, failures, stopped_by_user=False, limit=3, auto_recover=True):
    if stopped_by_user:
        return "manual-stop"
    if not auto_recover:
        return "auto-recover-disabled"
    if failures >= limit:
        return "limit-reached"
    return "retry"

def wait_before_retry(failures, base=2.0, cap=30.0):
    return min(cap, base * (2 ** max(0, failures - 1)))

def clear_uptime_for_tests():
    with _LOCK:
        _STATE.update(started_at=None, stopped_at=None, restarts=0, last_failures=0,
                      last_error="", last_action="", stopped_by_user=False)

def record_failure(max_retries=3, auto_recover=True, stopped_by_user=False, error=""):
    with _LOCK:
        failures = int(_STATE.get("last_failures", 0)) + 1
        _STATE["last_failures"] = failures
        _STATE["last_error"] = (str(error)[:160] if error else "startup-failure-%d" % failures)
        restarts = _STATE.get("restarts", 0)
    return recovery_decision(restarts, failures, stopped_by_user, max_retries, auto_recover)

def clear_failures():
    with _LOCK:
        _STATE["last_failures"] = 0

def _counter_file(root):
    return os.path.join(root, "data", "service_state.json")

def load_counter(root):
    try:
        with open(_counter_file(root), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        value = max(0, int(data.get("restarts", 0)))
    except Exception:
        value = 0
    with _LOCK:
        _STATE["restarts"] = value
    return value

def save_counter(root):
    with _LOCK:
        payload = {"restarts": int(_STATE.get("restarts", 0)), "saved_at": int(time.time())}
    try:
        path = _counter_file(root)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(temp, path)
    except Exception:
        pass

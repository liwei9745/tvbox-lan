# -*- coding: utf-8 -*-
"""Android 端 Python 启动器（Chaquopy 内运行）。服务对象由 stop() 关闭。"""
import os, sys, threading, time, json

_SERVERS = []
_THREADS = []
_STARTED = None
_RESTARTS = 0
_LAST_ERROR = ""
_STOPPED_BY_USER = False


def boot(res_dir, data_dir, admin_port, player_port, is_tv=False, node_starter=None, abi=""):
    global _SERVERS, _THREADS
    if _SERVERS: return True
    os.environ.update(ROOT=data_dir, TVBOX_RES_DIR=res_dir, TVBOX_INPROC="1",
                      TVBOX_ANDROID_TV="1" if is_tv else "0", TVBOX_ANDROID_ABI=abi or "", TVBOX_DATA=data_dir,
                      ADMIN_PORT=str(admin_port), PORT=str(admin_port), PLAYER_PORT=str(player_port),
                      PLAYER_INTERNAL="http://127.0.0.1:%d" % player_port,
                      PLAYER_BASE="", LAN_PORT=str(admin_port), HOME=data_dir)
    os.environ.setdefault("MEDIA_PROBE", "http://127.0.0.1:9")
    os.environ.setdefault("ADB_AGENT", "http://127.0.0.1:9")
    os.environ.setdefault("JS_DEV", "http://127.0.0.1:18097")
    admin_dir, player_dir = os.path.join(res_dir,"admin"), os.path.join(res_dir,"player")
    for d in (admin_dir, player_dir):
        if d not in sys.path: sys.path.insert(0,d)
    import importlib.util
    def load_mod(name,path):
        spec=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(spec)
        sys.modules[name]=m; spec.loader.exec_module(m); return m
    os.environ["PORT"] = str(player_port)
    player=load_mod("tvbox_player",os.path.join(player_dir,"player.py"))
    os.environ["PORT"] = str(admin_port)
    admin=load_mod("tvbox_admin",os.path.join(admin_dir,"admin.py"))
    if node_starter is not None:
        admin.JSDEV_STARTER = node_starter.call
    ps=player.start_server()
    try: ass=admin.start_server()
    except Exception: ps.server_close(); raise
    _SERVERS=[ass,ps]
    _THREADS=[threading.Thread(target=ass.serve_forever,name="tvbox-admin",daemon=True),
              threading.Thread(target=ps.serve_forever,name="tvbox-player",daemon=True)]
    for t in _THREADS: t.start()
    return True


def active():
    return bool(_SERVERS) and all(t.is_alive() for t in _THREADS)


def stop():
    global _SERVERS, _THREADS
    for server in reversed(_SERVERS):
        try: server.shutdown()
        except Exception: pass
        try: server.server_close()
        except Exception: pass
    for t in _THREADS:
        if t.is_alive(): t.join(timeout=2)
    _SERVERS, _THREADS = [], []
    return True

def health():
    """Report listener health without starting anything."""
    global _STARTED
    if _STARTED is None and _SERVERS:
        _STARTED = time.time()
    return {"running": active(), "started_at": _STARTED, "restarts": _RESTARTS, "last_error": _LAST_ERROR, "stopped_by_user": _STOPPED_BY_USER, "uptime_ms": max(0, int((time.time() - _STARTED) * 1000)) if _STARTED else 0}


def mark_user_stop():
    global _STOPPED_BY_USER
    _STOPPED_BY_USER = True


def clear_user_stop():
    global _STOPPED_BY_USER
    _STOPPED_BY_USER = False


def mark_restart():
    global _RESTARTS
    _RESTARTS += 1

def listener_health():
    """Independently report each listener thread and user-stop state."""
    return {"running": active(), "admin": bool(_THREADS and _THREADS[0].is_alive()),
            "player": bool(_THREADS and len(_THREADS) > 1 and _THREADS[1].is_alive()),
            "stopped_by_user": _STOPPED_BY_USER, "restarts": _RESTARTS,
            "last_error": _LAST_ERROR, "uptime_ms": health()["uptime_ms"]}


def listener_health_json():
    """JSON-safe health for Chaquopy (dict cannot be converted directly to java.util.Map)."""
    return json.dumps(listener_health(), ensure_ascii=False)


def stop_by_user():
    """Stop intentionally and remember it across app relaunches."""
    mark_user_stop()
    return stop()

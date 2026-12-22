# -*- coding: utf-8 -*-
"""Android 端 Python 启动器（Chaquopy 内运行）。服务对象由 stop() 关闭。"""
import os, sys, threading

_SERVERS = []
_THREADS = []


def boot(res_dir, data_dir, admin_port, player_port, is_tv=False):
    global _SERVERS, _THREADS
    if _SERVERS: return True
    os.environ.update(ROOT=data_dir, TVBOX_RES_DIR=res_dir, TVBOX_INPROC="1",
                      TVBOX_ANDROID_TV="1" if is_tv else "0", TVBOX_DATA=data_dir,
                      ADMIN_PORT=str(admin_port), PORT=str(admin_port), PLAYER_PORT=str(player_port),
                      PLAYER_INTERNAL="http://127.0.0.1:%d" % player_port,
                      PLAYER_BASE="http://127.0.0.1:%d" % player_port, LAN_PORT=str(admin_port), HOME=data_dir)
    os.environ.setdefault("MEDIA_PROBE", "http://127.0.0.1:9")
    os.environ.setdefault("ADB_AGENT", "http://127.0.0.1:9")
    os.environ.setdefault("JS_DEV", "http://127.0.0.1:9")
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

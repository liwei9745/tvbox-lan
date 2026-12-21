# -*- coding: utf-8 -*-
"""Android 端 Python 启动器（Chaquopy 内运行）"""
import os
import sys
import threading


def boot(res_dir, data_dir, admin_port, player_port, is_tv=False):
    """启动 admin + player（进程内线程）。res_dir 含 admin/player/tools，data_dir 可写。"""
    os.environ["ROOT"] = data_dir
    os.environ["TVBOX_RES_DIR"] = res_dir
    os.environ["TVBOX_INPROC"] = "1"
    os.environ["TVBOX_ANDROID_TV"] = "1" if is_tv else "0"
    os.environ["TVBOX_DATA"] = data_dir
    os.environ["ADMIN_PORT"] = str(admin_port)
    os.environ["PORT"] = str(admin_port)
    os.environ["PLAYER_PORT"] = str(player_port)
    os.environ["PLAYER_INTERNAL"] = "http://127.0.0.1:%d" % player_port
    os.environ["PLAYER_BASE"] = "http://127.0.0.1:%d" % player_port
    os.environ["LAN_PORT"] = str(admin_port)
    os.environ["HOME"] = data_dir
    os.environ.setdefault("MEDIA_PROBE", "http://127.0.0.1:9")
    os.environ.setdefault("ADB_AGENT", "http://127.0.0.1:9")
    os.environ.setdefault("JS_DEV", "http://127.0.0.1:9")

    admin_dir = os.path.join(res_dir, "admin")
    player_dir = os.path.join(res_dir, "player")
    for d in (admin_dir, player_dir):
        if d not in sys.path:
            sys.path.insert(0, d)

    import importlib.util

    def load_mod(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        m = importlib.util.module_from_spec(spec)
        sys.modules[name] = m
        spec.loader.exec_module(m)
        return m

    os.environ["PORT"] = str(player_port)
    player_mod = load_mod("tvbox_player", os.path.join(player_dir, "player.py"))
    threading.Thread(target=player_mod.main, daemon=True).start()

    os.environ["PORT"] = str(admin_port)
    admin_mod = load_mod("tvbox_admin", os.path.join(admin_dir, "admin.py"))
    admin_mod.main()

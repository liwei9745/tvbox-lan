#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox-LAN 独立服务端入口（PyInstaller 打包用）

用法：
  tvbox-lan-server.exe                启动服务并打开浏览器
  tvbox-lan-server.exe --port 18090   指定后台端口（默认 18090）
  tvbox-lan-server.exe --no-browser   不自动打开浏览器
  tvbox-lan-server.exe --browser-probe --host 127.0.0.1 --port 18093  独立浏览器探针
  tvbox-lan-server.exe --browser-selftest  离线检查 Chromium、JS 和 DOM
  tvbox-lan-server.exe --jsdev-selftest  以固定样例离线验证 Node 单次 JS 预检
  tvbox-lan-server.exe --tvbox-runner 内部：作为单源执行器子进程（供 player.py 调用）

源码直接运行（同一进程启动管理后台 + 试播服务 + Node 执行器，无需单独部署）：
  python server/standalone.py --no-browser --port 18090 --player-port 18091
  # JS 预检优先用 tools/jsdev/node(.exe)；源码模式找不到时回退到 PATH 里的 node

"""
import os
import sys
import threading
import time
import webbrowser
import argparse
import secrets
import atexit
import json
import shutil
import subprocess
import urllib.request

# Windows CI runners use cp1252 by default; force UTF-8 so Chinese chars don't crash
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass


def _res_dir():
    """资源目录：PyInstaller = _MEIPASS；源码 = 仓库根（含 admin/）或脚本所在目录。"""
    rd = getattr(sys, "_MEIPASS", None)
    if rd:
        return rd
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.dirname(here)
    return cand if os.path.isdir(os.path.join(cand, "admin")) else here


def _load_data_location():
    """加载共享的 admin/data_location.py（admin 与 standalone 共用同一份指针逻辑）。"""
    admin_dir = os.path.join(_res_dir(), "admin")
    if admin_dir not in sys.path:
        sys.path.insert(0, admin_dir)
    import data_location
    return data_location


def _wait_port_released(port, timeout=20.0):
    """重启助手：等待旧进程释放端口后再启动新实例。"""
    import socket
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.3)
        try:
            if s.connect_ex(("127.0.0.1", int(port))) != 0:
                return True
        finally:
            s.close()
        time.sleep(0.25)
    return False


def _data_root():
    """可写数据目录解析。

    优先级：
    1. 显式 --data / 非桌面模式下的 TVBOX_DATA 环境变量（高级用户显式指定，最高）
    2. Web 设置里保存的数据目录（重启后生效；桌面版 Electron 传入的默认 TVBOX_DATA 不覆盖它）
    3. 默认：~/.tvbox-lan → 程序同级 tvbox-lan-data → 当前目录 tvbox-lan-data
    """
    # Desktop and standalone installations do not use the Docker bridge.
    os.environ.setdefault("JS_DEV", "http://127.0.0.1:18097")
    os.environ.setdefault("ADB_AGENT", "http://127.0.0.1:18099")
    loc = None
    try:
        loc = _load_data_location()
    except Exception as e:
        print("[data] location module unavailable:", e, flush=True)
    candidates = []
    env = os.environ.get("TVBOX_DATA", "").strip()
    desktop = os.environ.get("TVBOX_DESKTOP") == "1"
    explicit = bool(os.environ.get("TVBOX_DATA_CLI") == "1") or (bool(env) and not desktop)
    if env and explicit:
        candidates.append(env)
    saved = ""
    if loc is not None:
        try:
            rec = loc.read_location()
            saved = (rec or {}).get("path") or ""
        except Exception:
            saved = ""
    if saved:
        candidates.append(saved)
    if env and not explicit:
        candidates.append(env)  # Electron 默认数据目录（仅当未保存自选目录时使用）
    home = os.path.expanduser("~")
    candidates.append(os.path.join(home, ".tvbox-lan"))
    here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    candidates.append(os.path.join(here, "tvbox-lan-data"))
    candidates.append(os.path.join(os.getcwd(), "tvbox-lan-data"))
    seen = set()
    tried = []
    saved_failed = False
    for base in candidates:
        try:
            key = os.path.normcase(os.path.abspath(base))
        except Exception:
            key = str(base)
        if key in seen:
            continue
        seen.add(key)
        tried.append(base)
        try:
            os.makedirs(base, exist_ok=True)
            probe = os.path.join(base, ".write-test")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
            if saved_failed:
                print("[data] saved data dir unavailable: %s ; using fallback: %s" % (saved, base), flush=True)
            return base
        except Exception:
            if saved and key == os.path.normcase(os.path.abspath(saved)):
                saved_failed = True
            continue
    raise RuntimeError("no writable data directory (tried: %s)" % ", ".join(tried))


_JSDEV_PROC = None


def _jsdev_local_port():
    try:
        from urllib.parse import urlparse
        u = urlparse(os.environ.get("JS_DEV", "http://127.0.0.1:18097"))
        if u.hostname in ("127.0.0.1", "localhost", "::1"):
            return int(u.port or 18097)
    except Exception:
        pass
    return 0


def _jsdev_healthy(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=0.5) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return bool(d.get("ok") and d.get("service") == "tvbox-jsdev")
    except Exception:
        return False


def stop_jsdev_worker():
    global _JSDEV_PROC
    p = _JSDEV_PROC
    _JSDEV_PROC = None
    if p is not None and p.poll() is None:
        try:
            p.terminate()
        except Exception:
            pass


def _jsdev_node(jsdir):
    """Return the Node binary for tools/jsdev (bundled first, then system).

    Packaged builds must stay self-contained, so they only accept the Node
    shipped beside the worker. When running from a source checkout (not
    frozen), fall back to `node` on PATH so a single `python server/standalone.py`
    also brings up JS precheck without installing a separate jsdev service.
    """
    bundled = os.path.join(jsdir, "node.exe" if os.name == "nt" else "node")
    if os.path.isfile(bundled):
        return bundled
    if not getattr(sys, "frozen", False):
        return shutil.which("node") or ""
    return ""


def start_jsdev_worker(res_dir):
    """Start the bundled Node jsdev worker (tools/jsdev) when available.

    Packaged standalone/desktop servers carry their own Node binary; source
    runs fall back to Node on PATH. JS_DEV must point to loopback. If JS_DEV
    is remote, no local Node is found, or a healthy worker is already on the
    port, this is a no-op (external executors keep working as before).
    """
    global _JSDEV_PROC
    try:
        port = _jsdev_local_port()
        if not port:
            return None
        jsdir = os.path.join(res_dir, "tools", "jsdev")
        worker = os.path.join(jsdir, "worker.mjs")
        if not os.path.isfile(worker):
            return None
        node = _jsdev_node(jsdir)
        if not node:
            print("[jsdev] Node runtime not found; JS precheck disabled (install Node.js 22+ or use a packaged build).", flush=True)
            return None
        if _jsdev_healthy(port):
            return None
        env = os.environ.copy()
        env["PORT"] = str(port)
        env["ALLOW_PRIVATE"] = "1"
        # Local worker is always loopback in standalone/source mode; do not let
        # an inherited JSDEV_HOST=0.0.0.0 expose it on the host LAN unexpectedly.
        env["JSDEV_HOST"] = "127.0.0.1"
        kwargs = {"cwd": jsdir, "env": env, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        _JSDEV_PROC = subprocess.Popen([node, worker], **kwargs)
        atexit.register(stop_jsdev_worker)
        for _ in range(40):
            if _jsdev_healthy(port):
                break
            if _JSDEV_PROC.poll() is not None:
                break
            time.sleep(0.2)
        return _JSDEV_PROC
    except Exception as e:
        print("[jsdev] start failed:", e, flush=True)
        return None


def run_runner():
    """--tvbox-runner：执行 player/runner.py 的单源调用."""
    res_dir = getattr(sys, "_MEIPASS", None)
    if not res_dir:
        _here = os.path.dirname(os.path.abspath(__file__))
        _cand = os.path.dirname(_here)
        res_dir = _cand if os.path.isdir(os.path.join(_cand, "admin")) else _here
    player_dir = os.path.join(res_dir, "player")
    if not os.path.isdir(player_dir):
        player_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "player")
    sys.path.insert(0, os.path.abspath(player_dir))
    import runner
    runner.main()


def start_services(admin_port, player_port):
    # 打包时资源在 _MEIPASS；源码运行时资源在仓库根（server/ 上一级）
    res_dir = getattr(sys, "_MEIPASS", None)
    if not res_dir:
        _here = os.path.dirname(os.path.abspath(__file__))
        _cand = os.path.dirname(_here)
        res_dir = _cand if os.path.isdir(os.path.join(_cand, "admin")) else _here
    root_data = _data_root()
    os.environ["ROOT"] = root_data
    os.environ.setdefault("ADMIN_PORT", str(admin_port))
    os.environ.setdefault("PORT", str(admin_port))
    os.environ.setdefault("PLAYER_PORT", str(player_port))
    os.environ.setdefault("PLAYER_INTERNAL", "http://127.0.0.1:%d" % player_port)
    os.environ.setdefault("LAN_PORT", str(admin_port))
    os.environ.setdefault("PLAYER_BASE", "http://127.0.0.1:%d" % player_port)
    os.environ.setdefault("MEDIA_PROBE", "http://127.0.0.1:18098")

    # admin / player 资源目录：打包时在 _MEIPASS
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

    # 启动 player（独立线程里的 HTTPServer）
    player_mod = load_mod("tvbox_player", os.path.join(player_dir, "player.py"))
    t_player = threading.Thread(target=player_mod.main, daemon=True)
    t_player.start()

    # 启动 admin：改端口（模块里 PORT 是常量，通过 env 在 import 前设置）
    admin_mod = load_mod("tvbox_admin", os.path.join(admin_dir, "admin.py"))
    return admin_mod


def open_browser_later(url, delay=2.0):
    def _go():
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:
            pass
    threading.Thread(target=_go, daemon=True).start()


def _configure_browser_runtime():
    # PyInstaller 6: Python/driver 在 _MEIPASS，浏览器缓存随可执行文件分发。
    # 源码模式保留 Playwright 自己的平台缓存目录。
    if getattr(sys, "frozen", False) and not os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip():
        app_dir = os.path.dirname(os.path.realpath(sys.executable))
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.path.join(app_dir, "ms-playwright")


def _watch_probe_parent():
    # Read the pipe directly: a blocked buffered read can deadlock interpreter shutdown.
    try:
        while os.read(0, 4096):
            pass
    except OSError:
        pass
    os._exit(0)  # Parent closed its pipe or died; stop even if serve_forever is blocked.


def run_browser_probe(argv):
    import runpy
    script = os.path.join(_res_dir(), "tools", "browser-probe.py")
    probe = runpy.run_path(script)
    if os.environ.get("TVBOX_PROBE_WATCH_STDIN") == "1":
        threading.Thread(target=_watch_probe_parent, daemon=True).start()
    return probe["main"](argv)


def browser_selftest():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(offline=True)
            page = context.new_page()
            page.set_content("<output id=result></output>"
                             "<script>document.querySelector('#result').textContent = 6 * 7</script>")
            if page.text_content("#result") != "42":
                raise RuntimeError("Chromium offline JS/DOM self-test failed")
        finally:
            browser.close()
    print("TVBOX_BROWSER_SELFTEST_OK", flush=True)


def jsdev_selftest():
    """Exercise only the packaged worker and a fixed offline fixture, never a user source."""
    import hashlib
    import tempfile

    jsdir = os.path.join(_res_dir(), "tools", "jsdev")
    node = _jsdev_node(jsdir)
    if not node:
        raise RuntimeError("Missing JS precheck Node runtime")
    with open(os.path.join(jsdir, "samples", "spider-demo.js"), encoding="utf-8") as source:
        demo = source.read()
    # Same fixed sample as the desktop offline demo. Normalize CRLF via text mode.
    if hashlib.sha256(demo.encode("utf-8")).hexdigest() != (
            "1d0f29f2f16ccc992fca81361ca9fe90e078c94160b806b85c66bd8505f2f49d"):
        raise RuntimeError("Unexpected JS precheck fixture")
    payload = json.dumps({"script": demo, "action": "home", "deep": True})
    with tempfile.TemporaryDirectory() as work:
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("NODE_", "JSDEV_", "TVBOX_", "BROWSER_PROBE"))}
        env.update(TMPDIR=work, TEMP=work, TMP=work, HOME=work, USERPROFILE=work)
        result = subprocess.run([node, os.path.join(jsdir, "worker.mjs"), "--single"],
                                input=payload, text=True, encoding="utf-8", cwd=work, env=env,
                                stdout=subprocess.PIPE, timeout=30, check=True)
    prefix = "__JSDEV_RESULT__"
    rows = [s[len(prefix):] for s in result.stdout.splitlines() if s.startswith(prefix)]
    if len(rows) != 1:
        raise RuntimeError("Missing or ambiguous JS precheck result")
    report = json.loads(rows[0])
    deep = report.get("l2") or {}
    if (report.get("ok") is not True or report.get("passed") is not True
            or report.get("sites") != ["电影", "电视剧", "动漫"]
            or not all(deep.get(k) is True for k in ("category", "detail", "player"))
            or deep.get("categoryItems") != 2 or deep.get("playUrl") != "http://demo.local/a.m3u8"):
        raise RuntimeError("Offline JS precheck returned incomplete evidence")
    print("TVBOX_JSDEV_SELFTEST_OK", flush=True)


def main():
    _configure_browser_runtime()
    if sys.argv[1:] == ["--jsdev-selftest"]:
        jsdev_selftest()
        return
    if sys.argv[1:2] == ["--browser-probe"]:
        raise SystemExit(run_browser_probe(sys.argv[2:]))
    if sys.argv[1:2] == ["--browser-selftest"]:
        browser_selftest()
        return
    if len(sys.argv) >= 2 and sys.argv[1] == "--tvbox-runner":
        run_runner()
        return
    # 数据目录切换后的自动重启：先等旧进程释放端口（由 admin 拉起本进程时设置）
    _relaunch_port = os.environ.pop("TVBOX_RELAUNCH_WAIT_PORT", "").strip()
    if _relaunch_port:
        try:
            _wait_port_released(int(_relaunch_port))
        except Exception:
            pass
    os.environ["TVBOX_STANDALONE"] = "1"
    ap = argparse.ArgumentParser(description="TVBox-LAN server")
    ap.add_argument("--port", type=int, default=0, help="admin port (default 18090)")
    ap.add_argument("--player-port", type=int, default=0, help="player port (default 18091)")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--data", default="", help="data dir (default ~/.tvbox-lan)")
    args = ap.parse_args()
    if args.data:
        os.environ["TVBOX_DATA"] = args.data
        os.environ["TVBOX_DATA_CLI"] = "1"
    admin_port = args.port or int(os.environ.get("TVBOX_ADMIN_PORT", "18090"))
    player_port = args.player_port or int(os.environ.get("TVBOX_PLAYER_PORT", "18091"))

    res_dir = getattr(sys, "_MEIPASS", None)
    if not res_dir:
        _here = os.path.dirname(os.path.abspath(__file__))
        _cand = os.path.dirname(_here)
        res_dir = _cand if os.path.isdir(os.path.join(_cand, "admin")) else _here
    root_data = _data_root()
    os.environ["ROOT"] = root_data
    os.environ["TVBOX_RES_DIR"] = res_dir
    os.environ["ADMIN_PORT"] = str(admin_port)
    os.environ["PORT"] = str(admin_port)
    os.environ["PLAYER_PORT"] = str(player_port)
    os.environ["PLAYER_INTERNAL"] = "http://127.0.0.1:%d" % player_port
    os.environ["LAN_PORT"] = str(admin_port)
    os.environ["PLAYER_BASE"] = "http://127.0.0.1:%d" % player_port

    os.environ.setdefault("JSDEV_TOKEN", secrets.token_hex(24))

    start_jsdev_worker(res_dir)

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

    # player.py 与 admin.py 都读 PORT 环境变量：分别加载前设置各自端口
    try:
        os.environ["PORT"] = str(player_port)
        player_mod = load_mod("tvbox_player", os.path.join(player_dir, "player.py"))
        threading.Thread(target=player_mod.main, daemon=True).start()
    except Exception as e:
        print("[player] start failed:", e, flush=True)

    try:
        os.environ["PORT"] = str(admin_port)
        admin_mod = load_mod("tvbox_admin", os.path.join(admin_dir, "admin.py"))
    except Exception as e:
        print("[admin] load failed:", e, flush=True)
        raise

    # 静态文件：admin 需要的 assets/app.html/qrcode.js 从 res_dir/admin 读取；www 数据从 root_data/www
    # admin 模块里 PORT 已在 import 时读取 os.environ["PORT"]，所以再启动 serve_forever
    url = "http://127.0.0.1:%d/app" % admin_port
    print("TVBox-LAN server starting ...", flush=True)
    print("  admin: %s" % url, flush=True)
    print("  config: http://127.0.0.1:%d/arcane.json" % admin_port, flush=True)
    print("  data: %s" % root_data, flush=True)
    if not args.no_browser and not os.environ.get("TVBOX_RELAUNCHED"):
        open_browser_later(url)
    try:
        admin_mod.main()
    except KeyboardInterrupt:
        print("\nbye", flush=True)


if __name__ == "__main__":
    main()

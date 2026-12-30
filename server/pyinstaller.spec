# -*- mode: python ; coding: utf-8 -*-
# TVBox-LAN 独立服务端 PyInstaller spec
# 用法（在仓库根）：pyinstaller --clean --noconfirm server\pyinstaller.spec
import os
from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.getcwd())
ADMIN = os.path.join(ROOT, "admin")
PLAYER = os.path.join(ROOT, "player")
TOOLS = os.path.join(ROOT, "tools")

datas = [
    (os.path.join(ADMIN, "admin.py"), "admin"),
    (os.path.join(ADMIN, "data_location.py"), "admin"),
    (os.path.join(ADMIN, "shells.py"), "admin"),
    (os.path.join(ADMIN, "app.html"), "admin"),
    (os.path.join(ADMIN, "qrcode.js"), "admin"),
    (os.path.join(ADMIN, "hls.min.js"), "admin"),
    (os.path.join(ADMIN, "assets"), "admin/assets"),
    (os.path.join(TOOLS, "jsdev"), "tools/jsdev"),
    (os.path.join(ADMIN, "ui.html"), "admin"),
    (os.path.join(PLAYER, "player.py"), "player"),
    (os.path.join(PLAYER, "runner.py"), "player"),
    (os.path.join(PLAYER, "base"), "player/base"),
    (os.path.join(TOOLS, "catpaw", "template.js"), "tools/catpaw"),
]
# The script is executed via runpy; the Node driver must retain its executable bit.
from playwright import __file__ as playwright_init
driver = os.path.join(os.path.dirname(playwright_init), "driver")
node = os.path.join(driver, "node.exe" if os.name == "nt" else "node")
_probe_py = os.path.join(TOOLS, "browser-probe.py")
for required in (_probe_py, node, os.path.join(driver, "package", "cli.js")):
    if not os.path.isfile(required):
        raise FileNotFoundError(required)
datas += [(_probe_py, "tools"), (os.path.join(driver, "package"), "playwright/driver/package")]
_probe_req = os.path.join(TOOLS, "requirements-browser.txt")
if os.path.exists(_probe_req):
    datas.append((_probe_req, "tools"))

hidden = [
    "admin", "data_location", "shells", "player", "runner", "base", "base.spider",
    "source_network", "runtime_checks", "source_catalog", "portable_backup",
    "adb_console", "adb_packages", "lan_capability",
]
hidden += collect_submodules("requests")
# Include imports of the probe data script, not just the standalone entry point.
hidden += ["glob", "hmac", "ipaddress", "math", "select", "socketserver", "http.server"]
hidden += collect_submodules("playwright", on_error="raise")
hidden += collect_submodules("bs4")
hidden += collect_submodules("lxml")
hidden += collect_submodules("Crypto")
hidden += collect_submodules("cryptography")
hidden += collect_submodules("PIL")
hidden += collect_submodules("cssselect")
hidden += collect_submodules("pyquery")
hidden += collect_submodules("paramiko")

a = Analysis(
    [os.path.join(ROOT, "server", "standalone.py")],
    pathex=[ROOT, ADMIN, PLAYER],
    binaries=[(node, "playwright/driver")],
    datas=[(src, dst) for src, dst in datas if os.path.exists(src)],
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="tvbox-lan-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="tvbox-lan-server",
)

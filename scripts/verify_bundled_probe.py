"""Fail publication unless the frozen executable can launch its own Chromium offline."""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def verify_runtime_proof(state):
    # During packaging, health must carry the authenticated child's offline proof.
    # A regular health response or a different service bound to the same port cannot pass.
    if state.get("verifiedRuntime") is not True:
        raise RuntimeError("Managed probe did not return authenticated offline proof")
    url = urlsplit(state["base"])
    if url.hostname != "127.0.0.1" or not url.port:
        raise RuntimeError("Expected an owned loopback probe")
    with urlopen(f"http://127.0.0.1:{url.port}/health", timeout=3) as reply:
        if "verified_runtime" in json.load(reply):
            raise RuntimeError("Verification proof should require the managed credential")
    return url.port


def verify_console_check(port, state):
    """Require the UX action, not just the executable self-test, to work offline."""
    if state.get("canSelftest") is not True or state.get("diagnostic", {}).get("state") != "untested":
        raise RuntimeError("Missing or stale diagnostic in fresh server")
    base = f"http://127.0.0.1:{port}"
    req = Request(base + "/api/browser/selftest", data=b'{"confirm":true}',
                  headers={"Content-Type": "application/json", "Origin": base})
    started = int(time.time())
    begin = time.monotonic()
    with urlopen(req, timeout=55) as reply:
        result = json.load(reply)
    if (result.get("scope") != "offline_selftest" or result.get("ok") is not True
            or result.get("passed") is not True or result.get("playbackVerified") is not False):
        raise RuntimeError("Invalid self-test verdict")
    with urlopen(base + "/api/browser/status", timeout=5) as reply:
        after = json.load(reply)
    diagnostic = after.get("diagnostic", {})
    checked = diagnostic.get("checkedAt")
    elapsed = diagnostic.get("elapsedMs")
    # Allow for the clock resolution of the parent and child processes.
    limit_ms = int((time.monotonic() - begin) * 1000) + 100
    if (after.get("available") is not True or after.get("verifiedRuntime") is not True
            or after.get("base") != state["base"] or after.get("canSelftest") is not True
            or diagnostic.get("state") != "passed" or type(checked) is not int
            or not started <= checked <= int(time.time())
            or type(elapsed) is not int or not 0 <= elapsed <= limit_ms):
        raise RuntimeError("Probe did not retain fresh diagnostic evidence")
    print("Bundled browser: console diagnostic and status readback passed")


def check_managed_probe(exe, work, env):
    """Exercise the actual packaged admin on disposable loopback ports and data."""
    with socket.socket() as admin, socket.socket() as player:
        admin.bind(("127.0.0.1", 0))
        player.bind(("127.0.0.1", 0))
        port, player_port = admin.getsockname()[1], player.getsockname()[1]
    env = dict(env, HOST="127.0.0.1", JS_DEV="", HOME=work, USERPROFILE=work,
               TVBOX_VERIFY_MANAGED_PROBE="1",
               APPDATA=work, LOCALAPPDATA=work, NO_PROXY="127.0.0.1,localhost")
    endpoint = f"http://127.0.0.1:{port}/api/browser/status"
    cmd = [str(exe), "--no-browser", "--data", work, "--port", str(port), "--player-port", str(player_port)]
    probe_port = None
    with subprocess.Popen(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL) as proc:
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"Server exited during startup: {proc.returncode}")
                try:
                    with urlopen(endpoint, timeout=3) as reply:
                        state = json.load(reply)
                    if state.get("available") and state.get("playwright"):
                        probe_port = verify_runtime_proof(state)
                        print("Bundled browser: managed proxy, offline DOM and authenticated handoff passed")
                        break
                except OSError:
                    pass
                time.sleep(0.5)
            if not probe_port:
                raise RuntimeError("Packaged admin did not bring up its own probe")
            verify_console_check(port, state)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", probe_port), timeout=1):
                pass
        except OSError:
            print("Bundled browser: auto-start and parent-exit cleanup passed")
            return
        time.sleep(0.25)
    raise RuntimeError("Orphaned browser probe still running after parent exit")


def verify(folder, stage=False):
    folder = Path(folder).resolve(strict=True)
    exe = folder / ("tvbox-lan-server.exe" if os.name == "nt" else "tvbox-lan-server")
    if not exe.is_file():
        raise FileNotFoundError(exe)
    cache = folder / "ms-playwright"
    if stage:
        source = Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"]).resolve(strict=True)
        if not any(source.glob("chromium_headless_shell-*")):
            raise RuntimeError("Staging cache has no Chromium headless shell")
        shutil.copytree(source, cache, symlinks=True, ignore=shutil.ignore_patterns(".links"))
    if not any(cache.glob("chromium_headless_shell-*")):
        raise RuntimeError("Package has no Chromium headless shell")
    # The installed app cannot use CI's browser path, Node driver, Python or cwd.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PLAYWRIGHT_", "PYTHON", "BROWSER_PROBE", "TVBOX_"))}
    env["PATH"] = os.path.join(os.environ["SystemRoot"], "System32") if os.name == "nt" else "/usr/bin:/bin"
    with tempfile.TemporaryDirectory() as work:
        def run(*args):
            result = subprocess.run([str(exe), *args], cwd=work, env=env, timeout=90,
                                    text=True, stdout=subprocess.PIPE, check=True)
            return result.stdout.strip()

        health = json.loads(run("--browser-probe", "--print-health"))
        if not (health.get("ok") and health.get("playwright")):
            raise RuntimeError("Frozen probe is unavailable")
        if "TVBOX_BROWSER_SELFTEST_OK" not in run("--browser-selftest").splitlines():
            raise RuntimeError("Frozen Chromium did not pass the offline JS test")
        print("Bundled browser: health and offline DOM checks passed")
        check_managed_probe(exe, work, env)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--stage", action="store_true", help="copy the explicitly configured CI cache first")
    args = parser.parse_args()
    verify(args.folder, args.stage)

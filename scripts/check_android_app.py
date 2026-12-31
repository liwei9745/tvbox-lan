"""Smoke-test just-built Android packages on the job-owned disposable API 30 AVD."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


BASE = "com.liwei9745.tvboxlan"
PACKAGES = {"tv": BASE, "mobile": BASE + ".mobile"}
SERIAL = "emulator-5554"


def verify_runtime(data, edition):
    if (edition not in PACKAGES or not isinstance(data, dict) or data.get("kind") != "android"
            or data.get("androidEdition") != edition or data.get("androidAbi") != "x86_64"
            or data.get("tvMode") is not (edition == "tv")):
        raise ValueError("Unexpected Android platform, edition, ABI or TV mode")


def app_views(xml, edition):
    try:
        tree = ET.fromstring(xml)
    except (ET.ParseError, TypeError) as exc:
        raise ValueError("Invalid UI hierarchy") from exc
    if edition not in PACKAGES:
        raise ValueError("Unknown edition")
    return [n for n in tree.iter("node") if n.get("package") == PACKAGES[edition]
            and n.get("class") == "android.webkit.WebView"]


def labels(view, edition):
    for node in view.iter("node"):
        if node.get("package", PACKAGES[edition]) == PACKAGES[edition]:
            for field in ("text", "content-desc"):
                if node.get(field):
                    yield node.get(field).strip()


def verify_dashboard(xml, edition):
    for view in app_views(xml, edition):
        text = " ".join(labels(view, edition))
        if "源总数" in text and "快速开始" in text:
            return
    raise ValueError("Expected dashboard content in the foreground app WebView")


def verify_media_result(xml, edition, provider):
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]+){3}", provider):
        raise ValueError("Invalid WebView provider")
    prefix = "自检通过：已验证静音样例请求和时长，未验证实际源播放。·WebView"
    for view in app_views(xml, edition):
        text = "".join("".join(labels(view, edition)).split())
        result = re.search(re.escape(prefix + provider) + r"·([0-9]{1,5})ms·离线HLS/DASH、伪媒体与拒绝检查通过。", text)
        if result and int(result[1]) <= 18000:
            return int(result[1])
    raise ValueError("No complete native offline verdict matching this WebView provider")


ACTIONS = {"more": ("更多页面", "更多"), "browser": ("浏览器嗅探",), "check": ("本机 WebView 自检",)}


def require_tv_focus(xml, action):
    # An accessible label elsewhere on the page is not evidence of focus.
    # A WebView host and its virtual document can both be WebViews. Count a nested
    # Android node once by identity; never merge two controls by label or position.
    views = app_views(xml, "tv")
    focused = list(dict.fromkeys(n for view in views for n in view.iter("node")
                                 if n not in views and n.get("focused") == "true"))
    if len(focused) != 1 or action not in ACTIONS:
        raise ValueError(f"Expected one focused TV control for {action}, found {len(focused)}")
    node = focused[0]
    if (node.get("package") != BASE or node.get("enabled") != "true"
            or node.get("clickable") != "true" or node.get("visible-to-user") == "false"):
        raise ValueError(f"Inactive or foreign TV focus for {action}")
    # Never confirm a broad parent which merely contains a different clickable child.
    if any(n is not node and n.get("clickable") == "true" for n in node.iter("node")):
        raise ValueError("Ambiguous nested TV action")
    if not any(label in ACTIONS[action] for label in labels(node, "tv")):
        raise ValueError(f"Unexpected TV focus for {action}")
    if node.get("bounds") != control_bounds(xml, "tv", action):
        raise ValueError(f"Focused {action} is not the visible target")

    if action == "browser":
        require_drawer(views, node)


def require_drawer(views, node):
    # The sidebar contains an identically named link. Require a titled enclosing
    # drawer on the right, not a visible label elsewhere in the dashboard.
    left, top, right, bottom = map(int, re.findall(r"[0-9]+", node.get("bounds")))
    for view in views:
        for parent in view.iter("node"):
            if parent in views or parent is node or parent.get("package") != BASE:
                continue
            match = re.fullmatch(r"\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]", parent.get("bounds", ""))
            if not match:
                continue
            x, y, end_x, end_y = map(int, match.groups())
            if (x > 0 and x <= left < right <= end_x and y <= top < bottom <= end_y
                    and node in parent.iter("node") and "更多页面" in labels(parent, "tv")):
                return
    raise ValueError("Focused browser link is outside the More drawer")


def control_point(xml, edition, action):
    bounds = control_bounds(xml, edition, action)
    left, top, right, bottom = map(int, re.findall(r"[0-9]+", bounds))
    return (left + right) // 2, (top + bottom) // 2


def control_bounds(xml, edition, action):
    allowed = ACTIONS[action]
    width, height = (1920, 1080) if edition == "tv" else (1080, 1920)
    points = set()
    for view in app_views(xml, edition):
        for node in view.iter("node"):
            if (node.get("package") != PACKAGES[edition] or node.get("enabled") != "true"
                    or node.get("clickable") != "true" or node.get("visible-to-user") == "false"):
                continue
            if not any(label in allowed for label in labels(node, edition)):
                continue
            match = re.fullmatch(r"\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]", node.get("bounds", ""))
            if not match:
                continue
            left, top, right, bottom = map(int, match.groups())
            if 0 <= left < right <= width and 0 <= top < bottom <= height and 20 <= bottom - top <= 250:
                x, y = (left + right) // 2, (top + bottom) // 2
                if action == "more" and (x < width * .75 or y < height * .75):
                    continue
                if action == "check" and not height * .16 < y < height * .76:
                    continue
                points.add(node.get("bounds"))
    if len(points) != 1:
        raise ValueError(f"Expected one reachable {action} control, found {len(points)}")
    return points.pop()


def hierarchy(device):
    dump = device("exec-out", "uiautomator", "dump", "/dev/tty")
    xml, end, _ = dump.partition("</hierarchy>")
    return xml + end


def describe_controls(xml, edition):
    # Do not persist raw UI trees, addresses, input values or app state.
    names = ("更多", "浏览器嗅探", "本机 WebView 自检", "自检通过", "自检超时", "本机能力未确认", "已取消",
             "WebView 运行异常", "清单自检证据不完整", "离线清单或拒绝检查失败", "刷新状态", "概览", "帮助")
    for view in app_views(xml, edition):
        for node in view.iter("node"):
            if node.get("focused") == "true":
                print("Focus:", node.get("class"), node.get("bounds"), "clickable:", node.get("clickable"))
            text = node.get("text", "") + node.get("content-desc", "")
            for name in names:
                if name in text:
                    print(name, node.get("class"), node.get("bounds"), "clickable:", node.get("clickable"),
                          "focused:", node.get("focused"))


def tv_media_keys(device, output):
    # On cold launch the first arrow can land in the top bar rather than the page.
    # DOWN leaves that bar; repeated LEFT reaches the bottom deck from any quick link.
    route = (("more", ("LEFT", "DOWN") + ("LEFT",) * 4 + ("RIGHT",) * 4),
             ("browser", ("RIGHT", "DOWN")), ("check", ("DOWN",)))
    for action, directions in route:
        if action != "more":
            # Wait for the drawer/route transition before sending direction keys.
            for attempt in range(4):
                xml = hierarchy(device)
                try:
                    control_point(xml, "tv", action)
                    break
                except ValueError:
                    if attempt == 3:
                        describe_controls(xml, "tv")
                        raise
        for direction in directions:
            device("shell", "input", "keyevent", "KEYCODE_DPAD_" + direction)
        xml = hierarchy(device)
        try:
            require_tv_focus(xml, action)
            if action == "check":
                require_idle(xml, "tv")
        except ValueError:
            describe_controls(xml, "tv")
            raise
        image = device("exec-out", "screencap", "-p", binary=True)
        verify_screen(image, "tv")
        (output / f"tv-dpad-{action}.png").write_bytes(image)
        print(f"TV D-pad: {directions} -> focus {action}, CENTER", flush=True)
        device("shell", "input", "keyevent", "KEYCODE_DPAD_CENTER")


def require_idle(xml, edition):
    text = " ".join(s for v in app_views(xml, edition) for s in labels(v, edition))
    if "仅检查内置静音样例和离线清单" not in text or "自检通过：" in text:
        raise ValueError("Expected fresh idle local media check")


def touch_media(device, edition):
    for action in ("more", "browser", "check"):
        print(f"{edition}: looking for {action}", flush=True)
        for attempt in range(5):
            xml = hierarchy(device)
            try:
                x, y = control_point(xml, edition, action)
                break
            except ValueError:
                if attempt == 4:
                    describe_controls(xml, edition)
                    raise
                if action == "check" and edition == "mobile" and attempt == 1:
                    # Move the phone-only offline permission notice above the viewport.
                    device("shell", "input", "swipe", "870", "1420", "870", "810", "460")
        if action == "check":
            require_idle(xml, edition)
        device("shell", "input", "tap", str(x), str(y))


def verify_probe_defaults(data):
    if (not isinstance(data, dict) or data.get("platform") != "android" or data.get("ok") is not True
            or any(data.get(key) is not False for key in ("configured", "parseBridgeConfigured", "available"))
            or data.get("base") != ""):
        raise ValueError("Unexpected external probe or bridge settings on a clean Android install")


def exercise_media(device, edition, port, output, provider, *, remote=False):
    verify_probe_defaults(local_json(port, "/api/browser/status"))
    before = local_json(port, "/api/parsecheck")
    if before.get("running") is not False or before.get("results") != {}:
        raise ValueError("Expected idle parse checks")
    if remote:
        if edition != "tv":
            raise ValueError("D-pad check requires TV edition")
        tv_media_keys(device, output)
    else:
        touch_media(device, edition)
    deadline = time.monotonic() + 25
    while True:
        try:
            xml = hierarchy(device)
            elapsed = verify_media_result(xml, edition, provider)
            break
        except ValueError:
            if time.monotonic() >= deadline:
                describe_controls(xml, edition)
                raise
            time.sleep(0.5)
    image = device("exec-out", "screencap", "-p", binary=True)
    verify_screen(image, edition)
    label = "tv-dpad" if remote else edition
    (output / f"{label}-media.png").write_bytes(image)
    if local_json(port, "/api/state").get("sites") != [] or local_json(port, "/api/parsecheck") != before:
        raise ValueError("Source list or parse check changed during offline diagnostic")
    verify_probe_defaults(local_json(port, "/api/browser/status"))
    print(f"PASS: {label} packaged bridge, WebView {provider}, {elapsed} ms, offline HLS/DASH and negative controls, "
          "no configured external services or source/scan changes", flush=True)


def verify_screen(image, edition):
    if len(image) < 24 or not image.startswith(b"\x89PNG\r\n\x1a\n") or image[12:16] != b"IHDR":
        raise ValueError("Expected a PNG screenshot")
    width, height = struct.unpack(">II", image[16:24])
    expected = {"mobile": (1080, 1920), "tv": (1920, 1080)}
    if (width, height) != expected[edition]:
        raise ValueError(f"Wrong {edition} display: {width}x{height}, expected {expected[edition]}")
    return f"{width}x{height}"


def orient_tv(device):
    # API 30 images differ in command naming. Never infer orientation from settings alone.
    for command in ("set-user-rotation", "user-rotation"):
        try:
            device("shell", "wm", command, "lock", "1")
        except subprocess.CalledProcessError:
            continue
        for _ in range(6):
            try:
                verify_screen(device("exec-out", "screencap", "-p", binary=True), "tv")
                return
            except ValueError:
                time.sleep(0.5)
    # Some phone profiles ignore rotation locks. Tilt only the disposable virtual device.
    device("shell", "settings", "put", "system", "accelerometer_rotation", "1")
    device("emu", "sensor", "set", "acceleration", "9.77622:0.812348:0.503848")
    # The dashboard loop still requires a real landscape screenshot.


def products(root):
    # Only the two exact, checksum-verified x86_64 splits, never user-provided paths.
    sums = (root / "SHA256SUMS").read_text(encoding="ascii").splitlines()
    found = {}
    for edition in PACKAGES:
        for variant in ("release", "debug"):
            name = f"{edition}/{variant}/app-{edition}-x86_64-{variant}.apk"
            apk = root / name
            if not apk.is_file():
                continue
            with apk.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if edition in found or sums.count(f"{digest}  {name}") != 1:
                raise ValueError(f"Ambiguous or unverified {edition} split")
            found[edition] = apk
    if found.keys() != PACKAGES.keys() or len({p.parent.name for p in found.values()}) != 1:
        raise ValueError("Need matching mobile and TV x86_64 splits")
    return found


def local_json(port, path):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError(f"No JSON at {path}")
        return json.loads(response.read(1024 * 1024))
    finally:
        connection.close()


def main():
    if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.environ.get("RUNNER_OS") != "Linux" or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"):
        sys.exit("Requires a manually dispatched disposable GitHub-hosted Linux runner")
    adb = str(Path(os.environ["ANDROID_HOME"]) / "platform-tools/adb")
    def device(*args, binary=False):
        raw = subprocess.check_output([adb, "-s", SERIAL, *args], timeout=45)
        return raw if binary else raw.decode("utf-8", errors="replace").strip()

    def require_fixture():
        if (device("emu", "avd", "name").splitlines()[0] != "offline-fixture"
                or device("shell", "getprop", "ro.kernel.qemu") != "1"
                or device("shell", "getprop", "ro.build.version.sdk") != "30"
                or device("shell", "getprop", "ro.product.cpu.abi") != "x86_64"
                or device("shell", "settings", "get", "global", "airplane_mode_on") != "1"):
            sys.exit("Refusing to operate outside the isolated API 30 fixture")

    require_fixture()
    update = device("shell", "dumpsys", "webviewupdate")
    match = re.search(r"Current WebView package .*?: \([^,]+, ([0-9.]+)\)", update)
    if not match:
        raise RuntimeError("Cannot determine active WebView provider")
    provider = match[1]
    apks = products(Path("verified-apks"))
    output = Path("app-smoke")
    output.mkdir(exist_ok=True)
    device("shell", "wm", "dismiss-keyguard")
    for edition in ("mobile", "tv"):
        require_fixture()
        package = PACKAGES[edition]
        if device("shell", "pm", "list", "packages", package):
            sys.exit("Expected clean emulator with no TVBox installation")
        if edition == "tv":
            device("shell", "wm", "density", "240")
            device("shell", "settings", "put", "system", "accelerometer_rotation", "0")
        print(f"Installing verified {edition} split on empty AVD", flush=True)
        if "Success" not in device("install", str(apks[edition])):
            raise RuntimeError(f"Unable to install {edition} APK")
        port = int(device("forward", "tcp:0", "tcp:18090"))
        try:
            phases = ("cold", "restart", "dpad") if edition == "tv" else ("cold", "restart")
            for phase in phases:
                require_fixture()
                start = device("shell", "am", "start", "-W", "-n", f"{package}/{BASE}.MainActivity")
                if "Status: ok" not in start:
                    raise RuntimeError(f"Activity launch failed: {edition}")
                if edition == "tv":
                    orient_tv(device)
                deadline = time.monotonic() + 70
                try:
                    while True:
                        try:
                            verify_runtime(local_json(port, "/api/runtime"), edition)
                            if local_json(port, "/api/state").get("sites") != []:
                                raise RuntimeError("Expected an empty source list")
                            verify_dashboard(hierarchy(device), edition)
                            image = device("exec-out", "screencap", "-p", binary=True)
                            size = verify_screen(image, edition)
                            break
                        except (OSError, http.client.HTTPException, ValueError, subprocess.CalledProcessError):
                            if time.monotonic() >= deadline:
                                raise
                            time.sleep(1)
                except Exception:
                    # Keep a failure screenshot from the same empty emulator for diagnosis.
                    (output / f"{edition}-{phase}-failed.png").write_bytes(
                        device("exec-out", "screencap", "-p", binary=True))
                    raise
                (output / f"{edition}-{phase}.png").write_bytes(image)
                print(f"PASS: {edition} {phase} {size} x86_64 runtime, empty sources and WebView dashboard", flush=True)
                remote = phase == "dpad"
                if remote or phase == "restart":
                    require_fixture()
                    try:
                        exercise_media(device, edition, port, output, provider, remote=remote)
                    except Exception:
                        (output / f"{edition}-{phase}-media-failed.png").write_bytes(
                            device("exec-out", "screencap", "-p", binary=True))
                        raise
                device("shell", "am", "force-stop", package)
        finally:
            device("forward", "--remove", f"tcp:{port}")
        if "Success" not in device("uninstall", package):
            raise RuntimeError(f"Unable to clean up {edition}")


if __name__ == "__main__":
    main()

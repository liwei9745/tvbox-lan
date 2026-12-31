"""Smoke-test just-built Android packages on the job-owned disposable API 30 AVD."""
import hashlib
import http.client
import json
import os
from pathlib import Path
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


def verify_dashboard(xml, edition):
    try:
        tree = ET.fromstring(xml)
    except (ET.ParseError, TypeError) as exc:
        raise ValueError("Invalid UI hierarchy") from exc
    for view in tree.iter("node"):
        if (edition not in PACKAGES or view.get("package") != PACKAGES[edition]
                or view.get("class") != "android.webkit.WebView"):
            continue
        text = " ".join(n.get(k, "") for n in view.iter("node") for k in ("content-desc", "text"))
        if "源总数" in text and "快速开始" in text:
            return
    raise ValueError("Expected dashboard content in the foreground app WebView")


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
            for phase in ("cold", "restart"):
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
                            dump = device("exec-out", "uiautomator", "dump", "/dev/tty")
                            xml, end, _ = dump.partition("</hierarchy>")
                            verify_dashboard(xml + end, edition)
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
                device("shell", "am", "force-stop", package)
        finally:
            device("forward", "--remove", f"tcp:{port}")
        if "Success" not in device("uninstall", package):
            raise RuntimeError(f"Unable to clean up {edition}")


if __name__ == "__main__":
    main()

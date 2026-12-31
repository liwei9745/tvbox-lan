"""Exercise the exact, locally built standalone ZIP before uploading it."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import zipfile

from verify_bundled_probe import verify


TARGETS = {
    "windows-x64": ("windows", "x86_64", "Start-TVBox-LAN.bat"),
    "linux-x64": ("linux", "x86_64", "start-tvbox-lan.sh"),
    "macos-arm64": ("darwin", "arm64", "Start-TVBox-LAN.command"),
}


def verify_archive(archive, target):
    system, cpu, launcher = TARGETS[target]
    machine = platform.machine().lower()
    machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    if (platform.system().lower(), machine) != (system, cpu):
        raise RuntimeError(f"Runner does not match target {target}")
    if archive.name != f"tvbox-lan-server-{target}.zip":
        raise RuntimeError("Unexpected standalone archive name")
    # Only called on the build output of this checkout, never on user uploads.
    with tempfile.TemporaryDirectory(prefix="standalone extracted ") as work:
        if system == "windows":
            with zipfile.ZipFile(archive) as package:
                package.extractall(work)
        else:
            # Python zipfile does not preserve Unix executable bits.
            subprocess.run(["unzip", "-q", str(archive.resolve()), "-d", work], check=True)
        server = Path(work) / "tvbox-lan-server"
        entry = server / launcher
        if not entry.is_file() or (system != "windows" and not os.access(entry, os.X_OK)):
            raise RuntimeError(f"Missing or unusable launcher: {launcher}")
        verify(server)
    with archive.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    summary = f"Standalone ZIP verified: {archive.name} ({archive.stat().st_size} bytes), SHA-256: {digest}"
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            print(summary, file=stream)
    return digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("target", choices=TARGETS)
    args = parser.parse_args()
    verify_archive(args.archive, args.target)

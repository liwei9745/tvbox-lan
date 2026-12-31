"""Verify the signed APK matrix and write an artifact-relative SHA256SUMS."""
import argparse
import hashlib
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


PACKAGE = "com.liwei9745.tvboxlan"
EDITION_IDS = {"tv": PACKAGE, "mobile": PACKAGE + ".mobile"}
ANDROID = "{http://schemas.android.com/apk/res/android}"
ABIS = frozenset({"armeabi-v7a", "arm64-v8a", "x86_64"})
ROOT = Path(__file__).resolve().parents[1]
WEBVIEW_ASSETS = {
    "assets/diagnostics/probe.html": ROOT / "apps/tvbox-lan-android/app/src/main/assets/diagnostics/probe.html",
    **{f"assets/tvbox/admin/{name}": ROOT / "admin" / name for name in (
        "app.html", "assets/pages/browser.js", "assets/pages/stage.js", "assets/media-check.js",
    )},
}
ASSETS = {
    *WEBVIEW_ASSETS,
    "assets/tvbox/admin/assets/lan-capability.js",
    "assets/tvbox/admin/lan_capability.py",
    "assets/tvbox/admin/admin.py",
    "assets/tvbox/admin/assets/presets/4k-av-jz.json",
    "assets/tvbox/admin/assets/presets/4kav-jz.py",
    "assets/tvbox/player/player.py",
    "assets/chaquopy/app.imy",
    "assets/tvbox/tools/jsdev/worker.mjs",
}


def apk_matrix(build_type):
    return {
        Path(edition, build_type, f"app-{edition}-{split}-{build_type}.apk"): (
            app_id, ABIS if split == "universal" else {split}
        )
        for edition, app_id in EDITION_IDS.items()
        for split in ABIS | {"universal"}
    }


def run_tool(*args):
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise ValueError(f"{Path(args[0]).name} failed: {result.stdout}{result.stderr}".strip())
    return result.stdout


def check_signature(apk, apksigner, expected_signer):
    details = run_tool(apksigner, "verify", "--verbose", "--print-certs", str(apk))
    signers = re.findall(r"^Signer #[0-9]+ certificate SHA-256 digest: ([0-9a-fA-F]{64})$",
                         details, re.MULTILINE)
    if [signer.lower() for signer in signers] != [expected_signer]:
        raise ValueError(f"unexpected signer SHA-256: {signers}; expected {expected_signer}")


def check_manifest(xml, app_id, build_type, mode, commit):
    root = ET.fromstring(xml)
    if root.tag != "manifest" or root.get("package") != app_id:
        raise ValueError(f"unexpected application ID {root.get('package')!r}; expected {app_id}")
    applications = root.findall("application")
    if len(applications) != 1:
        raise ValueError("expected exactly one manifest application element")
    application = applications[0]
    debuggable = application.get(ANDROID + "debuggable", "false")
    expected_debuggable = "true" if build_type == "debug" else "false"
    if debuggable != expected_debuggable:
        raise ValueError(f"unexpected android:debuggable={debuggable!r} for {build_type}")
    for key, expected in (("JSDEV_MODE", mode), ("SOURCE_COMMIT", f"git:{commit}")):
        matches = [element.get(ANDROID + "value") for element in application.findall("meta-data")
                   if element.get(ANDROID + "name") == f"{PACKAGE}.{key}"]
        if matches != [expected]:
            raise ValueError(f"unexpected {key}: {matches}; expected {expected!r}")


def check_entries(apk, expected_abis):
    with zipfile.ZipFile(apk) as archive:
        files = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
        names = set(files)
        if len(files) != len(names):
            raise ValueError("duplicate APK ZIP entries")
        missing = ASSETS - names
        if missing:
            raise ValueError(f"missing assets: {sorted(missing)}")
        # A previous build can contain all expected filenames but the wrong bridge UI.
        for name, source in WEBVIEW_ASSETS.items():
            expected = source.read_bytes()
            if not expected or archive.getinfo(name).file_size != len(expected) or archive.read(name) != expected:
                raise ValueError(f"stale WebView asset: {name}")
    actual_abis = {name.split("/")[1] for name in names
                   if name.startswith("lib/") and name.count("/") >= 2}
    if actual_abis != expected_abis:
        raise ValueError(f"unexpected ABI set: {sorted(actual_abis)}; expected {sorted(expected_abis)}")
    for abi in sorted(expected_abis):
        for lib in ("libnode.so", "libpython3.11.so"):
            if f"lib/{abi}/{lib}" not in names:
                raise ValueError(f"missing {lib} for {abi}")


def verify_apks(apk_root, build_type, mode, commit, expected_signer, apksigner, apkanalyzer):
    sums = apk_root / "SHA256SUMS"
    sums.unlink(missing_ok=True)
    matrix = apk_matrix(build_type)
    found = {path.relative_to(apk_root) for path in apk_root.rglob("*.apk") if path.is_file()}
    if found != matrix.keys():
        missing = sorted(path.as_posix() for path in matrix.keys() - found)
        unexpected = sorted(path.as_posix() for path in found - matrix.keys())
        raise ValueError(f"expected 8 flavored ABI APKs; missing: {missing}; unexpected: {unexpected}")
    checksums = []
    for relative, (app_id, abis) in sorted(matrix.items()):
        apk = apk_root / relative
        try:
            check_signature(apk, apksigner, expected_signer)
            check_manifest(run_tool(apkanalyzer, "manifest", "print", str(apk)),
                           app_id, build_type, mode, commit)
            check_entries(apk, abis)
            with apk.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
        except (OSError, ValueError, ET.ParseError, zipfile.BadZipFile) as exc:
            raise ValueError(f"{relative.as_posix()}: {exc}") from exc
        checksums.append(f"{digest}  {relative.as_posix()}\n")
        print(f"APK verified: {relative.as_posix()} ({app_id}, {build_type}, {mode}, {commit}, {sorted(abis)})")
    sums.write_text("".join(checksums), encoding="ascii", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk_root", type=Path)
    parser.add_argument("--build-type", choices=("debug", "release"), required=True)
    parser.add_argument("--mode", choices=("eager", "on-demand"), required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--signer-sha256", required=True)
    parser.add_argument("--apksigner", required=True)
    parser.add_argument("--apkanalyzer", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        parser.error("--commit must be a full lowercase Git SHA")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", args.signer_sha256):
        parser.error("--signer-sha256 must be a 64-digit hex certificate digest")
    try:
        verify_apks(args.apk_root, args.build_type, args.mode, args.commit,
                    args.signer_sha256.lower(), args.apksigner, args.apkanalyzer)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"APK verification failed: {exc}\n")


if __name__ == "__main__":
    main()

"""Check standalone artifact directories and SHA-256 receipts without unpacking ZIPs."""
import argparse
import hashlib
from pathlib import Path
import stat


TARGETS = {
    "windows": "windows-x64",
    "linux": "linux-x64",
    "macos": "macos-arm64",
}


def check_entries(directory: Path, expected: set[str]) -> None:
    info = directory.lstat()
    # Reject directory links, including junctions on Windows.
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_reparse_tag", 0):
        raise ValueError(f"Expected a non-link directory: {directory}")
    actual = {entry.name for entry in directory.iterdir()}
    if actual != expected:
        raise ValueError(
            f"Unexpected contents in {directory}: missing {sorted(expected - actual)}, "
            f"extra {sorted(actual - expected)}"
        )


def verify_artifact(directory: Path) -> None:
    archive = directory / f"{directory.name}.zip"
    receipt = directory / f"{archive.name}.sha256"
    check_entries(directory, {archive.name, receipt.name})
    for path in (archive, receipt):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_reparse_tag", 0) or not info.st_size:
            raise ValueError(f"Expected a nonempty regular file, not a link: {path}")

    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    # Compare the entire canonical line, including the exact basename and LF.
    expected = f"{digest}  {archive.name}\n".encode("ascii")
    with receipt.open("rb") as stream:
        if stream.read(len(expected) + 1) != expected:
            raise ValueError(f"SHA-256 mismatch or invalid checksum format: {receipt}")
    print(f"Verified {archive.name} SHA-256: {digest}")


def verify_set(root: Path, target: str) -> None:
    platforms = TARGETS.values() if target == "all" else [TARGETS[target]]
    names = [f"tvbox-lan-server-{platform}" for platform in platforms]
    check_entries(root, set(names))
    for name in names:
        verify_artifact(root / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--target", choices=("all", *TARGETS), required=True)
    args = parser.parse_args()
    try:
        verify_set(args.dist, args.target)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Standalone verification failed: {error}\n")

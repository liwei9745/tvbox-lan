"""Host-only synthetic fixture sanity check. No input file, URL or device."""
import hashlib
import json
import subprocess
from decimal import Decimal


def run(args, data=b""):
    return subprocess.run(args, input=data, capture_output=True, timeout=15)


def fixture():
    video = run([
        "ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
        "testsrc2=size=160x90:rate=10:duration=4", "-an", "-c:v", "libx264",
        "-profile:v", "baseline", "-threads", "1", "-g", "10", "-pix_fmt", "yuv420p",
        "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", "pipe:1",
    ])
    video.check_returncode()
    if not 0 < len(video.stdout) <= 256 * 1024:
        raise ValueError("fixture size outside budget")
    return video.stdout


def decode(data):
    result = run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "pipe", "-f", "mov",
        "-show_entries", "stream=codec_name,pix_fmt,width,height,profile:frame=best_effort_timestamp_time",
        "-of", "json", "pipe:0",
    ], data)
    if result.returncode or result.stderr:
        return []
    info = json.loads(result.stdout)
    stream, = info["streams"]
    if (stream["codec_name"] != "h264" or "Baseline" not in stream["profile"]
            or stream["pix_fmt"] != "yuv420p" or (stream["width"], stream["height"]) != (160, 90)):
        raise ValueError("unexpected track")
    return [Decimal(frame["best_effort_timestamp_time"]) * 1000 for frame in info["frames"]]


if __name__ == "__main__":
    clip = fixture()
    print("host only: bytes", len(clip), "sha256", hashlib.sha256(clip).hexdigest())
    # Remove complete trailing fragments, not half a compressed sample.
    offsets = []
    pos = 0
    while pos < len(clip):
        size = int.from_bytes(clip[pos:pos + 4], "big")
        if not 8 <= size <= len(clip) - pos:
            raise ValueError("unexpected MP4 box size")
        if clip[pos + 4:pos + 8] == b"moof":
            offsets.append(pos)
        pos += size
    if len(offsets) != 4:
        raise ValueError("unexpected fragment count")
    for name, data, count in [("full", clip, 40), ("half", clip[:offsets[2]], 20),
                              ("fake", b"<html>not video</html>", 0)]:
        pts = decode(data)
        if pts != list(range(0, count * 100, 100)):
            raise ValueError(f"{name}: unexpected decoded timestamps ({len(pts)} frames)")
        print(name, "frames", len(pts), "last_pts_ms", int(pts[-1]) if pts else "none")

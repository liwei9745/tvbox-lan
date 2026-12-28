"""P0-2 media-probe pure metrics + error classification tests (no real ffprobe)."""
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_probe():
    spec = importlib.util.spec_from_file_location("media_probe_service", ROOT / "tools" / "media-probe.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SAMPLE = {
    "streams": [
        {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080,
         "avg_frame_rate": "30000/1001", "r_frame_rate": "30/1", "bit_rate": "5000000"},
        {"codec_type": "audio", "codec_name": "aac", "bit_rate": "128000"},
    ],
    "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "12.5", "bit_rate": "6000000"},
}


class MediaProbeServiceTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_probe()

    def test_extract_metrics_full(self):
        m = self.mod.extract_metrics(json.dumps(SAMPLE))
        self.assertTrue(m["ok"])
        self.assertEqual(m["video"], "h264")
        self.assertEqual(m["audio"], "aac")
        self.assertEqual(m["width"], 1920)
        self.assertEqual(m["height"], 1080)
        self.assertEqual(m["fps"], 29.97)
        self.assertEqual(m["bit_rate"], 6000000)
        self.assertEqual(m["video_bit_rate"], 5000000)
        self.assertEqual(m["duration"], "12.5")
        self.assertEqual(m["streams"], 2)

    def test_extract_metrics_audio_only_and_empty(self):
        audio = self.mod.extract_metrics(json.dumps({"streams": [{"codec_type": "audio", "codec_name": "aac"}]}))
        self.assertTrue(audio["ok"])
        self.assertEqual(audio["video"], "")
        self.assertEqual(audio["width"], 0)
        self.assertFalse(self.mod.extract_metrics("").get("ok"))
        self.assertFalse(self.mod.extract_metrics("not json").get("ok"))

    def test_classify_error_codes(self):
        cases = [
            ("http://x: Server returned 403 Forbidden (access denied)", "HTTP_FORBIDDEN"),
            ("Server returned 404 Not Found", "HTTP_NOT_FOUND"),
            ("Server returned 401 Unauthorized (authorization failed)", "HTTP_UNAUTHORIZED"),
            ("Server returned 500 Internal Server Error", "HTTP_5XX"),
            ("Server returned 418 I am a teapot", "HTTP_4XX"),
            ("Invalid data found when processing input", "FFMPEG_INVALID_DATA"),
            ("Output file does not contain any stream", "NO_STREAMS"),
            ("Connection refused", "NETWORK"),
            ("Name or service not known", "NETWORK"),
            ("something odd", "FFMPEG_UNDEFINED"),
        ]
        for text, code in cases:
            self.assertEqual(self.mod.classify_error(text), code, text)
        self.assertEqual(self.mod.classify_error("", subprocess.TimeoutExpired(["ffprobe"], 1)), "FFMPEG_TIMEOUT")
        self.assertEqual(self.mod.classify_error("", FileNotFoundError("ffprobe")), "FFPROBE_NOT_FOUND")

    def test_probe_success_adds_elapsed_and_ok_code(self):
        done = subprocess.CompletedProcess(["ffprobe"], 0, json.dumps(SAMPLE).encode(), b"")
        with patch.object(self.mod.subprocess, "run", return_value=done) as run:
            out = self.mod.probe("https://example.com/v.mp4", headers={"Referer": "https://example.com/"})
        self.assertTrue(out["ok"])
        self.assertEqual(out["error_code"], "OK")
        self.assertEqual(out["error"], "")
        self.assertGreaterEqual(out["elapsed_ms"], 0)
        self.assertEqual(out["video"], "h264")
        cmd = run.call_args.args[0]
        self.assertIn("-headers", cmd)
        self.assertIn("Referer", "".join(cmd))

    def test_probe_invalid_data(self):
        done = subprocess.CompletedProcess(["ffprobe"], 1, b"", b"Invalid data found when processing input\n")
        with patch.object(self.mod.subprocess, "run", return_value=done):
            out = self.mod.probe("https://example.com/v.mp4")
        self.assertFalse(out["ok"])
        self.assertEqual(out["error_code"], "FFMPEG_INVALID_DATA")
        self.assertIn("Invalid data", out["error"])

    def test_probe_no_streams_without_stderr(self):
        done = subprocess.CompletedProcess(["ffprobe"], 0, b"{}", b"")
        with patch.object(self.mod.subprocess, "run", return_value=done):
            out = self.mod.probe("https://example.com/v.mp4")
        self.assertFalse(out["ok"])
        self.assertEqual(out["error_code"], "NO_STREAMS")

    def test_probe_redacts_urls_from_error(self):
        done = subprocess.CompletedProcess(["ffprobe"], 1, b"",
            b"https://cdn.example.com/v.m3u8?token=secret: Invalid data found when processing input\n")
        with patch.object(self.mod.subprocess, "run", return_value=done):
            out = self.mod.probe("https://cdn.example.com/v.m3u8?token=secret")
        self.assertEqual(out["error_code"], "FFMPEG_INVALID_DATA")
        self.assertNotIn("token", out["error"])
        self.assertNotIn("cdn.example.com", out["error"])
        self.assertIn("[url]", out["error"])
        self.assertIn("Invalid data", out["error"])

    def test_probe_timeout_and_missing_binary(self):
        with patch.object(self.mod.subprocess, "run", side_effect=subprocess.TimeoutExpired(["ffprobe"], 1)):
            out = self.mod.probe("https://example.com/v.mp4", timeout=1)
        self.assertEqual(out["error_code"], "FFMPEG_TIMEOUT")
        self.assertFalse(out["ok"])
        with patch.object(self.mod.subprocess, "run", side_effect=FileNotFoundError("ffprobe")):
            out = self.mod.probe("https://example.com/v.mp4")
        self.assertEqual(out["error_code"], "FFPROBE_NOT_FOUND")
        self.assertFalse(out["ok"])


if __name__ == "__main__":
    unittest.main()

"""Observe Android defaults offline; records behavior, not a desired regression contract."""
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin

PAGE = "https://fixture.invalid/watch?id=synthetic"


def replies():
    return [
        {"ok": True, "list": [{"vod_id": "one"}]},
        {"ok": True, "vod": {"lines": [{"name": "test", "episodes": [{"url": "one"}]}]}},
        {"url": PAGE},
    ]


def observe(tv):
    calls = []

    def intercept(req, **options):
        url = urlsplit(req.full_url)
        calls.append((req.get_method(), url.hostname, url.port, url.path,
                      parse_qs(url.query).get("url") == [PAGE], options.get("timeout")))
        raise OSError("offline fixture")

    env = dict(TVBOX_INPROC="1", TVBOX_ANDROID_TV=str(int(tv)), TVBOX_ANDROID_ABI="armeabi-v7a")
    with tempfile.TemporaryDirectory() as work, patch.dict(os.environ, env):
        for key in ("PARSE_BRIDGE", "BROWSER_PROBE", "BROWSER_PROBE_TOKEN", "TVBOX_STANDALONE"):
            os.environ.pop(key, None)
        m = load_admin(work)
        m.urlopen = intercept
        m.load_cfg = lambda: {"sites": [{"key": "sample", "api": "./fake.py"}]}
        m._parsecheck_support_reason = lambda site: ""  # isolate the checks after eligibility
        edition = m.update_runtime()["androidEdition"]
        assert edition == ("tv" if tv else "mobile")
        m.browser_probe_status()
        print(edition, "status checks:", calls)
        calls.clear()
        with patch.object(m, "_pj", side_effect=replies()):
            row = m._parsecheck_one("sample")
        print("parse checks:", calls, row["status"], m._parsecheck_evidence(row))
        m.PARSECHECK["results"] = {"sample": row}
        with patch.object(m, "atomic_write") as capture:
            m.save_parsecheck()
            saved = json.loads(capture.call_args.args[1])["results"]["sample"]
            print("snapshot keeps original page:", saved.get("play_url") == PAGE)
        calls.clear()
        m.PARSE_BRIDGE = m.BROWSER_PROBE = ""
        with patch.object(m, "_pj", side_effect=replies()):
            row = m._parsecheck_one("sample")
        print("empty endpoints:", calls, "invalid URL error:", "unknown url type" in row["error"])
        m.BROWSER_PROBE = "https://fixture.invalid"
        for engine, pw in (("webview", False), ("chromium", True)):
            health = dict(service="tvbox-browser-probe", ok=True, browser=engine, playwright=pw)
            m.urlopen = lambda *a, **kw: io.BytesIO(json.dumps(health).encode())
            print("simulated health:", engine, m.browser_probe_status()["available"])


if __name__ == "__main__":
    with patch.object(socket.socket, "connect", side_effect=AssertionError("no network")) as dial, \
            patch.object(socket, "getaddrinfo", side_effect=AssertionError("no DNS")) as dns:
        observe(False)
        observe(True)
        dial.assert_not_called()
        dns.assert_not_called()
        print("No socket connect or DNS calls.")

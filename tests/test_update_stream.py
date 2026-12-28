"""Exercise real HTTP/1.1 framing against memory-only upstream files."""
import hashlib
import http.client
import io
import json
import threading
import unittest
from unittest.mock import patch
from test_runtime_checks import a

ASSET = "TVBox-LAN-1.2.3-android.apk"
PAYLOAD = b"PK\x03\x04" + bytes(range(256)) * 520
SHA = hashlib.sha256(PAYLOAD).hexdigest()


class Reply(io.BytesIO):
    def __init__(self, data=PAYLOAD, status=200, headers=None):
        super().__init__(data)
        self.status = status
        self.headers = headers or {}


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.release = {"ok": True, "asset": ASSET, "assetSize": len(PAYLOAD), "assetSha256": SHA,
                        "sources": [{"ok": True, "id": "direct", "url": "https://fixture.invalid/package"}]}
        self.server = a.ThreadingHTTPServer(("127.0.0.1", 0), a.Handler)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)
        self.conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        self.addCleanup(self.conn.close)

    def download(self, reply, name=ASSET):
        with patch.object(a, "gh_update_check", return_value=self.release), patch.object(a, "urlopen", return_value=reply), patch.object(a.Handler, "authed", return_value=True):
            self.conn.request("GET", "/api/update/download?asset=" + name + "&source=direct")
            return self.conn.getresponse()

    def test_validated_stream_and_headers(self):
        res = self.download(Reply())
        self.assertEqual(res.status, 200)
        self.assertEqual(res.getheader("Content-Disposition"), f'attachment; filename="{ASSET}"')
        self.assertEqual(res.getheader("X-TVBox-Update-SHA256"), SHA)
        self.assertEqual(res.getheader("Content-Length"), str(len(PAYLOAD)))
        self.assertEqual(res.read(), PAYLOAD)

    def test_unframed_upstream_does_not_hang(self):
        self.release.update(assetSize=0, assetSha256="")
        res = self.download(Reply())
        self.assertTrue(res.chunked)
        self.assertEqual(res.read(), PAYLOAD)

    def test_truncated_and_corrupt_transfers_fail(self):
        for data in (PAYLOAD[:-1], PAYLOAD[:-1]+b"x"):
            with self.subTest(length=len(data)):
                res = self.download(Reply(data))
                with self.assertRaises(http.client.IncompleteRead):
                    res.read()
                self.conn.close()

    def test_reject_wrong_version_and_invalid_payload(self):
        res = self.download(Reply(), "TVBox-LAN-1.2.1-android.apk")
        self.assertEqual(res.status, 409)
        res.read()
        for reply in [Reply(b"<html>error"), Reply(status=206), Reply(headers={"Content-Length":"123"})]:
            res = self.download(reply)
            self.assertEqual(res.status, 502)
            res.read()

    def test_release_preference_and_mirror_urls(self):
        doc = {"tag_name":"v1.2.3", "assets":[{"name": ASSET, "size":len(PAYLOAD), "digest":"sha256:"+SHA}]}
        cache = {"latest_ts":0, "latest":None, "probe":{}}
        with patch.object(a, "_UPDATE_CACHE", cache), patch.object(a, "urlopen", return_value=Reply(json.dumps(doc).encode())) as op, patch.object(a, "_up_measure", return_value={"ok":True,"ms":1}):
            result = a.gh_update_check(ASSET)
            op.assert_called_once()
            self.assertEqual(result["assetSha256"], SHA)
            self.assertEqual(result["assetSize"], len(PAYLOAD))
            self.assertIn("https://ghproxy.net/https://github.com/", result["sources"][1]["url"])


if __name__ == "__main__":
    unittest.main()

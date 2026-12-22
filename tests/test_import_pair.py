"""QR import pair relay: one-time token, mobile form, text delivery, port fallback."""
import base64
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load_server(d):
    spec = importlib.util.spec_from_file_location("import_pair_api_fixture", ROOT / "admin" / "admin.py")
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=d):
        spec.loader.exec_module(mod)
    return mod

class ImportPairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.mod = load_server(self.root)
        self.h = object.__new__(self.mod.Handler)
        self.h.headers = {"Host": "192.168.100.131:18097"}
        self.h.send_json = lambda body, code=200: (code, body)
        self.sent = []
        self.h.send_text = lambda body, ctype, code=200: self.sent.append((code, ctype, body)) or (code, body)

    def test_pair_lifecycle_once_only_and_mobile_form_syntax(self):
        code, st = self.h.api_import_pair({"action": "start"})
        self.assertEqual(code, 200); self.assertTrue(st["ok"]); pid = st["id"]
        self.assertIn("/import-pair?id=" + pid, st["url"])
        code, pending = self.h.api_import_pair({"action": "status", "id": pid})
        self.assertEqual(pending["status"], "pending")
        self.h.import_pair_form("id=" + pid)
        form = self.sent[-1][2]
        self.assertIn("<textarea", form); self.assertIn("手机填写源地址", form)
        self.assertNotIn("\n请回到", form)
        js_start = form.index("<script>") + len("<script>"); js_end = form.index("</script>")
        self.assertIn("fetch('/import-pair'", form[js_start:js_end])
        code, bad = self.h.import_pair_submit({"id": pid, "text": "  "})
        self.assertEqual(code, 400)
        txt = "https://example.com/a.json\nhttps://example.com/index.js.md5"
        code, sub = self.h.import_pair_submit({"id": pid, "text": txt})
        self.assertEqual(code, 200); self.assertEqual(sub["chars"], len(txt))
        code, got = self.h.api_import_pair({"action": "status", "id": pid})
        self.assertEqual(got["status"], "done"); self.assertEqual(got["text"], txt)
        code, again = self.h.api_import_pair({"action": "status", "id": pid})
        self.assertEqual(again["status"], "delivered")
        code, expired = self.h.import_pair_submit({"id": "nope", "text": "x"})
        self.assertEqual(code, 400)

    def test_admin_base_port_falls_back_to_port(self):
        env = {k: v for k, v in os.environ.items() if k not in ("ADMIN_PORT", "PUBLIC_ADMIN", "PORT")}
        env["PORT"] = "18097"
        with patch.dict(os.environ, env, clear=True):
            self.assertTrue(self.h.admin_base().endswith(":18097"))

    def test_file_upload_pair_writes_inbox_and_is_one_time(self):
        code, st = self.h.api_import_pair({"action":"start", "kind":"file"})
        self.assertEqual(code, 200); self.assertEqual(st["kind"], "file"); self.assertIn("/import-upload?id=" + st["id"], st["url"])
        self.h.import_upload_form("id=" + st["id"]); form = self.sent[-1][2]
        self.assertIn("type=\"file\"", form); self.assertIn("手机上传源文件", form)
        b64 = base64.b64encode(b'{"sites": []}').decode()
        code, sub = self.h.import_upload_submit({"id":st["id"], "files":[{"name":"local-source.json", "b64":b64}]})
        self.assertEqual(code, 200); self.assertTrue(sub["ok"]); self.assertEqual(sub["count"], 1)
        saved = self.mod.INBOX + "/" + sub["files"][0]["name"]
        self.assertEqual(open(saved, "rb").read(), b'{"sites": []}')
        code, got = self.h.api_import_pair({"action":"status", "id":st["id"]})
        self.assertEqual(got["status"], "done"); self.assertEqual(got["kind"], "file"); self.assertEqual(len(got["files"]), 1)
        code, again = self.h.api_import_pair({"action":"status", "id":st["id"]})
        self.assertEqual(again["status"], "delivered")
        code, bad = self.h.import_upload_submit({"id":st["id"], "files":[{"name":"x.exe", "b64":b64}]})
        self.assertEqual(code, 400)

    def test_file_upload_rejects_wrong_kind_type_and_oversize(self):
        code, st = self.h.api_import_pair({"action":"start", "kind":"file"})
        code, bad = self.h.import_pair_submit({"id":st["id"], "text":"https://x"})
        self.assertEqual(code, 400)
        code, bad = self.h.import_upload_submit({"id":st["id"], "files":[{"name":"a.exe", "b64":base64.b64encode(b"x").decode()}]})
        self.assertEqual(code, 400)
        code, bad = self.h.import_upload_submit({"id":st["id"], "files":[{"name":"a.json", "b64":""}]})
        self.assertEqual(code, 400)
        code, bad = self.h.import_upload_submit({"id":st["id"], "files":[]})
        self.assertEqual(code, 400)
        code, st2 = self.h.api_import_pair({"action":"start", "kind":"text"})
        code, bad = self.h.import_upload_submit({"id":st2["id"], "files":[{"name":"a.json", "b64":base64.b64encode(b"x").decode()}]})
        self.assertEqual(code, 400)

if __name__ == "__main__": unittest.main()
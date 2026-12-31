"""QR import pair relay: one-time token, mobile form, text delivery, port fallback."""
import base64
import hashlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
import zipfile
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
        self.assertNotIn("自动导入", form)
        self.assertNotIn("自动接收并导入", form)
        for text in (form.split("<script>")[0], form.split("<script>")[1]):
            self.assertIn("暂存", text)
            self.assertIn("确认", text)
        b64 = base64.b64encode(b'{"sites": []}').decode()
        code, sub = self.h.import_upload_submit({"id":st["id"], "files":[{"name":"local-source.json", "b64":b64}]})
        self.assertEqual(code, 200); self.assertTrue(sub["ok"]); self.assertEqual(sub["count"], 1)
        saved = self.mod.INBOX + "/" + sub["files"][0]["name"]
        self.assertEqual(Path(saved).read_bytes(), b'{"sites": []}')
        code, got = self.h.api_import_pair({"action":"status", "id":st["id"]})
        self.assertEqual(got["status"], "done"); self.assertEqual(got["kind"], "file"); self.assertEqual(len(got["files"]), 1)
        code, again = self.h.api_import_pair({"action":"status", "id":st["id"]})
        self.assertEqual(again["status"], "delivered")
        code, bad = self.h.import_upload_submit({"id":st["id"], "files":[{"name":"x.exe", "b64":b64}]})
        self.assertEqual(code, 400)

    def upload(self, *names):
        _, pair = self.h.api_import_pair({"action": "start", "kind": "file"})
        files = [{"name": n, "b64": base64.b64encode(b"fixture").decode()} for n in names]
        code, _ = self.h.import_upload_submit({"id": pair["id"], "files": files})
        self.assertEqual(code, 200)
        _, got = self.h.api_import_pair({"action": "status", "id": pair["id"]})
        return [f["name"] for f in got["files"]]

    def inbox(self, body, status="imported"):
        m = self.mod
        with patch.object(self.h, "client_base", return_value="http://local.invalid"), \
                patch.object(m, "load_cfg", return_value={"sites": []}), patch.object(m, "stats", return_value={}), \
                patch.object(m, "save_cfg") as save, patch.object(m, "import_any") as process:
            def simulate(cfg, name, *args, **kwargs):
                if status == "imported":
                    cfg["sites"].append({"name": name})
                return [{"file": name, "status": status}]
            process.side_effect = simulate
            code, answer = self.h.api_import_inbox(body)
        return code, answer, [c.args[1] for c in process.call_args_list], save.call_count

    def test_scan_confirm_only_delivered_batch_once_and_manual_without_only(self):
        box = Path(self.mod.INBOX)
        box.mkdir(parents=True, exist_ok=True)
        other = box / "a.json"
        other.write_bytes(b"unrelated")
        first = self.upload("a.json", "a.json")
        second = self.upload("a.json")
        self.assertEqual(len(set(first + second + [other.name])), 4)
        confirm = {"origin": "手机扫码上传", "only": first}
        code, _, processed, saves = self.inbox(confirm)
        self.assertEqual((code, processed, saves), (200, ["a.json", "a.json"], 1))
        self.assertTrue(all(not (box / name).exists() for name in first))
        self.assertEqual(other.read_bytes(), b"unrelated")
        self.assertTrue((box / second[0]).is_file())
        self.assertEqual(self.inbox(confirm)[0], 409)
        self.assertEqual(self.inbox({"origin": "收件箱"})[2], sorted([other.name] + second))

    def test_empty_invalid_and_cross_batch_lists_do_not_import_or_move_anything(self):
        box = Path(self.mod.INBOX)
        batch = self.upload("a.json", "b.json")
        other = self.upload("a.json")
        before = sorted(box.iterdir())
        scan = {"origin": "手机扫码上传"}
        bad = [None, [], "a.json", {}, [None], [""], ["  "], ["../a.json"], [".hidden.json"],
               [batch[0], batch[0]], [batch[0], {}], [batch[0], "missing.json"]]
        for body in [scan, *({"only": value} for value in bad),
                     *({**scan, "only": value} for value in bad + [batch[:1], batch + other])]:
            with self.subTest(body=body):
                code, _, processed, saves = self.inbox(body)
                self.assertIn(code, (400, 409))
                self.assertEqual((processed, saves), ([], 0))
                self.assertEqual(sorted(box.iterdir()), before)

    def test_changed_or_missing_preview_file_rejects_whole_batch(self):
        box = Path(self.mod.INBOX)
        batch = self.upload("a.json", "b.json")
        confirm = {"origin": "手机扫码上传", "only": batch}
        changed = box / batch[1]
        changed.write_bytes(b"changed")
        for missing in (False, True):
            if missing:
                changed.unlink()
            code, _, processed, saves = self.inbox(confirm)
            self.assertEqual((code, processed, saves), (409, [], 0))
            self.assertTrue((box / batch[0]).is_file())

    def test_invalid_file_is_reported_and_retained_for_manual_recovery(self):
        batch = self.upload("bad.json")
        body = {"origin": "手机扫码上传", "only": batch}
        code, answer, _, saves = self.inbox(body, "invalid")
        self.assertEqual((code, answer["results"][0]["status"], saves), (200, "invalid", 0))
        self.assertTrue((Path(self.mod.INBOX) / batch[0]).is_file())
        self.assertEqual(self.inbox(body)[0], 409)

    def test_preview_must_be_delivered_and_current(self):
        _, start = self.h.api_import_pair({"action": "start", "kind": "file"})
        files = [{"name": "a.json", "b64": base64.b64encode(b"fixture").decode()}]
        _, upload = self.h.import_upload_submit({"id": start["id"], "files": files})
        name = upload["files"][0]["name"]
        body = {"origin": "手机扫码上传", "only": [name]}
        self.assertEqual(self.inbox(body)[0], 409)
        self.h.api_import_pair({"action": "status", "id": start["id"]})
        self.mod.IMPORT_PAIRS[start["id"]]["ts"] -= 901
        self.assertEqual(self.inbox(body)[0], 409)
        self.assertEqual(self.inbox({"only": [name]})[2], [name])

    def test_partial_import_keeps_bad_and_empty_configs_without_claiming_success(self):
        m = self.mod
        cfg = {"sites": [{"key": "unrelated", "api": "./fixture.py"}]}
        _, start = self.h.api_import_pair({"action": "start", "kind": "file"})
        fixtures = [b'{"lives":[{"url":"https://fixture.invalid/stream"}]}', b"bad", b'{"sites":[]}']
        files = [{"name": "same.json", "b64": base64.b64encode(raw).decode()} for raw in fixtures]
        self.h.import_upload_submit({"id": start["id"], "files": files})
        _, got = self.h.api_import_pair({"action": "status", "id": start["id"]})
        names = [item["name"] for item in got["files"]]
        with patch.object(self.h, "client_base", return_value="http://local.invalid"), \
                patch.object(m, "load_cfg", return_value=cfg), patch.object(m, "stats", return_value={}), \
                patch.object(m, "save_cfg") as save, patch.object(m, "fetch_url") as fetch:
            code, answer = self.h.api_import_inbox({"origin": "手机扫码上传", "only": names})
        self.assertEqual(code, 200)
        self.assertEqual([r["status"] for r in answer["results"]], ["imported", "invalid", "invalid"])
        self.assertEqual([f.is_file() for f in (Path(m.INBOX) / n for n in names)], [False, True, True])
        self.assertEqual(save.call_args.args[0]["sites"], [{"key": "unrelated", "api": "./fixture.py"}])
        self.assertEqual(len(save.call_args.args[0]["lives"]), 1)
        save.assert_called_once()
        fetch.assert_not_called()

    def parse_batch(self, cfg, *documents, phone=True, replies=None):
        """Use real upload, preview and parsers; keep all writes in the temporary inbox."""
        m = self.mod
        _, start = self.h.api_import_pair({"action": "start", "kind": "file"})
        files = []
        for doc in documents:
            archive = isinstance(doc, bytes)
            raw = doc if archive else json.dumps(doc).encode()
            files.append({"name": "fixture.zip" if archive else "fixture.json",
                          "b64": base64.b64encode(raw).decode()})
        code, _ = self.h.import_upload_submit({"id": start["id"], "files": files})
        self.assertEqual(code, 200)
        _, got = self.h.api_import_pair({"action": "status", "id": start["id"]})
        names = [item["name"] for item in got["files"]]
        body = {"origin": "手机扫码上传", "only": names} if phone else {"origin": "收件箱"}
        with patch.object(self.h, "client_base", return_value="http://local.invalid"), \
                patch.object(m, "load_cfg", return_value=cfg), patch.object(m, "stats", return_value={}), \
                patch.object(m, "save_cfg") as save, patch.object(m, "fetch_url", side_effect=replies) as fetch:
            code, answer = self.h.api_import_inbox(body)
        self.assertEqual(code, 200)
        self.assertEqual(fetch.call_count, len(replies or []))
        self.assertFalse(list(Path(m.DATA).glob(".phone-import-*")))
        self.assertLessEqual(save.call_count, 1)
        return (answer["results"], save.call_args.args[0] if save.called else None,
                [(Path(m.INBOX) / name).is_file() for name in names])

    def test_scan_rejects_global_dependency_changes_even_for_empty_or_duplicate_files(self):
        old = {"key": "old", "type": 3, "name": "Old", "api": "csp_Old"}
        new = {"type": 3, "name": "New", "api": "csp_New"}
        cfg = {"sites": [old], "spider": "old.jar"}
        before = json.dumps(cfg)
        for doc in ({"spider": "new.jar", "sites": []}, {"spider": "new.jar", "sites": [old]},
                    {"spider": "new.jar", "sites": [new]}, {"sites": [new]}):
            with self.subTest(doc=doc):
                rows, saved, retained = self.parse_batch(cfg, doc)
                self.assertIsNone(saved)
                self.assertEqual(retained, [True])
                self.assertEqual([r["status"] for r in rows], ["invalid"])
                self.assertIn("单独确认", rows[0]["reason"])
                self.assertNotIn(".jar", rows[0]["reason"])
                self.assertEqual(json.dumps(cfg), before)

    def test_scan_matching_or_first_global_dependency_is_allowed_but_not_counted(self):
        old = {"key": "old", "type": 3, "api": "csp_Old"}
        doc = {"spider": "shared.jar", "sites": [{"type": 3, "api": "csp_New"}]}
        for cfg in ({"sites": []}, {"sites": [old], "spider": "shared.jar"}):
            rows, saved, retained = self.parse_batch(cfg, doc)
            self.assertEqual(retained, [False])
            self.assertEqual([r["status"] for r in rows], ["imported"])
            self.assertEqual(saved["spider"], "shared.jar")
            self.assertEqual(saved["sites"][:-1], cfg["sites"])
            self.assertEqual(saved["sites"][-1]["key"], rows[0]["key"])

    def test_scan_single_cms_counts_once_with_key_and_ignores_unused_metadata(self):
        cms = {"type": 1, "api": "https://cms.invalid/api.php"}
        rows, saved, retained = self.parse_batch({"sites": []}, {"sites": [cms], "spider": "unused.jar"})
        self.assertEqual(retained, [False])
        self.assertEqual([r["status"] for r in rows], ["imported"])
        self.assertNotIn("spider", saved)
        self.assertEqual(rows[0]["key"], saved["sites"][0]["key"])
        self.assertEqual(saved["sites"][0]["import_from"], "手机扫码上传")
        for sites, expected in (([], "invalid"), ([cms], "duplicate")):
            rows, again, _ = self.parse_batch(saved, {"spider": "unused.jar", "sites": sites})
            self.assertIsNone(again)
            self.assertEqual([r["status"] for r in rows], [expected])

    def test_scan_live_and_cms_counts_follow_actual_entries_not_json_summaries(self):
        cms = {"type": 1, "api": "https://cms.invalid/api.php"}
        live = {"name": "Channel", "url": "https://live.invalid/live"}
        doc = {"sites": [cms, cms], "lives": [live, live, {"url": "https://live.invalid/two"}]}
        rows, saved, _ = self.parse_batch({"sites": []}, doc)
        self.assertEqual([r["status"] for r in rows], ["imported", "duplicate", "imported", "duplicate", "imported"])
        self.assertEqual([r.get("key") for r in rows[2:]], [None, None, None])
        self.assertEqual(rows[0]["key"], rows[1]["key"])
        self.assertEqual((len(saved["sites"]), len(saved["lives"])), (1, 2))
        rows, again, _ = self.parse_batch(saved, {"lives": [live]})
        self.assertEqual([r["status"] for r in rows], ["duplicate"])
        self.assertIsNone(again)

    def test_scan_mixed_entries_keep_valid_items_but_report_invalid_ones(self):
        cms = {"type": 1, "api": "https://cms.invalid/api.php"}
        doc = {"sites": [cms, {"name": "missing api"}], "lives": [{"url": "bad"}]}
        rows, saved, retained = self.parse_batch({"sites": []}, doc)
        self.assertEqual([r["status"] for r in rows], ["imported", "invalid", "invalid"])
        self.assertEqual(len(saved["sites"]), 1)
        self.assertEqual(retained, [True])

    def test_scan_does_not_install_global_for_a_duplicate_per_site_dependency(self):
        old = {"key": "old", "api": "csp_Old", "type": 3, "spider": "local.jar"}
        doc = {"spider": "new.jar", "sites": [{"api": "csp_Old", "type": 3},
                                              {"api": "https://cms.invalid/api.php", "type": 1}]}
        rows, saved, _ = self.parse_batch({"sites": [old]}, doc)
        self.assertEqual([r["status"] for r in rows], ["duplicate", "imported"])
        self.assertNotIn("spider", saved)
        self.assertEqual(saved["sites"][0], old)

    def test_scan_conflict_discards_whole_archive_not_valid_sibling(self):
        old = {"key": "old", "api": "csp_Old", "type": 3}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("cms.json", json.dumps({"sites": [{"type": 1, "api": "https://skip.invalid/api.php"}]}))
            archive.writestr("conflict.json", json.dumps({"spider": "other.jar"}))
        cfg = {"sites": [old], "spider": "old.jar"}
        cms = {"type": 1, "api": "https://keep.invalid/api.php"}
        rows, saved, retained = self.parse_batch(cfg, buf.getvalue(), {"sites": [cms]})
        self.assertEqual([r["status"] for r in rows], ["invalid", "imported"])
        self.assertEqual(retained, [True, False])
        self.assertEqual(saved["spider"], "old.jar")
        self.assertEqual(saved["sites"][0], old)
        self.assertEqual([s["api"] for s in saved["sites"]], [old["api"], cms["api"]])

    @staticmethod
    def zip_files(*entries):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            for name, raw in entries:
                archive.writestr(name, raw)
        return buf.getvalue()

    def output_fixture(self, label):
        live = b"#EXTM3U\nhttps://live.invalid/" + label.encode()
        script = b"class Spider:\n    def homeContent(self): return {}\n# " + label.encode()
        live_path = Path(self.mod.LIVEDIR, label + "-" + hashlib.sha256(live).hexdigest()[:8] + ".m3u")
        script_path = Path(self.mod.PYDIR, "py_" + hashlib.sha256(script).hexdigest()[:10] + ".py")
        for path in (live_path, script_path):
            path.parent.mkdir(parents=True, exist_ok=True)
        return [(label + ".m3u", live), (label + ".py", script)], {live_path: live, script_path: script}

    def output_snapshot(self):
        return {p: p.read_bytes() for p in Path(self.mod.WWW).rglob("*") if p.is_file()}

    def test_scan_rejected_zip_neither_creates_nor_replaces_outputs(self):
        cfg = {"sites": [{"key": "old", "api": "csp_Old", "type": 3}], "spider": "old.jar"}
        before = json.dumps(cfg)
        fresh, _ = self.output_fixture("fresh")
        existing, paths = self.output_fixture("taken")
        for path in paths:
            path.write_bytes(b"old-content")
        initial = self.output_snapshot()
        archive = self.zip_files(*fresh, *existing, ("conflict.json", b'{"spider":"new.jar"}'))
        with patch.object(self.mod, "audit") as audit:
            rows, saved, retained = self.parse_batch(cfg, archive)
        self.assertEqual([r["status"] for r in rows], ["invalid"])
        self.assertIn("单独确认", rows[0]["reason"])
        self.assertIsNone(saved)
        self.assertEqual(retained, [True])
        self.assertEqual(next(Path(self.mod.INBOX).glob("*.zip")).read_bytes(), archive)
        self.assertEqual(json.dumps(cfg), before)
        self.assertEqual(self.output_snapshot(), initial)
        self.assertFalse(any(c.args[0] in ("import", "replace") for c in audit.call_args_list))

    def test_scan_only_valid_zip_sibling_publishes_and_deduplicates_script(self):
        cfg = {"sites": [{"key": "old", "api": "csp_Old", "type": 3}], "spider": "old.jar"}
        bad, _ = self.output_fixture("rejected")
        good, expected = self.output_fixture("accepted")
        rejected = self.zip_files(*bad, ("conflict.json", b'{"spider":"new.jar"}'))
        accepted = self.zip_files(*good, ("again.py", good[1][1]))
        rows, saved, retained = self.parse_batch(cfg, rejected, accepted)
        self.assertEqual([r["status"] for r in rows], ["invalid", "imported", "imported", "duplicate"])
        self.assertEqual(rows[2]["key"], rows[3]["key"])
        self.assertEqual(retained, [True, False])
        self.assertEqual((len(saved["sites"]), len(saved["lives"])), (2, 1))
        self.assertEqual(self.output_snapshot(), expected)

    def test_scan_nested_json_script_before_conflict_leaves_no_output(self):
        cfg = {"sites": [{"key": "old", "api": "csp_Old", "type": 3}], "spider": "old.jar"}
        entries, _ = self.output_fixture("nested")
        inner = b'{"sites":[{"api":"https://fixture.invalid/local.py"}]}'
        outer = b'{"urls":["https://fixture.invalid/nested.json"]}'
        archive = self.zip_files(("outer.json", outer), ("conflict.json", b'{"spider":"new.jar"}'))
        rows, saved, retained = self.parse_batch(cfg, archive, replies=[inner, entries[1][1]])
        self.assertEqual([r["status"] for r in rows], ["invalid"])
        self.assertIsNone(saved)
        self.assertEqual(retained, [True])
        self.assertEqual(self.output_snapshot(), {})

    def test_scan_output_collision_keeps_previous_bytes_and_no_partial_files(self):
        entries, paths = self.output_fixture("collision")
        script = next(p for p in paths if p.suffix == ".py")
        script.write_bytes(b"keep")
        rows, saved, retained = self.parse_batch({"sites": []}, self.zip_files(*entries))
        self.assertEqual([r["status"] for r in rows], ["invalid"])
        self.assertIsNone(saved)
        self.assertEqual(retained, [True])
        self.assertEqual(self.output_snapshot(), {script: b"keep"})

    def test_scan_write_failure_rolls_back_this_upload_only(self):
        first, expected = self.output_fixture("first")
        failing, _ = self.output_fixture("fail")
        copy_file = self.mod.shutil.copyfileobj

        def fail_after_write(src, dest):
            copy_file(src, dest)
            if dest.name.endswith(".py"):
                raise OSError("fixture write failure")

        with patch.object(self.mod.shutil, "copyfileobj", side_effect=fail_after_write):
            rows, saved, retained = self.parse_batch({"sites": []}, self.zip_files(first[0]), self.zip_files(*failing))
        self.assertEqual([r["status"] for r in rows], ["imported", "invalid"])
        self.assertNotIn("fixture write failure", json.dumps(rows))
        self.assertEqual(retained, [False, True])
        self.assertEqual((len(saved["sites"]), len(saved["lives"])), (0, 1))
        self.assertEqual(self.output_snapshot(), {p: b for p, b in expected.items() if p.suffix == ".m3u"})

    def test_manual_archive_still_imports_live_and_script_files(self):
        entries, expected = self.output_fixture("manual")
        rows, saved, retained = self.parse_batch({"sites": []}, self.zip_files(*entries), phone=False)
        self.assertEqual([r["status"] for r in rows], ["imported", "imported"])
        self.assertEqual((len(saved["sites"]), len(saved["lives"])), (1, 1))
        self.assertEqual(retained, [False])
        self.assertEqual(self.output_snapshot(), expected)

    def test_manual_inbox_keeps_existing_parser_behavior(self):
        cfg = {"sites": [{"key": "old", "type": 3, "api": "csp_Old"}], "spider": "old.jar"}
        rows, saved, retained = self.parse_batch(cfg, {"spider": "new.jar"}, phone=False)
        self.assertEqual(saved["spider"], "new.jar")
        self.assertEqual(retained, [False])
        self.assertTrue(any("配置解析完成" in r.get("reason", "") for r in rows))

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

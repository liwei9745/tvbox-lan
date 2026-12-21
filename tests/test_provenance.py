"""Isolated provenance regressions; never read/write a deployed source library."""
import ast, base64, hashlib, json, os, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse
ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT / "admin/admin.py").read_text(encoding="utf-8-sig"))
NAMES = {"_public_import_url", "_import_source_display", "_record_import_source", "_source_location", "source_kind_of", "_import_origin", "_stamp_imported"}
env = dict(globals())
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES], type_ignores=[]), "helpers", "exec"), env)
handler = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Handler")
methods = [n for n in handler.body if isinstance(n, ast.FunctionDef) and n.name in {"api_import", "api_import_url", "api_import_js"}]
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(name="Harness", bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[])), "handlers", "exec"), env)
class Tests(unittest.TestCase):
    def setUp(self):
        self.cfg = {"sites": [], "lives": []}; self.saved = []
        env.update(LOCK=threading.Lock(), load_cfg=lambda:self.cfg, save_cfg=lambda c,t:self.saved.append(json.loads(json.dumps(c))), stats=lambda c:{}, stage_counts=lambda c:{}, fetch_url=lambda u:b"{}", audit=lambda *a:None)
        self.h = env["Harness"](); self.h.client_base=lambda:"http://test"; self.h.send_json=lambda x,*a:x
        def imp(c, *a, **kw):
            if not c["sites"]:
                c["sites"].append({"key":"one", "api":"./py/one.py"}); status="imported"
            else: status="duplicate"
            return [{"key":"one", "status":status}]
        env["import_any"] = imp
    def test_file_upload_does_not_reference_url(self):
        self.h.api_import({"files":[{"name":"one.py","b64":base64.b64encode(b"pass").decode()}]})
        self.assertEqual(len(self.saved),1)
        self.assertNotIn("import_url", self.cfg["sites"][0])
    def test_url_alias_persist_and_duplicate_membership(self):
        a="https://user:password@example.test/a.json?token=secret"
        self.h.api_import_url({"urls":[a],"sourceName":"4K feed"})
        self.h.api_import_url({"urls":["https://example.test/b.json"]})
        site=self.saved[-1]["sites"][0]
        self.assertEqual(len(site["import_sources"]),2)
        self.assertEqual(site["import_sources"][0]["name"],"4K feed")
        text=json.dumps(site)
        for word in ("password", "secret", "token="): self.assertNotIn(word,text)
        self.assertEqual(site["import_sources"][0]["url"],"https://example.test/a.json")
    def test_js_duplicate_source_metadata_is_saved(self):
        u="https://example.test/spider.js"
        self.cfg["sites"]=[{"key":"js_one", "api":u}]
        env["probe_js"]=lambda u:{"kind":"spider"}
        self.h.api_import_js({"urls":[u],"precheck":False,"sourceName":"JS feed"})
        self.assertEqual(self.saved[-1]["sites"][0]["import_sources"][0]["name"],"JS feed")
    def test_types_independent_of_location(self):
        cases=[("./py/a.py","py","local"),("https://x/a.py","py","remote"),("./js/a.js","js","local"),("csp_Foo","jar","client")]
        for api,typ,loc in cases:
            site={"api":api,"name":"网盘"}
            self.assertEqual(env["source_kind_of"](site),typ)
            self.assertEqual(env["_source_location"](site),loc)
    def test_source_identity_not_display_name(self):
        c={"sites":[{"key":"k"}]}
        for url in ("https://x/a?token=a", "https://x/a?token=b"):
            env["_record_import_source"](c,{"k"},url,"Same alias")
        entries=c["sites"][0]["import_sources"]
        self.assertEqual(len({x["id"] for x in entries}),2)
if __name__ == "__main__": unittest.main()
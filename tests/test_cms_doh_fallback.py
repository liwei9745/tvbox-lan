"""P0-3 cms_probe DoH fallback and evidence tests (no external network)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin  # noqa: E402

API = "http://example.com/api.php"


def _cms_docs():
    return {
        "ac=list": {"list": [{"vod_id": 1, "vod_name": "测试样本标题"}]},
        "ac=detail": {"list": [{"vod_id": 1, "vod_name": "测试样本标题",
                              "vod_play_url": "第1集$http://127.0.0.1:9/video.mp4"}]},
    }


class CmsDohFallbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)
        self.mod.ensure_dirs()
        self.doh_calls = []
        self.ok_media = {"ok": True, "ct": "video/mp4", "via": "head", "error_code": "OK",
                         "probe": {}, "error": ""}

    def _fake_fetch(self, docs=None, fail_search=False):
        docs = docs or _cms_docs()
        def fake(url, timeout=None, **kwargs):
            self.doh_calls.append(url)
            if fail_search and "ac=videolist" in url:
                raise self.mod.doh_pin.DohResolveError("search doh down")
            if "ac=videolist" in url:
                if "zzqx9k2m7v" in url:
                    body = {"list": []}
                else:
                    body = {"list": [{"vod_id": 1, "vod_name": "测试样本标题"}]}
            elif "ac=detail" in url:
                body = docs["ac=detail"]
            elif "ac=list" in url:
                body = docs["ac=list"]
            else:
                body = {"list": []}
            return {"status": 200, "body": json.dumps(body).encode("utf-8"),
                    "headers": {"content-type": "application/json"}, "final": url,
                    "ip": "203.0.113.10", "hops": 0, "via": "doh"}
        return fake

    def _run(self, fetch_json_side_effect, doh_fetch, media=None):
        with patch.object(self.mod, "_fetch_json", side_effect=fetch_json_side_effect) as fj, \
             patch.object(self.mod, "fetch_json_proxy", side_effect=RuntimeError("no proxy")), \
             patch.object(self.mod.doh_pin, "fetch", side_effect=doh_fetch), \
             patch.object(self.mod, "_media_check_detail", return_value=media or self.ok_media):
            r = self.mod.cms_probe(API, timeout=1.0)
        return r, fj

    def test_network_failure_uses_doh_for_list_search_and_detail(self):
        r, fj = self._run(lambda url, timeout=20: (_ for _ in ()).throw(TimeoutError("timed out")),
                          self._fake_fetch())
        self.assertTrue(r["via_doh"])
        self.assertEqual(r["doh"]["reason"], "list-network-failure")
        self.assertTrue(r["doh"]["ok"])
        self.assertEqual(r["doh"]["ip"], "203.0.113.10")
        self.assertEqual(r["doh"]["hops"], 0)
        self.assertEqual(r["doh"]["final"], API + "?ac=list")
        self.assertEqual(r["search_state"], "ok")
        self.assertTrue(r["search_checked"])
        self.assertTrue(r["detail_ok"])
        self.assertTrue(r["media_ok"])
        self.assertEqual(fj.call_count, 1)
        self.assertTrue(any("ac=list" in u for u in self.doh_calls))
        self.assertTrue(any("ac=videolist" in u for u in self.doh_calls))
        self.assertTrue(any("ac=detail" in u for u in self.doh_calls))

    def test_empty_list_uses_doh(self):
        empty = {"list": []}
        r, fj = self._run(lambda url, timeout=20: empty, self._fake_fetch())
        self.assertTrue(r["via_doh"])
        self.assertEqual(r["doh"]["reason"], "empty-list")
        self.assertTrue(r["doh"]["ok"])
        self.assertTrue(r["search_checked"])
        self.assertTrue(r["media_ok"])
        self.assertFalse(r["net"])
        self.assertEqual(fj.call_count, 1)

    def test_doh_failure_keeps_net_semantics(self):
        def doh_down(url, timeout=None, **kwargs):
            raise self.mod.doh_pin.DohResolveError("DoH resolve failed: all endpoints")
        r, fj = self._run(lambda url, timeout=20: (_ for _ in ()).throw(TimeoutError("timed out")), doh_down)
        self.assertFalse(r["via_doh"])
        self.assertTrue(r["net"])
        self.assertIn("服务端不可达", r["error"])
        self.assertFalse(r["doh"]["ok"])
        self.assertIn("DoH resolve failed", r["doh"]["error"])
        self.assertFalse(r["search_checked"])
        self.assertEqual(fj.call_count, 1)

    def test_http_500_does_not_use_doh(self):
        err = HTTPError(API + "?ac=list", 500, "Internal Server Error", {}, None)
        with patch.object(self.mod.doh_pin, "fetch") as df:
            r, fj = self._run(err, self._fake_fetch())
        self.assertFalse(r["via_doh"])
        self.assertFalse(r["net"])
        self.assertIn("ac=list 失败", r["error"])
        df.assert_not_called()
        self.assertEqual(fj.call_count, 1)

    def test_doh_search_failure_is_unknown_not_false_negative(self):
        r, fj = self._run(lambda url, timeout=20: (_ for _ in ()).throw(TimeoutError("timed out")),
                          self._fake_fetch(fail_search=True))
        self.assertTrue(r["via_doh"])
        self.assertEqual(r["search_state"], "unknown")
        self.assertTrue(r["search_checked"])
        self.assertEqual(r["doh"]["reason"], "list-network-failure")

    def test_http_408_504_429_500_do_not_use_doh(self):
        for code in (408, 429, 500, 504):
            with self.subTest(code=code):
                err = HTTPError(API + "?ac=list", code, "Request Timeout / Gateway Timeout", {}, None)
                def refuse_doh(url, timeout=None, **kwargs):
                    raise AssertionError("DoH must not be called for HTTP %s" % code)
                r, fj = self._run(err, refuse_doh)
                self.assertFalse(r["via_doh"])
                self.assertFalse(r["net"])
                self.assertIn("ac=list 失败", r["error"])
                self.assertEqual(fj.call_count, 1)

    def test_transient_classification_uses_exception_types(self):
        self.assertTrue(self.mod._cms_transient_exception(self.mod._TruncatedBody("truncated response: x")))
        self.assertTrue(self.mod._cms_transient_exception(self.mod.http.client.IncompleteRead(b"abc", 5)))
        self.assertTrue(self.mod._cms_transient_exception(HTTPError(API, 504, "Gateway Timeout", {}, None)))
        self.assertTrue(self.mod._cms_transient_exception(HTTPError(API, 408, "Request Timeout", {}, None)))
        self.assertFalse(self.mod._cms_transient_exception(HTTPError(API, 500, "Internal", {}, None)))
        self.assertFalse(self.mod._network_error_for_doh(HTTPError(API, 504, "Gateway Timeout", {}, None)))
        self.assertTrue(self.mod._network_error_for_doh(self.mod._TruncatedBody("truncated response: x")))
        self.assertTrue(self.mod._network_error_for_doh(TimeoutError("timed out")))

    def test_truncated_error_forwards_to_doh(self):
        def bad_fetch(url, timeout=20):
            raise self.mod._TruncatedBody("truncated response: Content-Length 100 but read 14")
        r, fj = self._run(bad_fetch, self._fake_fetch())
        self.assertTrue(r["via_doh"])
        self.assertEqual(r["doh"]["reason"], "list-network-failure")
        self.assertTrue(r["search_checked"])
        self.assertEqual(r["search_state"], "ok")
        self.assertFalse(r["transient"])

    def test_successful_fallback_clears_transient_and_net(self):
        r, _ = self._run(lambda url, timeout=20: (_ for _ in ()).throw(TimeoutError("timed out")),
                         self._fake_fetch())
        self.assertFalse(r["transient"])
        self.assertFalse(r["net"])
        self.assertTrue(r["search_checked"])
        self.assertEqual(r["error"], "")


if __name__ == "__main__":
    unittest.main()

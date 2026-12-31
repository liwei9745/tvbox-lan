"""Two independent admins, a private local probe and no LAN or external sites."""
import contextlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
sys.path.insert(0, str(ROOT / "tests"))
import lan_capability as lan
from test_cms_search_gate import load_admin

SPEC = importlib.util.spec_from_file_location("fixture_probe", ROOT / "tools/browser-probe.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
PEER = "http://192.168.1.20:18080"
CREATE = {"action":"create", "confirm":True}
HTTP = http.client.HTTPConnection


class OfflineConsent(unittest.TestCase):
    def test_old_page_cannot_cancel_or_observe_replacement(self):
        offers = lan.OfflineOffer()
        old = offers.manage(CREATE, True)
        def manage(action, grant):
            return offers.manage({"action": action, "offerId": grant["offerId"]}, False)
        self.assertEqual(manage("status", old), {"ok": True, "state": "pending"})
        self.assertTrue(manage("revoke", old)["revoked"])
        new = offers.manage(CREATE, True)
        self.assertNotEqual(old["offerId"], new["offerId"])
        self.assertFalse(manage("revoke", old)["revoked"])
        self.assertEqual(manage("status", old), {"ok": True, "state": "inactive"})
        self.assertEqual(manage("status", new), {"ok": True, "state": "pending"})
        self.assertEqual(offers.redeem({"code": new["code"]}, lan._result), lan._result())
        self.assertEqual(manage("status", new), {"ok": True, "state": "inactive"})

    def test_scoped_revoke_discards_late_success_and_failure(self):
        for fail in (False, True):
            offers = lan.OfflineOffer()
            grant = offers.manage(CREATE, True)
            def run():
                control = {"offerId": grant["offerId"]}
                self.assertEqual(offers.manage(dict(control, action="status"), False)["state"], "running")
                self.assertTrue(offers.manage(dict(control, action="revoke"), False)["revoked"])
                if fail:
                    raise ValueError("late failure")
                return lan._result()
            with self.assertRaisesRegex(ValueError, "撤销"):
                offers.redeem({"code": grant["code"]}, run)
            self.assertFalse(offers.busy)

    def test_status_does_not_extend_or_disclose_the_offer(self):
        offers = lan.OfflineOffer()
        with patch.object(lan.time, "monotonic", return_value=100) as tick:
            grant = offers.manage(CREATE, True)
            status = {"action": "status", "offerId": grant["offerId"]}
            for bad in ({"action": "status"}, dict(status, code=grant["code"]),
                        {"action": "revoke", "offerId": None}, dict(status, offerId="")):
                with self.assertRaises(ValueError):
                    offers.manage(bad, True)
            tick.return_value = 219
            self.assertEqual(offers.manage(status, True), {"ok": True, "state": "pending"})
            tick.return_value = 220
            self.assertEqual(offers.manage(status, True), {"ok": True, "state": "expired"})
            with self.assertRaises(ValueError):
                offers.redeem({"code": grant["code"]}, self.fail)

    def test_consumption_and_expiry(self):
        offers = lan.OfflineOffer()
        with patch.object(lan.time, "monotonic", return_value=100) as tick:
            code = offers.manage(CREATE, True)["code"]
            with self.assertRaises(ValueError): offers.manage(CREATE, True)
            tick.return_value = 220
            with self.assertRaises(ValueError): offers.redeem({"code":code}, self.fail)
            code = offers.manage(CREATE, True)["code"]
            for _ in range(5):
                with self.assertRaises(ValueError): offers.redeem({"code":"wrong"}, self.fail)
            with self.assertRaises(ValueError): offers.redeem({"code":code}, self.fail)
            code = offers.manage(CREATE, True)["code"]
            with self.assertRaisesRegex(ValueError, "撤销"):
                offers.redeem({"code":code}, lambda: offers.manage({"action":"revoke"}, False))
            with self.assertRaises(ValueError): offers.redeem({"code":code}, self.fail)

    def test_inflight_offer_cannot_be_reused_or_replaced(self):
        offers = lan.OfflineOffer()
        code = offers.manage(CREATE, True)["code"]
        def blocked():
            with self.assertRaises(ValueError): offers.redeem({"code":code}, self.fail)
            with self.assertRaises(ValueError): offers.manage(CREATE, True)
            raise ValueError("fixture-only failure")
        with self.assertRaises(lan.FixtureFailed): offers.redeem({"code":code}, blocked)
        self.assertFalse(offers.busy)
        with self.assertRaises(ValueError): offers.redeem({"code":code}, self.fail)

    def test_remote_owner_must_be_authenticated_and_same_origin(self):
        from email.message import Message
        h = Message()
        h["Content-Type"] = "application/json"
        h["Host"] = "192.168.1.20:18080"
        h["Origin"] = PEER
        h["X-Forwarded-Proto"] = "http"
        self.assertFalse(lan.offer_request(h, "127.0.0.1", False))
        self.assertTrue(lan.offer_request(h, "127.0.0.1", True))
        h.replace_header("Origin", "http://192.168.1.21:18080")
        self.assertFalse(lan.offer_request(h, "127.0.0.1", True))

    def test_untrusted_result_cannot_claim_playback(self):
        with patch.object(lan.http.client, "HTTPConnection") as conn:
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            reply.headers.get_content_type.return_value = "application/json"
            reply.read.return_value = json.dumps(dict(lan._result(),playbackVerified=True)).encode()
            with self.assertRaisesRegex(ValueError, "有效"):
                lan.request_fixture(dict(action="selftest", peer=PEER, code="12345678", confirm=True))
            sent = conn.return_value.request.call_args
            self.assertEqual(sent.args, ("POST", "/api/browser/lan-selftest"))
            self.assertEqual(json.loads(sent.kwargs["body"]), {"code":"12345678"})
            self.assertNotIn("Authorization", sent.kwargs["headers"])
            self.assertNotIn("Cookie", sent.kwargs["headers"])

    def test_no_scope_upgrade_or_address_forwarding(self):
        with patch.object(lan.http.client, "HTTPConnection") as conn:
            for extra in ({"confirm":False}, {"url":"https://fixture.invalid"}, {"peer":"http://127.0.0.1:18080"}):
                request = dict(action="selftest", confirm=True, peer=PEER, code="12345678")
                request.update(extra)
                with self.assertRaises(ValueError): lan.request_fixture(request)
            conn.assert_not_called()

    @contextlib.contextmanager
    def serve(self, server):
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown(); server.server_close(); worker.join(3)

    def post(self, port, endpoint, body, headers=None):
        con = HTTP("127.0.0.1", port, timeout=55)
        try:
            con.request("POST", endpoint, body=json.dumps(body), headers={"Content-Type":"application/json", **(headers or {})})
            response = con.getresponse()
            return response.status, json.loads(response.read())
        finally:
            con.close()

    def test_health_cannot_claim_playback_or_impersonate_a_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            admin = load_admin(tmp)
            admin.BROWSER_PROBE = "http://127.0.0.1:18093"
            admin.BROWSER_PROBE_TOKEN = "fixture-only"
            data = {"service":"unexpected", "ok":True, "playwright":True, "offlineCheck":True,
                    "diagnostic":{"state":"passed", "checkedAt":123, "extra":"private", "playbackVerified":True}}
            with patch.object(admin, "urlopen") as get:
                get.return_value.__enter__.return_value.read.side_effect = lambda: json.dumps(data).encode()
                self.assertFalse(admin.browser_probe_status()["available"])
                data["service"] = "tvbox-browser-probe"
                data["playwright"] = "false"
                self.assertFalse(admin.browser_probe_status()["available"])
                data["playwright"] = True
                status = admin.browser_probe_status()
                self.assertTrue(status["available"])
                self.assertEqual(status["diagnostic"], {"state":"passed", "checkedAt":123})
                data["diagnostic"].pop("checkedAt")
                self.assertEqual(admin.browser_probe_status()["diagnostic"], {"state":"untested"})
                del data["offlineCheck"]
                self.assertNotIn("diagnostic", admin.browser_probe_status())

    def test_diagnostic_is_explicit_and_recoverable(self):
        svc = probe.ProbeService({"token":"fixture-only", "max_concurrent":1})
        with patch.object(probe, "_browser_state", return_value=(True,True,"")), patch.object(probe, "_verify_managed_runtime") as verify:
            self.assertEqual(svc.health()["diagnostic"], {"state":"untested"})
            verify.assert_not_called()
            self.assertTrue(svc.limiter.acquire())
            self.assertEqual(svc.diagnostic(), 429)
            svc.limiter.release()
            def fail():
                self.assertEqual(svc.health()["diagnostic"]["state"], "running")
                self.assertEqual(svc.diagnostic(), 429)
                raise RuntimeError("sensitive runtime detail")
            verify.side_effect = fail
            self.assertEqual(svc.diagnostic(), 503)
            self.assertEqual(svc.limiter.active, 0)
            self.assertEqual(svc.health()["diagnostic"]["state"], "failed")
            self.assertNotIn("sensitive", json.dumps(svc.health()))
            verify.side_effect = None
            self.assertEqual(svc.diagnostic(), 200)
            self.assertEqual(svc.health()["diagnostic"]["state"], "passed")
            self.assertEqual(verify.call_count, 2)

    def test_admin_local_diagnostic_fixed_payload_and_origin(self):
        with contextlib.ExitStack() as stack:
            admin = load_admin(stack.enter_context(tempfile.TemporaryDirectory()))
            admin.PASSWORD = ""
            admin.BROWSER_PROBE_TOKEN = "fixture-only"
            port = stack.enter_context(self.serve(probe.make_server("127.0.0.1", 0, {"token":"fixture-only"})))
            admin.BROWSER_PROBE = f"http://127.0.0.1:{port}"
            owner = stack.enter_context(self.serve(admin.make_http_server("127.0.0.1",0)))
            origin = {"Origin":f"http://127.0.0.1:{owner}"}
            path = "/api/browser/selftest"
            verify = stack.enter_context(patch.object(probe, "_verify_managed_runtime"))
            stack.enter_context(patch.object(probe, "_browser_state", return_value=(True,True,"")))
            self.assertEqual(self.post(owner, path, {"confirm":True})[0], 403)
            for payload in ({}, {"confirm":1}, {"confirm":True, "url":"https://fixture.invalid"}):
                self.assertEqual(self.post(owner,path,payload,origin)[0], 400)
            initial = admin.browser_probe_status()
            self.assertTrue(initial["canSelftest"])
            self.assertEqual(initial["diagnostic"], {"state":"untested"})
            verify.assert_not_called()
            self.assertEqual(self.post(owner,path,{"confirm":True},origin), (200,lan._result()))
            self.assertEqual(admin.browser_probe_status()["diagnostic"]["state"], "passed")
            verify.assert_called_once_with()
            admin.BROWSER_PROBE = "http://192.168.1.1:18093"
            self.assertEqual(self.post(owner,path,{"confirm":True},origin)[0], 503)
            verify.assert_called_once_with()

    def test_http_revoke_during_execution_hides_both_late_verdicts(self):
        with contextlib.ExitStack() as stack:
            helper = load_admin(stack.enter_context(tempfile.TemporaryDirectory()))
            helper.PASSWORD = ""
            helper.BROWSER_PROBE = "http://127.0.0.1:18093"
            helper.BROWSER_PROBE_TOKEN = "test-only"
            port = stack.enter_context(self.serve(helper.make_http_server("127.0.0.1", 0)))
            owner = {"Origin": f"http://127.0.0.1:{port}"}
            path = "/api/browser/lan-offer"
            for failed in (False, True):
                rc, grant = self.post(port, path, dict(CREATE, scoped=True), owner)
                self.assertEqual(rc, 200)
                entered, finish = threading.Event(), threading.Event()
                def fixture(*args):
                    entered.set()
                    if not finish.wait(timeout=6):
                        raise ValueError("fixture wait expired")
                    if failed:
                        raise ValueError("private failure detail")
                    return lan._result()
                responses = []
                def invoke():
                    responses.append(self.post(port, "/api/browser/lan-selftest", {"code": grant["code"]}))
                with patch.object(helper.lan_capability, "run_local_fixture", side_effect=fixture):
                    thread = threading.Thread(target=invoke, daemon=True)
                    thread.start()
                    try:
                        self.assertTrue(entered.wait(timeout=3))
                        body = {"offerId": grant["offerId"], "action": "status"}
                        self.assertEqual(self.post(port, path, body, owner), (200, {"ok": True, "state":"running"}))
                        self.assertEqual(self.post(port, path, dict(body, action="revoke"), owner),
                                         (200, {"ok": True, "revoked": True}))
                    finally:
                        finish.set()
                        thread.join(timeout=4)
                    self.assertFalse(thread.is_alive())
                    self.assertEqual(len(responses), 1)
                    self.assertEqual(responses[0][0], 403)
                    self.assertNotIn("private", json.dumps(responses))
                    self.assertNotIn("passed", responses[0][1])
                    self.assertFalse(helper.LAN_OFFER.busy)

    def test_end_to_end(self):
        self.exchange(False)

    @unittest.skipUnless(os.environ.get("TVBOX_TEST_OFFLINE_CHROMIUM") == "1", "requires isolated Chromium")
    def test_real_offline_chromium(self):
        self.exchange(True)

    def exchange(self, real):
        with contextlib.ExitStack() as stack:
            sender = load_admin(stack.enter_context(tempfile.TemporaryDirectory()))
            helper = load_admin(stack.enter_context(tempfile.TemporaryDirectory()))
            sender.PASSWORD = helper.PASSWORD = ""
            helper.BROWSER_PROBE_TOKEN = "fixture-only"
            probe_port = stack.enter_context(self.serve(probe.make_server("127.0.0.1", 0, {"token":"fixture-only"})))
            helper.BROWSER_PROBE = f"http://127.0.0.1:{probe_port}"
            target = stack.enter_context(self.serve(helper.make_http_server("127.0.0.1", 0)))
            source = stack.enter_context(self.serve(sender.make_http_server("127.0.0.1", 0)))
            owner = {"Origin":f"http://127.0.0.1:{target}"}
            client = {"Origin":f"http://127.0.0.1:{source}"}
            offer = "/api/browser/lan-offer"
            invoke = "/api/browser/lan-capability"
            self.assertEqual(self.post(target, offer, CREATE)[0], 403)
            rc, grant = self.post(target, offer, dict(CREATE, scoped=True), owner)
            self.assertEqual(rc, 200)
            control = {"action":"status", "offerId":grant["offerId"]}
            self.assertEqual(self.post(target, offer, control)[0], 403)
            self.assertEqual(self.post(target, offer, {"action":"revoke"}, owner)[0], 400)
            self.assertEqual(self.post(target, offer, control, owner), (200, {"ok": True, "state":"pending"}))
            body = dict(action="selftest", peer=PEER, confirm=True, code=grant["code"])
            # Redirect only the test fixture’s synthetic peer to the isolated second admin.
            def local_connection(host, port, **kwargs):
                if host == "192.168.1.20" and port == 18080:
                    return HTTP("127.0.0.1", target, **kwargs)
                self.assertEqual((host, port), ("127.0.0.1", probe_port))
                return HTTP(host, port, **kwargs)
            stack.enter_context(patch.object(lan.http.client, "HTTPConnection", side_effect=local_connection))
            if not real:
                check = stack.enter_context(patch.object(probe, "_verify_managed_runtime"))
            rc, report = self.post(source, invoke, body, client)
            self.assertEqual((rc, report), (200, {"ok":True, "scope":"offline_selftest", "passed":True,
                                                   "peer":PEER, "playbackVerified":False}))
            self.assertEqual(self.post(target, offer, control, owner), (200, {"ok": True, "state":"inactive"}))
            self.assertEqual(self.post(source, invoke, body, client)[0], 400)
            if not real: check.assert_called_once_with()
            self.assertFalse(sender.LAN_CAPABILITY.apply({"action":"status"})["peer"])
            self.assertFalse(helper.LAN_OFFER.busy)

    def test_probe_does_not_accept_a_url_or_unauthenticated_calls(self):
        with self.serve(probe.make_server("127.0.0.1", 0, {"token":"fixture-only"})) as port, patch.object(probe, "_verify_managed_runtime") as run:
            auth = {"X-Browser-Probe-Token":"fixture-only"}
            self.assertEqual(self.post(port, "/selftest", {})[0], 403)
            self.assertEqual(self.post(port, "/selftest?url=invalid", {}, auth)[0], 403)
            self.assertEqual(self.post(port, "/selftest", {"url":"https://fixture.invalid"}, auth)[0], 400)
            run.assert_not_called()
            run.side_effect = RuntimeError("private detail")
            self.assertEqual(self.post(port, "/selftest", {}, auth), (503, {"ok":False}))


if __name__ == "__main__":
    unittest.main()

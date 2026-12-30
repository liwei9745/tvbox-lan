import json
from email.message import Message
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "admin"))
import lan_capability as lan

PEER = "http://192.168.1.20:18080"
GRANT = {"action":"grant", "peer":PEER, "confirm":True}


class LanCapabilityTests(unittest.TestCase):
    def test_local_same_origin_only(self):
        h = Message()
        h["Host"] = "127.0.0.1:18090"
        h["Origin"] = "http://127.0.0.1:18090"
        h["Content-Type"] = "application/json"
        self.assertTrue(lan.local_request(h, "::ffff:127.0.0.1"))
        self.assertFalse(lan.local_request(h, "192.168.1.20"))
        h.replace_header("Origin", "http://localhost:8080")
        self.assertFalse(lan.local_request(h, "127.0.0.1"))
        h.replace_header("Origin", "http://127.0.0.1:18090")
        h["X-Forwarded-Proto"] = "http"
        self.assertFalse(lan.local_request(h, "127.0.0.1"))

    def test_explicit_peer_and_path(self):
        for peer in ("http://127.0.0.1:18090", "http://169.254.169.254:18080", "http://example.org:18080",
                     PEER+"/other", PEER+"?q=1", PEER.replace("18080", "22"), PEER.replace("http://", "http://x:y@")):
            with self.assertRaises(ValueError):
                lan.normalize(peer)
        self.assertEqual(lan.normalize(PEER+"/"), PEER)

    def test_projection_and_no_redirect(self):
        with patch.object(lan.http.client, "HTTPConnection") as ctor:
            c = ctor.return_value
            r = c.getresponse.return_value
            r.status = 200
            r.headers.get_content_type.return_value = "application/json"
            r.read.return_value = json.dumps({"service":"tvbox-browser-probe", "ok":True, "available":True,
                "playwright":True, "active":0, "max_concurrent":2, "secret":"not-returned"}).encode()
            self.assertEqual(lan.read_status(PEER), dict(available=True, playwright=True, active=0, maxConcurrent=2))
            c.request.assert_called_once_with("GET", "/api/browser/status", headers={"Accept":"application/json", "Connection":"close"})
            for status in (302, 401, 403, 500):
                r.status = status
                with self.assertRaises(ValueError):
                    lan.read_status(PEER)
            self.assertEqual(c.close.call_count, 5)

    def test_consent_scope_expiry_and_revocation(self):
        grant = lan.CapabilityGrant()
        with patch.object(lan.time, "monotonic", return_value=100) as clock, patch.object(lan, "read_status", return_value={}) as read:
            self.assertEqual(grant.apply({"action":"status"})["peer"], "")
            for body in (dict(GRANT,confirm=False),dict(GRANT,action="scan"),dict(GRANT,action="check")):
                with self.assertRaises(ValueError): grant.apply(body)
            read.assert_not_called()
            self.assertEqual(grant.apply(GRANT)["ttl"], 600)
            with self.assertRaises(ValueError): grant.apply({"action":"check","peer":"http://10.0.0.2:18090"})
            clock.return_value=500
            self.assertEqual(grant.apply(dict(GRANT,action="check"))["ttl"],200)
            clock.return_value=701
            with self.assertRaises(ValueError): grant.apply(dict(GRANT,action="check"))
            grant.apply(GRANT)
            grant.apply({"action":"revoke"})
            with self.assertRaises(ValueError): grant.apply(dict(GRANT,action="check"))
            self.assertEqual(read.call_count,3)

    def test_revocation_wins_over_inflight_response(self):
        grant = lan.CapabilityGrant()
        with patch.object(lan, "read_status", side_effect=lambda _:grant.apply({"action":"revoke"})):
            with self.assertRaisesRegex(ValueError, "撤销"): grant.apply(GRANT)
        self.assertEqual(grant.apply({"action":"status"})["peer"], "")


if __name__ == "__main__":
    unittest.main()

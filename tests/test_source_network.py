"""Synthetic site records, JS files and in-memory HTTP traffic only."""
import hashlib
import importlib.util
import io
import json
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


MODULE = Path(__file__).resolve().parents[1] / "admin" / "source_network.py"
SPEC = importlib.util.spec_from_file_location("source_network", MODULE)
net = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(net)
API = "https://source.test/api"
MD5_URL = "https://source.test/js/index.js.md5"
PUBLIC = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))


class NetworkTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.script = self.root / "www" / "js" / "sample.js"
        self.script.parent.mkdir(parents=True)
        self.local = {"api": "./js/sample.js?rev=2", "import_url": MD5_URL}
        self.dns = self.mock(net.socket, "getaddrinfo", return_value=[PUBLIC])
        self.socket = self.mock(net.socket, "socket", side_effect=AssertionError("unexpected connection"))
        self.tls = self.mock(net.ssl, "create_default_context").return_value.wrap_socket
        self.tls.side_effect = lambda sock, server_hostname: sock
        self.sockets = []

    def mock(self, module, name, **kwargs):
        context = patch.object(module, name, **kwargs)
        self.addCleanup(context.stop)
        return context.start()

    def reply(self, status=200, body=b"", location=None):
        raw = ("HTTP/1.1 %d fake\r\nContent-Length: %d\r\n" % (status, len(body))).encode()
        if location:
            raw += ("Location: %s\r\n" % location).encode()
        sock = Mock()
        sock.makefile.return_value = io.BytesIO(raw + b"\r\n" + body)
        self.sockets.append(sock)
        self.socket.side_effect = self.sockets
        return sock

    def check(self, site=None):
        result = net.check_site(site if site is not None else {"api": API}, self.root)
        self.assertIsInstance(result["elapsed_ms"], int)
        self.assertGreaterEqual(result["elapsed_ms"], 0)
        for word in ("secret", "source.test", "password", "token=", str(self.root)):
            self.assertNotIn(word, json.dumps(result, ensure_ascii=False))
        return result

    def test_http_success_only_uses_registered_api(self):
        sock = self.reply(body=b"secret")
        result = self.check({"api": "http://source.test:8080/api", "url": API, "ext": API})
        self.assertEqual((result["kind"], result["status"], result["http_status"]), ("api", "ok", 200))
        self.assertEqual((result["dns"], result["tls"]), ("ok", "n/a"))
        self.assertIsNone(result["md5_match"])
        self.assertIsNone(result["static_signature"])
        self.tls.assert_not_called()
        self.assertIn(b"Host: source.test:8080", sock.sendall.call_args.args[0])
        self.assertTrue(sock.close.called)

    def test_https_same_origin_redirect_pins_ip_and_preserves_sni(self):
        first = self.reply(302, location="/next")
        second = self.reply(204)
        result = self.check({"api": API + "?token=secret#password"})
        self.assertEqual((result["redirects"], result["tls"], result["http_status"]), (1, "ok", 204))
        self.dns.assert_called_once_with("source.test", 443, type=socket.SOCK_STREAM)
        for sock in (first, second):
            sock.connect.assert_called_once_with(PUBLIC[-1])
            self.tls.assert_any_call(sock, server_hostname="source.test")
        request = second.sendall.call_args.args[0]
        self.assertIn(b"GET /next HTTP/1.1", request)
        self.assertNotIn(b"secret", request)

    def test_unsafe_redirects_never_reach_another_socket(self):
        for target in ("//elsewhere.test/x", "http://source.test/x", "https://source.test:444/x",
                       "https://user:password@source.test/x", "https://127.0.0.1/secret"):
            with self.subTest(target=target):
                self.sockets.clear()
                self.reply(307, location=target)
                result = self.check({"api": API + "?token=secret"})
                self.assertEqual(result["code"], "redirect_blocked")
                self.assertEqual(result["redirects"], 0)
        self.assertEqual(self.socket.call_count, 5)

    def test_redirect_limit(self):
        for _ in range(4):
            self.reply(301, location="/loop")
        result = self.check()
        self.assertEqual((result["code"], result["redirects"]), ("redirect_limit", 3))

    def test_mixed_public_and_nonpublic_dns_is_rejected_before_connect(self):
        for ip in ("10.0.0.3", "169.254.169.254", "127.0.0.1", "::1", "fc00::1", "224.0.0.1",
                   "::ffff:192.168.0.1", "64:ff9b::7f00:1", "2002:7f00:1::"):
            with self.subTest(ip=ip):
                self.dns.return_value = [PUBLIC, (*PUBLIC[:4], (ip, 443))]
                self.assertEqual(self.check()["code"], "blocked_address")
        self.socket.assert_not_called()

    def test_errors_do_not_echo_dns_tls_or_response_details(self):
        self.dns.side_effect = socket.gaierror("secret")
        result = self.check()
        self.assertEqual((result["code"], result["dns"]), ("dns_error", "error"))
        self.dns.side_effect = TimeoutError("secret")
        self.assertEqual(self.check()["code"], "dns_timeout")
        self.dns.side_effect = None
        sock = self.reply()
        self.tls.side_effect = ssl.SSLCertVerificationError("secret")
        result = self.check()
        self.assertEqual((result["code"], result["tls"]), ("tls_certificate", "error"))
        self.assertTrue(sock.close.called)
        sock.connect.side_effect = TimeoutError("secret")
        self.socket.side_effect = [sock]
        self.assertEqual(self.check()["code"], "timeout")

    def test_http_errors(self):
        for status, code in ((401, "http_auth"), (403, "http_auth"), (404, "http_error"), (503, "http_error")):
            self.sockets.clear()
            self.reply(status, b"secret")
            result = self.check()
            self.assertEqual((result["status"], result["http_status"], result["code"]), ("error", status, code))

    def test_local_and_client_sources_do_not_request_arbitrary_urls(self):
        for site in (API, [{"api": API}], {"api": "./py/a.py", "import_url": MD5_URL}, {"api": "./js/a.js"},
                     {"api": "csp_Test", "ext": API}, {"api": API, "group": "JAR"},
                     {"api": API + ".jar"}, {"api": API, "spider": API}, {"url": API},
                     {"api": "./js/sample.js", "import_url": API + "-index.js.md5"}):
            self.assertEqual(self.check(site)["status"], "not_applicable")
        self.dns.assert_not_called()

    def test_multiple_md5_sources_including_distinct_ids_are_ambiguous(self):
        for entries in ([{"id": "a", "url": MD5_URL}, {"id": "b", "url": MD5_URL}],
                        [{"url": "https://other.test/index.js.md5"}]):
            result = self.check(dict(self.local, import_sources=entries))
            self.assertEqual((result["status"], result["code"]), ("not_applicable", "ambiguous_source"))
        self.dns.assert_not_called()

    def test_static_signature_is_independent_of_network_and_digest(self):
        self.script.write_bytes(b" " * 65532 + b"websiteBundle")
        result = self.check({"api": self.local["api"]})
        self.assertIs(result["static_signature"], True)
        self.assertEqual(result["status"], "not_applicable")
        self.dns.assert_not_called()
        self.script.write_bytes(b"plain text")
        self.reply(body=hashlib.md5(b"plain text").hexdigest().encode())
        result = self.check(self.local)
        self.assertIs(result["static_signature"], False)
        self.assertIs(result["md5_match"], True)

    def test_only_md5_requested_and_import_credentials_removed(self):
        raw = b"function HomeContent() { throw Error(); }"
        self.script.write_bytes(raw)
        checksum = hashlib.md5(raw).hexdigest().upper().encode()
        sock = self.reply(body=checksum + b"  index.js\n")
        url = "https://user:password@source.test/js/index.js.md5?token=secret#secret"
        result = self.check(dict(self.local, import_sources=[{"url": url}]))
        self.assertEqual((result["kind"], result["status"], result["code"]), ("js_md5", "ok", "md5_match"))
        self.assertIs(result["static_signature"], True)
        request = sock.sendall.call_args.args[0]
        self.assertIn(b"GET /js/index.js.md5 HTTP/1.1", request)
        for word in (b"password", b"token", b"Authorization", b"secret"):
            self.assertNotIn(word, request)
        self.assertEqual(self.socket.call_count, 1)
        self.assertEqual(self.script.read_bytes(), raw)

    def test_md5_mismatch_invalid_and_oversize(self):
        self.script.write_bytes(b"js")
        for body, expected in ((b"0" * 32, False), (b"secret", None), (b"0" * 32 + b" " * 4096, None)):
            self.sockets.clear()
            self.reply(body=body)
            result = self.check({"api": self.local["api"], "import_sources": [{"url": MD5_URL}]})
            self.assertEqual(result["status"], "error")
            self.assertIs(result["md5_match"], expected)
            self.assertEqual(result["code"], "md5_invalid" if expected is None else "md5_mismatch")

    def test_partial_md5_is_invalid_even_with_a_complete_hex_digest(self):
        self.script.write_bytes(b"plain text")
        self.reply(206, hashlib.md5(b"plain text").hexdigest().encode())
        result = self.check(self.local)
        self.assertEqual(result["code"], "md5_invalid")
        self.assertIsNone(result["md5_match"])

    def test_missing_or_escaping_script_never_connects(self):
        (self.root / "outside.js").write_bytes(b"secret")
        for api in ("./js/missing.js", "./../outside.js"):
            self.assertEqual(self.check(dict(self.local, api=api))["code"], "local_file")
        self.dns.assert_not_called()


if __name__ == "__main__":
    unittest.main()

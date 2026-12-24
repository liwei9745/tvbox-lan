# -*- coding: utf-8 -*-
import importlib.util
import os, socket, struct, sys, tempfile, threading, types, unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'admin'))

def load_admin(tmp):
    spec = importlib.util.spec_from_file_location('lan_dualstack_admin_fixture', ROOT / 'admin' / 'admin.py')
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=tmp):
        spec.loader.exec_module(mod)
    return mod

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = b'ok'
        self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

class LanDualStackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_admin(self.tmp.name)

    def test_wildcard_server_accepts_ipv4_and_ipv6_same_port(self):
        srv = self.mod.make_http_server('0.0.0.0', 0, H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        op = build_opener(ProxyHandler({}))
        self.assertEqual(op.open('http://127.0.0.1:%d/' % port, timeout=3).read(), b'ok')
        if srv.address_family == socket.AF_INET6:
            self.assertEqual(op.open('http://[::1]:%d/' % port, timeout=3).read(), b'ok')

    def test_client_base_keeps_ipv6_brackets(self):
        fake = object.__new__(self.mod.Handler)
        fake.headers = {'Host': '[2408:8270:1025:2a40::9]:18090'}
        with patch.dict(os.environ, LAN_PORT='18090'):
            self.assertEqual(self.mod.Handler.client_base(fake), 'http://[2408:8270:1025:2a40::9]:18090')

    def test_static_lan_wiring_and_playbase(self):
        admin = (ROOT / 'admin/admin.py').read_text(encoding='utf-8')
        player = (ROOT / 'player/player.py').read_text(encoding='utf-8')
        boot = (ROOT / 'apps/tvbox-lan-android/app/src/main/python/tvbox_boot.py').read_text(encoding='utf-8')
        js = (ROOT / 'admin/assets/pages/clients.js').read_text(encoding='utf-8')
        kt = (ROOT / 'apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('srv = make_http_server()', admin)
        self.assertIn('IPV6_V6ONLY, 0', admin)
        self.assertIn('class DualStackQuietServer', player)
        self.assertIn('IPV6_V6ONLY, 0', player)
        self.assertIn('PLAYER_BASE=""', boot)
        self.assertNotIn('PLAYER_BASE="http://127.0.0.1', boot)
        self.assertIn('fun lanAddresses(): String', kt)
        self.assertIn('paintLanShare', js)
        self.assertIn('lanShare', js)
        self.assertIn('rmnet|ccmni|tun|ppp', js)
        self.assertIn('rows.sort', js)
        self.assertIn('更多 IPv6 地址', js)
        self.assertIn('v6s.slice(0, 1)', js)

    def test_local_service_origins_rewrite_to_current_host(self):
        txt = '{"parses":[{"url":"http://127.0.0.1:18092/parse?url="}],"live":"http://192.168.100.5:18091/live.m3u","local":"http://127.0.0.1:5266/iptv.m3u"}'
        out = self.mod.rewrite_local_service_hosts(txt, '[fd5f:1445:58e0:0:87f:b6ff:fec8:9132]:18090')
        self.assertIn('http://[fd5f:1445:58e0:0:87f:b6ff:fec8:9132]:18092/parse?url=', out)
        self.assertIn('http://[fd5f:1445:58e0:0:87f:b6ff:fec8:9132]:18091/live.m3u', out)
        self.assertIn('http://127.0.0.1:5266/iptv.m3u', out)

    def test_loopback_host_bases_use_lan_ip_and_request_port(self):
        fake = object.__new__(self.mod.Handler)
        fake.headers = {'Host': '127.0.0.1:18097'}
        with patch.object(self.mod, 'preferred_lan_host', return_value='192.168.100.131'):
            self.assertEqual(self.mod.Handler.client_base(fake), 'http://192.168.100.131:18097')
            self.assertEqual(self.mod.Handler.admin_base(fake), 'http://192.168.100.131:18097')
            self.assertEqual(self.mod.Handler.player_base(fake), 'http://192.168.100.131:%s' % self.mod.PLAYER_PORT)
        fake.headers = {'Host': '192.168.100.131:18097'}
        self.assertEqual(self.mod.Handler.client_base(fake), 'http://192.168.100.131:18097')

    def test_preferred_lan_host_skips_vpn_tun_address(self):
        fcntl = types.ModuleType('fcntl')
        def fake_ioctl(fd, req, buf):
            nm = buf.split(b'\0', 1)[0].decode()
            ip = {'wlan0': '192.168.1.109', 'tun0': '10.10.14.1'}[nm]
            return b'\0' * 20 + socket.inet_aton(ip) + b'\0' * 14
        fcntl.ioctl = fake_ioctl
        class FakeSock:
            def fileno(self): return 1
            def getsockname(self): return ('10.10.14.1', 5555)
            def close(self): pass
        with patch.dict(sys.modules, {'fcntl': fcntl}), \
             patch.object(self.mod.socket, 'if_nameindex', return_value=[(1, 'tun0'), (2, 'wlan0')]), \
             patch.object(self.mod.socket, 'socket', return_value=FakeSock()), \
             patch.object(self.mod.socket, 'getaddrinfo', return_value=[]):
            self.assertEqual(self.mod._lan_interface_ipv4s(), ['192.168.1.109'])
            self.mod._LAN_HOST_CACHE.update(ts=0, host='')
            self.assertEqual(self.mod.preferred_lan_host(), '192.168.1.109')
            self.assertTrue(self.mod._is_virtual_iface('tun0'))
            self.assertFalse(self.mod._is_virtual_iface('wlan0'))


if __name__ == '__main__':
    unittest.main()
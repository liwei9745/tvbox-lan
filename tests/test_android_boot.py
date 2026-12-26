"""Android boot lifecycle tests use temporary resources and random ports."""
import importlib.util, os, shutil, sys, tempfile, socket, time, urllib.request, unittest
from unittest.mock import Mock, patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


class BootTests(unittest.TestCase):
    def test_start_health_stop_release(self):
        def free():
            s=socket.socket();s.bind(("127.0.0.1",0));p=s.getsockname()[1];s.close();return p
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ), patch.object(sys, "path", list(sys.path)):
            res = Path(d) / "res"
            for name in ("admin", "player"):
                shutil.copytree(ROOT / name, res / name, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
            spec=importlib.util.spec_from_file_location("boot_fixture",ROOT/"apps/tvbox-lan-android/app/src/main/python/tvbox_boot.py");m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
            p1,p2=free(),free(); starter = Mock()
            m.boot(str(res),d,p1,p2,False,starter);time.sleep(.25)
            self.assertIs(sys.modules["tvbox_admin"].JSDEV_STARTER, starter.call)
            starter.call.assert_not_called()
            self.assertTrue(m.active())
            self.assertEqual(urllib.request.urlopen(f"http://127.0.0.1:{p1}/api/state",timeout=2).status,200)
            self.assertEqual(urllib.request.urlopen(f"http://127.0.0.1:{p2}/health",timeout=2).status,200)
            starter.call.assert_not_called()
            m.stop();time.sleep(.15)
            for port in (p1,p2):
                with self.assertRaises(Exception): urllib.request.urlopen(f"http://127.0.0.1:{port}/",timeout=.3)

if __name__=="__main__": unittest.main()
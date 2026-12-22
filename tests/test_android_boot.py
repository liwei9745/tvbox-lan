"""Android boot lifecycle tests use temporary resources and random ports."""
import importlib.util, tempfile, socket, time, urllib.request, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


class BootTests(unittest.TestCase):
    def test_start_health_stop_release(self):
        def free():
            s=socket.socket();s.bind(("127.0.0.1",0));p=s.getsockname()[1];s.close();return p
        with tempfile.TemporaryDirectory() as d:
            res=Path(d)/"res"; (res/"admin").mkdir(parents=True); (res/"player").mkdir()
            for src,dst in [(ROOT/"admin/admin.py",res/"admin/admin.py"),(ROOT/"admin/source_catalog.py",res/"admin/source_catalog.py"),(ROOT/"admin/runtime_checks.py",res/"admin/runtime_checks.py"),(ROOT/"admin/source_network.py",res/"admin/source_network.py"),(ROOT/"admin/shells.py",res/"admin/shells.py"),(ROOT/"admin/portable_backup.py",res/"admin/portable_backup.py"),(ROOT/"player/player.py",res/"player/player.py"),(ROOT/"player/runner.py",res/"player/runner.py")]:
                if src.exists(): dst.write_bytes(src.read_bytes())
            import shutil; shutil.copytree(ROOT/"player/base",res/"player/base",dirs_exist_ok=True)
            spec=importlib.util.spec_from_file_location("boot_fixture",ROOT/"apps/tvbox-lan-android/app/src/main/python/tvbox_boot.py");m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
            p1,p2=free(),free();m.boot(str(res),d,p1,p2,False);time.sleep(.25)
            self.assertTrue(m.active())
            self.assertEqual(urllib.request.urlopen(f"http://127.0.0.1:{p1}/api/state",timeout=2).status,200)
            self.assertEqual(urllib.request.urlopen(f"http://127.0.0.1:{p2}/health",timeout=2).status,200)
            m.stop();time.sleep(.15)
            for port in (p1,p2):
                with self.assertRaises(Exception): urllib.request.urlopen(f"http://127.0.0.1:{port}/",timeout=.3)

if __name__=="__main__": unittest.main()
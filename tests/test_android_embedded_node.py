# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class AndroidEmbeddedNodeContractTests(unittest.TestCase):
    def test_native_bridge_and_workflows(self):
        nb = (ROOT / "apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/NodeBridge.kt").read_text(encoding="utf-8")
        for s in ("System.loadLibrary(\"node\")", "TVBOX_JSDEV_EMBEDDED", "JSDEV_HOST", "NODE_OPTIONS", "startNodeWithArguments"):
            self.assertIn(s, nb)
        cm = (ROOT / "apps/tvbox-lan-android/app/src/main/cpp/CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn("libnode.so", cm)
        wf = (ROOT / ".github/workflows/android.yml").read_text(encoding="utf-8")
        self.assertIn("nodejs-mobile-android-24.24.0-0.zip", wf)
        self.assertIn("nodejs-mobile-android-lite-24.24.0-0.zip", wf)
        self.assertIn("NODE_RUNTIME", wf)
        self.assertIn("inputs.node_runtime || 'full'", wf)
        rwf = (ROOT / ".github/workflows/release-all.yml").read_text(encoding="utf-8")
        self.assertIn("nodejs-mobile-android-24.24.0-0.zip", rwf)
        self.assertNotIn("nodejs-mobile-android-lite-24.24.0-0.zip", rwf)
        self.assertIn("tools/verify_android_apks.py", wf)
        self.assertIn("lib/%s/libnode.so", rwf)
        for a in ("arm64-v8a", "armeabi-v7a", "x86_64"): self.assertIn(a, wf)

    def test_embedded_worker_threads_paths(self):
        w = (ROOT / "tools/jsdev/worker.mjs").read_text(encoding="utf-8")
        self.assertIn("function runIsolatedThread", w)
        self.assertIn("TVBOX_JSDEV_EMBEDDED", w)
        self.assertIn("__confluxWorker", w)
        self.assertIn("args: args.slice(1)", w)
        c = (ROOT / "tools/jsdev/conflux-run.mjs").read_text(encoding="utf-8")
        self.assertIn("parentPort.postMessage", c)
        self.assertIn("workerData.args", c)
        h = (ROOT / "tools/jsdev/lib/catvod-host.mjs").read_text(encoding="utf-8")
        self.assertIn("syncFetch", h)
        self.assertTrue((ROOT / "tools/jsdev/lib/sync-http.mjs").exists())
        self.assertTrue((ROOT / "tools/jsdev/lib/sync-http-worker.mjs").exists())

    def test_stopping_service_ends_embedded_node_process(self):
        svc = (ROOT / "apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/ServerService.kt").read_text(encoding="utf-8")
        manifest = (ROOT / "apps/tvbox-lan-android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn('android:process=":server"', manifest)
        destroy = svc.split("override fun onDestroy()", 1)[1].split("// Method is resolved by Android 15", 1)[0]
        python_stop = destroy.index('bootModule?.callAttr("stop")')
        super_destroy = destroy.index("super.onDestroy()")
        node_process_stop = destroy.index("Process.killProcess(Process.myPid())")
        self.assertLess(python_stop, super_destroy)
        self.assertLess(super_destroy, node_process_stop)


if __name__ == "__main__":
    unittest.main()

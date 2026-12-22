"""Isolated P1 lifecycle policy regressions; no services or network."""
import importlib.util, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))

def load(name):
    path = ROOT / "admin" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name + "_test_import", path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

state = load("service_state")
policy = load("service_policy")
sync = load("service_sync")

class LifecyclePolicyTests(unittest.TestCase):
    def test_restart_counter_and_uptime(self):
        with patch.dict(state._STATE, {"started_at":None,"restarts":0,"last_error":"","last_action":"","stopped_by_user":False}, clear=True):
            state.mark_started(); state.mark_error("x"); state.mark_started("restart")
            st = state.status()
            self.assertEqual(st["restarts"], 1); self.assertGreaterEqual(st["uptime_ms"], 0); self.assertEqual(st["last_error"], "")
            state.mark_error("boom"); self.assertEqual(state.status()["last_error"], "boom")
            state.mark_stopped("manual"); self.assertTrue(state.status()["stopped_by_user"])
            state.mark_started("restart"); state.mark_started("restart"); self.assertEqual(state.status()["restarts"], 3)
    def test_failure_counter_respects_limit(self):
        state.clear_uptime_for_tests()
        self.assertEqual(state.record_failure(3), "retry")
        self.assertEqual(state.record_failure(3), "retry")
        self.assertEqual(state.record_failure(3), "limit-reached")
        state.clear_failures()
    def test_auto_recover_disabled_is_blocking(self):
        self.assertEqual(state.recovery_decision(0, 0, auto_recover=False), "auto-recover-disabled")
        state.clear_uptime_for_tests()
        self.assertEqual(state.record_failure(3, auto_recover=False), "auto-recover-disabled")
        self.assertEqual(state.status()["last_failures"], 1)
    def test_bounded_recovery_and_manual_stop(self):
        self.assertEqual(state.recovery_decision(0, 0), "retry")
        self.assertEqual(state.recovery_decision(3, 3), "limit-reached")
        self.assertEqual(state.recovery_decision(0, 0, stopped_by_user=True), "manual-stop")
        self.assertEqual(state.wait_before_retry(1), 2.0)
        self.assertEqual(state.wait_before_retry(6), 30.0)
    def test_preferences_validation_and_path(self):
        self.assertIsNone(policy.validate_service_settings({"max_retries": 9}))
        self.assertIsNone(policy.validate_service_settings({"start_at_boot": "yes"}))
        self.assertEqual(policy.validate_service_settings({"auto_recover": False, "max_retries": 2}), {"auto_recover": False, "max_retries": 2})
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, ROOT=d):
            self.assertEqual(policy.save_service_settings({"max_retries": 2})["max_retries"], 2)
            self.assertFalse(policy.service_settings()["start_at_boot"])
    def test_runtime_specific_action_boundaries(self):
        self.assertFalse(policy.service_actions({"kind":"docker"})["canStop"])
        self.assertTrue(policy.service_actions({"kind":"android"})["canRestart"])
        self.assertTrue(policy.service_actions({"kind":"server-linux"})["canBoot"])
        with patch.object(policy, "docker_control_available", return_value=False):
            self.assertIsNone(policy.docker_command("restart"))
        with patch.object(policy, "docker_control_available", return_value=True):
            self.assertEqual(policy.docker_command("restart")[-2:], ["tvbox-admin", "tvbox-player"])
            self.assertIsNone(policy.docker_command("rm"))
    def test_android_15_fgs_limit(self):
        self.assertFalse(policy.android_fgs_policy(34)["limited"])
        p = policy.android_fgs_policy(35)
        self.assertTrue(p["limited"]); self.assertEqual(p["limitHours"], 6); self.assertFalse(p["bootAutostartSupported"])
    def test_sync_removes_userinfo_and_rejects_non_http(self):
        self.assertEqual(sync.normalize_peer("https://user:pass@nas.example:8443/"), "https://nas.example:8443")
        self.assertEqual(sync.normalize_peer("javascript:alert(1)"), "")
        self.assertEqual(sync.normalize_peer("ftp://nas"), "")
    def test_sync_digest_conflicts_and_removed_files(self):
        with tempfile.TemporaryDirectory() as d:
            import hashlib
            from pathlib import Path
            Path(d, "data").mkdir()
            Path(d, "data", "sites.json").write_text("local", encoding="utf-8")
            remote = {"data/sites.json": hashlib.sha256(b"remote").hexdigest(), "data/new.json": hashlib.sha256(b"x").hexdigest()}
            result = sync.compare_digests(remote, d)
            self.assertEqual(result["changed"], ["data/sites.json"])
            self.assertEqual(result["new"], ["data/new.json"])
            self.assertTrue(result["conflict"])
            self.assertTrue(result["conflict"])
    def test_sync_status_has_no_credential(self):
        with tempfile.TemporaryDirectory() as d:
            rec = sync.record(d, "nas", "abc", 2, "ok")
            self.assertEqual(rec["result"], "ok")
            self.assertNotIn("password", str(sync.public_status(d)))

    def test_android15_disables_boot_autostart(self):
        import sys
        with patch.object(sys, "getandroidapilevel", return_value=34, create=True):
            self.assertTrue(policy.service_actions({"kind": "android"})["canBoot"])
        with patch.object(sys, "getandroidapilevel", return_value=35, create=True):
            self.assertFalse(policy.service_actions({"kind": "android"})["canBoot"])

    def test_restart_counter_persists_across_state_reload(self):
        with tempfile.TemporaryDirectory() as d:
            state.clear_uptime_for_tests()
            state.mark_started("start"); state.mark_started("restart"); state.save_counter(d)
            self.assertTrue(os.path.isfile(os.path.join(d, "data", "service_state.json")))
            state.clear_uptime_for_tests(); self.assertEqual(state.status()["restarts"], 0)
            self.assertEqual(state.load_counter(d), 1)
            self.assertEqual(state.status()["restarts"], 1)

if __name__ == "__main__": unittest.main()

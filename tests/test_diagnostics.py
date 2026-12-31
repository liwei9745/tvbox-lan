"""Offline contracts for the sanitized local diagnostics report."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_cms_search_gate import load_admin


class DiagnosticsReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.m = load_admin(tmp.name)
        Path(self.m.DATA).mkdir(parents=True, exist_ok=True)

    def report(self, *, sites, config_error=None, player=True, pc=None, free=512 * 1024 * 1024):
        config = patch.object(self.m, "load_cfg", side_effect=config_error) if config_error else patch.object(
            self.m, "load_cfg", return_value={"sites": sites, "proxy": "http://user:SECRET@proxy.invalid/"})
        with config, patch.object(self.m, "update_runtime", return_value={"kind": "server-linux", "label": "Linux 独立服务端"}), \
                patch.object(self.m.runtime_checks, "ready", return_value=player) as ready, \
                patch.object(self.m, "load_parsecheck", return_value=(pc or {"running": False, "results": {}})), \
                patch.object(self.m.shutil, "disk_usage", return_value=SimpleNamespace(free=free)):
            result = self.m.diagnostics_report()
        return result, ready

    @staticmethod
    def checks(report):
        return {item["id"]: item for item in report["checks"]}

    def test_healthy_local_state_is_sanitized_and_does_not_probe_sources(self):
        report, ready = self.report(sites=[
            {"key": "sample", "name": "SECRET_NAME", "api": "https://example.invalid/SECRET",
             "token": "SECRET_TOKEN"}], pc={"running": False, "results": {"sample": {}}})
        self.assertEqual(report["summary"]["status"], "ok")
        self.assertEqual(report["sources"], {"total": 1, "missingApi": 0, "duplicateKeys": 0, "emptyKeys": 0})
        self.assertEqual(self.checks(report)["sources"]["status"], "ok")
        self.assertEqual(self.checks(report)["player"]["status"], "ok")
        self.assertEqual(self.checks(report)["data"]["status"], "ok")
        self.assertEqual(self.checks(report)["browser"]["status"], "info")
        self.assertEqual(report["browserProbe"], {"configured": bool(self.m.BROWSER_PROBE)})
        self.assertEqual(report["appVersion"], self.m.RELEASE_VERSION)
        serialized = json.dumps(report, ensure_ascii=False)
        for secret in ("SECRET", "example.invalid", "proxy.invalid", "sample"):
            self.assertNotIn(secret, serialized)
        self.assertIn("TVBox-LAN 诊断摘要", report["text"])
        self.assertIn("未访问真实源或外部探针", report["text"])
        self.assertEqual(ready.call_args.args[0], self.m.PLAYER_INTERNAL)

    def test_warnings_are_counted_and_preserve_safe_fixed_reasons(self):
        report, _ = self.report(sites=[
            {"key": "dup", "api": "./a.py"}, {"key": "dup", "api": ""}], player=False,
            pc={"running": False, "results": {}, "error": "SECRET upstream failure"}, free=10 * 1024 * 1024)
        checks = self.checks(report)
        self.assertEqual(report["summary"]["status"], "warn")
        self.assertEqual(report["summary"]["counts"]["warn"], 4)
        self.assertEqual(checks["sources"]["status"], "warn")
        self.assertEqual(report["sources"], {"total": 2, "missingApi": 1, "duplicateKeys": 1, "emptyKeys": 0})
        self.assertEqual(checks["player"]["status"], "warn")
        self.assertEqual(checks["data"]["status"], "warn")
        self.assertEqual(checks["parse"]["status"], "warn")
        self.assertNotIn("SECRET", json.dumps(report, ensure_ascii=False))

    def test_config_failure_is_error_and_never_echoes_exception_text(self):
        report, _ = self.report(sites=[], config_error=RuntimeError("SECRET-CONFIG"), pc={
            "running": False, "results": {}, "error": "SECRET-ERROR"})
        checks = self.checks(report)
        self.assertEqual(report["summary"]["status"], "error")
        self.assertEqual(checks["sources"]["status"], "error")
        self.assertEqual(checks["parse"]["status"], "warn")
        self.assertNotIn("SECRET", json.dumps(report, ensure_ascii=False))

    def test_running_parse_is_datetime_free_informational_state(self):
        report, _ = self.report(sites=[], pc={"running": True, "done": 2, "total": 5, "results": {}})
        check = self.checks(report)["parse"]
        self.assertEqual(check["status"], "info")
        self.assertIn("2 / 5", check["detail"])

    def test_get_route_uses_local_report_without_network(self):
        source = (ROOT / "admin" / "admin.py").read_text(encoding="utf8")
        self.assertIn('if path == "/api/diagnostics":\n                return self.send_json(diagnostics_report())', source)


if __name__ == "__main__":
    unittest.main()

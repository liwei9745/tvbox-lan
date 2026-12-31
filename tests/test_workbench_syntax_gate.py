"""Phase 16 gate: workbench scripts are parsed before browser smoke starts."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WorkbenchSyntaxGateTests(unittest.TestCase):
    def test_script_covers_classic_and_module_workbench_scripts(self):
        script = (ROOT / "scripts/check_workbench_js.sh").read_text(encoding="utf8")
        for needle in ("set -euo pipefail", "find admin -maxdepth 1 -name \"*.js\" -type f",
                       "node --check \"$f\"", "find admin/assets -name \"*.js\" -type f",
                       "node --input-type=module --check", "workbench syntax OK"):
            self.assertIn(needle, script)
        assets = list((ROOT / "admin/assets").rglob("*.js"))
        self.assertGreaterEqual(len(assets), 40)
        self.assertTrue((ROOT / "admin/qrcode.js").is_file())
        self.assertTrue((ROOT / "admin/hls.min.js").is_file())

    def test_js_syntax_job_runs_workbench_gate(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf8")
        job = workflow.split("  js-syntax:", 1)[1]
        self.assertIn("bash scripts/check_workbench_js.sh", job)
        self.assertNotIn("continue-on-error", job)

    def test_browser_smoke_runs_responsive_suites(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf8")
        job = workflow.split("  browser-smoke:", 1)[1].split("  gecko-spike:", 1)[0]
        self.assertIn("needs: js-syntax", job)
        for name in ("test_responsive_p0_ui.py", "test_responsive_p1_ui.py", "test_responsive_p2_ui.py"):
            self.assertIn(name, job)
        self.assertNotIn("continue-on-error", job)


if __name__ == "__main__":
    unittest.main()

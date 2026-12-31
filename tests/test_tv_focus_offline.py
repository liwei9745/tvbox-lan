# -*- coding: utf-8 -*-
"""Regression checks for the offline TV audit; no daemon or working data."""
import json
import os
import unittest

import tv_focus_audit as audit


class OfflineFixtureTests(unittest.TestCase):
    def test_reject_network_and_mutations(self):
        origin = audit.ORIGIN
        fixture = audit.Fixture(3)
        for method, url, body in [
            ("GET", "https://other.invalid/api/state", None),
            ("GET", origin + ".invalid/assets/core.js", None),
            ("GET", origin + "/assets/../app.html", None),
            ("GET", origin + "/assets/presets/example.json", None),
            ("GET", origin + "/api/unknown", None),
            ("GET", origin + "/api/state?action=delete", None),
            ("POST", origin + "/api/dedupe", '{"apply":true}'),
            ("POST", origin + "/api/dedupe?apply=1", "{}"),
            ("POST", origin + "/api/stage", "{}"),
            ("POST", origin + "/api/sites", "{}"),
            ("POST", origin + "/api/import-inbox", "{}"),
            ("DELETE", origin + "/api/state", None),
        ]:
            with self.subTest(method=method, url=url):
                self.assertIsNone(fixture.lookup(method, url, body))
        response = fixture.lookup("POST", origin + "/api/dedupe", "{}")
        self.assertEqual(len(response["similar"]) + len(response["api"]), 3)
        self.assertEqual(fixture.lookup("GET", origin + "/api/runtime", None), audit.RUNTIME)

    def test_static_snapshot_is_run_scoped_and_fails_closed(self):
        from unittest.mock import Mock, patch
        route = Mock()
        route.request.method = "GET"
        route.request.url = audit.ORIGIN + "/assets/tv-nav.js"
        route.request.post_data = None
        assets = {}
        audit.Fixture(1, assets).handle(route)
        self.assertIn(b"initTvNav", route.fulfill.call_args.kwargs["body"])
        with patch.object(audit.Path, "read_bytes", side_effect=PermissionError("private")):
            audit.Fixture(2, assets).handle(route)
            self.assertEqual(route.fulfill.call_count, 2)
            fresh = audit.Fixture(0)
            fresh.handle(route)
            route.abort.assert_called_once()
            self.assertEqual(fresh.events, ["asset-unreadable"])

    def test_graph_budget_and_missing_return(self):
        nodes = [{"id": str(i), "text": str(i), "zone": "page"} for i in range(11)]
        nodes[10]["zone"] = "bottomnav"
        edges = {str(i): {"ArrowDown": {"to": str(i+1), "guided": True}} for i in range(10)}
        graph = dict(nodes=nodes, edges=edges, defaultId="0", defaultText="0", sw=960)
        result = audit.analyze(graph)
        self.assertEqual(result["deckDist"], 10)
        self.assertEqual(result["hard"], [{"text": "9", "dist": 9}])
        self.assertEqual(result["hardPaths"], {"9": ["ArrowDown"]*9})
        self.assertEqual(result["maxAnyDeckDist"], 10)
        self.assertEqual(result["steps"]["other"]["9"], 9)
        self.assertEqual([x["dist"] for x in result["longReturns"]], [10, 9, 8, 7])
        del edges["9"]
        result = audit.analyze(graph)
        self.assertIsNone(result["deckDist"])
        self.assertEqual(len(result["noReturn"]), 10)
        self.assertEqual(len(result["traps"]), 10)
        self.assertEqual(len(result["unreachable"]), 1)
        graph["defaultId"] = None
        self.assertTrue(audit.analyze(graph)["defaultMissing"])

    def test_matrix_enumeration(self):
        from unittest.mock import patch
        expected = {
            "backup": (0, 1, 5, 6, 21), "stage": (0, 1, 4, 5, 17),
            "import": (0, 1, 6, 7, 25), "dedupe": (0, 1, 3, 4, 13),
            "toggles": (0, 1, 8, 9, 197), "library": (0, 1, 6, 7, 24),
        }
        with patch.object(audit, "audit_case", side_effect=lambda _, *args, assets: args):
            self.assertEqual(list(audit.matrix(None)), [
                (route, count, theme, viewport)
                for theme in ("classic", "apple")
                for viewport in ((960, 540), (1280, 720), (1920, 1080))
                for route, counts in expected.items() for count in counts
            ])

    def test_incomplete_matrix_does_not_leak_exceptions(self):
        from unittest.mock import patch
        with patch.object(audit, "audit_case", side_effect=ValueError("private:fixture")):
            case = next(audit.matrix(None))
        self.assertEqual(case["events"], ["incomplete:ValueError"])
        self.assertEqual(audit.summary([case])["events"], 1)
        self.assertNotIn("private", json.dumps(case))


class OfflineBrowserTests(unittest.TestCase):
    """Small real-browser smoke in discovery. Use --offline for the full diagnostic report."""

    @classmethod
    def setUpClass(cls):
        required = os.getenv("TVBOX_REQUIRE_BROWSER_TESTS") == "1"
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            if required:
                raise
            raise unittest.SkipTest("Playwright not installed")
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        try:
            cls.browser = audit.chromium(pw)
        except Error:
            if required:
                raise
            raise unittest.SkipTest("No local Chromium browser available")
        cls.addClassCleanup(cls.browser.close)

    def test_cli_is_offline_by_default_and_outputs_diagnostics(self):
        from unittest.mock import patch
        import io
        import sys

        case = {"states": [], "events": ["blocked-request"]}
        with patch.object(sys, "argv", ["audit", "--json", "test.json"]), \
                patch.object(audit, "authorized") as live, \
                patch.object(audit, "matrix", return_value=[case]), \
                patch("playwright.sync_api.sync_playwright"), \
                patch.object(audit, "chromium") as launch, \
                patch.object(audit.Path, "write_text") as write, \
                patch.object(sys, "stdout", io.StringIO()):
            launch.return_value.__enter__.return_value.version = "test"
            self.assertEqual(audit.main(), 1)
            live.assert_not_called()
            report = json.loads(write.call_args.args[0])
        self.assertEqual(report["cases"], [case])
        self.assertEqual(report["summary"]["events"], 1)

    def test_intercept_and_redact(self):
        fixture = audit.Fixture(1)
        with self.browser.new_context(offline=True, service_workers="block") as context:
            fixture.attach(context)
            page = context.new_page()
            page.set_content('<main id="page"><button id="private" value="private">private</button></main>'
                             '<div style="position:fixed;inset:0;background:black"></div>')
            page.evaluate("""async origin => {
                document.querySelector("button").focus();
                console.error("private");
                await fetch("https://external.invalid/private").catch(()=>{});
                await fetch(origin+"/api/import-inbox", {method:"POST",body:"private"}).catch(()=>{});
            }""", audit.ORIGIN)
            graph = page.evaluate(audit.JS, True)
            self.assertEqual(fixture.events.count("blocked-request"), 2)
            self.assertIn("error", fixture.events)
            self.assertNotIn("private", json.dumps([fixture.events, graph]))
            self.assertEqual(audit.analyze(graph)["occluded"], ["f0:button"])

    def test_real_workbench(self):
        for route, count, theme, viewport in [
            ("backup", 21, "classic", (1280, 720)),
            ("stage", 17, "apple", (960, 540)),
            ("import", 25, "classic", (960, 540)),
            ("dedupe", 13, "apple", (1920, 1080)),
            ("toggles", 197, "classic", (1280, 720)),
            ("library", 24, "apple", (1920, 1080)),
            ("backup", 0, "apple", (960, 540)),
            ("backup", 0, "classic", (1280, 720)),
            ("import", 7, "apple", (1920, 1080)),
            ("stage", 1, "classic", (1920, 1080)),
            ("import", 6, "apple", (1280, 720)),
            ("dedupe", 4, "classic", (1280, 720)),
        ]:
            with self.subTest(route=route, count=count, theme=theme, viewport=viewport):
                case = audit.audit_case(self.browser, route, count, theme, viewport)
                self.assertEqual(case["events"], [])
                states = case["states"]
                expected = ["first" if count else "empty"]
                if route != "library" and count > audit.SIZES[route]:
                    if count > 2*audit.SIZES[route]:
                        expected.append("middle")
                    expected.append("last")
                    if route == "dedupe":
                        expected.append("recheck")
                    expected.extend(["back", "refresh"])
                self.assertEqual([s["state"] for s in states], expected)
                for state in states:
                    self.assertGreater(state["pageNodes"], 0)
                    self.assertEqual(state["issues"], [], state["state"])
                    self.assertFalse(state["defaultMissing"])
                    self.assertIsNotNone(state["deckDist"])
                    self.assertEqual(state["noReturn"], [])
                    self.assertEqual(state["traps"], [])
                    self.assertEqual(state["unreachable"], [])
                    self.assertEqual(state["occluded"], [])
                    grouped = state["steps"]
                    self.assertEqual(sum(map(len, grouped.values())), state["pageNodes"])
                    self.assertLessEqual(state["maxAnyDeckDist"], 6)
                stats = audit.summary([case])
                counts = stats["hardByRouteState"][route]
                self.assertEqual(stats["hard"], sum(sum(v.values()) for v in counts.values()))
                self.assertEqual(stats["initialDeckDist"], max(s["deckDist"] for s in states
                                                               if s["state"] in ("first", "empty", "refresh")))
                if route in ("backup", "stage", "import", "dedupe"):
                    self.assertTrue(states[0]["steps"]["frequent"])
                self.assertNotIn("http", json.dumps(case))


if __name__ == "__main__":
    unittest.main()

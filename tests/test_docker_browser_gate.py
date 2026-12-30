"""Run as `python3 - --smoke` inside the candidate image; unit tests need no browser."""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock


def verify_render(chromium):
    browser = chromium.launch(headless=True, timeout=30_000)
    try:
        page = browser.new_page(offline=True, service_workers="block")
        page.set_default_timeout(10_000)
        page.set_content("""<!doctype html>
            <main id="result">pending</main>
            <script>document.getElementById("result").textContent = "rendered-" + (6 * 7)</script>
        """)
        result = page.locator("#result")
        if result.inner_text() != "rendered-42" or not result.is_visible():
            raise RuntimeError("offline Chromium page did not render the expected text")
        if not result.screenshot().startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("offline Chromium screenshot failed")
        print(f"Chromium {browser.version}: offline script, layout and screenshot OK")
    finally:
        browser.close()


class DockerBrowserGateTests(unittest.TestCase):
    def test_browser_install_is_mandatory(self):
        root = Path(__file__).resolve().parents[1]
        dockerfile = (root / "server/Dockerfile").read_text(encoding="utf-8")
        install = dockerfile.split("RUN pip install", 1)[1].split("\n\n", 1)[0]
        self.assertIn("-r /tmp/requirements-browser.txt", install)
        self.assertIn("&& python3 -m playwright install --with-deps --only-shell chromium", install)
        self.assertNotIn("||", install)

    def test_both_images_must_pass_before_publication(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/server.yml").read_text(encoding="utf-8")
        verify, publish = workflow.split("\n  publish:")
        for platform in ("linux/amd64", "linux/arm64"):
            self.assertIn("- platform: " + platform, verify)
        self.assertIn("platforms: ${{ matrix.platform }}", verify)
        self.assertIn("load: true", verify)
        self.assertIn("push: false", verify)
        for forbidden in ("packages: write", "docker push", "continue-on-error", "|| true"):
            self.assertNotIn(forbidden, verify)
        steps = ("docker run", "--pull=never", "--network none", "--entrypoint python3",
                 "- --smoke", "< tests/test_docker_browser_gate.py", "docker save",
                 "actions/upload-artifact")
        positions = [verify.index(step) for step in steps]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("needs: verify", publish)
        self.assertNotIn("always()", publish)
        self.assertNotIn("docker/build-push-action", publish)
        self.assertIn("for arch in amd64 arm64", publish)
        self.assertLess(publish.index("docker load"), publish.index("docker push"))
        self.assertLess(publish.index("docker push"), publish.index("imagetools create"))

    def test_launch_error_is_not_downgraded(self):
        chromium = MagicMock()
        chromium.launch.side_effect = RuntimeError("missing browser")
        with self.assertRaisesRegex(RuntimeError, "missing browser"):
            verify_render(chromium)

    def test_render_failure_aborts_and_closes_browser(self):
        chromium = MagicMock()
        browser = chromium.launch.return_value
        result = browser.new_page.return_value.locator.return_value
        for text, visible, screenshot in (("pending", True, b""), ("rendered-42", False, b""),
                                          ("rendered-42", True, b"invalid")):
            with self.subTest(text=text, visible=visible):
                browser.reset_mock()
                result.inner_text.return_value = text
                result.is_visible.return_value = visible
                result.screenshot.return_value = screenshot
                with self.assertRaises(RuntimeError):
                    verify_render(chromium)
                browser.close.assert_called_once_with()


if __name__ == "__main__":
    if sys.argv[1:] == ["--smoke"]:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            verify_render(playwright.chromium)
    else:
        unittest.main()

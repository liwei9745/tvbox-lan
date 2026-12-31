import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_android_app import verify_dashboard, verify_runtime


TV = "com.liwei9745.tvboxlan"
MOBILE = TV + ".mobile"
MARKERS = '<node text="源总数：3"/><node content-desc="快速开始"/>'


def runtime(edition):
    return {
        "kind": "android",
        "androidEdition": edition,
        "androidAbi": "x86_64",
        "tvMode": edition == "tv",
    }


def dump(package, children, outside="", view="android.webkit.WebView"):
    return (
        f'<hierarchy><node class="{view}" package="{package}">'
        f'{children}</node>{outside}</hierarchy>'
    )


class RuntimeTests(unittest.TestCase):
    def test_valid_editions(self):
        verify_runtime(runtime("mobile"), "mobile")
        verify_runtime(runtime("tv"), "tv")

    def test_missing_fields(self):
        for edition in ("mobile", "tv"):
            for field in runtime(edition):
                with self.subTest(edition=edition, missing=field):
                    data = runtime(edition)
                    del data[field]
                    with self.assertRaises(ValueError):
                        verify_runtime(data, edition)

    def test_wrong_fields(self):
        for edition, other in (("mobile", "tv"), ("tv", "mobile")):
            for field, value in (("kind", "desktop"), ("androidAbi", "arm64-v8a"),
                                 ("androidEdition", other)):
                with self.subTest(edition=edition, field=field), self.assertRaises(ValueError):
                    verify_runtime({**runtime(edition), field: value}, edition)

    def test_tv_mode_requires_exact_boolean(self):
        for edition, expected in (("mobile", False), ("tv", True)):
            for value in (not expected, int(expected), str(expected).lower(), None):
                with self.subTest(edition=edition, value=value), self.assertRaises(ValueError):
                    verify_runtime(dict(runtime(edition), tvMode=value), edition)


class DashboardTests(unittest.TestCase):
    def test_nested_markers_and_combined_labels(self):
        for edition, package in (("tv", TV), ("mobile", MOBILE)):
            with self.subTest(edition=edition):
                verify_dashboard(dump(package, f'<node>{MARKERS}</node>'), edition)
                verify_dashboard(dump(package, '<node text="源总数 3 快速开始"/>'), edition)
                verify_dashboard(dump(package, '<node content-desc="源总数快速开始"/>'), edition)

    def test_wrong_package_or_edition(self):
        for edition, package in (("tv", MOBILE), ("mobile", TV), ("tv", "other.app"), ("tv", "")):
            with self.subTest(package=package), self.assertRaises(ValueError):
                verify_dashboard(dump(package, MARKERS), edition)

    def test_waiting_blank_and_incomplete_pages(self):
        for children in ('', '<node text="正在等待服务启动"/>', '<node text="源总数"/>',
                         '<node content-desc="快速开始"/>', '<node resource-id="源总数快速开始"/>'):
            with self.subTest(children=children), self.assertRaises(ValueError):
                verify_dashboard(dump(TV, children), "tv")

    def test_blank_or_malformed_dump(self):
        for xml in ("", "  ", "<hierarchy/>", dump(TV, MARKERS)[:-1]):
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                verify_dashboard(xml, "tv")

    def test_markers_must_be_inside_webview(self):
        for xml in (
            dump(TV, MARKERS, view="android.widget.FrameLayout"),
            dump(TV, "", outside=MARKERS),
            dump(TV, '<node text="源总数"/>', outside='<node content-desc="快速开始"/>'),
        ):
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                verify_dashboard(xml, "tv")


if __name__ == "__main__":
    unittest.main()

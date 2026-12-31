import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_android_app import verify_dashboard, verify_media_result, verify_runtime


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


class MediaResultTests(unittest.TestCase):
    provider = "83.0.4103.106"
    message = "自检通过：已验证静音样例请求和时长，未验证实际源播放。"
    suffix = f" · WebView {provider} · 524 ms"
    result = message + suffix

    def test_complete_result_in_either_label(self):
        for edition, package in (("tv", TV), ("mobile", MOBILE)):
            for attr in ("text", "content-desc"):
                with self.subTest(edition=edition, attr=attr):
                    xml = dump(package, f'<node {attr}="{self.result}"/>')
                    elapsed = verify_media_result(xml, edition, self.provider)
                    self.assertIs(type(elapsed), int)
                    self.assertEqual(elapsed, 524)

    def test_wrapped_result_across_nested_labels(self):
        xml = dump(MOBILE, (
            '<node text="本机 WebView 自检"/>'
            '<node><node text="自检通过：已验证静音样例请求和时长，&#10;未验证实际源播放。"/>'
            '<node content-desc="·WebView 120.0.6099.43·"/><node text="37ms"/></node>'
        ))
        self.assertEqual(verify_media_result(xml, "mobile", "120.0.6099.43"), 37)

    def test_wrong_package_or_edition(self):
        label = f'<node text="{self.result}"/>'
        for edition, package in (("tv", MOBILE), ("mobile", TV), ("tv", "other.app"), ("tv", "")):
            with self.subTest(edition=edition, package=package), self.assertRaises(ValueError):
                verify_media_result(dump(package, label), edition, self.provider)

    def test_evidence_must_be_in_one_app_webview(self):
        label = f'<node text="{self.result}"/>'
        message = f'<node text="{self.message}"/>'
        suffix = f'<node content-desc="{self.suffix}"/>'
        for xml in (
            "", "<hierarchy/>", dump(TV, label)[:-1],
            dump(TV, label, view="android.widget.FrameLayout"),
            dump(TV, "", outside=label),
            dump(TV, f'<node package="{MOBILE}" text="{self.result}"/>'),
            dump(TV, "", outside=f'<node class="android.webkit.WebView" package="other.app">{label}</node>'),
            dump(TV, message, outside=f'<node class="android.webkit.WebView" package="{TV}">{suffix}</node>'),
            dump(TV, f'<node resource-id="{self.result}"/>'),
        ):
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                verify_media_result(xml, "tv", self.provider)

    def test_matching_placeholder_is_not_a_provider_version(self):
        for provider in ("", "unknown", "83.0", "83x0x4103x106"):
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                result = self.result.replace(self.provider, provider)
                verify_media_result(dump(TV, f'<node text="{result}"/>'), "tv", provider)

    def test_incomplete_or_unrelated_feedback(self):
        for feedback in (
            "仅检查内置静音样例，不联网、不检测你的源。",
            "正在验证本机页面加载、媒体请求与时长…",
            "未观察到样例请求" + self.suffix,
            "自检通过：已验证静音样例请求和时长。" + self.suffix,
            self.message + "其他状态" + self.suffix,
            self.message + " · 524 ms",
            self.result.replace(self.provider, "83.0.4103.107"),
            self.result.replace(self.provider, self.provider + "0"),
            self.result.replace(self.provider, "83x0x4103x106"),
            self.result.removesuffix(" · 524 ms"),
            self.result.removesuffix(" ms"),
            self.result.replace("524", "-1"),
            self.result.replace("524", "5.24"),
        ):
            with self.subTest(feedback=feedback), self.assertRaises(ValueError):
                verify_media_result(dump(TV, f'<node text="{feedback}"/>'), "tv", self.provider)


if __name__ == "__main__":
    unittest.main()

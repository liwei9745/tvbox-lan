import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_android_app import require_tv_focus, verify_dashboard, verify_media_result, verify_probe_defaults, verify_runtime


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


class ProbeDefaultsTests(unittest.TestCase):
    def test_require_explicit_android_defaults_and_no_address(self):
        clean = dict(ok=True, platform="android", configured=False, parseBridgeConfigured=False,
                     available=False, base="")
        verify_probe_defaults(clean)
        for key in clean:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                verify_probe_defaults({k: v for k, v in clean.items() if k != key})
        for changed in ({"configured": 0}, {"parseBridgeConfigured": True}, {"available": True},
                        {"base": "https://fixture.invalid"}, {"platform": "docker"}, {"ok": False}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                verify_probe_defaults(dict(clean, **changed))


class TvFocusTests(unittest.TestCase):
    more = "[1570,952][1870,1050]"
    browser = "[1200,410][1510,500]"
    check = "[780,490][1140,580]"

    @staticmethod
    def button(text, bounds, *, desc="", children="", package=TV, focused="true",
               clickable="true", enabled="true"):
        return (
            f'<node class="android.widget.Button" package="{package}" bounds="{bounds}" '
            f'focused="{focused}" clickable="{clickable}" enabled="{enabled}" '
            f'text="{text}" content-desc="{desc}">{children}</node>'
        )

    @staticmethod
    def drawer(children):
        return (
            f'<node class="android.view.View" package="{TV}" bounds="[840,0][1920,1080]">'
            f'<node package="{TV}" text="更多页面" bounds="[870,20][1100,90]"/>'
            f'{children}</node>'
        )

    def test_focused_control_or_its_label(self):
        for action, label, bounds in (
            ("more", "更多页面", self.more), ("more", "更多", self.more),
            ("browser", "浏览器嗅探", self.browser), ("check", "本机 WebView 自检", self.check),
        ):
            for attr in ("text", "content-desc"):
                child = f'<node package="{TV}" {attr}="{label}" bounds="{bounds}"/>'
                direct = self.button(label, bounds) if attr == "text" else self.button("", bounds, desc=label)
                for button in (direct, self.button("", bounds, children=child)):
                    with self.subTest(action=action, button=button):
                        xml = dump(TV, self.drawer(button) if action == "browser" else button)
                        self.assertIsNone(require_tv_focus(xml, action))

    def test_nested_webview_is_one_control_not_two(self):
        inner = f'<node class="android.webkit.WebView" package="{TV}" focused="true">'
        target = self.button("更多", self.more)
        require_tv_focus(dump(TV, inner + target + "</node>"), "more")
        with self.assertRaises(ValueError):
            require_tv_focus(dump(TV, inner + target + target + "</node>"), "more")

    def test_browser_focus_must_be_inside_the_more_drawer(self):
        outside = self.button("浏览器嗅探", "[0,410][96,500]")
        target = self.button("浏览器嗅探", self.browser)
        for children in (self.drawer("") + outside, self.drawer(outside), self.drawer("") + target, target):
            with self.subTest(children=children), self.assertRaises(ValueError):
                require_tv_focus(dump(TV, children), "browser")

    def test_visible_target_does_not_prove_focus(self):
        other = self.button("刷新", "[390,490][670,580]")
        target = self.button("本机 WebView 自检", self.check, focused="false")
        for children in (target, other + target, self.button("本机 WebView 自检", self.check) + other):
            with self.subTest(children=children), self.assertRaises(ValueError):
                require_tv_focus(dump(TV, children), "check")

    def test_focused_parent_cannot_borrow_a_clickable_child_label(self):
        target = self.button("浏览器嗅探", self.browser, focused="false")
        for bounds in ("[840,0][1920,1080]", self.browser):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                parent = self.button("", bounds, children=target)
                require_tv_focus(dump(TV, self.drawer(parent)), "browser")

    def test_only_the_tv_webview_can_supply_focus_and_label(self):
        more = self.button("更多", self.more)
        foreign = f'<node package="{MOBILE}" text="更多" bounds="{self.more}"/>'
        for xml in (
            "", "<hierarchy/>", dump(TV, more)[:-1],
            dump(MOBILE, more), dump(TV, more, view="android.widget.FrameLayout"),
            dump(TV, "", outside=more), dump(TV, self.button("更多", self.more, package=MOBILE)),
            dump(TV, self.button("", self.more, children=foreign)),
        ):
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                require_tv_focus(xml, "more")

    def test_inactive_or_wrong_control(self):
        for button in (
            self.button("更多", self.more, clickable="false"),
            self.button("更多", self.more, enabled="false"),
            self.button("更多页面设置", self.more),
            self.button("浏览器嗅探", self.more),
        ):
            with self.subTest(button=button), self.assertRaises(ValueError):
                require_tv_focus(dump(TV, button), "more")

    def test_bounds_must_be_valid_and_in_the_expected_region(self):
        for bounds in ("", "bad", "[900,490][900,580]", "[900,580][1140,490]",
                       "[-1,490][300,580]", "[1700,490][1921,580]", self.more):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                require_tv_focus(dump(TV, self.button("本机 WebView 自检", bounds)), "check")
        for bounds in ("[100,952][400,1050]", "[1570,50][1870,150]", "[1570,952][1870,1081]"):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                require_tv_focus(dump(TV, self.button("更多", bounds)), "more")


class MediaResultTests(unittest.TestCase):
    provider = "83.0.4103.106"
    message = "自检通过：已验证静音样例请求和时长，未验证实际源播放。"
    manifests = " · 离线 HLS / DASH、伪媒体与拒绝检查通过。"
    suffix = f" · WebView {provider} · 524 ms" + manifests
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
            '<node content-desc="·WebView 120.0.6099.43·"/><node text="37ms · 离线 HLS / DASH、"/>'
            '<node text="伪媒体与拒绝检查通过。"/></node>'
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
            self.result.removesuffix(self.manifests),
            self.result.replace("伪媒体与拒绝检查通过", "伪媒体与拒绝检查失败"),
            self.result.replace("HLS / DASH", "HLS"),
            self.result.replace(" · 524 ms", ""),
            self.result.replace(" ms", ""),
            self.result.replace("524", "-1"),
            self.result.replace("524", "5.24"),
        ):
            with self.subTest(feedback=feedback), self.assertRaises(ValueError):
                verify_media_result(dump(TV, f'<node text="{feedback}"/>'), "tv", self.provider)


if __name__ == "__main__":
    unittest.main()

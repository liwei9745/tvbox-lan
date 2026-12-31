# -*- coding: utf-8 -*-
"""Headless preset import tests with synthetic, manually settled API responses."""
import json
import os
import re
import unittest
from pathlib import Path
from urllib.parse import urlsplit

try:
    from playwright.sync_api import Error, expect, sync_playwright
except ImportError:
    if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
        raise
    sync_playwright = None

ASSETS = Path(__file__).resolve().parents[1] / "admin" / "assets"
ORIGIN = "http://preset-import.test"
SECRET_URL = "https://demo:secret-password@fixture.invalid/index.js.md5?token=secret-token"

PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="/assets/tokens.css">
<link rel="stylesheet" href="/assets/components.css">
<link rel="stylesheet" href="/assets/pages.css">
<main id="page"></main>
<script>
window.qrcode = () => ({addData(){}, make(){}, createImgTag(){return "";}});
window.pending = [];
window.requests = [];
window.metaRefreshes = 0;
window.refreshSourceMeta = async () => { metaRefreshes++; return 42; };
window.fetch = async (path, opt) => {
  const body = opt?.body ? JSON.parse(opt.body) : null;
  requests.push({path, body});
  if (path === "/api/source-catalog") return Response.json({presets:PRESET_FIXTURE});
  if (path === "/api/runtime") return Response.json({kind:"test", capabilities:{nodeRunner:true}});
  if (path === "/api/health/summary") return Response.json({items:[{key:"saved-js", sourceType:"js"}]});
  if (path === "/api/js/scan") return Response.json({ok:true});
  if (path === "/api/import-pair" || path === "/api/import-inbox" ||
      path === "/api/import-js" || path === "/api/import-url" || path === "/api/import-preset") {
    return new Promise(resolve => pending.push((data, status) => resolve(Response.json(data, {status}))));
  }
  throw Error("Unexpected mock path: " + path);
};
</script>
<script type="module">
  import importPage from "/assets/pages/import.js";
  importPage(document.querySelector("#page"));
  window.remount = () => importPage(document.querySelector("#page"));
</script>"""


@unittest.skipUnless(sync_playwright, "Playwright is required for preset import browser tests")
class PresetImportUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = sync_playwright().start()
        cls.addClassCleanup(p.stop)
        if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
            cls.browser = p.chromium.launch()
            cls.addClassCleanup(cls.browser.close)
            return
        for channel in (None, "chrome", "msedge"):
            try:
                cls.browser = p.chromium.launch(channel=channel)
                break
            except Error:
                continue
        else:
            raise unittest.SkipTest("No local Chromium browser is available")
        cls.addClassCleanup(cls.browser.close)

    def page(self, presets, width=375, tv=False, height=740):
        page = self.browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda error: errors.append(error))
        self.addCleanup(lambda: self.assertEqual(errors, []))

        def route(handler):
            url = urlsplit(handler.request.url)
            if url.netloc != "preset-import.test":
                return handler.abort()
            if url.path == "/":
                html = PAGE.replace("PRESET_FIXTURE", json.dumps(presets))
                if tv:
                    html = html.replace('Response.json({kind:"test", capabilities:{nodeRunner:true}})',
                                        'Response.json({kind:"test", tvMode:true, capabilities:{nodeRunner:true}})')
                    html = html.replace('  import importPage from "/assets/pages/import.js";\n  importPage(document.querySelector("#page"));',
                                        '  import { initTvNav } from "/assets/tv-nav.js";\n  import importPage from "/assets/pages/import.js";\n  await initTvNav();\n  importPage(document.querySelector("#page"));')
                return handler.fulfill(content_type="text/html", body=html)
            if url.path.startswith("/assets/"):
                asset = ASSETS / url.path.removeprefix("/assets/")
                if asset.is_file():
                    return handler.fulfill(path=str(asset))
            return handler.abort()

        page.route("**/*", route)
        page.goto(ORIGIN)
        expect(page.locator("#presetList input")).to_have_count(len(presets))
        return page

    @staticmethod
    def release(page, data, status=200):
        page.wait_for_function("pending.length === 1")
        page.evaluate("([data, status]) => pending.shift()(data, status)", [data, status])

    def upload(self, page, files):
        page.click("#importPhoneUploadBtn")
        self.release(page, {"id": "batch", "kind": "file", "url": ORIGIN + "/import-upload?id=batch"})
        self.release(page, {"status": "done", "kind": "file", "files": files})

    def test_phone_file_confirm_only_saved_names_once(self):
        page = self.page([])
        files = [{"original": "<img>.json", "name": "saved-1.json", "size": 42},
                 {"original": "test.py", "name": "saved-2.py", "size": 2048}]
        self.upload(page, files)
        box = page.locator("#importPairBox")
        expect(box).to_contain_text("尚未导入")
        expect(box).to_contain_text("<img>.json")
        expect(box.locator("img")).to_have_count(0)
        expect(box).to_contain_text("42 B")
        expect(box).to_contain_text("2 个文件")
        self.assertFalse(page.evaluate("requests.some(r => /import-inbox|scan/.test(r.path))"))
        page.eval_on_selector("#importPairConfirm", "b => { b.click(); b.click(); }")
        expect(box).to_contain_text("正在导入")
        self.assertEqual(page.evaluate("requests.filter(r=>r.path==='/api/import-inbox').map(r=>r.body)"),
                         [{"origin": "手机扫码上传", "only": ["saved-1.json", "saved-2.py"]}])
        self.release(page, {"results": [{"status": "imported", "key": "saved-js"},
                                        {"status": "invalid", "reason": SECRET_URL}]})
        expect(box).to_contain_text("部分成功")
        expect(box).to_contain_text("失败 1")
        self.assertNotIn("secret-token", page.inner_text("body"))
        self.assertEqual(page.evaluate("requests.filter(r=>r.path==='/api/js/scan').length"), 1)

    def test_phone_rejects_invalid_batches_and_cancelled_confirm(self):
        page = self.page([])
        good = {"name": "saved.json", "size": 10}
        for batch in (None, [], [None], [good, good], [good, {}], [{"name": "../path.json", "size": 1}],
                      [{"name": " ", "size": 10}], [{"name": "saved.json", "size": 0}]):
            self.upload(page, batch)
            expect(page.locator("#importPairBox")).to_contain_text("清单无效")
            expect(page.locator("#importPairConfirm")).to_have_count(0)
        self.upload(page, [good])
        page.evaluate("window.oldConfirm = document.querySelector('#importPairConfirm')")
        page.click("#importPairClose")
        expect(page.locator("#importPairBox")).to_contain_text("收件箱")
        expect(page.locator("#importPhoneUploadBtn")).to_be_focused()
        page.evaluate("oldConfirm.click()")
        self.assertFalse(page.evaluate("requests.some(r=>/import-inbox|scan/.test(r.path))"))

    def test_phone_late_start_poll_confirm_and_changed_input(self):
        page = self.page([])
        start = {"id": "x", "url": ORIGIN + "/import-pair?id=x"}
        page.click("#importPairBtn")
        page.wait_for_function("pending.length === 1")
        page.keyboard.press("Escape")
        self.release(page, start)
        self.assertEqual(page.evaluate("pending.length"), 0)
        page.click("#importPairBtn")
        self.release(page, start)
        page.fill("#impUrl", "new value")
        self.release(page, {"kind": "text", "status": "done", "text": "old"})
        expect(page.locator("#impUrl")).to_have_value("new value")
        page.click("#importPairBtn")
        self.release(page, start)
        page.wait_for_function("pending.length === 1", timeout=3000)
        page.evaluate("remount()")
        page.fill("#impUrl", "next page")
        self.release(page, {"kind": "text", "status": "done", "text": "late"})
        expect(page.locator("#impUrl")).to_have_value("next page")
        self.upload(page, [{"name": "saved.json", "size": 10}])
        page.click("#importPairConfirm")
        page.evaluate("remount()")
        self.release(page, {"results": [{"status": "imported", "key": "saved-js"}]})
        expect(page.locator("#importPairBox")).to_be_empty()
        self.assertFalse(page.evaluate("requests.some(r=>/summary|scan/.test(r.path))"))
        self.assertEqual(page.evaluate("metaRefreshes"), 0)

    def test_phone_pending_timer_and_observer_dispose_on_same_tab_reentry(self):
        page = self.page([])
        page.evaluate("""() => {
            const timeout = window.setTimeout, cancel = window.clearTimeout;
            const disconnect = MutationObserver.prototype.disconnect;
            window.removed = 0; window.cleared = false;
            MutationObserver.prototype.disconnect = function(){ removed++; return disconnect.call(this); };
            window.setTimeout = (fn, ms, ...args) => {
                const id = timeout(fn, ms, ...args);
                if(ms === 1500) window.pollTimer = id;
                return id;
            };
            window.clearTimeout = id => {
                if(id && id === window.pollTimer) window.cleared = true;
                cancel(id);
            };
        }""")
        page.click("#importPhoneUploadBtn")
        self.release(page, {"id": "batch", "url": ORIGIN + "/import-upload?id=batch"})
        self.release(page, {"status": "pending"})
        page.wait_for_function("!!window.pollTimer", timeout=3000)
        page.evaluate("remount()")
        page.wait_for_function("cleared && removed > 0", timeout=3000)
        self.assertEqual(page.evaluate("requests.filter(r => r.path === '/api/import-pair').length"), 2)

    def test_phone_failed_confirm_has_no_retry_or_sensitive_output(self):
        page = self.page([])
        self.upload(page, [{"name": "saved.json", "size": 42}])
        page.click("#importPairConfirm")
        self.release(page, {"error": SECRET_URL}, 409)
        expect(page.locator("#importPairBox")).to_contain_text("导入失败")
        expect(page.locator("#importPairConfirm")).to_have_count(0)
        expect(page.locator("#importPairClose")).to_be_focused()
        self.assertNotIn("secret-token", page.inner_text("body"))
        self.assertFalse(page.evaluate("requests.some(r=>/summary|scan/.test(r.path))"))

    def test_progress_tracks_request_settlement_and_sanitizes_outcomes(self):
        presets = [
            {"id": "mixed", "name": "测试配置", "format": "tvbox-json", "url": "https://fixture.invalid/config"},
            {"id": "js", "name": "测试脚本", "format": "index-js-md5", "url": SECRET_URL},
            {"id": "fail", "name": SECRET_URL, "format": "tvbox-json", "url": SECRET_URL},
            {"id": "empty", "name": "测试空结果", "format": "tvbox-json", "url": "https://fixture.invalid/empty"},
        ]
        page = self.page(presets, width=320)
        action = page.get_by_role("button", name="导入选中接口", exact=True)
        log = page.get_by_role("log", name="预设导入日志")
        progress = page.get_by_role("progressbar", name="预设导入进度")
        expect(progress).to_be_hidden()
        action.click()
        expect(page.locator("#presetMsg")).to_contain_text("请先勾选")
        page.get_by_role("button", name="全选", exact=True).press("Enter")
        action.press("Enter")
        expect(progress).to_have_attribute("max", "4")
        expect(progress).to_have_attribute("value", "0")
        expect(log).to_contain_text("1/4 测试配置：开始导入")
        expect(page.locator("#presetImport")).to_be_disabled()
        expect(page.locator("#presetList input").first).to_be_disabled()

        self.release(page, {"results": [
            {"status": "imported", "key": "config", "file": SECRET_URL, "reason": SECRET_URL},
            {"status": "duplicate", "reason": SECRET_URL},
            {"status": "skipped", "reason": SECRET_URL},
            {"status": "invalid", "reason": "HTTP Error 404 for " + SECRET_URL},
        ]})
        expect(progress).to_have_attribute("value", "1")
        expect(log).to_contain_text("测试配置：部分成功（新增/更新 1 条，重复 1 条，跳过 1 条，失败 1 条）")
        expect(log).to_contain_text("接口地址不存在（404）")
        expect(log).to_contain_text("2/4 测试脚本：开始导入")
        self.release(page, {"ok": True, "added": [{"key": "saved-js", "name": SECRET_URL, "api": SECRET_URL}],
                            "items": [{"status": "local", "file": SECRET_URL}]})
        expect(progress).to_have_attribute("value", "2")
        expect(log).to_contain_text("测试脚本：成功（新增/更新 1 条）")
        self.release(page, {"error": "certificate has expired at " + SECRET_URL}, 502)
        expect(progress).to_have_attribute("value", "3")
        expect(log).to_contain_text("预设接口 3：失败（失败 1 条）")
        expect(log).to_contain_text("请检查设备日期和时间")
        self.release(page, {"results": []})
        expect(progress).to_have_attribute("value", "4")
        expect(progress).to_have_attribute("aria-valuetext", "已处理 4 / 4 个接口")
        expect(log).to_contain_text("测试空结果：已跳过（跳过 1 条）")
        expect(log.get_by_role("listitem")).to_have_count(8)
        expect(page.locator("#presetMsg")).to_have_text("预设接口处理完毕：新增/更新 2 条，重复 1 条，跳过 2 条，失败 2 条。")
        expect(action).to_be_enabled()
        expect(page.locator("#presetList input").first).to_be_enabled()
        self.assertNotRegex(page.locator("#page").inner_text(), r"secret-(?:token|password)|fixture\.invalid")
        page.wait_for_function("requests.some(x => x.path === '/api/js/scan') && metaRefreshes === 1")
        scans = page.evaluate("requests.filter(x => x.path === '/api/js/scan')")
        self.assertEqual(scans[0]["body"]["keys"], ["saved-js"])
        js_import = page.evaluate("requests.find(x => x.path === '/api/import-js').body")
        self.assertEqual(js_import, {"urls": [SECRET_URL], "origin": "预设接口目录", "sourceName": "测试脚本"})
        self.assertTrue(page.locator("#presetCard").evaluate("el => el.scrollWidth <= el.clientWidth + 1"))

    def test_tv_legacy_webview_imports_all_presets_and_survives_navigation(self):
        presets = [{"id": str(i), "name": "电视预设 %d" % i, "format": "bundled-tvbox"} for i in range(1, 16)]
        page = self.page(presets, width=1280, tv=True)
        # HK1 WebView 83 predates Element.replaceChildren. No traffic leaves this fixture.
        page.evaluate("delete Element.prototype.replaceChildren")
        page.locator("#presetAll").focus()
        page.keyboard.press("Enter")
        expect(page.locator("#presetCount")).to_have_text("已选 15 / 15")
        page.keyboard.press("ArrowRight")
        expect(page.locator("#presetImport")).to_be_focused()
        page.keyboard.press("Enter")
        bar = page.locator("#presetProgress")
        expect(bar).to_be_visible(timeout=1500)
        expect(bar).to_have_attribute("max", "15")
        expect(bar).to_have_attribute("value", "0")
        expect(page.locator("#presetMsg")).to_contain_text("电视预设 1")
        expect(page.locator("#presetElapsed")).to_contain_text("已用 1 秒", timeout=3500)
        self.assertEqual(page.evaluate("pending.length"), 1)
        self.release(page, {"error": "HTTP Error 404"}, 404)
        expect(bar).to_have_attribute("value", "1")
        page.evaluate("async () => (await import('/assets/pages/import.js')).default(document.querySelector('#page'))")
        expect(page.locator("#presetList input:checked")).to_have_count(15)
        expect(page.locator("#presetImport")).to_be_disabled()
        expect(bar).to_have_attribute("value", "1")
        expect(page.locator("#presetLog")).to_contain_text("电视预设 1：失败")
        for i in range(2, 16):
            self.release(page, {"results": [{"status": "duplicate"}]})
            expect(bar).to_have_attribute("value", str(i))
        expect(page.locator("#presetMsg")).to_contain_text("重复 14 条，跳过 0 条，失败 1 条")
        expect(page.locator("#presetImport")).to_be_enabled()
        self.assertEqual(page.evaluate("requests.filter(x => x.path === '/api/import-preset').map(x => x.body.id)"),
                         [str(i) for i in range(1, 16)])

    def test_preset_unexpected_setup_failure_unlocks_retry(self):
        page = self.page([{"id": "one", "name": "测试", "format": "bundled-tvbox"}])
        page.locator("#presetAll").click()
        page.evaluate("() => { document.querySelector('#presetLog ul').appendChild = () => { throw Error('fixture'); }; }")
        page.locator("#presetImport").click()
        expect(page.locator("#presetMsg")).to_contain_text("导入中断")
        expect(page.locator("#presetImport")).to_be_enabled()
        expect(page.locator("#presetAll")).to_be_enabled()
        expect(page.locator("#presetList input")).to_be_enabled()
        self.assertEqual(page.evaluate("pending.length"), 0)
        page.evaluate("delete document.querySelector('#presetLog ul').appendChild")
        page.locator("#presetImport").click()
        self.release(page, {"results": []})
        expect(page.locator("#presetMsg")).to_contain_text("预设接口处理完毕")

    def test_tv_remote_can_focus_and_toggle_preset_checkbox(self):
        presets = [{"id": "tv-1", "name": "电视预设", "format": "tvbox-json", "url": "https://fixture.invalid/tv"}]
        page = self.page(presets, width=1280, tv=True)
        expect(page.locator("html")).to_have_class(re.compile(r"\btv-mode\b"))
        # ArrowDown from 全选 must skip controls inside the closed advanced <details> and land on the preset item.
        page.locator("#presetAll").focus()
        page.keyboard.press("ArrowDown")
        checkbox = page.locator("#presetList input[data-preset]")
        expect(checkbox).to_be_focused()
        page.keyboard.press("Enter")
        expect(checkbox).to_be_checked()
        expect(page.locator(".preset-item")).to_have_class(re.compile(r"(?:^|\s)on(?:\s|$)"))
        expect(page.locator("#presetCount")).to_have_text("已选 1 / 1")
        page.keyboard.press("Enter")
        expect(checkbox).not_to_be_checked()
        expect(page.locator("#presetCount")).to_have_text("已选 0 / 1")
        # With no focusable element left below, ArrowDown must scroll the page instead of getting stuck.
        page.evaluate("""() => {
            const b = document.createElement("button"); b.id = "tvLastControl"; b.textContent = "末项"; b.tabIndex = 0;
            document.querySelector("#page").appendChild(b);
            b.focus({preventScroll: true}); window.scrollTo(0, 0);
        }""")
        page.keyboard.press("ArrowDown")
        page.wait_for_function("window.scrollY > 0")


    def test_tv_quick_entry_reuses_preset_import_and_locks_duplicates(self):
        presets = [{"id": str(i), "name": "电视预设 %d" % i, "format": "bundled-tvbox"} for i in (1, 2)]
        mobile = self.page(presets, width=375)
        expect(mobile.locator("#tvPresetImport")).to_be_hidden()
        page = self.page(presets, width=1280, tv=True, height=720)
        quick = page.locator("#tvPresetImport")
        expect(quick).to_be_visible()
        # The standalone fixture keeps its original first focusable link; Down reaches the pair action, Right the shortcut.
        expect(page.locator('a[href="#/subscribe"]')).to_be_focused()
        page.keyboard.press("ArrowDown")
        expect(page.locator("#importPairBtn")).to_be_focused()
        page.keyboard.press("ArrowRight")
        expect(quick).to_be_focused()
        # Enter before selecting anything must reuse the original validation, without any request.
        page.keyboard.press("Enter")
        expect(page.locator("#presetMsg")).to_have_text("请先勾选要导入的接口。")
        expect(page.locator("#presetProgressText")).to_have_text("请先勾选要导入的接口")
        self.assertEqual(page.evaluate("pending.length"), 0)
        page.keyboard.press("ArrowDown")
        expect(page.locator("#presetAll")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#presetCount")).to_have_text("已选 2 / 2")
        page.keyboard.press("ArrowRight")
        expect(page.locator("#presetImport")).to_be_focused()
        page.keyboard.press("ArrowUp")
        expect(quick).to_be_focused()
        page.keyboard.press("Enter")
        page.wait_for_function("pending.length === 1")
        expect(page.locator("#presetProgress")).to_be_visible()
        expect(page.locator("#presetProgress")).to_have_attribute("max", "2")
        expect(quick).to_be_disabled()
        expect(quick).to_have_text("正在导入…")
        expect(page.locator("#presetImport")).to_be_disabled()
        expect(page.locator("#presetList input[data-preset]").first).to_be_disabled()
        # A repeated Enter on the shortcut while running must not queue a second batch.
        page.keyboard.press("Enter")
        self.assertEqual(page.evaluate("pending.length"), 1)
        self.release(page, {"results": [{"status": "duplicate"}]})
        expect(page.locator("#presetProgress")).to_have_attribute("value", "1")
        page.wait_for_function("pending.length === 1")
        self.release(page, {"results": [{"status": "duplicate"}]})
        expect(page.locator("#presetMsg")).to_contain_text("预设接口处理完毕")
        expect(quick).to_be_enabled()
        expect(quick).to_have_text("导入选中预设")
        expect(page.locator("#presetImport")).to_be_enabled()
        expect(page.locator("#presetImport")).to_have_text("导入选中接口")
        self.assertEqual(page.evaluate("requests.filter(x => x.path === '/api/import-preset').map(x => x.body.id)"),
                         ["1", "2"])


    def test_bundled_preset_uses_local_endpoint_and_label(self):
        presets = [{"id": "bundled-test", "name": "内置测试源", "format": "bundled-tvbox",
                    "file": "assets/presets/4k-av-jz.json", "siteKeys": ["4KAV"]}]
        page = self.page(presets)
        checkbox = page.get_by_role("checkbox", name="内置测试源 内置预设", exact=True)
        expect(checkbox).to_be_visible()
        # Clicking import with no selection must explain what is missing instead of staying at 等待开始.
        page.get_by_role("button", name="导入选中接口", exact=True).click()
        expect(page.locator("#presetMsg")).to_have_text("请先勾选要导入的接口。")
        expect(page.locator("#presetProgressText")).to_have_text("请先勾选要导入的接口")
        page.get_by_role("button", name="全选", exact=True).click()
        page.get_by_role("button", name="导入选中接口", exact=True).click()
        expect(page.locator("#presetRun")).to_have_class(re.compile(r"(?:^|\s)is-running(?:\s|$)"))
        expect(page.locator("#presetProgress")).to_be_visible()
        expect(page.locator("#presetProgressText")).to_have_text("已处理 0 / 1 个接口")
        expect(page.locator("#presetLog")).to_contain_text("内置测试源：开始导入")
        self.release(page, {"results": [{"status": "imported", "key": "4KAV", "name": "测试站点"}]})
        expect(page.locator("#presetMsg")).to_contain_text("新增/更新 1 条")
        expect(page.locator("#presetLog")).to_contain_text("内置测试源：成功（新增/更新 1 条）")
        expect(page.locator("#presetProgressText")).to_have_text("已处理 1 / 1 个接口")
        expect(page.locator("#presetRun")).not_to_have_class(re.compile(r"(?:^|\s)is-running(?:\s|$)"))
        request = page.evaluate("requests.find(x => x.path === '/api/import-preset').body")
        self.assertEqual(request, {"id": "bundled-test", "origin": "预设接口目录", "sourceName": "内置测试源"})
        self.assertFalse(page.evaluate("requests.some(x => x.path === '/api/import-url')"))

    def test_log_is_bounded_and_resets_for_next_run(self):
        presets = [{"id": f"test-{i}", "name": f"测试预设 {i}", "format": "tvbox-json",
                    "url": f"https://fixture.invalid/{i}"} for i in range(1, 23)]
        page = self.page(presets)
        log = page.get_by_role("log", name="预设导入日志")
        page.get_by_role("button", name="全选", exact=True).click()
        page.get_by_role("button", name="导入选中接口", exact=True).click()
        for _ in presets:
            self.release(page, {"results": [{"status": "duplicate"}]})
        expect(log.get_by_role("listitem")).to_have_count(40)
        expect(log.get_by_role("listitem").first).to_have_text("3/22 测试预设 3：开始导入")
        expect(log.get_by_role("listitem").last).to_have_text("22/22 测试预设 22：已跳过（重复 1 条）")
        expect(page.locator("#presetLogLimit")).to_be_visible()

        page.get_by_role("button", name="取消全选", exact=True).click()
        page.get_by_role("checkbox", name="测试预设 1 TVBox JSON", exact=True).check()
        page.get_by_role("button", name="导入选中接口", exact=True).click()
        expect(log.get_by_role("listitem")).to_have_count(1)
        expect(page.locator("#presetLogLimit")).to_be_hidden()
        expect(page.locator("#presetProgress")).to_have_attribute("value", "0")
        self.release(page, {"ok": True})
        expect(log).to_contain_text("未收到有效的导入结果")
        expect(page.locator("#presetProgress")).to_have_attribute("value", "1")


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""P0 browser regressions: touch floors, 320/landscape overflow, modal focus cycles.

Uses the real admin/app.html + CSS/JS with mock /api responses, so no running server is needed.
Run locally:  python -B -m unittest discover -s tests -p "test_responsive_p0_ui.py" -v
"""
import json
import os
import unittest
from pathlib import Path
from urllib.parse import urlsplit

try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    if os.environ.get("TVBOX_REQUIRE_BROWSER_TESTS") == "1":
        raise
    sync_playwright = None

ROOT = Path(__file__).resolve().parents[1]
ADMIN = ROOT / "admin"
ASSETS = ADMIN / "assets"
ORIGIN = "http://p0.test"

TOUCH_VIEWPORTS = [(390, 844), (600, 960), (768, 1024), (834, 1194), (1024, 768)]

STATE = {
    "sites": [
        {"key": "demo_ok", "name": "示例源 A", "status": "ok", "sourceType": "cms", "stage": "promoted", "rate": 98},
        {"key": "demo_client", "name": "示例源 B", "status": "client", "sourceType": "js", "stage": "candidate", "rate": 60},
    ],
    "stage": {"promoted": 1, "candidate": 1},
    "stats": {"sites": 2},
    "publish": {"published": 1},
    "split": {"ts": 0},
}
RESPONSES = {
    "/api/runtime": {"kind": "android", "label": "Android", "tvMode": False,
                     "capabilities": {"nodeRunner": False, "cmsDirect": True, "pythonRuntime": True}},
    "/api/state": STATE,
    "/api/health/summary": {"items": STATE["sites"], "total": 2, "counts": {"ok": 1, "client": 1}},
    "/api/governance": {"untested": 0, "dead": 0, "dead_pct": 0, "searchbad": 0, "unknown": 0, "engine_ok": 2},
    "/api/engine/scan": {"job": {"running": False, "done": 0, "total": 0},
                         "summary": {"engine_ok": 0, "media_ok": 0, "total": 0}, "updated": 0},
    "/api/browser/status": {"ok": True, "configured": False, "available": False, "error": "可选组件未启用"},
    "/api/update/check": {"ok": True, "hasUpdate": False, "current": "0.0.0", "latest": "0.0.0"},
    "/api/update/notice": {"ok": True, "hasUpdate": False, "pending": False, "checkedAt": 1},
    "/api/check/quick": {"running": False},
    "/api/tasks": {"items": [], "ts": 0},
}

FIXTURE = """<div id="p0-fixture" style="display:flex;flex-direction:column;gap:12px">
  <section class="card">
    <h3 class="card-title">P0 触控控件矩阵</h3>
    <div class="row">
      <button class="btn" type="button">主按钮</button>
      <button class="btn sm" type="button">小按钮</button>
      <button class="btn ghost sm" type="button">次按钮</button>
      <button class="icon-btn" type="button" aria-label="图标按钮">图标</button>
      <button class="chip" type="button">筛选</button>
      <button class="seg-btn on" type="button">分段</button>
      <button class="subtab on" type="button">标签</button>
      <button class="adv-tile" type="button"><span class="adv-tile-text"><span class="adv-tile-title">高级工具</span><span class="adv-tile-desc">说明文字</span></span></button>
    </div>
    <div class="row" style="margin-top:10px">
      <label class="field" style="flex:1 1 180px">文本<input type="text" value="示例"></label>
      <label class="field" style="flex:1 1 180px">选择<select><option>选项一</option><option>选项二</option></select></label>
      <label class="field" style="flex:1 1 180px">备注<textarea rows="2">备注</textarea></label>
    </div>
    <div class="row" style="margin-top:10px">
      <label class="row" style="gap:8px"><input type="checkbox" id="p0Chk"><span>整行复选框</span></label>
      <label class="row" style="gap:8px"><span>整行开关</span><span class="switch"><input type="checkbox"><i></i></span></label>
      <label class="switch" aria-label="独立开关"><input type="checkbox"><i></i></label>
    </div>
    <div class="row" style="margin-top:10px">
      <div class="theme-switch"><button type="button" aria-pressed="true">经典</button><button type="button" aria-pressed="false">Apple</button></div>
      <div class="help-menu" style="position:static;display:block;min-width:0;box-shadow:none;padding:0;border:0;background:transparent">
        <a href="#/help">使用指南</a>
        <div class="help-theme"><span class="help-theme-label">界面主题</span><div class="help-theme-opts"><button type="button" role="menuitemradio" aria-checked="true">经典</button><button type="button" role="menuitemradio" aria-checked="false">Apple</button></div></div>
      </div>
    </div>
  </section>
  <section class="card">
    <h3 class="card-title">卡片与表格操作</h3>
    <div class="lib-grid" style="grid-template-columns:minmax(0,1fr)">
      <article class="lib-card" style="max-width:100%">
        <label class="lib-check" aria-label="选择示例源"><input type="checkbox" class="lib-cb"></label>
        <div class="lib-head"><b>示例源</b></div>
        <div class="hint mono lib-key">demo_key</div>
        <div class="row lib-acts" style="gap:4px;margin-top:10px">
          <button class="btn ghost sm" type="button">详情</button>
          <button class="btn ghost sm" type="button">编辑</button>
          <button class="btn ghost sm" type="button">复制接口</button>
          <button class="btn ghost sm" type="button">拨测</button>
          <button class="btn ghost sm" type="button">删除</button>
          <button class="btn sm" type="button" style="margin-left:auto">转正</button>
        </div>
      </article>
    </div>
    <div class="scroll" style="margin-top:10px"><table class="tbl"><thead><tr><th>源</th><th>状态</th><th>操作</th></tr></thead><tbody><tr><td>示例源</td><td>可用</td><td><button class="btn sm" type="button">查看</button></td></tr></tbody></table></div>
    <div style="margin-top:10px"><button class="dir-picker-item" type="button">目录项</button></div>
  </section>
</div>"""

TARGET_SELECTOR = ", ".join([
    "button.btn", ".icon-btn", ".chip", ".seg-btn", ".subtab", ".nav a", ".quick-link",
    ".bottomnav .bn-item", ".help-menu a", ".theme-switch button", ".help-theme-opts button",
    ".dir-picker-item", ".adv-tile", "select",
    'input:not([type="checkbox"]):not([type="radio"]):not([type="hidden"]):not([type="file"]):not([type="range"])',
    "textarea", ".switch", ".lib-check",
    'label.row:has(input[type="checkbox"])', 'label.row:has(input[type="radio"])',
])

MEASURE_JS = """([sel, need]) => {
  const vis = (e) => { const cs=getComputedStyle(e); const r=e.getBoundingClientRect();
    return cs.display!=="none" && cs.visibility!=="hidden" && r.width>0 && r.height>0 && r.right>0 && r.left<innerWidth; };
  const els = [...document.querySelectorAll(sel)].filter(vis);
  const bad = [];
  for(const e of els){ const r=e.getBoundingClientRect(); const w=Math.round(r.width*10)/10, h=Math.round(r.height*10)/10;
    if(w < need - 0.1 || h < need - 0.1) bad.push({tag:e.tagName.toLowerCase(), cls:(e.className||"").toString().slice(0,28),
      w, h, text:(e.getAttribute("aria-label")||e.textContent||"").trim().slice(0,16)}); }
  const overflow = [...document.querySelectorAll("#p0-fixture *")].filter(e => !e.closest(".scroll") && vis(e) &&
    e.getBoundingClientRect().right > innerWidth + 1).slice(0, 5).map(e => (e.tagName.toLowerCase()+"."+((e.className||"").toString().split(" ")[0]||"")));
  return {coarse: matchMedia("(pointer: coarse)").matches, tap: getComputedStyle(document.documentElement).getPropertyValue("--tap-min").trim(),
    count: els.length, bad, pageScrollWidth: document.documentElement.scrollWidth, overflow};
}"""

DRAWER_JS = """async () => {
  const { drawer } = await import("/assets/ui.js");
  const opener = document.createElement("button");
  opener.id = "p0-opener"; opener.type = "button"; opener.textContent = "打开测试抽屉";
  opener.style.cssText = "position:fixed;left:8px;top:8px;z-index:9999";
  document.body.appendChild(opener); opener.focus();
  globalThis.__p0Drawer = drawer({ title: "焦点测试",
    body: '<button type="button" id="p0-d1">内容操作</button><a class="btn" href="#/help">帮助链接</a>',
    foot: '<button type="button" class="btn" id="p0-d2">底部操作</button>' });
}"""


@unittest.skipUnless(sync_playwright, "Playwright is required for responsive browser tests")
class ResponsiveP0UiTests(unittest.TestCase):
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

    def _open(self, width, height, touch):
        context = self.browser.new_context(viewport={"width": width, "height": height},
                                          is_mobile=touch, has_touch=touch, reduced_motion="reduce")
        self.addCleanup(context.close)
        errors, unexpected = [], []

        def handle(route):
            req = route.request
            url = urlsplit(req.url)
            path = url.path
            if url.netloc != "p0.test":
                unexpected.append(req.method + " " + req.url)
                return route.abort()
            if path in ("/", "/app"):
                return route.fulfill(path=ADMIN / "app.html", content_type="text/html; charset=utf-8")
            if path.startswith("/assets/"):
                file = (ADMIN / path[1:]).resolve()
                if ASSETS in file.parents and file.is_file():
                    mime = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                            ".svg": "image/svg+xml", ".ico": "image/x-icon", ".png": "image/png",
                            ".json": "application/json; charset=utf-8"}.get(file.suffix, "application/octet-stream")
                    return route.fulfill(path=file, content_type=mime)
            if path in RESPONSES:
                return route.fulfill(status=200, content_type="application/json; charset=utf-8",
                                     body=json.dumps(RESPONSES[path], ensure_ascii=False))
            if path.startswith("/api/"):
                unexpected.append(req.method + " " + path)
                return route.fulfill(status=200, content_type="application/json; charset=utf-8", body="{}")
            unexpected.append(req.method + " " + path)
            return route.fulfill(status=404, content_type="text/plain", body="not found")

        context.route("**/*", handle)
        page = context.new_page()
        self.addCleanup(page.close)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(ORIGIN + "/?nosse=1#/dashboard", wait_until="domcontentloaded", timeout=20000)
        page.wait_for_selector("#page .quick-link", timeout=15000)
        page.wait_for_timeout(350)
        return page, errors, unexpected

    def _inject_fixture(self, page):
        page.evaluate("(html) => document.querySelector('#page').insertAdjacentHTML('beforeend', html)", FIXTURE)
        page.wait_for_timeout(120)

    def test_phone_preview_wraps_long_names_and_respects_reduced_motion(self):
        for ui, width, height in (("classic", 320, 640), ("apple", 844, 390)):
            with self.subTest(ui=ui):
                page, errors, unexpected = self._open(width, height, True)
                page.route("**/api/runtime", lambda r: r.fulfill(json={"kind":"desktop"}))
                page.route("**/api/source-catalog", lambda r: r.fulfill(json={"presets":[]}))
                def pair(route):
                    if route.request.post_data_json["action"] == "start":
                        return route.fulfill(json={"id":"p", "kind":"file", "url":ORIGIN+"/pair"})
                    return route.fulfill(json={"kind":"file", "status":"done",
                                               "files":[{"name":"x" * 100 + ".json", "size":300}]})
                page.route("**/api/import-pair", pair)
                page.evaluate("""ui => {
                    document.documentElement.dataset.uiTheme = ui;
                    document.documentElement.style.fontSize = "150%";
                    window.qrcode = () => ({addData(){}, make(){}, createImgTag(){return "";}});
                    location.hash = "#/import";
                }""", ui)
                page.locator("#importPhoneUploadBtn").tap()
                page.wait_for_selector("#importPairConfirm", timeout=4000)
                self.assertTrue(page.locator("#importPairBox").evaluate("""box =>
                    box.scrollWidth <= box.clientWidth + 1 && box.getBoundingClientRect().right <= innerWidth + 1 &&
                    [...box.querySelectorAll("button")].every(b => b.offsetHeight >= 48 && b.offsetWidth >= 48 &&
                        getComputedStyle(b).animationName === "none" && getComputedStyle(b).transform === "none")"""))
                page.locator("#importPairClose").tap()
                self.assertIn("收件箱", page.inner_text("#importPairBox"))
                self.assertEqual(errors, [])
                self.assertEqual(unexpected, [])

    def test_narrow_review_wraps_long_source_name(self):
        page, errors, unexpected = self._open(320, 640, True)
        review = {"total":1,"asOf":"2026-12-31",
                  "counts":{"repeated_play_failure":0,"declining":1,"watch":0,"stable":0,"insufficient":0},
                  "items":[{"key":"fixture","name":"verylongname"*10,"reason":"declining","from":40,"to":10,"newFailures":3}]}
        page.route("**/api/health/trend?*", lambda r:r.fulfill(json={
            "days":[{"date":"2026-12-31","scored":1,"avg":10}], "review":review}))
        page.evaluate("location.hash = '#/trends'")
        page.wait_for_selector("#trendReview button")
        self.assertTrue(page.locator("#trendReview").evaluate("el=>el.scrollWidth<=el.clientWidth+1"))
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),321)
        self.assertEqual(errors + unexpected, [])

    def test_phone_and_desktop_switches_remain_unpaged(self):
        sites = [{"key": f"cms_{i:03}", "name": f"频道 {i:03}"} for i in range(1, 198)]
        for width, height, touch in ((390,844,True),(1280,720,False)):
            with self.subTest(width=width):
                page, errors, unexpected = self._open(width,height,touch)
                page.route(ORIGIN + "/api/state", lambda route: route.fulfill(json={"sites":sites}))
                page.evaluate("location.hash = '#/toggles'")
                page.wait_for_selector("#tgList [data-tg=cms_197]", state="attached", timeout=5000)
                self.assertEqual(page.locator("#tgList [data-tg]").count(), 197)
                self.assertFalse(page.is_visible("#tgPager"))
                self.assertFalse(page.is_visible("#tgTips"))
                page.fill("#tgQ", "cms_090")
                page.wait_for_function("document.querySelectorAll('#tgList [data-tg]').length === 1", timeout=5000)
                self.assertFalse(page.is_visible("#tgClear"))
                self.assertEqual(errors + unexpected, [])

    def test_touch_targets_at_phone_tablet_and_desktop(self):
        for width, height in TOUCH_VIEWPORTS:
            with self.subTest(width=width):
                page, errors, unexpected = self._open(width, height, True)
                self._inject_fixture(page)
                m = page.evaluate(MEASURE_JS, [TARGET_SELECTOR, 48])
                self.assertTrue(m["coarse"], "Playwright touch context must match pointer: coarse")
                self.assertEqual(m["tap"], "48px")
                self.assertEqual(m["bad"], [], "undersized touch targets at %dpx" % width)
                self.assertLessEqual(m["pageScrollWidth"], width + 1, "page horizontal overflow at %dpx" % width)
                self.assertEqual(m["overflow"], [], "fixture overflow at %dpx" % width)
                self.assertEqual(errors, [])
                self.assertEqual(unexpected, [])
        page, errors, unexpected = self._open(1440, 900, False)
        self._inject_fixture(page)
        m = page.evaluate(MEASURE_JS, [TARGET_SELECTOR, 44])
        self.assertFalse(m["coarse"])
        self.assertEqual(m["tap"], "44px")
        self.assertEqual(m["bad"], [], "undersized desktop targets (44px floor)")
        self.assertEqual(errors, [])
        self.assertEqual(unexpected, [])

    def test_no_horizontal_overflow_at_320_and_landscape_844(self):
        for width, height in ((320, 640), (844, 390)):
            with self.subTest(viewport=(width, height)):
                page, errors, unexpected = self._open(width, height, True)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width + 1,
                                     "real dashboard overflow at %dx%d" % (width, height))
                self._inject_fixture(page)
                m = page.evaluate(MEASURE_JS, [TARGET_SELECTOR, 48])
                self.assertLessEqual(m["pageScrollWidth"], width + 1, "fixture causes page overflow at %dx%d" % (width, height))
                self.assertEqual(m["overflow"], [], "fixture overflow at %dx%d" % (width, height))
                self.assertEqual(errors, [])
                self.assertEqual(unexpected, [])

    def _assert_inside(self, page, scope, label):
        for i in range(30):
            page.keyboard.press("Tab")
            inside = page.evaluate("(sel) => !!(document.activeElement && document.activeElement.closest(sel))", scope)
            self.assertTrue(inside, "%s: focus escaped after Tab %d" % (label, i + 1))

    def test_drawer_and_search_trap_focus_and_restore(self):
        page, errors, unexpected = self._open(1440, 900, False)
        # --- drawer ---
        page.evaluate(DRAWER_JS)
        page.wait_for_selector(".drawer.on", timeout=5000)
        self.assertTrue(page.evaluate("document.querySelector('.app').inert"))
        self.assertEqual(page.evaluate("document.querySelector('.app').getAttribute('aria-hidden')"), "true")
        self.assertTrue(page.evaluate("!!document.activeElement.closest('.drawer')"))
        self._assert_inside(page, ".drawer", "drawer")
        page.keyboard.press("Escape")
        page.wait_for_function("!document.querySelector('.drawer')", timeout=5000)
        self.assertEqual(page.evaluate("document.activeElement.id"), "p0-opener")
        self.assertFalse(page.evaluate("document.querySelector('.app').inert"))
        self.assertIsNone(page.evaluate("document.querySelector('.app').getAttribute('aria-hidden')"))
        self.assertEqual(page.evaluate("document.querySelectorAll('[inert]').length"), 0)
        page.evaluate("document.getElementById('p0-opener').remove()")
        # --- global search: Tab cycle + Escape restore ---
        page.focus("#btnHelp")
        page.keyboard.press("Control+k")
        page.wait_for_selector("#gsModal:not([hidden])", timeout=5000)
        page.wait_for_timeout(150)
        self.assertTrue(page.evaluate("document.querySelector('.app').inert"))
        self.assertEqual(page.evaluate("document.activeElement.id"), "gsInput")
        self.assertEqual(page.locator("#gsModal button:visible").count(), 0)
        self.assertEqual(page.locator("#gsList .gs-item").count(), 6)
        self._assert_inside(page, "#gsModal", "search")
        page.keyboard.press("Escape")
        page.wait_for_selector("#gsModal[hidden]", state="attached", timeout=5000)
        page.wait_for_timeout(250)
        self.assertEqual(page.evaluate("document.activeElement.id"), "btnHelp")
        self.assertFalse(page.evaluate("document.querySelector('.app').inert"))
        self.assertIsNone(page.evaluate("document.querySelector('.app').getAttribute('aria-hidden')"))
        # --- global search: Back closes and restores focus ---
        page.focus("#btnHelp")
        page.keyboard.press("Control+k")
        page.wait_for_selector("#gsModal:not([hidden])", timeout=5000)
        page.evaluate("history.back()")
        page.wait_for_selector("#gsModal[hidden]", state="attached", timeout=5000)
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate("document.activeElement.id"), "btnHelp")
        self.assertFalse(page.evaluate("document.querySelector('.app').inert"))
        # --- selecting a result closes and does not leave a search history marker ---
        page.focus("#btnHelp")
        page.keyboard.press("Control+k")
        page.wait_for_selector("#gsModal:not([hidden])", timeout=5000)
        page.locator(".gs-item").first.click()
        page.wait_for_selector("#gsModal[hidden]", state="attached", timeout=5000)
        page.wait_for_timeout(400)
        self.assertIsNone(page.evaluate("(history.state || {}).__tvboxSearch || null"))
        self.assertFalse(page.evaluate("document.querySelector('.app').inert"))
        self.assertEqual(errors, [])
        self.assertEqual(unexpected, [])


if __name__ == "__main__":
    unittest.main()

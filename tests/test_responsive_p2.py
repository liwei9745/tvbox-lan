# -*- coding: utf-8 -*-
"""P2 TV 10-foot contract tests (static)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class P2StaticContractTests(unittest.TestCase):
    def test_tv_10foot_layer_and_load_order(self):
        app = read("admin/app.html")
        order = ["touch.css?v=20261231c2", "tv.css?v=20261231d"]
        self.assertLess(app.index(order[0]), app.index(order[1]))
        self.assertIn("tv.css?v=20261231d", app)
        tv = read("admin/assets/tv.css")
        for needle in (
            "--tap-min:56px", "--tv-fs-body:20px", "--tv-pad:40px",
            "html.tv-mode body{font-size:var(--tv-fs-body);font-weight:500;line-height:1.55}",
            "html.tv-mode .content{padding:24px var(--tv-pad) calc(120px + env(safe-area-inset-bottom))",
            "html.tv-mode .topbar{background:var(--bg);padding:12px var(--tv-pad)",
            "html.tv-mode .topbar .eyebrow{display:none}",
            "html.tv-mode .sidebar{display:none!important}",
            "html.tv-mode .bottomnav{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;position:fixed",
            "background:var(--bg-deep);\n  border-top:1px solid var(--line)",
            "@supports (color: color-mix(in srgb, red 50%, blue)){",
            "html.tv-mode .bottomnav .bn-item.on{color:var(--text);border-color:var(--accent);background:var(--surface-3)}",
            "html.tv-mode .bottomnav .bn-item{position:relative;display:flex;flex-direction:row",
            "html.tv-mode .bottomnav .bn-item .ico{width:24px;height:24px}",
            "min-height:64px",
            "font-size:19px",
            'html[data-ui-theme="apple"].tv-mode .bottomnav{background:rgba(255,255,255,.92)',
            ".tv-more-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))",
            ".tv-more-item{display:flex;align-items:center;gap:12px;min-height:64px",
            "html.tv-mode .btn{font-size:var(--tv-fs-btn);min-width:56px;min-height:56px",
            'html.tv-mode .content .btn[style*="min-height"]{min-height:56px!important}',
            "html.tv-mode .btn.sm{font-size:var(--tv-fs-btn);min-height:56px",
            "html.tv-mode .switch{width:56px;height:56px",
            "html.tv-mode .help-grid{grid-template-columns:minmax(0,1fr)",
            "html.tv-mode #libChips .chip{min-height:56px",
            "html.tv-mode .content select,html.tv-mode .content textarea{min-height:56px;font-size:19px}",
            "html.tv-mode .tv-action-more{display:inline-flex}",
            "html.tv-mode .tv-secondary{display:none}",
            "html.tv-mode .tv-only{display:flex}",
            "html.tv-mode #resBody>tr:not(.tv-page-current){display:none}",
            "html.tv-mode #libGrid .lib-card:nth-child(n+7){display:none}",
            "html.tv-mode #libGrid.tv-show-all .lib-card{display:flex}",
            "html.tv-mode .tv-actions-open .tv-secondary{display:inline-flex}",
        ):
            self.assertIn(needle, tv)

    def test_tv_single_primary_navigation(self):
        app = read("admin/app.html")
        # TV (C 方案): bottom deck is the single primary nav; sidebar is hidden; More opens all pages.
        self.assertIn("openTvMore", app)
        self.assertIn("tv-more-grid", app)
        self.assertIn("tv-more-drawer", app)
        self.assertIn('d.el.id = "tvMore"', app)
        self.assertIn('bnMore.setAttribute("aria-expanded", "true")', app)
        self.assertIn('bnMore.setAttribute("aria-controls", "tvMore")', app)
        self.assertIn("bnMore.classList.toggle(\"on\", !onDeck)", app)
        self.assertIn('<nav class="bottomnav" aria-label="快捷导航">', app)
        self.assertIn('data-route="stage" class="bn-item"', app)
        tv = read("admin/assets/tv.css")
        self.assertIn("html.tv-mode .sidebar{display:none!important}", tv)
        self.assertIn("html.tv-mode .bottomnav{display:grid", tv)
        self.assertIn(".tv-more-drawer{width:min(1080px,94vw)!important}", tv)
        self.assertIn(".tv-more-item.on{", tv)
        self.assertNotIn("html.tv-mode .bottomnav{display:none!important}", tv)
        layout = read("admin/assets/layout.css")
        self.assertNotIn("html.tv-mode .bottomnav{display:grid", layout)
        self.assertNotIn("html.tv-mode .content{padding-bottom:112px}", layout)
        self.assertNotIn(".tv-more-grid", layout)
        apple = read("admin/assets/apple-theme.css")
        self.assertNotIn("tv-mode .bottomnav", apple)
        self.assertIn('[data-tv-more]', app)
        self.assertIn('scope.querySelectorAll(".tv-secondary")', app)

    def test_stage_library_tv_simplification_wiring(self):
        stage = read("admin/assets/pages/stage.js")
        for needle in ("tv-secondary", "data-tv-more", "tvRowsTools", "applyTvRowPage()", "TV_ROWS", "tv-page-current"):
            self.assertIn(needle, stage)
        # Old behavior (400 rows) preserved as upper bound; TV pages 4 rows via CSS class.
        self.assertIn("items.slice(0, 400)", stage)
        lib = read("admin/assets/pages/library.js")
        for needle in ("tv-secondary", "data-tv-more", "tvShowAllLib", "syncTvLibTools(items.length)", "tv-show-all", "n > 6"):
            self.assertIn(needle, lib)
        clients = read("admin/assets/pages/clients.js")
        for needle in ("data-tv-actions", "tv-secondary", "data-tv-more", "tvShowAllClients", "syncTvClientsTools(rows.length)", "n > 2"):
            self.assertIn(needle, clients)
        tv = read("admin/assets/tv.css")
        for needle in ("#libGrid .lib-card:nth-child(n+7)", "#resBody>tr:not(.tv-page-current)", "#cliRows>div:nth-child(n+3)"):
            self.assertIn(needle, tv)

    def test_tv_focus_guidance_primary_actions_and_clients_autofocus(self):
        tv = read("admin/assets/tv.css")
        for needle in (
            "html.tv-mode #btnQuick{min-width:200px;min-height:64px;font-size:21px",
            "html.tv-mode #btnAdv{min-height:64px}",
            "html.tv-mode .quick-opt-count{border:0;background:transparent",
        ):
            self.assertIn(needle, tv)
        stage = read("admin/assets/pages/stage.js")
        for needle in (
            # P2-01：自动聚焦标记从 #btnQuick 有意识移到激活模式页签，并保留一次 DOWN 到一键检测。
            'data-tv-autofocus data-tv-down="#btnQuick"',
            'data-tv-right="#btnAdv"',
            'data-tv-left="#btnQuick"',
            'data-tv-up="[data-mode].on"',
            'data-tv-up="#capRefresh"',
            'data-tv-down="#btnQuick"',
            'data-tv-down=".quick-opt input:not(:disabled)"',
            "function syncAdvNav()",
            'href="#i-play"',
        ):
            self.assertIn(needle, stage)
        self.assertNotIn('id="btnQuick" disabled data-tv-autofocus', stage,
                         'P2-01: 一键检测不得再是默认焦点（会误触发起检测）')
        self.assertIn('b.setAttribute("data-tv-autofocus", "")', stage,
                      'P2-01: 激活/禁用状态变化时只在可用激活页签上维护自动聚焦标记')
        nav = read("admin/assets/tv-nav.js")
        for needle in (
            "function focusGuide(ae, dir)",
            "const sel = ae.dataset[key];",
            "[data-tv-autofocus]",
            "let userMoved = false;",
            "const waiting = !list.length || (auto && !list.includes(auto) && auto.disabled);",
            "if(overlap <= 0 && perp > Math.max(100, primary * 1.35)) continue;",
            "return sbVisible ? targetZone('sidebar') : targetZone('bottomnav');",
        ):
            self.assertIn(needle, nav)
        clients = read("admin/assets/pages/clients.js")
        for needle in (
            'firstCopy.setAttribute("data-tv-autofocus", "")',
            'id="tvShowAllClients" aria-expanded="false" style="display:none"',
        ):
            self.assertIn(needle, clients)

    def test_tv_nav_safe_scroll_and_deck_dpad(self):
        nav = read("admin/assets/tv-nav.js")
        for needle in ("zone === 'page'", "const safeTop = (tb ? tb.getBoundingClientRect().bottom : 0) + 16",
                       "const deckTop = deck && getComputedStyle(deck).display !== 'none' ? deck.getBoundingClientRect().top : innerHeight",
                       "const safeBottom = Math.max(24, innerHeight - deckTop + 16)",
                       "if(r.top >= safeTop && r.bottom <= innerHeight - safeBottom) return;",
                       "el.scrollIntoView({block:'center'"):
            self.assertIn(needle, nav)
        smoke = read("tests/stage_mobile_smoke.py")
        self.assertIn("D-pad could not reach the first row 检测 button", smoke)
        self.assertNotIn("expect(page.locator('#fltKind')).to_be_focused()", smoke)

    def test_tv_source_switches_paginate_without_mutating_sources(self):
        js = read("admin/assets/pages/toggles.js")
        for needle in ("const pageSize = 8;", "rows.slice(page * pageSize, (page+1)*pageSize)",
                       "PageDown:1, PageUp:-1, Home:\"first\", End:\"last\"",
                       "if(!isTv() || !e.target.matches(\"[data-tg]\"",
                       "query = search.value.trim();", "page = 0;",
                       "if(seq !== loadSeq || !list.isConnected) return;",
                       "tvReady?.then(() => {"):
            self.assertIn(needle, js)
        tv = read("admin/assets/tv.css")
        for needle in ("html.tv-mode #tgPager{display:flex",
                       "html.tv-mode #tgPager[hidden]",
                       "html.tv-mode #tgList .scroll{max-height:none!important}"):
            self.assertIn(needle, tv)
        app = read("admin/app.html")
        self.assertIn("const tvReady = initTvNav();", app)
        self.assertIn("route(\"toggles\", root => togglesPage(root, tvReady))", app)

    def test_versions_and_p0_p1_preserved(self):
        for rel in ("tests/test_apple_preview.py", "tests/test_data_location.py", "tests/test_ui_layout_typography.py", "tests/test_responsive_p0.py", "tests/test_responsive_p1.py"):
            self.assertIn("20261230u", read(rel), rel)
        self.assertIn("--tap-min:44px", read("admin/assets/tokens.css"))
        self.assertIn("html.tv-mode{--tap-min:0px}", read("admin/assets/touch.css"))
        self.assertNotIn("tv-mode .bottomnav", read("tests/test_apple_preview.py"))

    def test_p2_02_android_devices_copy_is_platform_aware_and_punctuation_is_normalized(self):
        devices = read("admin/assets/pages/devices.js")
        adb = read("admin/assets/pages/adb-panel.js")
        for needle in ('runtimeKind === "android"', "renderAndroidNotice", "export function endSentence",
                       "设备连接测试、ADB 画面预览与应用安装/更新需在桌面管理台（电脑）上操作",
                       "本机播放器客户端自动连接", "扫描并唤醒本机客户端"):
            self.assertIn(needle, devices)
        android_branch = devices.split('if(runtimeKind === "android"){', 1)[1].split("await load();", 1)[0]
        for forbidden in ("http://", "127.0.0.1", "请在本机打开", "只在运行管理台"):
            self.assertNotIn(forbidden, android_branch, "Android 设备页不得输出桌面地址/引导")
        self.assertIn("export function terminate", adb)
        self.assertIn("export function withFollowup", adb)
        self.assertIn('withFollowup("读取设备列表失败：" + e.message, "请刷新设备重试。")', adb)
        self.assertNotIn('+ "。请刷新设备重试。"', adb)

    def test_p3_01_02_03_and_o1_focus_layout_rules(self):
        layout = read("admin/assets/layout.css")
        for needle in (
            ".topbar .meta{margin-left:auto;display:flex;align-items:center;gap:0;color:var(--muted);font-size:var(--fs-sm)}",
            ".topbar .meta > * + *{margin-left:12px}",
            "html:not(.tv-mode) .topbar #metaSites{white-space:nowrap;flex:0 0 auto}",
            ".skip-link{position:absolute;left:12px;top:-96px;z-index:300", ".skip-link:focus{top:96px}",
            ".topbar .meta > * + *{margin-left:5px}",
        ):
            self.assertIn(needle, layout)
        apple = read("admin/assets/apple-theme.css")
        for needle in (
            'html[data-ui-theme="apple"] .topbar .meta{font-size:14px;color:#3c3c43;gap:0;}',
            'html[data-ui-theme="apple"] .topbar .meta > * + *{margin-left:12px;}',
            'html[data-ui-theme="apple"] .topbar .meta > * + *{margin-left:5px;}',
        ):
            self.assertIn(needle, apple)
        pages = read("admin/assets/pages.css")
        for needle in (
            ".subtab:focus-visible{outline:2px solid var(--ring);outline-offset:-3px;border-radius:10px}",
            "html.tv-mode .subtab:focus,",
            "html.tv-mode .subtab.tv-focus{",
            "box-shadow:inset 0 0 0 3px var(--ring),inset 0 0 0 5px var(--accent)!important;",
            "transform:none!important;",
        ):
            self.assertIn(needle, pages)
        # 焦点样式不得只依赖 :focus-visible（WebView 83 不支持，脚本聚焦不保证触发）。
        self.assertIn("html.tv-mode .subtab:focus,", pages)
        tv = read("admin/assets/tv.css")
        for needle in (
            "html.tv-mode .topbar .meta{font-size:17px;gap:0}",
            "html.tv-mode .topbar .meta > * + *{margin-left:14px}",
            "html.tv-mode .skip-link{left:var(--tv-pad);top:-96px}",
            "html.tv-mode .skip-link:focus{top:calc(96px + env(safe-area-inset-top, 0px))}",
        ):
            self.assertIn(needle, tv)
        nav = read("admin/assets/tv-nav.js")
        self.assertIn("classList.add('tv-focus')", nav)
        self.assertIn("classList.remove('tv-focus')", nav)
        app = read("admin/app.html")
        self.assertIn('<a class="skip-link" href="#page">跳到内容</a>', app)
        self.assertLess(app.index('class="skip-link"'), app.index('<header class="topbar">'),
                        "P3-03：跳过链接 DOM 顺序保持不变")


if __name__ == "__main__":
    unittest.main()

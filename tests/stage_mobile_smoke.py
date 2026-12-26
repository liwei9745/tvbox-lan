"""Offline stage UI smoke tests (Playwright + Chrome).

Full suite: python -B tests/stage_mobile_smoke.py
TV remote only: python -B tests/stage_mobile_smoke.py --tv-js-cancellation
"""

from argparse import ArgumentParser
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


ADMIN = Path(__file__).resolve().parents[1] / "admin"
ORIGIN = "https://stage.invalid"
NETWORK = ORIGIN + "/api/source/network"
SOURCE = {
    "key": "cms_" + "fixture0123" * 5, "name": "示例分类源", "sourceType": "cms",
    "status": "client", "reason": "可解析，等待播放复核", "sourceLocation": "remote",
    "importDate": "2026-02-01", "importFrom": "手动导入",
    "importUrl": "https://fixture.invalid/" + "long-path/" * 6 + "list.json",
}
OTHER = {"key": "other", "name": "示例脚本源", "sourceType": "js", "status": "ok"}


def mock_requests(context, kind, errors, busy=False):
    docker = kind == "docker"
    runtime = {"kind": kind, "label": "Docker" if docker else "Android"}
    responses = {
        "/api/runtime": {**runtime, "capabilities": {
            "nodeRunner": docker, "adbControl": docker, "devicePlaybackTest": docker,
            "pythonRuntime": True, "cmsDirect": True, "httpProbe": True,
        }},
        "/api/state": {"sites": [OTHER, SOURCE]},
        "/api/health/summary": {"items": [OTHER, SOURCE], "total": 2,
                                "counts": {"ok": 1, "client": 1}},
        "/api/check/quick": {"running": False},
        "/api/update/check": {"ok": True, "hasUpdate": False},
    }
    if busy:
        statuses = (["pan"] * 10 + ["dead"] * 3 + ["untested"] * 185
                    + ["searchbad"] * 2 + ["unknown"] * 4)
        items = [{"key": f"sample_{i}", "name": f"示例源 {i + 1}", "status": status}
                 for i, status in enumerate(statuses)]
        responses["/api/state"] = {"sites": items}
        responses["/api/health/summary"] = {
            "items": items, "total": len(items), "counts": {s: statuses.count(s) for s in set(statuses)},
        }
        responses["/api/check/quick"] = {"state": {
            "running": True, "phase": "cms-scan", "done": len(items) // 2, "total": len(items),
        }}
    result = {
        "kind": "api", "status": "ok", "code": "ok", "message": "HTTP 请求成功",
        "dns": "ok", "tls": "ok", "http_status": 200, "elapsed_ms": 25, "redirects": 0,
        "md5_match": None, "static_signature": None, "runtime": runtime,
    }
    assets = ADMIN / "assets"

    def handle(route):
        request = route.request
        path = urlsplit(request.url).path
        if request.url == NETWORK and request.method == "POST":
            return route.fulfill(json=result)
        if request.url.startswith(ORIGIN + "/") and request.method == "GET":
            if path == "/":
                return route.fulfill(path=ADMIN / "app.html", content_type="text/html; charset=utf-8")
            if path in responses:
                return route.fulfill(json=responses[path])
            if path.startswith("/assets/"):
                file = (ADMIN / path[1:]).resolve()
                if assets in file.parents and file.is_file():
                    mime = {".js": "text/javascript", ".css": "text/css"}.get(file.suffix)
                    return route.fulfill(path=file, content_type=mime)
        errors.append(f"Unexpected request: {request.method} {path}")
        route.abort()

    context.route("**/*", handle)  # No server, no pass-through, even on a test failure.
    return runtime["label"]


def check_width(page, width):
    # The shell hides overflow-x: document.scrollWidth alone misses clipped tables.
    assert page.evaluate("innerWidth") == width, "Mobile viewport meta missing"
    overflow = page.evaluate("""() => {
        const nodes = document.querySelectorAll(`html, body, #page, #quickCard, #quickBar, #healthChips,
            #healthChips .chips, #healthChips button,
            #provFilters, #provFilters select, #resCard, #resCard .scroll, #resBody,
            #resBody tr, #resBody td, #resBody b, #resBody .tag, #resBody button`);
        return [...nodes].filter(el => {
            const r = el.getBoundingClientRect();
            return r.width && (r.left < -1 || r.right > innerWidth + 1 ||
                (el.clientWidth && el.scrollWidth > el.clientWidth + 1));
        }).map(el => [el.id || el.className || el.tagName, el.clientWidth, el.scrollWidth]);
    }""")
    assert not overflow, f"Horizontal clipping at {width}px: {overflow}"


def check_status_grid(browser, width, height, dpr, zoom, expected_rows):
    print(f"stage filters: {width}x{height}, DPR {dpr}, text {zoom}%", flush=True)
    with browser.new_context(viewport={"width": width, "height": height}, is_mobile=width < 1000,
                             has_touch=width < 1000, device_scale_factor=dpr, reduced_motion="reduce",
                             service_workers="block") as context:
        errors = []
        mock_requests(context, "android", errors, busy=True)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(ORIGIN + "/?nosse=1#/stage")
        expect(page.locator("#quickText")).to_contain_text("50%")
        assert page.locator("#quickBar").inner_text().count("%") == 1
        page.evaluate("zoom => { document.documentElement.style.fontSize = zoom + '%'; }", zoom)
        if zoom > 100:
            page.evaluate("document.documentElement.dataset.theme = 'light'")
        grid = page.locator("#healthChips")
        buttons = grid.get_by_role("button")
        expected = (
            ("all", "全部", 204), ("ok", "可用", 0), ("client", "可解析", 0),
            ("pan", "网盘", 10), ("dead", "失效", 3), ("untested", "未检测", 185),
            ("searchbad", "搜索异常", 2), ("unknown", "待确认", 4),
        )
        expect(buttons).to_have_count(len(expected))
        # Measure each row separately: flex items in a partial desktop row expand.
        row_sizes = buttons.evaluate_all("""els => {
            const rows = new Map();
            for (const el of els) rows.set(el.offsetTop, (rows.get(el.offsetTop) || 0) + 1);
            return [...rows.values()];
        }""")
        assert row_sizes == expected_rows, (width, zoom, row_sizes)
        check_width(page, width)
        min_height = 40 if width <= 900 else 64
        for i, (chip_id, name, count) in enumerate(expected):
            button = buttons.nth(i)
            expect(button).to_have_attribute("data-chip", chip_id)
            expect(button.locator("span")).to_have_text(name)
            expect(button.locator("b")).to_have_text(str(count))
            assert button.evaluate("""(el, minHeight) => {
                const b = el.getBoundingClientRect();
                return b.height >= minHeight && b.width >= 44 && [...el.children].every(child => {
                    const range = document.createRange();
                    range.selectNodeContents(child);
                    const r = range.getBoundingClientRect();
                    return range.getClientRects().length === 1 && r.width > 0 && r.left >= b.left &&
                        r.right <= b.right && r.top >= b.top && r.bottom <= b.bottom;
                });
            }""", min_height), f"Undersized, wrapped or clipped {name} at {width}px"
        for chip_id, count in (("untested", 185), ("searchbad", 2), ("unknown", 4)):
            button = grid.locator(f'[data-chip="{chip_id}"]')
            if width < 1000:
                button.tap()
            else:
                button.press("Enter")
            expect(button).to_be_focused()
            expect(grid.locator('[aria-pressed="true"]')).to_have_attribute("data-chip", chip_id)
            expect(page.locator("#resBody tr")).to_have_count(count)
            assert f"f={chip_id}" in page.url
        assert not errors, errors


def check_mobile(page, width):
    filters = page.locator("#provFilters")
    toggle = filters.locator("summary")
    kind = filters.locator("#fltKind")
    expect(toggle).to_be_visible()
    expect(kind).to_be_hidden()
    check_width(page, width)
    toggle.tap()
    for control in ("#fltDate", "#fltFrom", "#fltUrl", "#fltKind", "#fltLocation", "#provReset"):
        expect(filters.locator(control)).to_be_visible()
    check_width(page, width)
    kind.select_option("cms")
    expect(page.locator("#resBody tr")).to_have_count(1)
    expect(page.get_by_text(SOURCE["name"], exact=True)).to_be_visible()
    filters.locator("#provReset").tap()
    expect(page.locator("#resBody tr")).to_have_count(2)
    toggle.tap()
    expect(kind).to_be_hidden()


def check_rows(page):
    for item, label in ((OTHER, "可用"), (SOURCE, "可解析")):
        row = page.locator("#resBody tr").filter(has_text=item["name"])
        expect(row.get_by_text(item["name"], exact=True)).to_be_visible()
        status = row.locator("td:nth-child(2) .tag")
        expect(status).to_have_text(label)
        expect(status).to_be_visible()
        assert status.evaluate("""el => {
            const text = document.createRange();
            text.selectNodeContents(el);
            return getComputedStyle(el).writingMode === "horizontal-tb" &&
                   text.getClientRects().length === 1;
        }"""), f"Wrapped or vertical status: {label}"
        for action in ("check", "shot", "network"):
            button = row.locator(f'[data-{action}="{item["key"]}"]')
            expect(button).to_be_visible()
    expect(page.locator('[data-promote="other"]')).to_be_visible()


def check_network(page, mobile):
    button = page.locator(f'[data-network="{SOURCE["key"]}"]')
    if not mobile:
        # Exercise real TV/keyboard traversal rather than assigning focus with JS.
        for _ in range(80):
            page.keyboard.press("Tab")
            if button.evaluate("el => el === document.activeElement"):
                break
        expect(button).to_be_focused()
        expect(button).to_be_in_viewport()
        assert button.evaluate("""el => {
            const style = getComputedStyle(el);
            return el.matches(":focus-visible") && style.outlineStyle !== "none" &&
                   parseFloat(style.outlineWidth) > 0;
        }"""), "Missing TV keyboard focus outline"
    with page.expect_response(NETWORK) as response:
        if mobile:
            button.tap()
        else:
            page.keyboard.press("Enter")
    request = response.value.request
    assert request.method == "POST" and request.post_data_json == {"key": SOURCE["key"]}, (
        "Network check must only POST the selected source key"
    )
    expect(page.locator(".drawer .dbody")).to_contain_text("HTTP 请求成功")


def smoke(browser, width, kind):
    mobile = width < 768
    print(f"stage: {kind} {width}px", flush=True)
    with browser.new_context(viewport={"width": width, "height": 800}, is_mobile=mobile,
                             has_touch=mobile, reduced_motion="reduce", service_workers="block") as context:
        errors = []
        label = mock_requests(context, kind, errors)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(ORIGIN + "/?nosse=1#/stage")
        expect(page.locator("#resBody tr")).to_have_count(2)
        assert not errors, errors
        if mobile:
            check_mobile(page, width)
        check_rows(page)
        expect(page.locator("#capInfo")).to_be_visible()
        expect(page.locator("#capInfo")).to_contain_text(label)
        for option in ("#optJs", "#optTv"):
            box = page.locator(option)
            if kind == "android":
                expect(box).to_be_disabled()
                expect(box).not_to_be_checked()
            else:
                expect(box).to_be_visible()
                expect(box).to_be_enabled()
        page.locator('[data-shot="other"]').click()
        expect(page.locator(".drawer .dbody")).to_contain_text("统一状态")
        page.keyboard.press("Escape")
        expect(page.locator(".drawer")).to_have_count(0)
        check_network(page, mobile)
        assert not errors, errors


def focus_js_precheck_with_dpad(page, button):
    expect(page.locator('html.tv-mode')).to_be_attached()
    expect(page.locator('#page [data-mode=engine]')).to_be_focused()
    # Navigate real page geometry with the TV listener: no Tab, click or locator.focus().
    for key in ('ArrowDown', 'ArrowDown', 'ArrowDown', 'ArrowRight', 'ArrowRight'):
        page.keyboard.press(key)
    expect(page.locator('#fltKind')).to_be_focused()
    page.keyboard.press('ArrowDown')
    expect(page.locator('[data-shot=other]')).to_be_focused()
    page.keyboard.press('ArrowLeft')
    expect(button).to_be_focused()
    expect(button).to_be_in_viewport()
    assert button.evaluate('el => getComputedStyle(el).boxShadow !== "none"'), (
        'Missing TV remote focus highlight'
    )


def check_js_cancellation(browser, mobile=False, *, tv=False):
    width = 390 if mobile else 1280
    with browser.new_context(viewport={"width": width, "height": 800},
                             is_mobile=mobile, has_touch=mobile, reduced_motion="reduce",
                             service_workers="block") as context:
        errors, scans, cancels = [], [], []
        mock_requests(context, "android", errors)
        context.route(ORIGIN + "/api/runtime", lambda r: r.fulfill(json={
            "kind": "android", "tvMode": tv,
            "capabilities": {"nodeRunner": True, "cmsDirect": True,
                             "jsEngine": {"online": True, "jobCancellation": True}}}))
        scan_url, cancel_url = ORIGIN + "/api/js/scan", ORIGIN + "/api/js/cancel"
        context.route(scan_url, lambda r: scans.append(r))
        context.route(cancel_url, lambda r: cancels.append(r))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(ORIGIN + "/?nosse=1#/stage")
        button = page.locator('[data-check="other"]')
        row = button.locator("xpath=ancestor::tr")

        def activate():
            if mobile:
                button.tap()
            elif tv:
                expect(button).to_be_focused()
                page.keyboard.press("Enter")
            else:
                button.press("Enter")

        expect(button).to_be_enabled()
        if tv:
            focus_js_precheck_with_dpad(page, button)
        with page.expect_request(scan_url) as scan:
            activate()
        assert scan.value.method == "POST"
        scan_body = scan.value.post_data_json
        assert scan_body["keys"] == [OTHER["key"]]
        assert scan_body["jobId"]
        expect(button).to_have_text("取消预检")
        expect(row.locator("[data-js-elapsed]")).to_contain_text("已等")
        with page.expect_request(cancel_url) as cancel:
            activate()
        assert cancel.value.method == "POST"
        assert cancel.value.post_data_json == {"jobId": scan_body["jobId"]}
        expect(button).to_have_text("正在取消…")
        expect(button).to_have_attribute("aria-disabled", "true")
        if tv:
            activate()  # Repeated OK while cancellation is pending must not send a second POST.
        with page.expect_response(cancel_url):
            cancels[0].fulfill(json={"ok": True})
        expect(button).to_have_text("正在取消…")
        scans[0].fulfill(json={"ok": False, "code": "cancelled"})
        expect(row.get_by_role("status")).to_have_text("JS 预检已取消")
        expect(button).to_have_text("检测")
        expect(button).to_be_enabled()
        if not mobile:
            expect(button).to_be_focused()
        with page.expect_request(scan_url) as rerun:
            activate()
        assert rerun.value.method == "POST"
        rerun_body = rerun.value.post_data_json
        assert rerun_body["keys"] == scan_body["keys"]
        assert rerun_body["jobId"] and rerun_body["jobId"] != scan_body["jobId"]
        scans[1].fulfill(json={"ok": True, "okCount": 1})
        expect(row.get_by_role("status")).to_contain_text("JS 首页预检通过")
        if tv:
            expect(button).to_be_focused()
        assert (len(scans), len(cancels)) == (2, 1), (len(scans), len(cancels))
        assert not errors, errors


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--tv-js-cancellation", action="store_true",
                        help="Run only the simulated D-pad and Enter cancellation check.")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        with playwright.chromium.launch(channel="chrome") as browser:
            print("stage: simulated TV remote JS cancellation", flush=True)
            check_js_cancellation(browser, tv=True)
            if not args.tv_js_cancellation:
                for mobile in (False, True):
                    check_js_cancellation(browser, mobile)
                # Compact auto-fit grid through 900px; desktop wraps after six flex items.
                for case in ((320, 640, 3, 100, [3, 3, 2]), (320, 640, 3, 200, [3, 3, 2]),
                             (360, 800, 3, 130, [3, 3, 2]), (390, 844, 3, 100, [4, 4]),
                             (844, 390, 3, 150, [7, 1]), (1280, 720, 1, 100, [6, 2])):
                    check_status_grid(browser, *case)
                for width in (320, 360, 375, 390, 844, 1280):
                    for kind in ("android", "docker"):
                        smoke(browser, width, kind)
    print("TV JS cancellation check passed." if args.tv_js_cancellation else "Stage smoke checks passed.")

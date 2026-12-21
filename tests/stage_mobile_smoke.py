"""Offline stage UI smoke test: python -B tests/stage_mobile_smoke.py (Playwright + Chrome)."""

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


def mock_requests(context, kind, errors):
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
        const nodes = document.querySelectorAll(`html, body, #page, #quickCard, #healthChips .chips,
            #provFilters, #provFilters select, #resCard, #resCard .scroll, #resBody,
            #resBody tr, #resBody td, #resBody b, #resBody .tag, #resBody button`);
        return [...nodes].filter(el => {
            const r = el.getBoundingClientRect();
            return r.width && (r.left < -1 || r.right > innerWidth + 1 ||
                (el.clientWidth && el.scrollWidth > el.clientWidth + 1));
        }).map(el => [el.id || el.className || el.tagName, el.clientWidth, el.scrollWidth]);
    }""")
    assert not overflow, f"Horizontal clipping at {width}px: {overflow}"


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


if __name__ == "__main__":
    with sync_playwright() as playwright:
        with playwright.chromium.launch(channel="chrome") as browser:
            for width in (360, 375, 390, 844, 1280):
                for kind in ("android", "docker"):
                    smoke(browser, width, kind)
    print("Stage smoke checks passed.")

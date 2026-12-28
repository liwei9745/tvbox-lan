"""Offline update checks: python -B tests/update_smoke.py (Playwright + Chrome)."""

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


ADMIN = Path(__file__).resolve().parents[1] / "admin"
ORIGIN = "https://update.invalid"
DOWNLOAD = ORIGIN + "/api/update/download"
ASSET = "TVBox-LAN-1.2.3-android-mobile-arm64-v8a.apk"
UNIVERSAL = "TVBox-LAN-1.2.3-android-mobile-universal.apk"
LEGACY_ASSET = "TVBox-LAN-1.2.3-android.apk"
TV_ASSET = "TVBox-LAN-1.2.3-android-tv-arm64-v8a.apk"
SERVER_ASSET = "TVBox-LAN-1.2.3-server-windows-x64.zip"
BACKUP_NAME = "pre-update-v1.2.2-to-v1.2.3-test.zip"
PAYLOAD = bytes(range(256)) * 256
BEST = {"id": "direct", "name": "GitHub 直连", "ok": True, "ms": 42}
UPDATE = {
    "ok": True, "current": "1.2.2", "latest": "1.2.3", "hasUpdate": True,
    "runtime": {"kind": "android", "label": "Android", "androidEdition": "mobile",
                "androidAbi": "arm64-v8a", "assetSuffix": "-android-mobile-arm64-v8a.apk",
                "assetUniversal": "-android-mobile-universal.apk"},
    "source": "fixture", "asset": ASSET,
    "assets": [ASSET, UNIVERSAL, LEGACY_ASSET, TV_ASSET, SERVER_ASSET],
    "best": BEST, "sources": [
        BEST,
        {"id": "ghproxyorg", "name": "gh-proxy.org", "ok": True, "ms": 158},
        {"id": "ghproxynet", "name": "ghproxy.net", "ok": True, "ms": 210},
        {"id": "ghproxycom", "name": "gh-proxy.com", "ok": False, "ms": 6042,
         "error": "The read operation timed out"},
    ],
}
NOTICE = {"ok": True, "current": "1.2.2", "latest": "1.2.3", "hasUpdate": True,
          "checkedAt": 1, "source": "fixture"}


def mock_requests(context, downloads, backups, errors, runtime_kind="android"):
    check_body = {**UPDATE, "runtime": {**UPDATE["runtime"], "kind": runtime_kind}}
    def handle(route):
        req = route.request
        path = urlsplit(req.url).path
        if req.method == "POST" and path == "/api/update/backup":
            payload = json.loads(req.post_data or "{}")
            rec = {"name": BACKUP_NAME, "size": 2048,
                   "download": "/api/update/backup/download?name=" + BACKUP_NAME}
            backups.append({"request": payload, **rec})
            return route.fulfill(json={"ok": True, **rec})
        if req.method == "GET" and req.url.startswith(ORIGIN + "/"):
            if path == "/app":
                return route.fulfill(path=ADMIN / "app.html", content_type="text/html; charset=utf-8")
            if path.startswith("/assets/"):
                file = (ADMIN / path[1:]).resolve()
                if ADMIN / "assets" in file.parents and file.is_file():
                    mime = {".js": "text/javascript", ".css": "text/css"}.get(file.suffix)
                    return route.fulfill(path=file, content_type=mime)
            if path == "/api/runtime":
                return route.fulfill(json={"kind": runtime_kind, "label": runtime_kind, "capabilities": {}})
            if path == "/api/state":
                return route.fulfill(json={"sites": []})
            if path == "/api/update/notice":
                return route.fulfill(json=NOTICE)
            if path == "/api/update/check":
                return route.fulfill(json=check_body)
            if path == "/api/update/backups":
                items = [{k: v for k, v in b.items() if k != "request"} for b in backups]
                return route.fulfill(json={"ok": True, "backups": items})
            if path == "/api/update/download":
                downloads.append(req.url)
                # Downloads 2/3 fail on the first try so the UI auto-switches to the
                # third line; 5/6/7 fail all three lines; retry (#8) succeeds.
                if len(downloads) in (2, 3, 5, 6, 7):
                    return route.abort("connectionreset")
                return route.fulfill(body=PAYLOAD, content_type="application/octet-stream", headers={
                    "Content-Length": str(len(PAYLOAD)),
                    "Content-Disposition": f'attachment; filename="{ASSET}"',
                })
        errors.append(f"Unexpected request: {req.method} {req.url}")
        route.abort()

    context.route("**/*", handle)  # No server or external pass-through.


def check_width(page):
    assert page.evaluate("innerWidth") == 360
    clipped = page.evaluate("""() => {
        const nodes = document.querySelectorAll(`html, body, #page, #updSummary, #updBackup, #updProgress, #updSources,
            #updAsset, #updLine, #updGo, #updBar, #updDlText, #updCancel, #updRetry, #updInstall`);
        return [...nodes].filter(el => {
            const r = el.getBoundingClientRect();
            return r.width && (r.left < -1 || r.right > innerWidth + 1 ||
                (el.clientWidth && el.scrollWidth > el.clientWidth + 1));
        }).map(el => [el.id || el.tagName, el.clientWidth, el.scrollWidth]);
    }""")
    assert not clipped, f"Horizontal clipping at 360px: {clipped}"


def source_of(url):
    return parse_qs(urlsplit(url).query).get("source", [""])[0]


def check_url(url, source="direct"):
    assert url.partition("?")[0] == DOWNLOAD, url
    query = parse_qs(urlsplit(url).query)
    assert query.get("asset") == [ASSET] and query.get("source") == [source], url


def check_browser(page, downloads, backups):
    # route.fulfill is atomic. Hold the first response at 50% until the real UI aborts it.
    page.evaluate("""() => {
        const fetch = window.fetch;
        window.fetch = async (url, options) => {
            const res = await fetch(url, options);
            if (new URL(res.url).pathname !== "/api/update/download") return res;
            window.fetch = fetch;
            const bytes = new Uint8Array(await res.arrayBuffer());
            const stream = new ReadableStream({start(controller) {
                controller.enqueue(bytes.subarray(0, bytes.length / 2));
                options.signal.addEventListener("abort", () => {
                    window.downloadAborted = true;
                    controller.error(new DOMException("Cancelled", "AbortError"));
                });
            }});
            return new Response(stream, {headers: res.headers});
        };
    }""")
    assets = page.locator("#updAsset option").evaluate_all("els => els.map(e => e.value)")
    assert assets == [ASSET, UNIVERSAL, LEGACY_ASSET, TV_ASSET, SERVER_ASSET], assets
    page.locator("#updLine").select_option("ghproxyorg")
    expect(page.locator("#updLineHint")).to_contain_text("手动指定线路")
    expect(page.locator("#updSummary")).to_contain_text("手动指定线路")
    page.locator("#updLine").select_option("auto")
    expect(page.locator("#updLineHint")).to_contain_text("自动使用实测质量最好的可用线路")
    page.locator("#updGo").tap()
    expect(page.locator("#updBackup")).to_contain_text(BACKUP_NAME)
    assert len(backups) == 1 and backups[0]["request"].get("next") == "1.2.3", backups
    expect(page.locator("#updBar")).to_be_visible()
    expect(page.locator("#updBar")).to_have_js_property("value", 50)
    expect(page.locator("#updDlText")).to_contain_text("50%")
    check_width(page)
    page.locator("#updCancel").tap()
    expect(page.locator("#updProgress")).to_contain_text("已取消")
    assert page.evaluate("window.downloadAborted") and len(downloads) == 1

    # First attempt fails on direct, then on gh-proxy.org; third line succeeds automatically.
    with page.expect_download() as saved:
        page.locator("#updGo").tap()
    assert saved.value.suggested_filename == ASSET
    assert saved.value.path().read_bytes() == PAYLOAD
    expect(page.locator("#updBar")).to_have_js_property("value", 100)
    assert len(downloads) == 4 and len(backups) == 1, (downloads, backups)
    assert [source_of(u) for u in downloads] == ["direct", "direct", "ghproxyorg", "ghproxynet"]

    # All three lines fail; the retry button restarts from the best line and succeeds.
    page.locator("#updGo").tap()
    expect(page.locator("#updProgress")).to_contain_text("已尝试 3 条线路")
    assert len(downloads) == 7
    check_width(page)
    expect(page.locator("#updRetry")).to_be_visible()
    with page.expect_download() as saved2:
        page.locator("#updRetry").tap()
    assert saved2.value.suggested_filename == ASSET
    assert saved2.value.path().read_bytes() == PAYLOAD
    expect(page.locator("#updBar")).to_have_js_property("value", 100)
    assert len(downloads) == 8, downloads
    assert [source_of(u) for u in downloads] == [
        "direct", "direct", "ghproxyorg", "ghproxynet",
        "direct", "ghproxyorg", "ghproxynet", "direct"]


LEGACY = """
window.opened = [];
window.TVBoxAndroid = {openDownload(url) { opened.push(url); }};
"""


NATIVE = """() => {
    window.calls = [];
    let state = {status:"idle", asset:"", source:"", received:0, total:0, message:"", canRetryInstall:false};
    window.emitUpdate = patch => {
        state = {...state, ...patch};
        window.onTVBoxUpdate(state);
    };
    window.TVBoxAndroid = {
        updateStatus() { return JSON.stringify(state); },
        startUpdate(asset, source) {
            calls.push(["start", asset, source]);
            state = {...state, asset, source};
        },
        cancelUpdate() { calls.push(["cancel"]); },
        retryInstall() { calls.push(["install"]); },
    };
    if (window.onTVBoxUpdate) window.onTVBoxUpdate(state);
}"""


def wait_calls(page, n):
    page.wait_for_function("n => window.calls && window.calls.length === n", arg=n)


def check_native(page, downloads, backups):
    def emit(status, **fields):
        page.evaluate("patch => emitUpdate(patch)", {"status": status, **fields})

    # The native WebView injects its bridge in onPageFinished, not at script load.
    page.evaluate(NATIVE)
    expect(page.locator("#updGo")).to_be_visible()
    assets = page.locator("#updAsset option").evaluate_all("els => els.map(e => e.value)")
    assert assets == [ASSET, UNIVERSAL, LEGACY_ASSET], assets
    expect(page.locator("#updGo")).to_contain_text("下载并安装")
    start = ["start", ASSET, "ghproxyorg"]
    page.locator("#updLine").select_option("ghproxyorg")
    page.locator("#updGo").tap()
    wait_calls(page, 1)
    expect(page.locator("#updBackup")).to_contain_text(BACKUP_NAME)
    assert len(backups) == 1 and backups[0]["request"].get("next") == "1.2.3", backups
    assert page.evaluate("calls") == [start], (page.evaluate("calls"), downloads)
    emit("downloading", received=1024, total=4096, message="正在下载安装包")
    expect(page.locator("#updBar")).to_be_visible()
    expect(page.locator("#updBar")).to_have_js_property("value", 25)
    expect(page.locator("#updDlText")).to_contain_text("25%")
    check_width(page)
    page.locator("#updCancel").tap()
    wait_calls(page, 2)
    assert page.evaluate("calls") == [start, ["cancel"]]
    emit("cancelled", message="更新已取消")
    expect(page.locator("#updProgress")).to_contain_text("已取消")

    page.locator("#updGo").tap()
    wait_calls(page, 3)
    assert page.evaluate("calls") == [start, ["cancel"], start]
    emit("error", message="下载或读取失败，请检查线路与可用空间后重试")
    wait_calls(page, 4)
    assert page.evaluate("calls")[-1] == ["start", ASSET, "direct"]
    expect(page.locator("#updDlText")).to_contain_text("已自动切换")
    emit("downloading", received=2048, total=0, message="正在下载安装包")
    expect(page.locator("#updDlText")).to_contain_text("KB")
    emit("verifying", received=4096, total=4096, message="正在校验")
    expect(page.locator("#updProgress")).to_contain_text("校验")
    emit("permission", message="请允许此应用安装未知应用，返回后继续")
    expect(page.locator("#updProgress")).to_contain_text("安装")
    emit("ready", message="未获得安装权限，请重试安装", canRetryInstall=True)
    expect(page.locator("#updInstall")).to_be_visible()
    check_width(page)
    page.locator("#updInstall").tap()
    assert page.evaluate("calls") == [start, ["cancel"], start, ["start", ASSET, "direct"], ["install"]]
    emit("installing", message="请在系统安装器中确认安装", canRetryInstall=False)
    expect(page.locator("#updProgress")).to_contain_text("安装")
    assert not downloads, f"WebView fetched APK in addition to native download: {downloads}"
    assert len(backups) == 1, backups


def check_legacy(page, downloads, backups):
    page.locator("#updGo").tap()
    expect(page.locator("#updProgress")).to_contain_text("浏览器")
    expect(page.locator("#updProgress")).not_to_contain_text("下载完成")
    expect(page.locator("#updBackup")).to_contain_text(BACKUP_NAME)
    assert len(backups) == 1
    urls = page.evaluate("opened")
    assert len(urls) == 1 and not downloads, (urls, downloads)
    check_url(urls[0])


def check_android_no_bridge(page, downloads, backups):
    expect(page.locator("#updGo")).to_have_count(0)
    expect(page.locator("#updSummary")).to_contain_text("未检测到本机安装器桥接")
    expect(page.locator("#updSummary")).to_contain_text("GitHub 发布页")
    assert not downloads and not backups, (downloads, backups)
    check_width(page)


def smoke(browser, check, *, bridge=None, expected_saves=0, runtime_kind="android", expect_go=True):
    print(f"update: {check.__name__} 360px", flush=True)
    with browser.new_context(viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True,
                             reduced_motion="reduce", service_workers="block") as context:
        downloads, backups, saves, errors = [], [], [], []
        mock_requests(context, downloads, backups, errors, runtime_kind)
        if bridge:
            context.add_init_script(bridge)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("download", lambda d: saves.append(d.url))
        page.goto(ORIGIN + "/app?nosse=1#/update")
        if expect_go:
            expect(page.locator("#updGo")).to_be_visible()
        expect(page.locator("#navUpdateBadge")).to_be_visible()
        assert not errors, errors
        check_width(page)
        check(page, downloads, backups)
        assert not errors, errors
        assert len(saves) == expected_saves, saves


if __name__ == "__main__":
    with sync_playwright() as playwright:
        with playwright.chromium.launch(channel="chrome") as browser:
            smoke(browser, check_browser, expected_saves=2, runtime_kind="desktop-windows")
            smoke(browser, check_legacy, bridge=LEGACY, runtime_kind="desktop-windows")
            smoke(browser, check_native, expect_go=False)
            smoke(browser, check_android_no_bridge, runtime_kind="android", expect_go=False)
    print("Update smoke checks passed.")

"""Verify Android diagnostics via adb forward and optionally copy it in desktop Chrome."""
import argparse
import json
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4


def smoke(port, browser=False):
    origin = f"http://127.0.0.1:{port}"
    diagnostic_path = "/api/js/diagnostics"
    opener = build_opener(ProxyHandler({}))

    def request(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = Request(origin + path, data, {"Content-Type": "application/json"})
        with opener.open(req, timeout=20) as res:
            return json.load(res)

    marker = "DO_NOT_EXPORT_" + uuid4().hex
    ident = uuid4().hex
    bad_script = f'function homeContent() {{ throw new Error("{marker}"); }}'
    bad = request("/api/js/test", {"script": bad_script, "action": "home", "jobId": ident})
    assert bad["ok"] is False and marker in bad["error"], bad.get("code")
    good_script = 'function homeContent(){return {class:[{type_id:"1",type_name:"DIAG_OK"}]};}'
    assert request("/api/js/test", {"script": good_script, "action": "home"})["passed"]

    def check(payload):
        assert payload["schemaVersion"] == 2
        assert payload["runtime"]["kind"] == "android"
        assert payload["runtime"]["abi"] in ("armeabi-v7a", "arm64-v8a", "x86_64")
        assert payload["appVersion"]
        engine = payload["jsEngine"]
        assert engine["mode"] == "embedded" and engine["online"] and engine["version"].startswith("v")
        assert engine["rssMb"] > 0 and engine["uptimeSec"] >= 0
        history = engine["recentJobs"]
        assert 2 <= len(history) <= 20
        assert [(x["kind"], x["outcome"]) for x in history[-2:]] == [("test", "failed"), ("test", "succeeded")]
        assert all(set(x) == {"kind", "outcome", "finishedAt", "waitMs", "runMs"} for x in history)
        serialized = json.dumps(payload)
        assert all(secret not in serialized for secret in (marker, ident, "lastError", "href"))

    diag = request(diagnostic_path)
    check(diag)
    print("Android diagnostics API: " + diag["runtime"]["abi"] + ", counters/history/redaction OK.")
    if not browser:
        return

    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as p, p.chromium.launch(channel="chrome") as chrome:
        with chrome.new_context(service_workers="block") as ctx:
            ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)
            def route(req):
                target = urlsplit(req.request.url)
                if f"{target.scheme}://{target.netloc}" != origin or req.request.method != "GET":
                    return req.abort()
                if target.path in ("/app", diagnostic_path) or target.path.startswith("/assets/"):
                    return req.continue_()
                # Never fetch live device settings, credentials or the source library.
                return req.fulfill(json={})
            ctx.route("**/*", route)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(origin + "/app?nosse=1#/settings?tab=net")
            with page.expect_response(origin + diagnostic_path) as pending:
                page.locator("#btnCopyJsDiag").click()
            response = pending.value
            assert response.ok
            expect(page.get_by_text("已复制 JS 诊断", exact=True)).to_be_visible()
            copied = json.loads(page.evaluate("navigator.clipboard.readText()"))
            assert copied == response.json()
            check(copied)
            assert not errors, errors
            print("Desktop Chrome copied exact JSON from the Android app (not a WebView test).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18095)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    smoke(args.port, args.browser)

"""Android JS queue smoke test through an adb forward, without changing sources or settings."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import time
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4


def smoke(port):
    base = f"http://127.0.0.1:{port}"
    def request(path, data=None, timeout=30):
        opener = build_opener(ProxyHandler({}))
        req = Request(base + path, None if data is None else json.dumps(data).encode(),
                      {"Content-Type": "application/json"})
        with opener.open(req, timeout=timeout) as response:
            return json.load(response)

    def engine():
        return request("/api/runtime", timeout=5)["capabilities"]["jsEngine"]

    def wait_for(predicate):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            state = engine()
            if predicate(state):
                return
            time.sleep(0.15)
        raise AssertionError(f"Unexpected executor state: {state}")

    state = engine()
    assert state["mode"] == "embedded" and state["online"] and state["jobCancellation"], state
    assert state["active"] == state["queued"] == 0 and state["limit"] == 2, state
    slow = "async function homeContent(){await new Promise(r=>setTimeout(r,22000));return {class:[]};}"
    quick = 'function homeContent(){return {class:[{type_id:"1",type_name:"CANCEL_RETRY_OK"}]};}'
    ids = [uuid4().hex for _ in range(3)]
    def submit(job, script):
        return request("/api/js/test", {"jobId": job, "action": "home", "script": script})

    with ThreadPoolExecutor(max_workers=3) as pool:
        try:
            running = [pool.submit(submit, job, slow) for job in ids[:2]]
            wait_for(lambda e: e["active"] == 2)
            queued = pool.submit(submit, ids[2], quick)
            wait_for(lambda e: e["queued"] == 1)
            assert request("/api/js/cancel", {"jobId": ids[2]})["ok"]
            assert queued.result(timeout=5)["code"] == "cancelled"
            assert request("/api/js/cancel", {"jobId": ids[0]})["ok"]
            assert running[0].result(timeout=5)["code"] == "cancelled"
            again = submit(ids[0], quick)
            assert again["passed"] and "CANCEL_RETRY_OK" in again["sites"], again
            assert request("/api/js/cancel", {"jobId": ids[1]})["ok"]
            assert running[1].result(timeout=5)["code"] == "cancelled"
            wait_for(lambda e: e["active"] == e["queued"] == 0)
        finally:
            for job in ids:
                try:
                    request("/api/js/cancel", {"jobId": job}, timeout=3)
                except OSError:
                    pass
    print("Embedded Android queue: queued cancel, running cancel, retry and idle verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18095)
    smoke(parser.parse_args().port)

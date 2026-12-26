"""HTTP integration tests for the Node worker, using only loopback fixtures."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


WORKER = Path(__file__).resolve().parents[1] / "tools" / "jsdev" / "worker.mjs"
NODE = shutil.which("node")
HOST = "127.0.0.1"
TOKEN = "local-queue-integration-token"
SCRIPT = 'function home() { return {class: [{type_id: "1", type_name: "Fixture"}], list: []}; }'
WAIT = 8


@unittest.skipUnless(NODE, "Node.js is required for the jsdev queue integration tests")
class JsdevQueueTests(unittest.TestCase):
    def start_worker(self, queue_timeout_ms=30000, *, embedded=False):
        self.requested = threading.Event()
        self.release = threading.Event()
        self.disconnected = threading.Event()
        requested, release, disconnected = self.requested, self.release, self.disconnected

        class ScriptFixture(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                if self.path == "/hold.js":
                    requested.set()
                    # Keep the fetch pending until released or the worker closes its socket.
                    self.connection.settimeout(0.05)
                    deadline = time.monotonic() + 2 * WAIT
                    while not release.is_set() and time.monotonic() < deadline:
                        try:
                            if not self.connection.recv(1):
                                disconnected.set()
                                return
                        except socket.timeout:
                            pass
                        except ConnectionResetError:
                            disconnected.set()
                            return
                if self.path not in ("/hold.js", "/quick.js"):
                    self.send_error(404)
                    return
                data = SCRIPT.encode("utf-8")
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/javascript")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # Test cleanup may interrupt a fetch.

        fixture = ThreadingHTTPServer((HOST, 0), ScriptFixture)
        self.fixture_url = f"http://{HOST}:{fixture.server_port}"
        thread = threading.Thread(target=fixture.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(fixture.server_close)
        self.addCleanup(thread.join, WAIT)
        self.addCleanup(fixture.shutdown)

        self.executor = ThreadPoolExecutor(max_workers=3)
        self.addCleanup(self.executor.shutdown, cancel_futures=True)
        self.log = tempfile.TemporaryFile()
        self.addCleanup(self.log.close)
        with socket.socket() as probe:
            probe.bind((HOST, 0))
            self.port = probe.getsockname()[1]
        env = dict(
            os.environ, PORT=str(self.port), JSDEV_HOST=HOST, JSDEV_TOKEN=TOKEN,
            ALLOW_PRIVATE="1", JSDEV_MAX_CONCURRENT="1", JSDEV_QUEUE_LIMIT="1",
            JSDEV_QUEUE_TIMEOUT_MS=str(queue_timeout_ms),
            TVBOX_JSDEV_EMBEDDED="1" if embedded else "0",
            NO_PROXY=HOST, no_proxy=HOST,
        )
        self.worker = subprocess.Popen(
            [NODE, str(WORKER)], cwd=WORKER.parent, env=env,
            stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT,
        )
        self.addCleanup(self.stop_worker)
        self.addCleanup(self.release.set)
        self.wait_health(0, 0)

    def stop_worker(self):
        if self.worker.poll() is None:
            self.worker.kill()
        self.worker.wait(timeout=WAIT)

    def request(self, path, payload=None, *, auth=True, timeout=WAIT):
        headers = {"X-JSDEV-Token": TOKEN} if auth else {}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        with_socket = http.client.HTTPConnection(HOST, self.port, timeout=timeout)
        try:
            with_socket.request("GET" if payload is None else "POST", path,
                                None if payload is None else json.dumps(payload), headers)
            response = with_socket.getresponse()
            return response.status, json.loads(response.read())
        finally:
            with_socket.close()

    def wait_health(self, active, queued):
        deadline = time.monotonic() + WAIT
        last = None
        while time.monotonic() < deadline:
            if self.worker.poll() is not None:
                self.log.seek(0)
                self.fail(f"Node worker exited with {self.worker.returncode}: {self.log.read().decode(errors='replace')}")
            try:
                last = self.request("/health", auth=False, timeout=0.5)
            except OSError as error:
                last = error
            else:
                status, body = last
                if status == 200 and body.get("service") == "tvbox-jsdev":
                    if (body.get("active"), body.get("queued")) == (active, queued):
                        return
            time.sleep(0.02)
        self.fail(f"Expected /health active={active}, queued={queued}, got {last!r}")

    def start_held_job(self, path, job_id):
        url = self.fixture_url + "/hold.js"
        payload = {"jobId": job_id}
        if path == "/scan":
            payload["urls"] = [url, self.fixture_url + "/quick.js"]
        else:
            payload["url"] = url
        job = self.executor.submit(self.request, path, payload)
        self.assertTrue(self.requested.wait(WAIT), "Worker did not fetch the loopback fixture")
        self.wait_health(1, 0)
        return job

    def assert_cancelled(self, job):
        status, body = job.result(timeout=WAIT)
        self.assertEqual((status, body.get("ok"), body.get("code")), (200, False, "cancelled"), body)

    def assert_fixture_success(self, response):
        status, body = response
        self.assertEqual((status, body.get("ok"), body.get("sites")), (200, True, ["Fixture"]), body)

    def cancel(self, job_id, *, auth=True):
        return self.request("/cancel", {"jobId": job_id}, auth=auth)

    def test_queued_cancel_and_full_queue_recovery(self):
        self.start_worker()
        running = self.start_held_job("/test", "held-test_job-0001")
        queued_id = "queued-conflux_0001"
        queued = self.executor.submit(self.request, "/conflux",
                                      {"jobId": queued_id, "url": self.fixture_url + "/quick.js"})
        self.wait_health(1, 1)

        status, body = self.request("/test", {"script": SCRIPT})
        self.assertEqual((status, body.get("code")), (503, "queue_full"), body)
        self.assertEqual(self.cancel(queued_id, auth=False)[0], 401)
        self.wait_health(1, 1)
        status, body = self.cancel(queued_id)
        self.assertEqual((status, body.get("ok")), (200, True), body)
        self.assert_cancelled(queued)
        self.wait_health(1, 0)
        self.assertEqual(self.cancel(queued_id)[0], 404)

        recent = self.request("/health")[1]["recentJobs"]
        self.assertEqual([item["outcome"] for item in recent], ["queue_full", "cancelled"])
        self.assertTrue(all(item["runMs"] is None for item in recent))

        replacement = self.executor.submit(self.request, "/test", {"script": SCRIPT})
        self.wait_health(1, 1)
        self.release.set()
        self.assert_fixture_success(running.result(timeout=WAIT))
        self.assert_fixture_success(replacement.result(timeout=WAIT))
        self.wait_health(0, 0)

    def test_recent_history_is_bounded_and_does_not_store_source_content(self):
        self.start_worker(embedded=True)
        failure = {"script": 'function home() { throw new Error("PRIVATE_FIXTURE"); }'}
        self.assertFalse(self.request("/test", failure)[1]["ok"])
        failed = self.request("/health")[1]["recentJobs"][-1]
        self.assertEqual(failed["outcome"], "failed")
        self.assertNotIn("PRIVATE_FIXTURE", json.dumps(failed))
        for _ in range(21):
            self.assert_fixture_success(self.request("/test", {"script": SCRIPT}))
        recent = self.request("/health")[1]["recentJobs"]
        self.assertEqual(len(recent), 20)
        self.assertEqual({item["outcome"] for item in recent}, {"succeeded"})
        for item in recent:
            self.assertEqual(set(item), {"kind", "outcome", "finishedAt", "waitMs", "runMs"})
            self.assertGreaterEqual(item["runMs"], 0)

    def assert_running_scan_cancellation(self, *, embedded):
        self.start_worker(embedded=embedded)
        job_id = "running-scan_0001"
        running = self.start_held_job("/scan", job_id)
        waiter = self.executor.submit(self.request, "/test", {"script": SCRIPT})
        self.wait_health(1, 1)

        status, body = self.cancel(job_id)
        self.assertEqual((status, body.get("ok")), (200, True), body)
        self.assert_cancelled(running)
        self.assertTrue(self.disconnected.wait(WAIT), "Cancellation did not close the active fetch")
        self.assert_fixture_success(waiter.result(timeout=WAIT))
        self.wait_health(0, 0)
        self.assertEqual(self.cancel(job_id)[0], 404)

    def test_running_scan_cancellation_promotes_waiter_in_child_process_mode(self):
        self.assert_running_scan_cancellation(embedded=False)

    def test_running_scan_cancellation_promotes_waiter_in_worker_thread_mode(self):
        self.assert_running_scan_cancellation(embedded=True)

    def test_job_id_validation_on_all_submission_endpoints(self):
        self.start_worker()
        for endpoint in ("/test", "/scan", "/conflux"):
            for invalid in (None, 123, "a" * 15, "a" * 81, "a" * 15 + "/", "a" * 16 + "\n"):
                with self.subTest(endpoint=endpoint, job_id=invalid):
                    self.assertEqual(self.request(endpoint, {"jobId": invalid})[0], 400)
        for valid in ("a" * 14 + "_-", "a" * 78 + "_-"):
            self.assert_fixture_success(self.request("/test", {"jobId": valid, "script": SCRIPT}))
        self.wait_health(0, 0)


    def test_queue_timeout_reclaims_capacity_and_job_id(self):
        self.start_worker(queue_timeout_ms=1200)
        running = self.start_held_job("/test", "held-test_job-0002")
        payload = {"jobId": "timed-out_test_0001", "script": SCRIPT}
        waiting = self.executor.submit(self.request, "/test", payload)
        self.wait_health(1, 1)
        status, body = waiting.result(timeout=WAIT)
        self.assertEqual((status, body.get("code")), (503, "queue_timeout"), body)
        self.wait_health(1, 0)
        self.assertEqual(self.cancel(payload["jobId"])[0], 404)
        last = self.request("/health")[1]["recentJobs"][-1]
        self.assertEqual(last["outcome"], "queue_timeout")
        self.assertIsNone(last["runMs"])

        retry = self.executor.submit(self.request, "/test", payload)
        self.wait_health(1, 1)
        self.release.set()
        self.assert_fixture_success(running.result(timeout=WAIT))
        self.assert_fixture_success(retry.result(timeout=WAIT))
        self.wait_health(0, 0)


if __name__ == "__main__":
    unittest.main()

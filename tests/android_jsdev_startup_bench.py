"""Measure process-cold startup on a dedicated Android TV test device (force-stops app)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import re
from statistics import median
import subprocess
import time


PACKAGE = "com.liwei9745.tvboxlan"
COMPONENT = PACKAGE + "/.MainActivity"
PROBES = {"admin": (18090, "/api/state"), "node": (18097, "/health")}


def bench(args):
    def adb(*argv):
        result = subprocess.run([args.adb, "-s", args.serial, *argv], check=True,
                                capture_output=True, text=True, timeout=25, errors="replace")
        return result.stdout.strip()

    def server_pid():
        output = adb("shell", f"pidof {PACKAGE}:server || true")
        pids = output.split()
        if len(pids) > 1 or (pids and not pids[0].isdigit()):
            raise RuntimeError("Expected at most one Android :server process")
        return int(pids[0]) if pids else None

    def ready(name, port):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.4)
        try:
            conn.request("GET", PROBES[name][1])
            response = conn.getresponse()
            if response.status != 200:
                return False
            # The admin state may be large. A successful header is enough for listener readiness.
            if name == "admin":
                return True
            return json.load(response).get("service") == "tvbox-jsdev"
        except (OSError, http.client.HTTPException, ValueError):
            return False
        finally:
            conn.close()

    def first_js(port):
        source = 'function homeContent(){return {class:[{type_id:"1",type_name:"BENCH_OK"}]};}'
        body = json.dumps({"script": source, "action": "home"})
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        t0 = time.monotonic()
        try:
            conn.request("POST", "/api/js/test", body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            result = json.load(response)
            if response.status != 200 or not result.get("passed") or "BENCH_OK" not in result.get("sites", []):
                raise RuntimeError("Inline JS benchmark did not pass")
            return round((time.monotonic() - t0) * 1000)
        finally:
            conn.close()

    def request_json(port, path, payload=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            body = None if payload is None else json.dumps(payload)
            conn.request("GET" if body is None else "POST", path, body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"{path} returned HTTP {response.status}")
            return json.load(response)
        finally:
            conn.close()

    ports = {}
    rows = []
    original_js = None
    try:
        for name, (port, _) in PROBES.items():
            ports[name] = int(adb("forward", "tcp:0", f"tcp:{port}"))
        if args.unreachable_remote:
            config = request_json(ports["admin"], "/api/settings")
            if "js" not in config:
                raise RuntimeError("This Android build uses only embedded Node; remote fallback testing requires the earlier experimental APK")
            settings = config.get("js") or {}
            if settings.get("dev_url") or settings.get("token"):
                raise RuntimeError("Refusing to overwrite an existing remote executor configuration")
            original_js = {"dev_url": "", "token": ""}
            request_json(ports["admin"], "/api/settings",
                         {"section": "js", "values": {"dev_url": "http://127.0.0.1:1", "token": ""}})
        for index in range(args.runs):
            previous_pid = server_pid() if args.verify_relaunch else None
            adb("shell", "am", "force-stop", PACKAGE)
            if args.verify_relaunch and server_pid() is not None:
                raise RuntimeError("Android :server process survived force-stop")
            if any(ready(name, port) for name, port in ports.items()):
                raise RuntimeError("A tested listener survived force-stop; aborting measurement")
            observations = ("admin",) if args.node_off or args.on_demand else tuple(ports)
            with ThreadPoolExecutor(max_workers=len(observations)) as pool:
                t0 = time.monotonic()
                def observe(name, port):
                    while time.monotonic() - t0 < 25:
                        if ready(name, port):
                            return round((time.monotonic() - t0) * 1000)
                        time.sleep(0.05)
                    raise RuntimeError(name + " did not become ready")
                observers = {name: pool.submit(observe, name, ports[name]) for name in observations}
                launch = adb("shell", "am", "start", "-W", "-n", COMPONENT)
                if "Status: ok" not in launch:
                    raise RuntimeError(launch)
                row = {name + "ReadyMs": future.result() for name, future in observers.items()}
                activity = re.search(r"(?m)^TotalTime: *(\d+)", launch)
                if activity:
                    row["activityTotalMs"] = int(activity[1])
            if args.verify_relaunch:
                new_pid = server_pid()
                if new_pid is None or new_pid == previous_pid:
                    raise RuntimeError("Expected a new Android :server process after relaunch")
                row["serverPid"] = new_pid
            time.sleep(args.idle_seconds)
            mem = adb("shell", "dumpsys", "meminfo", PACKAGE + ":server")
            stats = re.search(r"TOTAL PSS:\s*(\d+)\s+TOTAL RSS:\s*(\d+)", mem)
            if not stats:
                raise RuntimeError("Could not parse :server PSS/RSS")
            row.update(serverPssKiB=int(stats[1]), serverRssKiB=int(stats[2]))
            if args.node_off or args.on_demand:
                engine = request_json(ports["admin"], "/api/runtime")["capabilities"]["jsEngine"]
                if engine["mode"] != "embedded" or engine["online"]:
                    raise RuntimeError("Expected embedded mode with no available executor")
                if args.on_demand:
                    if engine["state"] != "dormant" or engine.get("canStart") is not True:
                        raise RuntimeError("Expected a dormant executor that can be started")
                    diag = request_json(ports["admin"], "/api/js/diagnostics")["jsEngine"]
                    if diag["online"]:
                        raise RuntimeError("Diagnostic request started Node")
                if ready("node", ports["node"]):
                    raise RuntimeError("A passive probe opened the Node listener")
            if not args.node_off:
                if args.parallel_first:
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        tasks = [pool.submit(first_js, ports["admin"]) for _ in range(2)]
                        row["parallelFirstMaxMs"] = max(task.result() for task in tasks)
                else:
                    row["firstJsMs"] = first_js(ports["admin"])
                if args.on_demand and not ready("node", ports["node"]):
                    raise RuntimeError("Successful JS request did not leave Node ready")
                if args.verify_relaunch and server_pid() != row["serverPid"]:
                    raise RuntimeError("Service process changed during the JS check")
                if args.unreachable_remote:
                    active = request_json(ports["admin"], "/api/runtime")["capabilities"]["jsEngine"]
                    if not (active["mode"] == "embedded" and active["online"] and active.get("fallback")):
                        raise RuntimeError("Local fallback did not become ready")
            rows.append(row)
            print(json.dumps({"run": index + 1, **row}), flush=True)
        common = set.intersection(*(set(row) for row in rows))
        print(json.dumps({"median": {k: median(row[k] for row in rows) for k in sorted(common - {"serverPid"})}}))
    finally:
        try:
            if original_js is not None:
                request_json(ports["admin"], "/api/settings", {"section": "js", "values": original_js})
                settings = request_json(ports["admin"], "/api/settings").get("js") or {}
                if settings.get("dev_url") or settings.get("token"):
                    raise RuntimeError("Remote JS settings were not restored")
                print("Remote JS settings restored.", flush=True)
        finally:
            for port in ports.values():
                adb("forward", "--remove", f"tcp:{port}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--serial", required=True)
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--idle-seconds", type=int, choices=range(1, 61), default=10)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--node-off", action="store_true",
                      help="measure a control APK without a running JS executor")
    mode.add_argument("--on-demand", action="store_true",
                      help="verify passive calls leave Node dormant, then time startup via JS")
    parser.add_argument("--parallel-first", action="store_true", help="start two concurrent first requests")
    parser.add_argument("--unreachable-remote", action="store_true",
                        help="temporarily set an unreachable loopback executor; requires empty JS settings")
    parser.add_argument("--verify-relaunch", action="store_true",
                        help="assert a fresh :server PID and that JS runs in that same process")
    args = parser.parse_args()
    if args.unreachable_remote and not args.on_demand:
        parser.error("--unreachable-remote requires --on-demand")
    bench(args)

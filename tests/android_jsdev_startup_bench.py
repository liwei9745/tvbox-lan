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

    ports = {}
    rows = []
    try:
        for name, (port, _) in PROBES.items():
            ports[name] = int(adb("forward", "tcp:0", f"tcp:{port}"))
        for index in range(args.runs):
            adb("shell", "am", "force-stop", PACKAGE)
            if any(ready(name, port) for name, port in ports.items()):
                raise RuntimeError("A tested listener survived force-stop; aborting measurement")
            observations = ("admin",) if args.node_off else tuple(ports)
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
            time.sleep(args.idle_seconds)
            mem = adb("shell", "dumpsys", "meminfo", PACKAGE + ":server")
            stats = re.search(r"TOTAL PSS:\s*(\d+)\s+TOTAL RSS:\s*(\d+)", mem)
            if not stats:
                raise RuntimeError("Could not parse :server PSS/RSS")
            row.update(serverPssKiB=int(stats[1]), serverRssKiB=int(stats[2]))
            if args.node_off:
                if ready("node", ports["node"]):
                    raise RuntimeError("Control APK unexpectedly started embedded Node")
                conn = http.client.HTTPConnection("127.0.0.1", ports["admin"], timeout=10)
                try:
                    conn.request("GET", "/api/runtime")
                    response = conn.getresponse()
                    engine = json.load(response)["capabilities"]["jsEngine"]
                    if response.status != 200 or engine["mode"] != "embedded" or engine["online"]:
                        raise RuntimeError("Control must have embedded mode and no available executor")
                finally:
                    conn.close()
            else:
                row["firstJsMs"] = first_js(ports["admin"])
            rows.append(row)
            print(json.dumps({"run": index + 1, **row}), flush=True)
        common = set.intersection(*(set(row) for row in rows))
        print(json.dumps({"median": {k: median(row[k] for row in rows) for k in sorted(common)}}))
    finally:
        for port in ports.values():
            adb("forward", "--remove", f"tcp:{port}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--serial", required=True)
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--idle-seconds", type=int, choices=range(1, 61), default=10)
    parser.add_argument("--node-off", action="store_true",
                        help="measure a control APK without a running JS executor")
    bench(parser.parse_args())

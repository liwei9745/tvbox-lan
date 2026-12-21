"""Short, direct health checks for the configured TVBox services only."""
import json
from concurrent.futures import ThreadPoolExecutor
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def service_json(base, path):
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(base + path, timeout=1.2) as response:
            data = json.loads(response.read(65536))
            return data if isinstance(data, dict) and data.get("ok") is True else {}
    except Exception:
        return {}


def ready(base, service):
    return bool(base and base != "http://127.0.0.1:9" and
                service_json(base, "/health").get("service") == service)


def detect(kind, player, node, adb, host):
    # Android contains a Python player, not Node or an ADB host.
    if kind == "android":
        node = adb = ""
    with ThreadPoolExecutor(max_workers=3) as pool:
        player_up = pool.submit(ready, player, "tvbox-player")
        js_up = pool.submit(ready, node, "tvbox-jsdev")
        adb_up = pool.submit(ready, adb, "tvbox-adb").result()
        connected = False
        if adb_up and host:
            target = host if ":" in host else host + ":5555"
            devices = service_json(adb, "/devices").get("devices") or []
            connected = isinstance(devices, list) and any(
                isinstance(d, dict) and d.get("state") == "device" and d.get("serial") == target
                for d in devices)
        return {"httpProbe": True, "dnsProbe": True, "tlsProbe": True, "cmsDirect": True,
                "jsStatic": True, "md5Check": True, "pythonRuntime": player_up.result(),
                "nodeRunner": js_up.result(), "jsRuntime": js_up.result(),
                "adbControl": adb_up, "devicePlaybackTest": connected}

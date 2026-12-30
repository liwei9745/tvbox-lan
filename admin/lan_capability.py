"""Short-lived LAN consent for a fixed, read-only TVBox-LAN capability request."""
import http.client
import ipaddress
import json
import re
import threading
import time


_NETWORKS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
TTL = 600


def local_request(headers, peer):
    host = headers.get("Host", "").lower()
    return (peer in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
            and bool(re.fullmatch(r"(127[.]0[.]0[.]1|localhost|\[::1\])(:[0-9]{1,5})?", host))
            and headers.get("Origin", "").lower() in ("http://" + host, "https://" + host)
            and headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
            and not any(h in headers for h in ("Forwarded", "X-Forwarded-For", "X-Real-IP", "X-Forwarded-Proto"))
            and headers.get_content_type() == "application/json")


def normalize(value):
    if not isinstance(value, str):
        raise ValueError("请填写协助端地址。")
    match = re.fullmatch(r"(https?)://([0-9.]{7,15}):([1-9][0-9]{0,4})/?", value.strip())
    if not match or int(match[3]) not in (18080, 18090):
        raise ValueError("请填写私网 IPv4 工作台地址，端口为 18080 或 18090，不含路径和口令。")
    try:
        address = ipaddress.IPv4Address(match[2])
    except ValueError:
        raise ValueError("私网 IPv4 地址无效。") from None
    if not any(address in n and address not in (n.network_address, n.broadcast_address) for n in _NETWORKS):
        raise ValueError("仅支持局域网私有 IPv4 地址。")
    return f"{match[1]}://{address}:{match[3]}"


def read_status(peer):
    scheme, endpoint = normalize(peer).split("://")
    host, port = endpoint.split(":")
    cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
    conn = cls(host, int(port), timeout=5)
    try:
        # Direct socket, fixed path, no redirects, no cookies or credentials.
        conn.request("GET", "/api/browser/status", headers={"Accept": "application/json", "Connection": "close"})
        reply = conn.getresponse()
        if reply.status in (401, 403):
            raise ValueError("对方要求身份验证，未发送登录信息。")
        if reply.status != 200 or reply.headers.get_content_type() != "application/json":
            raise ValueError("协助端未返回有效的工作台状态。")
        raw = reply.read(16385)
        if len(raw) > 16384:
            raise ValueError("协助端响应过大。")
        data = json.loads(raw.decode("utf-8"))
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("无法读取协助端，请核对局域网、端口与服务状态。") from None
    finally:
        conn.close()
    if not isinstance(data, dict) or data.get("service") != "tvbox-browser-probe" or data.get("ok") is not True:
        raise ValueError("无法确认对方是 TVBox-LAN 浏览器探针。")
    def count(field):
        n = data.get(field)
        return n if type(n) is int and 0 <= n <= 128 else None
    return {"available": data.get("available") is True, "playwright": data.get("playwright") is True,
            "active": count("active"), "maxConcurrent": count("max_concurrent")}


class CapabilityGrant:
    """One volatile grant per local service, never used by the scan pipeline."""
    def __init__(self):
        self.lock = threading.Lock()
        self.peer = ""
        self.until = 0
        self.generation = 0
        self.busy = False

    def _view(self):
        ttl = max(0, int(self.until - time.monotonic()))
        return {"ok": True, "peer": self.peer if ttl else "", "ttl": ttl, "scope": "status_only"}

    def apply(self, body):
        if not isinstance(body, dict):
            raise ValueError("请求格式错误。")
        action = body.get("action")
        with self.lock:
            if action == "revoke":
                self.generation += 1
                self.peer, self.until = "", 0
                return self._view()
            if action == "status":
                return self._view()
            if self.busy:
                raise ValueError("正在检查协助端，请稍后再试。")
            if action == "grant" and body.get("confirm") is True:
                peer = normalize(body.get("peer"))
                self.generation += 1
                self.peer, self.until = "", 0
            elif action == "check" and self._view()["peer"] and body.get("peer") == self.peer:
                peer = self.peer
            else:
                raise ValueError("请核对协助端并重新授权。")
            generation = self.generation
            self.busy = True
        try:
            status = read_status(peer)
            with self.lock:
                if generation != self.generation or (action == "check" and not self._view()["peer"]):
                    raise ValueError("授权已撤销或过期。")
                if action == "grant":
                    self.peer, self.until = peer, time.monotonic() + TTL
                return dict(self._view(), capability=status)
        finally:
            with self.lock:
                self.busy = False

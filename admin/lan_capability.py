"""Independent LAN permissions for status checks and single-use offline fixtures."""
import http.client
import ipaddress
import json
import re
import secrets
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


SELFTEST_SCOPE = "offline_selftest"
OFFER_TTL = 120


def offer_request(headers, peer, authenticated):
    # Only the existing local console, or an authenticated private-IP admin UI.
    if local_request(headers, peer):
        return True
    if not authenticated or headers.get_content_type() != "application/json":
        return False
    origin = headers.get("Origin", "")
    try:
        normalize(origin)
    except ValueError:
        return False
    return (origin in ("http://" + headers.get("Host", ""), "https://" + headers.get("Host", ""))
            and headers.get("Sec-Fetch-Site", "same-origin") == "same-origin")


def _result():
    return {"ok": True, "scope": SELFTEST_SCOPE, "passed": True, "playbackVerified": False}


class FixtureFailed(Exception):
    """An authorized fixture failed, distinct from an invalid code."""


class OfflineOffer:
    """Single-use capability. No remote page, source data or executable input."""
    def __init__(self):
        self.lock = threading.Lock()
        self.code = None
        self.expires = 0
        self.failures = 0
        self.generation = 0
        self.busy = False
        self.offer_id = None
        self.scoped = False

    def _state(self, offer_id):
        if self.offer_id != offer_id:
            return "inactive"
        if time.monotonic() >= self.expires:
            self.code = None
            return "expired"
        if self.busy:
            return "running"
        return "pending" if self.code else "inactive"

    def manage(self, body, ready):
        with self.lock:
            if isinstance(body, dict) and set(body) == {"action", "offerId"}:
                offer_id = body["offerId"]
                if not isinstance(offer_id, str) or not re.fullmatch("[0-9a-f]{32}", offer_id):
                    raise ValueError("无效的授权标识。")
                state = self._state(offer_id)
                if body["action"] == "status":
                    return {"ok": True, "state": state}
                if body["action"] != "revoke":
                    raise ValueError("无效的授权操作。")
                if state not in ("pending", "running"):
                    return {"ok": True, "revoked": False}
                self.generation += 1
                self.code = self.offer_id = None
                return {"ok": True, "revoked": True}
            # Legacy consoles may revoke only a grant created with the old protocol.
            if body == {"action": "revoke"}:
                if self.scoped and (self.code or self.busy) and time.monotonic() < self.expires:
                    raise ValueError("请在生成授权码的页面撤销本次授权。")
                self.generation += 1
                self.code = self.offer_id = None
                return {"ok": True}
            scoped = isinstance(body, dict) and body.get("scoped") is True
            expected = {"action": "create", "confirm": True}
            if scoped:
                expected["scoped"] = True
            if body != expected or body.get("confirm") is not True:
                raise ValueError("需要确认仅允许一次离线自检。")
            if not ready:
                raise ValueError("需要已配置认证的本机浏览器探针。")
            if self.busy:
                raise ValueError("已有自检正在执行，请等待完成。")
            if self.code and self.expires > time.monotonic():
                raise ValueError("已有授权码，请先撤销或等待到期。")
            self.generation += 1
            self.failures = 0
            self.code = f"{secrets.randbelow(100000000):08d}"
            self.expires = time.monotonic() + OFFER_TTL
            self.scoped = scoped
            self.offer_id = secrets.token_hex(16)
            return {"ok": True, "code": self.code, "offerId": self.offer_id,
                    "ttl": OFFER_TTL, "scope": SELFTEST_SCOPE}

    def redeem(self, body, run):
        with self.lock:
            if not self.code or time.monotonic() >= self.expires:
                self.code = None
                raise ValueError("授权码无效或已失效。")
            code = body.get("code") if isinstance(body, dict) else None
            if (not isinstance(code, str) or not re.fullmatch("[0-9]{8}", code)
                    or set(body) != {"code"} or not secrets.compare_digest(code, self.code)):
                self.failures += 1
                if self.failures >= 5:
                    self.code = None
                raise ValueError("授权码无效或已失效。")
            self.code = None  # Consume before releasing the lock, including on failure.
            generation = self.generation
            self.busy = True
        try:
            failure = None
            try:
                result = run()
            except ValueError as exc:
                failure = exc
            with self.lock:
                if generation != self.generation or time.monotonic() >= self.expires:
                    raise ValueError("授权已撤销或过期。")
                if failure is not None:
                    raise FixtureFailed() from failure
                return result
        finally:
            with self.lock:
                self.busy = False


def _post_fixed(conn, path, payload, headers):
    try:
        conn.request("POST", path, body=json.dumps(payload).encode("ascii"),
                     headers={"Content-Type": "application/json", "Connection": "close", **headers})
        reply = conn.getresponse()
        if reply.status != 200 or reply.headers.get_content_type() != "application/json":
            if path == "/selftest":
                if reply.status == 429:
                    raise ValueError("探针繁忙，请等待当前任务完成。")
                if reply.status == 403:
                    raise ValueError("本机探针认证失败，请核对服务配置。")
                if reply.status == 404:
                    raise ValueError("当前探针版本不支持离线自检。")
                raise ValueError("浏览器未通过离线自检，请检查运行时和系统依赖。")
            if reply.status == 403:
                raise ValueError("授权码无效、过期或已撤销。")
            raise ValueError("未能完成离线自检，请检查两端版本和探针状态。")
        raw = reply.read(4097)
        if len(raw) > 4096:
            raise ValueError("协助端响应过大。")
        value = json.loads(raw.decode("utf-8"))
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("自检响应中断，请重新确认协助端和网络。") from None
    finally:
        conn.close()
    if (not isinstance(value, dict) or value.get("ok") is not True or value.get("scope") != SELFTEST_SCOPE
            or value.get("passed") is not True or value.get("playbackVerified") is not False):
        raise ValueError("未收到有效的离线自检结果。")
    return _result()


def _fixture_port(probe):
    match = re.fullmatch(r"http://(127[.]0[.]0[.]1|localhost):([1-9][0-9]{0,4})", probe)
    return int(match[2]) if match and 1024 <= int(match[2]) <= 65535 else None


def supports_local_fixture(probe, token):
    return bool(token and _fixture_port(probe))


def run_local_fixture(probe, token):
    port = _fixture_port(probe)
    if not token or not port:
        raise ValueError("仅允许已授权的本机探针执行自检。")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=45)
    return _post_fixed(conn, "/selftest", {}, {"X-Browser-Probe-Token": token})


def request_fixture(body):
    if set(body) != {"action", "peer", "code", "confirm"} or body["confirm"] is not True or body["action"] != "selftest":
        raise ValueError("请单独确认离线自检。")
    code = body.get("code")
    if not isinstance(code, str) or not re.fullmatch("[0-9]{8}", code):
        raise ValueError("请填写协助端提供的 8 位授权码。")
    peer = normalize(body["peer"])
    scheme, endpoint = peer.split("://")
    host, port = endpoint.split(":")
    cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
    result = _post_fixed(cls(host, int(port), timeout=50), "/api/browser/lan-selftest", {"code": code}, {})
    return dict(result, peer=peer)

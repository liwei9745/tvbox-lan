"""按需检查一条已登记的源。仅验证 HTTP、JS 静态特征和摘要，不执行脚本。"""
import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, suppress
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit


_TIMEOUT = 5
_MAX_REDIRECTS = 3
_MD5_LIMIT = 4096
_JS_LIMIT = 64 * 1024 * 1024
# Mirror admin.JS_SPIDER_SIGNS and include the bundle marker, without importing the server.
_SIGNS = (b"homecontent", b"categorycontent", b"detailcontent", b"playercontent", b"searchcontent",
          b"class spider", b"class myspider", b"var rule", b"rule =", b"__js__", b"js2proxy",
          b"csp_", b"catvod", b"spider", b"websitebundle")
_OVERLAP = max(map(len, _SIGNS)) - 1
# getaddrinfo does not honor socket timeouts. Bound concurrent resolver work.
_RESOLVER = ThreadPoolExecutor(max_workers=4, thread_name_prefix="source-dns")


class _Problem(Exception):
    def __init__(self, code, message, status="error"):
        self.code, self.message, self.status = code, message, status


def _md5_source(site):
    # Two IDs can represent different subscriptions with the same public URL.
    urls, identities = set(), set()
    entries = site.get("import_sources")
    for item in [*(entries if isinstance(entries, list) else []), {"url": site.get("import_url")}]:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        parsed = urlsplit(item["url"].strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            continue
        if parsed.path.rsplit("/", 1)[-1].lower() != "index.js.md5":
            continue
        public = parsed._replace(netloc=parsed.netloc.rsplit("@", 1)[-1].lower(),
                                 query="", fragment="").geturl()
        urls.add(public)
        if item.get("id"):
            identities.add(str(item["id"]))
    if len(urls) > 1 or len(identities) > 1:
        raise _Problem("ambiguous_source", "关联多个 index.js.md5 来源，未自动选择或联网。", "not_applicable")
    if not urls:
        raise _Problem("no_target", "本地 JS 未关联 index.js.md5；不执行脚本。", "not_applicable")
    return urls.pop()


def _local_js(root, api, result):
    try:
        relative = api[2:]
        if relative.startswith("/") or "\\" in relative or ":" in relative or ".." in relative.split("/"):
            raise ValueError
        base = (Path(root) / "www").resolve(strict=True)
        path = (base / relative).resolve(strict=True)
        if not path.is_relative_to(base) or path.suffix.lower() != ".js" or not path.is_file():
            raise ValueError
        digest = hashlib.md5(usedforsecurity=False)
        size, tail, found = 0, b"", False
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(65536), b""):
                size += len(block)
                if size > _JS_LIMIT:
                    raise _Problem("local_size", "本地 JS 超过 64 MiB 检查上限。")
                digest.update(block)
                if not found:
                    data = tail + block.lower()
                    found = any(marker in data for marker in _SIGNS)
                    tail = data[-_OVERLAP:]
        result["static_signature"] = found
        return digest.hexdigest().encode("ascii")
    except (OSError, RuntimeError, ValueError):
        raise _Problem("local_file", "本地 JS 不存在、不可读或路径越界。") from None


def _origin(parsed):
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.port == 0:
        raise ValueError
    host = parsed.hostname.encode("idna").decode("ascii").lower()
    if not re.fullmatch(r"[a-z0-9_.:-]+", host):
        raise ValueError
    return parsed.scheme, host, parsed.port or (443 if parsed.scheme == "https" else 80)


def _public(ip):
    if ip.version == 6:
        if ip.ipv4_mapped:
            return _public(ip.ipv4_mapped)
        # Exclude transition/tunnel and translation ranges, including NAT64.
        if ip not in ipaddress.ip_network("2000::/3") or ip.sixtofour or ip.teredo:
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _resolve(host, port, result):
    future = _RESOLVER.submit(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    try:
        addresses = future.result(timeout=_TIMEOUT)
    except TimeoutError:
        future.cancel()
        result["dns"] = "error"
        raise _Problem("dns_timeout", "DNS 解析超时。") from None
    except OSError:
        addresses = []
    if not addresses:
        result["dns"] = "error"
        raise _Problem("dns_error", "DNS 解析失败。")
    result["dns"] = "ok"
    if any(not _public(ipaddress.ip_address(addr[0])) for *_, addr in addresses):
        raise _Problem("blocked_address", "目标含非公网地址，已阻止连接。")
    return addresses


def _connect(addresses):
    # Use only the exact socket addresses already checked; never re-resolve.
    deadline = time.monotonic() + _TIMEOUT
    for family, socktype, proto, _, addr in addresses:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        try:
            sock = socket.socket(family, socktype, proto)
        except OSError:
            continue
        try:
            sock.settimeout(remaining)
            sock.connect(addr)
            sock.settimeout(_TIMEOUT)
            return sock
        except TimeoutError:
            sock.close()
            raise
        except OSError:
            sock.close()
    raise _Problem("connect_error", "无法建立 TCP 连接。")


def _request(parsed, addresses, result):
    scheme, host, port = _origin(parsed)
    target = quote(parsed.path or "/", safe="/%:;=+@,!$&'()*~-._")
    if parsed.query:
        target += "?" + quote(parsed.query, safe="%/?@:;=+,$&!'()*~-._")
    # Supplying the socket ourselves bypasses proxy, cookie and auth handlers.
    with closing(http.client.HTTPConnection(host, port, timeout=_TIMEOUT)) as conn:
        conn.auto_open = False
        conn.sock = _connect(addresses)
        if scheme == "https":
            try:
                conn.sock = ssl.create_default_context().wrap_socket(conn.sock, server_hostname=host)
            except OSError as exc:
                result["tls"] = "error"
                if isinstance(exc, ssl.SSLCertVerificationError):
                    raise _Problem("tls_certificate", "TLS 证书验证失败。") from None
                if isinstance(exc, TimeoutError):
                    raise _Problem("tls_timeout", "TLS 握手超时。") from None
                raise _Problem("tls_error", "TLS 握手失败。") from None
            result["tls"] = "ok"
        authority = "[" + host + "]" if ":" in host else host
        if port != (443 if scheme == "https" else 80):
            authority += ":" + str(port)
        conn.request("GET", target, headers={"Host": authority, "Connection": "close"})
        with conn.getresponse() as response:
            status = result["http_status"] = response.status
            if status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise _Problem("redirect_invalid", "重定向缺少目标地址。")
                return location, None
            if status in (401, 403):
                raise _Problem("http_auth", "HTTP %d：需要认证或访问被拒绝，未使用导入凭据。" % status)
            if not 200 <= status < 300:
                raise _Problem("http_error", "HTTP %d：未返回成功状态。" % status)
            if result["kind"] != "js_md5":
                return None, None
            expected = response.length
            body = response.read(_MD5_LIMIT + 1)
            if status == 206 or len(body) > _MD5_LIMIT or (expected is not None and len(body) != expected):
                raise _Problem("md5_invalid", "远程 MD5 响应不完整或超过大小限制。")
            return None, body


def _fetch(url, result):
    parsed = urlsplit(url)
    parsed = parsed._replace(netloc=parsed.netloc.rsplit("@", 1)[-1], fragment="")
    origin = _origin(parsed)
    addresses = _resolve(origin[1], origin[2], result)
    while True:
        location, body = _request(parsed, addresses, result)
        if location is None:
            return body
        if result["redirects"] >= _MAX_REDIRECTS:
            raise _Problem("redirect_limit", "重定向次数超过上限。")
        parsed = urlsplit(urljoin(parsed.geturl(), location))
        if parsed.username is not None or _origin(parsed) != origin:
            raise _Problem("redirect_blocked", "已阻止跨源或携带认证信息的重定向。")
        result.update(redirects=result["redirects"] + 1, http_status=None, tls="n/a")


def _check(site, root, result):
    if not isinstance(site, dict):
        raise _Problem("no_target", "只支持已登记的单条源记录。", "not_applicable")
    api = str(site.get("api") or "").strip()
    path = api.partition("?")[0].partition("#")[0]
    if (site.get("group") == "JAR" or site.get("spider") or api.startswith("csp_")
            or path.lower().endswith(".jar")):
        raise _Problem("client_source", "CSP/JAR 需客户端运行，不下载或执行。", "not_applicable")
    if api.lower().startswith(("http://", "https://")):
        result["kind"] = "api"
        _fetch(api, result)
        result.update(status="ok", code="http_ok", message="HTTP 请求成功；未执行脚本，不能据此判断可播。")
        return
    if not path.startswith("./") or not path.lower().endswith(".js"):
        raise _Problem("no_target", "没有可检测的远程 API；不执行本地脚本。", "not_applicable")
    try:
        url = _md5_source(site)
    except _Problem:
        # Keep the no-target reason even if the optional local file is missing.
        with suppress(_Problem):
            _local_js(root, path, result)
        raise
    result["kind"] = "js_md5"
    digest = _local_js(root, path, result)
    body = _fetch(url, result)
    match = re.fullmatch(rb"([0-9a-fA-F]{32})(?:[ \t]+\*?index\.js)?", body.strip())
    if not match:
        raise _Problem("md5_invalid", "远程 MD5 格式无效。")
    result["md5_match"] = digest == match[1].lower()
    if not result["md5_match"]:
        raise _Problem("md5_mismatch", "本地 JS 与远程 MD5 不一致；未更新或执行脚本。")
    result.update(status="ok", code="md5_match", message="本地 JS 与远程 MD5 一致；不代表签名可信、执行成功或可播。")


def check_site(site, root):
    """Accept one server-loaded site record, never a user-provided URL or options."""
    started = time.monotonic()
    result = dict(kind="none", status="error", dns="n/a", tls="n/a", http_status=None,
                  redirects=0, md5_match=None, static_signature=None)
    try:
        _check(site, root, result)
    except _Problem as exc:
        result.update(status=exc.status, code=exc.code, message=exc.message)
    except TimeoutError:
        result.update(code="timeout", message="网络请求超时。")
    except (ValueError, http.client.InvalidURL):
        result.update(code="invalid_url", message="登记地址或重定向地址无效。")
    except (OSError, http.client.HTTPException):
        result.update(code="network_error", message="网络连接中断或 HTTP 响应异常。")
    result["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    return result

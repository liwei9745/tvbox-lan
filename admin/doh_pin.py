"""DoH-resolved pinned HTTP(S) fetch used as a same-host diagnostic fallback (P0-3).

Why this exists: a source can look dead because the server DNS, a fake-IP proxy or
a regional gateway is broken.  Globalping tests other vantage points; this module
tests *this machine* with DNS resolved separately over DoH and the socket pinned to
the resolved address while keeping Host/SNI intact.  It is only a fallback for
network-class failures, never the normal request path.

Standard library only.  Design adapted from the DoH pinning approach in
zhuzhuyule/juhe-subhub (gzip + Content-Length checks, SNI/Host preserved, cross-domain
redirects re-resolved).
"""
import gzip
import http.client
import io
import ipaddress
import json
import os
import socket
import ssl
import time
import zlib
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

DOH_ENDPOINTS = ("https://doh.pub/dns-query", "https://cloudflare-dns.com/dns-query")
ENABLED = os.environ.get("TVBOX_DOH", "1").strip().lower() not in ("0", "false", "off", "no")
DEFAULT_TIMEOUT = 20
MAX_BYTES = 5 * 1024 * 1024
MAX_HOPS = 5
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TVBox-LAN-DoH"
REDIRECT_CODES = (301, 302, 303, 307, 308)


class DohError(Exception):
    """Base class so admin.cms_probe can classify DoH failures as transient."""


class DohResolveError(DohError):
    pass


class DohFetchError(DohError):
    pass


def _parse_doh_answer(payload):
    try:
        doc = json.loads(payload.decode("utf-8", "replace") if isinstance(payload, (bytes, bytearray)) else payload)
    except (TypeError, ValueError):
        return []
    if not isinstance(doc, dict):
        return []
    ips = []
    for ans in doc.get("Answer") or []:
        if not isinstance(ans, dict) or int(ans.get("type") or 0) != 1:
            continue
        ip = str(ans.get("data") or "").strip()
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            continue
        if ip not in ips:
            ips.append(ip)
    return ips


def _idna(host):
    try:
        return host.encode("idna").decode("ascii")
    except Exception:
        return host


def doh_resolve(host, timeout=4, endpoints=None, deadline=None):
    """Resolve A records through DoH JSON API; try endpoints in order."""
    host = str(host or "").strip().rstrip(".")
    if not host:
        raise DohResolveError("empty host")
    try:
        ipaddress.ip_address(host)
        return [host]
    except ValueError:
        pass
    host = _idna(host)
    errors = []
    for base in (endpoints or DOH_ENDPOINTS):
        sep = "&" if "?" in base else "?"
        url = base + sep + urlencode({"name": host, "type": "A"})
        t = timeout
        if deadline is not None:
            rem = deadline - time.monotonic()
            if rem <= 0:
                errors.append("%s: deadline exceeded" % base)
                break
            t = max(0.2, min(timeout, rem))
        try:
            req = Request(url, headers={"Accept": "application/dns-json", "User-Agent": USER_AGENT})
            with urlopen(req, timeout=t) as r:
                payload = r.read(64 * 1024)
            ips = _parse_doh_answer(payload)
            if ips:
                return ips
            errors.append("%s: no A records" % base)
        except Exception as e:
            errors.append("%s: %s" % (base, type(e).__name__))
    raise DohResolveError("DoH resolve failed: " + "; ".join(errors)[:300])


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, ip, timeout):
        super().__init__(host, port, timeout=timeout)
        self._pinned_ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, ip, timeout, context):
        super().__init__(host, port, timeout=timeout, context=context)
        self._pinned_ip = ip

    def connect(self):
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _gunzip_limited(raw, limit):
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
            out = gz.read(limit + 1)
    except (OSError, EOFError, zlib.error):
        raise
    if len(out) > limit:
        raise DohFetchError("truncated response: gzip output exceeds limit")
    return out


def _fetch_once(url, timeout, headers, resolve_fn, max_bytes, context):
    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.hostname:
        raise DohFetchError("unsupported URL scheme or missing host")
    host = _idna(parsed.hostname)
    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        ips = resolve_fn(host)
    except DohError:
        raise
    except Exception as e:
        raise DohResolveError("resolve callback failed: %s" % str(e)[:120]) from e
    if not ips:
        raise DohResolveError("no A records for %s" % host)
    target = parsed.path or "/"
    if parsed.query:
        target += "?" + parsed.query
    hdrs = {"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "gzip"}
    if isinstance(headers, dict):
        hdrs.update({str(k): str(v) for k, v in headers.items() if str(k).lower() != "host"})
    hdrs["Host"] = parsed.netloc.rsplit("@", 1)[-1]
    last_err = None
    for ip in ips:
        conn = None
        try:
            if scheme == "https":
                conn = _PinnedHTTPSConnection(host, port, ip, timeout, context)
            else:
                conn = _PinnedHTTPConnection(host, port, ip, timeout)
            conn.request("GET", target, headers=hdrs)
            resp = conn.getresponse()
            raw = resp.read(max_bytes)
            rh = {}
            for k, v in resp.getheaders():
                rh[str(k).lower()] = v
            cl = str(rh.get("content-length") or "").strip()
            if cl.isdigit() and int(cl) <= max_bytes and len(raw) != int(cl):
                raise DohFetchError("truncated response: Content-Length %s, read %d" % (cl, len(raw)))
            enc = (rh.get("content-encoding") or "").lower()
            if "gzip" in enc:
                try:
                    raw = _gunzip_limited(raw, max_bytes)
                except DohFetchError:
                    raise
                except (OSError, EOFError, zlib.error) as e:
                    raise DohFetchError("bad/truncated gzip response: %s" % str(e)[:80]) from e
            return {"status": resp.status, "headers": rh, "body": raw, "ip": ip}
        except DohFetchError:
            raise
        except Exception as e:
            last_err = e
            continue
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    raise DohFetchError("connect failed: %s" % (str(last_err)[:120] or "no address"))


def fetch(url, timeout=DEFAULT_TIMEOUT, headers=None, max_bytes=MAX_BYTES,
          max_hops=MAX_HOPS, resolve=None, deadline=None):
    """GET via a DoH-pinned connection, following redirects with re-resolution.

    deadline is an optional time.monotonic() value shared across DNS + all hops so
    a fallback probe has a bounded worst-case duration.
    """
    if not ENABLED:
        raise DohFetchError("DoH fallback disabled (TVBOX_DOH=0)")
    def _resolve_with_budget(host):
        if resolve is not None:
            return resolve(host)
        if deadline is None:
            return doh_resolve(host)
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise DohResolveError("deadline exceeded")
        return doh_resolve(host, timeout=max(0.2, min(4.0, rem)), deadline=deadline)
    resolve_fn = _resolve_with_budget
    context = ssl.create_default_context()
    current = str(url)
    hops = 0
    while True:
        hop_timeout = timeout
        if deadline is not None:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise DohFetchError("deadline exceeded")
            hop_timeout = max(0.2, min(timeout, rem))
        step = _fetch_once(current, hop_timeout, headers, resolve_fn, max_bytes, context)
        status = int(step["status"])
        loc = step["headers"].get("location")
        if status in REDIRECT_CODES and loc:
            if hops >= max_hops:
                raise DohFetchError("too many redirects (%d)" % max_hops)
            nxt = urljoin(current, loc)
            nxt_scheme = urlsplit(nxt).scheme.lower()
            if nxt_scheme not in ("http", "https"):
                raise DohFetchError("redirected to unsupported scheme")
            current = nxt
            hops += 1
            continue
        return {"status": status, "headers": step["headers"], "body": step["body"],
                "final": current, "ip": step["ip"], "hops": hops, "via": "doh"}


def fetch_json(url, **kwargs):
    """Fetch and JSON-decode a URL through the DoH-pinned channel."""
    resp = fetch(url, **kwargs)
    if int(resp.get("status") or 0) != 200:
        raise DohFetchError("DoH HTTP %s" % resp.get("status"))
    try:
        return json.loads(resp["body"].decode("utf-8", "replace").lstrip("\ufeff"))
    except (UnicodeError, ValueError) as e:
        raise DohFetchError("DoH response is not JSON: %s" % str(e)[:80]) from e

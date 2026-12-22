"""Explicit, authenticated NAS backup exchange metadata."""
import base64, os, json, hashlib, re, time
import portable_backup

# Explicitly allowed sync scopes. "secrets" and "history" must never be pulled by sync.
SYNC_SCOPES = {
    "settings": ["settings"],
    "sources": ["sites", "scripts", "states"],
    "settings+sources": ["settings", "sites", "scripts", "states"],
}

def scope_groups(scope):
    return list(SYNC_SCOPES.get(str(scope or "settings"), []))

def _backup_query(scope):
    if scope == "settings":
        return "scope=settings"
    if scope == "sources":
        return "scope=sources"
    return "groups=" + ",".join(SYNC_SCOPES[scope])

def rollback_backup_path(backups_dir, name):
    name = str(name or "")
    if not re.fullmatch(r"sync-before-[A-Za-z0-9_.-]+\.zip", name):
        return ""
    base = os.path.abspath(backups_dir)
    path = os.path.abspath(os.path.join(base, name))
    return path if os.path.dirname(path) == base and os.path.isfile(path) else ""

def _path(root): return os.path.join(root, "data", "sync.json")
def load(root):
    try:
        with open(_path(root), "r", encoding="utf-8") as f: data = json.load(f)
        return data if isinstance(data, dict) else {"enabled": False, "peers": [], "last": None}
    except Exception:
        return {"enabled": False, "peers": [], "last": None}
def save(root, data):
    os.makedirs(os.path.dirname(_path(root)), exist_ok=True)
    tmp = _path(root) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _path(root))
def normalize_peer(url):
    u = str(url or "").strip().rstrip("/")
    if not (u.startswith("https://") or u.startswith("http://")): return ""
    # Never persist userinfo in the sync peer record.
    from urllib.parse import urlsplit, urlunsplit
    p = urlsplit(u)
    if not p.hostname: return ""
    return urlunsplit((p.scheme, p.hostname + (":" + str(p.port) if p.port else ""), p.path, "", ""))
def public_status(root):
    d = load(root)
    return {"enabled": bool(d.get("enabled")), "peers": [{"id": x.get("id"), "url": x.get("url"), "lastSync": x.get("lastSync"), "lastHash": x.get("lastHash")} for x in d.get("peers", [])], "last": d.get("last")}
def record(root, peer_id, digest, count, result="ok", url=""):
    d = load(root)
    d.setdefault("peers", [])
    item = next((x for x in d["peers"] if x.get("id") == peer_id), None)
    if item is None:
        item = {"id": peer_id, "url": "", "lastSync": None, "lastHash": ""}
        d["peers"].append(item)
    peer_url = url or (peer_id if str(peer_id).startswith(("http://", "https://")) else "")
    if peer_url and not item.get("url"): item["url"] = peer_url
    item.update(lastSync=int(time.time()), lastHash=digest if result == "ok" else item.get("lastHash"), lastResult=result, count=count)
    d["last"] = {"peer": peer_id, "result": result, "files": count, "ts": int(time.time()), "hash": digest if result == "ok" else ""}
    save(root, d)
    return d["last"]
def fingerprint(raw): return hashlib.sha256(raw).hexdigest()


def auth_headers(username="", password=""):
    if not password:
        return {}
    token = base64.b64encode(((username or "admin") + ":" + str(password)).encode("utf-8")).decode("ascii")
    return {"Authorization": "Basic " + token}

def pull_backup(url, timeout=20, username="", password="", scope="settings"):
    from urllib.request import Request, urlopen
    if not url.startswith(("http://", "https://")):
        raise ValueError("invalid peer")
    scope = str(scope or "settings")
    if scope not in SYNC_SCOPES:
        raise ValueError("invalid sync scope")
    headers = {"User-Agent": "tvbox-lan-sync"}
    headers.update(auth_headers(username, password))
    req = Request(url.rstrip("/") + "/api/backup/zip?" + _backup_query(scope), headers=headers)
    from urllib.error import HTTPError
    try:
        with urlopen(req, timeout=timeout) as resp:
            if resp.status != 200 or not resp.headers.get("Content-Type", "").startswith("application/zip"):
                raise ValueError("not backup zip")
            data = resp.read(32 * 1024 * 1024 + 1)
    except HTTPError as e:
        if e.code in (401, 403):
            raise ValueError("NAS 管理台认证失败，请检查管理密码") from e
        raise
    if len(data) > 32 * 1024 * 1024:
        raise ValueError("backup too large")
    info = portable_backup.inspect_backup(data)
    # inspect_backup intentionally exports a sample; sync needs full digest map.
    import zipfile, json
    with zipfile.ZipFile(__import__("io").BytesIO(data)) as z:
        manifest = json.loads(z.read("manifest.json").decode("utf-8"))
    if manifest.get("includeSecrets"):
        raise ValueError("同步拒绝包含凭据的备份")
    if set(manifest.get("groups") or []) != set(SYNC_SCOPES[scope]):
        raise ValueError("远端备份范围与请求不一致")
    info["manifest"] = manifest
    return data, info


def push_backup(url, raw, timeout=20):
    import base64
    from urllib.request import Request, urlopen
    body = json.dumps({"data": base64.b64encode(raw).decode("ascii")}).encode("utf-8")
    req = Request(url.rstrip("/") + "/api/backup/zip/inspect", data=body, headers={"Content-Type": "application/json", "User-Agent": "tvbox-lan-sync"})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def manifest_digests(manifest):
    return {str(e.get("path")): str(e.get("sha256")) for e in (manifest or {}).get("files", []) if e.get("path") and e.get("sha256")}


def _scope_files(groups, root):
    if groups is None:
        return ["data/" + sub for sub in ("sites.json", "service.json", "settings.json", "rollout.json")]
    candidates = set()
    for group in groups:
        spec = portable_backup.GROUP_SPECS.get(group) or {}
        candidates.update(spec.get("files") or [])
        for directory in spec.get("dirs") or []:
            base = os.path.join(root, *directory.split("/"))
            for dirpath, _dirs, names in os.walk(base):
                for name in names:
                    rel = os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/")
                    candidates.add(rel)
    return candidates

def compare_digests(remote_files, root, groups=None):
    changed, new_files = [], []
    for name, digest in (remote_files or {}).items():
        if not name.startswith(("data/", "www/")) or ".." in name.split("/"): continue
        path = os.path.join(root, *name.split("/"))
        try:
            with open(path, "rb") as fh: local = fh.read()
        except OSError:
            new_files.append(name); continue
        if hashlib.sha256(local).hexdigest() != digest: changed.append(name)
    removed = []
    for name in _scope_files(groups, root):
        if name not in (remote_files or {}) and os.path.isfile(os.path.join(root, *name.split("/"))): removed.append(name)
    return {"changed": changed, "new": new_files, "removed": removed, "conflict": bool(changed or removed)}


def compare_manifest(remote, root):
    """Compare remote manifest hashes with files currently on this device."""
    changed, new_files, removed = [], [], []
    current = set()
    for entry in (remote or {}).get("files", []):
        name = str(entry.get("path") or "")
        if not name.startswith(("data/", "www/")) or ".." in name.split("/"): continue
        current.add(name)
        try:
            with open(os.path.join(root, *name.split("/")), "rb") as fh: raw = fh.read()
        except OSError: new_files.append(name); continue
        digest = hashlib.sha256(raw).hexdigest()
        if entry.get("sha256") and digest != entry.get("sha256"): changed.append(name)
    probe = os.path.join(root, "data")
    if os.path.isdir(probe):
        for sub in ("sites.json", "service.json", "settings.json", "rollout.json"):
            name = "data/" + sub
            if os.path.isfile(os.path.join(root, name)) and name not in current: removed.append(name)
    return {"changed": changed, "new": new_files, "removed": removed, "conflict": bool(changed or removed)}
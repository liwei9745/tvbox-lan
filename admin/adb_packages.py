"""Select and materialize trusted TVBox-LAN Android release APKs.

This module deliberately has no ADB or installer integration.  It only selects a
package for an already inspected device and verifies the APK before yielding a
temporary file.
"""

import contextlib
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import urllib.parse
import zipfile
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

PACKAGE = "com.liwei9745.tvboxlan"
EDITION_PACKAGES = {"tv": PACKAGE, "mobile": PACKAGE + ".mobile"}
ABIS = ("armeabi-v7a", "arm64-v8a", "x86_64")
ABI_ALIASES = {
    "aarch64": "arm64-v8a",
    "arm64": "arm64-v8a",
    "armv7l": "armeabi-v7a",
    "armv7": "armeabi-v7a",
    "x86-64": "x86_64",
    "amd64": "x86_64",
}
MAX_APK_BYTES = 512 * 1024 * 1024
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
_ASSET = re.compile(r"^TVBox-LAN-([0-9]+(?:\.[0-9]+){1,3})-android-(tv|mobile)-(armeabi-v7a|arm64-v8a|x86_64|universal)\.apk$")

_SHA = re.compile(r"^[0-9a-fA-F]{64}$")
_VERSION = re.compile(r"^[0-9]+(?:\.[0-9]+){1,3}$")

_DOWNLOAD_PREFIX = "https://github.com/liwei9745/tvbox-lan/releases/download/"
_ANDROID_NS = "http://schemas.android.com/apk/res/android"


def _fail(message):
    raise ValueError(message)


def _normal_abis(device):
    values = device.get("abis") if isinstance(device, dict) else None
    if not isinstance(values, (list, tuple)):
        _fail("设备 ABI 信息不可用")
    result = []
    for value in values:
        value = str(value or "").strip().lower()
        value = ABI_ALIASES.get(value, value)
        if value in ABIS and value not in result:
            result.append(value)
    if not result:
        _fail("设备没有受支持的 ABI")
    return result


def _edition(device):
    value = str(device.get("edition") or "").strip().lower() if isinstance(device, dict) else ""
    if value not in EDITION_PACKAGES:
        _fail("无法识别设备版本（仅支持 TV 或 mobile）")
    return value


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _size(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0 or value > MAX_APK_BYTES:
        _fail("安装包大小元数据无效")
    return value


def _parse_len(data, offset):
    first = data[offset]
    if first & 0x80:
        return ((first & 0x7f) << 8) | data[offset + 1], 2
    return first, 1


def _strings(data, start):
    if start + 28 > len(data):
        _fail("APK Manifest 损坏")
    count, styles, flags, strings_start = struct.unpack_from("<IIII", data, start + 8)
    if count > 100000 or start + 28 + count * 4 > len(data):
        _fail("APK Manifest 字符串池无效")
    utf8 = bool(flags & 0x100)
    values = []
    for index in range(count):
        relative = struct.unpack_from("<I", data, start + 28 + index * 4)[0]
        pos = start + strings_start + relative
        if pos >= len(data):
            _fail("APK Manifest 字符串池越界")
        if utf8:
            _, used = _parse_len(data, pos)  # UTF-16 unit count precedes the UTF-8 byte count
            pos += used
            length, used = _parse_len(data, pos)
            pos += used
            raw = data[pos:pos + length]
            values.append(raw.decode("utf-8", "replace"))
        else:
            units = struct.unpack_from("<H", data, pos)[0]
            pos += 2 if units < 0x8000 else 4
            if units >= 0x8000:
                units = ((units & 0x7fff) << 16) | struct.unpack_from("<H", data, pos - 2)[0]
            raw = data[pos:pos + units * 2]
            values.append(raw.decode("utf-16le", "replace"))
    return values


def _binary_manifest(data):
    if len(data) < 8 or struct.unpack_from("<H", data, 0)[0] != 3:
        _fail("APK Manifest 格式不支持")
    xml_header_size = struct.unpack_from("<H", data, 2)[0]
    pool_start = xml_header_size
    if pool_start + 8 > len(data) or struct.unpack_from("<H", data, pool_start)[0] != 1:
        _fail("APK Manifest 缺少字符串池")
    pool_size = struct.unpack_from("<I", data, pool_start + 4)[0]
    strings = _strings(data, pool_start)
    offset = pool_start + pool_size
    attrs = {}
    while offset + 8 <= len(data):
        chunk_type, header_size, chunk_size = struct.unpack_from("<HHI", data, offset)
        if chunk_size <= 0 or chunk_size < header_size or offset + chunk_size > len(data):
            _fail("APK Manifest 区块无效")
        if chunk_type == 0x0102 and offset + 36 <= len(data):
            name_index = struct.unpack_from("<I", data, offset + 20)[0]
            if name_index < len(strings) and strings[name_index] == "manifest":
                attr_start, attr_size, count = struct.unpack_from("<HHH", data, offset + 24)
                # attributeStart is relative to ResXMLTree_attrExt, 16 bytes
                # after the chunk header, rather than to the chunk itself.
                attr_offset = offset + 16 + attr_start
                for _ in range(count):
                    if attr_offset + 20 > offset + chunk_size:
                        _fail("APK Manifest 属性无效")
                    _ns, key, raw, value_size, _res, value_type, value_data = struct.unpack_from("<IIIHBBI", data, attr_offset)
                    if key < len(strings):
                        name = strings[key]
                        if raw != 0xffffffff and raw < len(strings):
                            value = strings[raw]
                        elif value_type == 3 and value_data < len(strings):
                            value = strings[value_data]
                        elif value_type in (16, 17):
                            value = value_data
                        else:
                            value = ""
                        attrs[name] = value
                    attr_offset += attr_size or 20
                break
        offset += chunk_size
    if "package" not in attrs:
        _fail("APK Manifest 缺少包名")
    return attrs


def _manifest(data):
    if len(data) > MAX_MANIFEST_BYTES:
        _fail("APK Manifest 过大")
    if data.lstrip().startswith(b"<"):
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            _fail("APK Manifest 无法解析")
        package = root.get("package")
        version_name = root.get("{%s}versionName" % _ANDROID_NS) or root.get("versionName")
        version_code = root.get("{%s}versionCode" % _ANDROID_NS) or root.get("versionCode")
        try:
            version_code = int(str(version_code), 0)
        except (TypeError, ValueError):
            _fail("APK Manifest versionCode 无效")
        if not package or not version_name:
            _fail("APK Manifest 缺少包名或版本")
        return {"package": package, "versionName": str(version_name), "versionCode": version_code}
    attrs = _binary_manifest(data)
    try:
        version_code = int(attrs.get("versionCode"), 0) if isinstance(attrs.get("versionCode"), str) else int(attrs.get("versionCode"))
    except (TypeError, ValueError):
        _fail("APK Manifest versionCode 无效")
    version_name = attrs.get("versionName")
    if not version_name:
        _fail("APK Manifest 缺少版本名")
    return {"package": str(attrs.get("package")), "versionName": str(version_name), "versionCode": version_code}


def _apk_info(path):
    try:
        with zipfile.ZipFile(path) as archive:
            try:
                if archive.getinfo("AndroidManifest.xml").file_size > MAX_MANIFEST_BYTES:
                    _fail("APK Manifest 过大")
                manifest = _manifest(archive.read("AndroidManifest.xml"))
            except KeyError:
                _fail("安装包缺少 Android Manifest")
            actual = set()
            for name in archive.namelist():
                if name.startswith("lib/") and name.count("/") >= 2:
                    abi = name.split("/", 2)[1]
                    actual.add(abi)
    except (OSError, zipfile.BadZipFile, struct.error, IndexError, UnicodeError):
        _fail("安装包格式无效")
    if not actual:
        _fail("安装包未包含可核验的 ABI")
    return manifest, actual


def _check_abi(actual, abi, target_abi=None):
    if abi == "universal":
        if not actual or not actual.issubset(set(ABIS)) or (target_abi and target_abi not in actual):
            _fail("安装包 ABI 与 universal 不匹配")
    elif actual != {abi}:
        _fail("安装包 ABI 与设备不匹配")


def _read_sums(root):
    sums = root / "SHA256SUMS"
    try:
        text = sums.read_text(encoding="ascii")
    except (OSError, UnicodeError):
        _fail("本地安装包缺少有效 SHA256SUMS")
    result = {}
    for line in text.splitlines():
        match = re.match(r"^([0-9a-fA-F]{64})\s+[* ]?(.+?)\s*$", line)
        if match:
            result[match.group(2).replace("\\", "/")] = match.group(1).lower()
    return result


def _local_package(device, edition, abis):
    raw = os.environ.get("TVBOX_ADB_APK_DIR", "").strip()
    if not raw:
        return None
    if raw.startswith(("http://", "https://")) or any(ch in raw for ch in ("\x00", ";", "|", "&")):
        _fail("本地 APK 目录无效")
    root = Path(raw).expanduser()
    if not root.is_absolute() or not root.is_dir():
        _fail("本地 APK 目录不可用")
    sums = _read_sums(root)
    candidates = list(abis) + ["universal"]
    for abi in candidates:
        relative = Path(edition) / "release" / ("app-%s-%s-release.apk" % (edition, abi))
        path = root / relative
        if not path.is_file():
            continue
        try:
            digest = _sha256(path)
        except OSError:
            _fail("本地安装包读取失败")
        expected = sums.get(relative.as_posix())
        if expected != digest:
            _fail("本地安装包摘要校验失败")
        manifest, actual = _apk_info(path)
        if not _VERSION.fullmatch(str(manifest["versionName"])):
            _fail("安装包版本格式无效")
        if manifest["package"] != EDITION_PACKAGES[edition]:
            _fail("安装包包名与版本不匹配")
        _check_abi(actual, abi, abis[0] if abi == "universal" else abi)
        return {"asset": path.name, "abi": abi, "version": manifest["versionName"],
                "source": "本地已校验构建", "size": _size(path.stat().st_size), "sha256": digest,
                "versionCode": manifest["versionCode"],
                "_path": str(path), "_local_root": str(root), "_package": manifest["package"],
                "_target_abi": abis[0] if abi == "universal" else abi}
    _fail("本地目录没有匹配的 TVBox-LAN 安装包")


def _official_package(device, edition, abis, latest):
    try:
        info = latest()
    except Exception:
        _fail("无法取得官方安装包元数据")
    if not isinstance(info, dict) or info.get("source_id") != "direct" or not info.get("ok", True):
        _fail("官方安装包元数据不可用")
    version = str(info.get("version") or "").strip()
    tag = str(info.get("tag") or "v" + version).strip()
    if not _VERSION.fullmatch(version) or tag != "v" + version:
        _fail("官方版本元数据无效")
    assets = info.get("assets")
    meta = info.get("meta")
    if not isinstance(assets, (list, tuple)) or not isinstance(meta, dict):
        _fail("官方安装包摘要元数据缺失")
    for abi in list(abis) + ["universal"]:
        asset = "TVBox-LAN-%s-android-%s-%s.apk" % (version, edition, abi)
        if asset not in assets or not _ASSET.fullmatch(asset):
            continue
        row = meta.get(asset)
        if not isinstance(row, dict):
            _fail("官方安装包摘要元数据缺失")
        size = _size(row.get("size"))
        sha = str(row.get("sha256") or "").lower()
        if not _SHA.fullmatch(sha):
            _fail("官方安装包 SHA256 元数据无效")
        url = _DOWNLOAD_PREFIX + urllib.parse.quote(tag, safe="") + "/" + asset
        version_code = row.get("versionCode")
        if version_code is not None:
            try:
                version_code = int(version_code)
            except (TypeError, ValueError):
                _fail("官方安装包 versionCode 元数据无效")
            if version_code <= 0:
                _fail("官方安装包 versionCode 元数据无效")
        return {"asset": asset, "abi": abi, "version": version, "source": "官方 GitHub 正式包",
                "size": size, "sha256": sha, "_url": url, "_package": EDITION_PACKAGES[edition],
                "versionCode": version_code,
                "_target_abi": abis[0] if abi == "universal" else abi}
    _fail("官方版本没有匹配设备版本的正式安装包")


def choose_package(device, latest):
    """Choose the first ABI-compatible TV/mobile package."""
    if not callable(latest):
        _fail("官方版本查询接口无效")
    edition = _edition(device)
    abis = _normal_abis(device)
    local = _local_package(device, edition, abis)
    return local if local is not None else _official_package(device, edition, abis, latest)


def _validate_package(package):
    if not isinstance(package, dict):
        _fail("安装包信息无效")
    for key in ("asset", "abi", "version", "source", "size", "sha256"):
        if key not in package:
            _fail("安装包信息不完整")
    asset = str(package["asset"])
    if not asset or "/" in asset or "\\" in asset or ".." in asset:
        _fail("安装包名称无效")
    size = _size(package["size"])
    sha = str(package["sha256"]).lower()
    if not _SHA.fullmatch(sha):
        _fail("安装包 SHA256 无效")
    abi = str(package["abi"])
    if abi not in ABIS and abi != "universal":
        _fail("安装包 ABI 无效")
    version = str(package["version"])
    if not _VERSION.fullmatch(version):
        _fail("安装包版本无效")
    return asset, size, sha, abi, version


def _download_checked(url, target, size):
    if not url.startswith(_DOWNLOAD_PREFIX):
        _fail("官方安装包下载地址无效")
    request = Request(url, headers={"User-Agent": "TVBox-LAN admin"})
    total = 0
    try:
        with urlopen(request, timeout=30) as response, open(target, "wb") as output:
            final = urllib.parse.urlsplit(response.geturl())
            if final.scheme != "https" or final.hostname not in ("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"):
                _fail("正式包下载来源不匹配")
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > size:
                    _fail("官方安装包大小超出元数据")
                output.write(chunk)
    except OSError:
        _fail("官方安装包下载失败，请检查到 GitHub 的网络连接。")
    if total != size:
        _fail("官方安装包大小校验失败")


@contextlib.contextmanager
def materialize(package):
    """Keep partial downloads and the verified copy private to this install."""
    asset, size, expected_sha, abi, version = _validate_package(package)
    with tempfile.TemporaryDirectory(prefix="tvbox-lan-apk-") as directory:
        target = Path(directory) / "package.apk"
        if "_path" in package:
            source = Path(package["_path"]).resolve()
            if Path(package["_local_root"]).resolve() not in source.parents or source.name != asset:
                _fail("本地安装包来源无效")
            if source.stat().st_size != size:
                _fail("本地安装包大小校验失败")
            shutil.copyfile(source, target)
        else:
            _download_checked(package["_url"], target, size)
        if target.stat().st_size != size or _sha256(target) != expected_sha:
            _fail("安装包摘要校验失败")
        manifest, actual = _apk_info(target)
        if manifest["package"] != package["_package"]:
            _fail("安装包包名校验失败")
        if manifest["versionName"] != version:
            _fail("安装包版本校验失败")
        if package.get("versionCode") is not None and package["versionCode"] != manifest["versionCode"]:
            _fail("安装包 versionCode 校验失败")
        _check_abi(actual, abi, package["_target_abi"])
        yield str(target)

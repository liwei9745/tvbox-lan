#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单个 py 源的单次调用执行器（子进程，便于超时与隔离）

stdin: {"file": "...", "method": "...", "args": [...], "extend": "", "out": "..."}
结果写入 out 指定的 JSON 文件；stdout/stderr 不参与协议。
"""

import contextlib
import base64
import importlib.util
import io
import json
import os
import sys
import traceback

PLAYER_DIR = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True


def _find_spider_class(mod):
    obj = getattr(mod, "Spider", None)
    if isinstance(obj, type):
        return obj
    best = None
    for name in dir(mod):
        v = getattr(mod, name)
        if isinstance(v, type) and hasattr(v, "playerContent") and v.__module__ == mod.__name__:
            if best is None or name == "Spider":
                best = v
    return best


def _json_default(o):
    if isinstance(o, (bytes, bytearray)):
        return {"__b64__": base64.b64encode(bytes(o)).decode("ascii")}
    return str(o)


def _write(out, result):
    try:
        tmp = out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, default=_json_default)
        os.replace(tmp, out)
    except Exception:
        pass


def execute(req):
    """执行一次源调用；req 为 dict（与 stdin JSON 同结构），返回 result dict（也写入 out）。"""
    path = req["file"]
    method = req["method"]
    args = req.get("args") or []
    extend = req.get("extend") or ""
    out = req["out"]
    result = {"ok": False}

    pydir = os.path.dirname(os.path.abspath(path))
    if PLAYER_DIR not in sys.path:
        sys.path.insert(0, PLAYER_DIR)
    if pydir not in sys.path:
        sys.path.insert(0, pydir)
    try:
        os.chdir(pydir)
    except Exception:
        pass

    buf = io.StringIO()
    inst = None
    try:
        with contextlib.redirect_stdout(buf):
            spec = importlib.util.spec_from_file_location("tvbox_spider_mod", path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["tvbox_spider_mod"] = mod
            spec.loader.exec_module(mod)
            cls = _find_spider_class(mod)
            if cls is None:
                raise RuntimeError("找不到 Spider 类")
            try:
                inst = cls()
            except TypeError:
                inst = cls(extend)
            if getattr(inst, "extend", None) in (None, ""):
                try:
                    inst.extend = extend
                except Exception:
                    pass
            if isinstance(getattr(inst, "header", None), dict) and not isinstance(getattr(inst, "headers", None), dict):
                try:
                    inst.headers = inst.header
                except Exception:
                    pass
            init = getattr(inst, "init", None)
            if callable(init):
                try:
                    init(extend)
                except TypeError:
                    init()

        if method == "home":
            data = {}
            fn = getattr(inst, "homeContent", None)
            if callable(fn):
                try:
                    data["home"] = fn(False)
                except TypeError:
                    data["home"] = fn(False, {})
            fn = getattr(inst, "homeVideoContent", None)
            if callable(fn):
                try:
                    data["video"] = fn()
                except Exception:
                    data["video"] = {}
            result = {"ok": True, "data": data}
            _write(out, result)
            return

        fn = getattr(inst, method, None)
        if not callable(fn):
            raise RuntimeError("源没有实现方法 %s" % method)
        with contextlib.redirect_stdout(buf):
            if method == "searchContent" and len(args) == 2:
                try:
                    data = fn(*args)
                except TypeError:
                    data = fn(args[0], args[1], "1")
            else:
                data = fn(*args)
            if isinstance(data, str):
                s = data.strip()
                if s[:1] in ("{", "["):
                    try:
                        data = json.loads(s)
                    except Exception:
                        pass
        result = {"ok": True, "data": data}
    except BaseException as e:
        tb = traceback.format_exc()
        result = {
            "ok": False,
            "error": "%s: %s" % (type(e).__name__, e),
            "trace": tb[-2000:],
            "log": buf.getvalue()[-2000:],
        }
    finally:
        try:
            if inst is not None and hasattr(inst, "destroy"):
                inst.destroy()
        except Exception:
            pass

    _write(out, result)
    return result


def main():
    raw = sys.stdin.buffer.read()
    req = json.loads(raw.decode("utf-8"))
    execute(req)


if __name__ == "__main__":
    main()

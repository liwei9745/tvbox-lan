import vm from "node:vm";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { syncFetch } from "./sync-http.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
let ACTIVE_PROXY = "";
export function setProxy(p) { ACTIVE_PROXY = String(p || "").trim(); }
export function getProxySetting() { return ACTIVE_PROXY; }
const storeFile = path.join(__dirname, "..", ".store.json");
let store = {};
try { store = JSON.parse(fs.readFileSync(storeFile, "utf8")); } catch {}

export function saveStore() {
  try { fs.writeFileSync(storeFile, JSON.stringify(store, null, 2)); } catch {}
}

function md5(s) { return crypto.createHash("md5").update(String(s)).digest("hex"); }
function sha1(s) { return crypto.createHash("sha1").update(String(s)).digest("hex"); }
function sha256(s) { return crypto.createHash("sha256").update(String(s)).digest("hex"); }
function aes(mode, encrypt, input, inBase64, key, iv, outBase64) {
  const algo = mode === "cbc" ? "aes-256-cbc" : "aes-256-ecb";
  const k = Buffer.from(String(key), "utf8");
  const keyBuf = k.length === 32 ? k : crypto.createHash("sha256").update(k).digest();
  const ivBuf = iv ? Buffer.from(String(iv), "utf8").subarray(0, 16) : Buffer.alloc(16, 0);
  const data = inBase64 ? Buffer.from(String(input), "base64") : Buffer.from(String(input), "utf8");
  try {
    if (encrypt) {
      const c = crypto.createCipheriv(algo, keyBuf, algo === "aes-256-ecb" ? null : ivBuf);
      const out = Buffer.concat([c.update(data), c.final()]);
      return outBase64 ? out.toString("base64") : out.toString("hex");
    }
    const dc = crypto.createDecipheriv(algo, keyBuf, algo === "aes-256-ecb" ? null : ivBuf);
    const out = Buffer.concat([dc.update(data), dc.final()]);
    return outBase64 ? out.toString("utf8") : out.toString("base64");
  } catch (e) { return ""; }
}

function curl(args, timeout = 25000) {
  try {
    const out = execFileSync("curl.exe", ["-sS", "-L", "--max-time", String(Math.floor(timeout / 1000)), ...args],
      { timeout, maxBuffer: 32 * 1024 * 1024, windowsHide: true });
    return { code: 200, content: out.toString("utf8"), headers: {} };
  } catch (e) {
    const out = e.stdout ? e.stdout.toString("utf8") : "";
    return { code: e.status || 0, content: out, headers: {}, error: String(e.message).slice(0, 200) };
  }
}

function curlSync(url, options = {}) {
  const opt = typeof options === "string" ? { method: options } : (options || {});
  if (process.env.TVBOX_JSDEV_EMBEDDED === "1") { const _sp = Object.assign({}, opt); if (!_sp.proxy) _sp.proxy = ACTIVE_PROXY; return syncFetch(url, _sp); }
  const args = [];
  const headers = opt.headers || opt.header || {};
  for (const [k, v] of Object.entries(headers)) args.push("-H", k + ": " + v);
  if (opt.data) {
    if (typeof opt.data === "object" && !Buffer.isBuffer(opt.data)) {
      args.push("-H", "Content-Type: application/x-www-form-urlencoded", "--data", new URLSearchParams(opt.data).toString());
    } else {
      args.push("--data", String(opt.data));
    }
  }
  if (opt.method && String(opt.method).toLowerCase() === "post" && !opt.data) args.push("-X", "POST");
  if (ACTIVE_PROXY) args.push("-x", ACTIVE_PROXY);
  const r = curl([...args, url], opt.timeout || 25000);
  return { code: r.code, content: r.content, headers: r.headers, error: r.error || "" };
}

function buildHttp() {
  const http = async (url, options = {}) => curlSync(url, options);
  http.fetch = http;
  return http;
}

export function createContext(spiderPath) {
  const http = buildHttp();
  const logs = [];
  const baseDir = path.dirname(spiderPath);
  const sandbox = {
    console: {
      log: (...a) => logs.push(["log", a.map(String).join(" ")]),
      error: (...a) => logs.push(["error", a.map(String).join(" ")]),
      warn: (...a) => logs.push(["warn", a.map(String).join(" ")]),
      info: (...a) => logs.push(["info", a.map(String).join(" ")]),
      debug: (...a) => logs.push(["debug", a.map(String).join(" ")]),
      trace: (...a) => logs.push(["trace", a.map(String).join(" ")]),
      group: () => {},
      groupEnd: () => {}
    },
    print: (...a) => logs.push(["print", a.map(String).join(" ")]),
    http, req: (url, opt) => curlSync(url, opt || {}),
    local: {
      get: (r, k) => (store[r] || {})[k] ?? "",
      set: (r, k, v) => { store[r] = store[r] || {}; store[r][k] = v; saveStore(); },
      delete: (r, k) => { if (store[r]) delete store[r][k]; saveStore(); }
    },
    md5, sha1, sha256, md5X: md5, aesX: aes,
    base64Encode: (s) => Buffer.from(String(s), "utf8").toString("base64"),
    base64Decode: (s) => Buffer.from(String(s), "base64").toString("utf8"),
    btoa: (s) => Buffer.from(String(s), "binary").toString("base64"),
    atob: (s) => Buffer.from(String(s), "base64").toString("binary"),
    getProxy: () => "http://127.0.0.1:9978/proxy",
    getPort: () => 9978,
    js2Proxy: () => "http://127.0.0.1:9978/proxy?do=js",
    joinUrl: (p, c) => { try { return new URL(c, p).toString(); } catch { return c; } },
    s2t: (s) => s, t2s: (s) => s,
    setTimeout, clearTimeout, URL, URLSearchParams, TextEncoder, TextDecoder,
    Buffer, JSON, Math, Date, RegExp, Promise, Array, Object, String, Number, Boolean, parseInt, parseFloat,
    encodeURIComponent, decodeURIComponent, encodeURI, decodeURI, escape, unescape,
    atob2: null,
    __logs: logs,
    __http: http
  };
  sandbox.globalThis = sandbox;
  sandbox.window = sandbox;
  const ctx = vm.createContext(sandbox);
  return { ctx, sandbox, logs };
}

export async function loadSpider(spiderArg) {
  let src = "";
  let name = spiderArg;
  if (/^https?:\/\//i.test(spiderArg)) {
    const r = await fetch(spiderArg);
    src = await r.text();
    name = new URL(spiderArg).pathname.split("/").pop() || "remote.js";
  } else {
    src = fs.readFileSync(spiderArg, "utf8");
  }
  const { ctx, logs } = createContext(spiderArg);
  vm.runInContext(src, ctx, { filename: name, timeout: 30000 });
  const api = vm.runInContext(`({
    rule: typeof rule !== "undefined" ? rule : (globalThis.rule || null),
    fns: Object.keys(globalThis).filter((k) => typeof globalThis[k] === "function")
  })`, ctx);
  return { ctx, logs, rule: api.rule, fns: api.fns, name };
}

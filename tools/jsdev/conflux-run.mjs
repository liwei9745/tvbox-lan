#!/usr/bin/env node
// Conflux 扩展运行时：在 Node vm 里执行 definePackage 扩展，提供 ctx.http 等宿主 API。
// 用法:
//   node conflux-run.mjs <url|file> --meta
//   node conflux-run.mjs <url|file> --type list --id browse --input '{"params":{"category":"home"},"page":1}'
//   node conflux-run.mjs <url|file> --type search --id main --input '{"query":"测试"}'
//   node conflux-run.mjs <url|file> --type detail --id main --input '{"ref":{"source":"custom","id":"/movie/xxx"}}'
// 选项: --proxy http://...   超时: --timeout ms

import vm from "node:vm";
import fs from "node:fs";
import { createRequire } from "node:module";
import { parentPort, workerData } from "node:worker_threads";
import { syncFetch } from "./lib/sync-http.mjs";

const CONFLUX_WORKER = !!(workerData && workerData.__confluxWorker);
const argv = CONFLUX_WORKER ? (workerData.args || []) : process.argv.slice(2);
let __confluxEmitted = false;
function emit(obj) {
  if (__confluxEmitted) return;
  __confluxEmitted = true;
  if (CONFLUX_WORKER) { try { parentPort.postMessage(obj); parentPort.close(); } catch {} }
  else console.log(JSON.stringify(obj));
}
const target = argv[0];
function opt(name, def) {
  const i = argv.indexOf("--" + name);
  return i >= 0 && argv[i + 1] ? argv[i + 1] : def;
}
const mode = argv.includes("--meta") ? "meta" : opt("type", "");
const extId = opt("id", "");
const input = opt("input", "{}");
const proxy = opt("proxy", process.env.HTTP_PROXY || process.env.https_proxy || "");
const timeoutMs = parseInt(opt("timeout", "30000"), 10);

const require = createRequire(import.meta.url);
let undici = null;
try { undici = require("undici"); } catch {}
if (undici && proxy) {
  try {
    undici.setGlobalDispatcher(new undici.ProxyAgent(proxy));
  } catch {}
}

function fetchWithTimeout(url, init, ms) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), ms);
  return fetch(url, Object.assign({}, init, { signal: ctl.signal })).finally(() => clearTimeout(t));
}

function buildQuery(url, query) {
  if (!query) return url;
  const qs = new URLSearchParams(query).toString();
  return url + (url.indexOf("?") >= 0 ? "&" : "?") + qs;
}

async function httpRequest(method, url, options) {
  const cfg = options || {};
  const finalUrl = buildQuery(url, cfg.query);
  const headers = Object.assign({
    "User-Agent": "Mozilla/5.0 (Linux; Android 11) AppleWebKit/537.36 Conflux-Node",
    "Accept": "*/*",
    "Accept-Language": "zh-CN,zh;q=0.9"
  }, cfg.headers || {});
  let body;
  if (cfg.body !== undefined && cfg.body !== null) {
    if (typeof cfg.body === "string") body = cfg.body;
    else if (cfg.body instanceof Uint8Array) body = cfg.body;
    else {
      body = JSON.stringify(cfg.body);
      if (!headers["Content-Type"]) headers["Content-Type"] = "application/json";
    }
  }
  if (process.env.TVBOX_JSDEV_EMBEDDED === "1" && proxy) {
    const sr = syncFetch(finalUrl, { method, headers, body, timeout: cfg.timeoutMs || timeoutMs, proxy });
    if (sr.error) { const err = new Error("request failed: " + sr.error); err.status = 0; throw err; }
    const ct = String((sr.headers["content-type"] || sr.headers["Content-Type"] || "")).toLowerCase();
    let data = sr.content;
    if (ct.indexOf("json") >= 0) { try { data = JSON.parse(sr.content); } catch { data = sr.content; } }
    return { status: sr.code, data, headers: sr.headers || {} };
  }
  let res;
  try {
    res = await fetchWithTimeout(finalUrl, { method, headers, body }, cfg.timeoutMs || timeoutMs);
  } catch (e) {
    const err = new Error("request failed: " + String(e && e.message || e));
    err.status = 0;
    throw err;
  }
  const text = await res.text();
  const ct = (res.headers.get("content-type") || "").toLowerCase();
  let data = text;
  if (ct.indexOf("json") >= 0) {
    try { data = JSON.parse(text); } catch { data = text; }
  }
  return { status: res.status, data, headers: Object.fromEntries(res.headers.entries()) };
}

const ctx = {
  http: {
    get: (url, options) => httpRequest("GET", url, options),
    post: (url, options) => httpRequest("POST", url, options)
  },
  cache: new Map(),
  settings: {},
  device: { platform: "node", version: "1.0" },
  log: (...a) => console.error("[conflux]", ...a)
};

function ExtensionError(info) {
  const i = info || {};
  const e = new Error(i.message || "extension error");
  e.name = "ExtensionError";
  e.code = i.code || "internal";
  e.retryable = !!i.retryable;
  e.extension = true;
  return e;
}

function loadSource(url) {
  if (url.startsWith("http://") || url.startsWith("https://")) return null;
  return fs.readFileSync(url, "utf8");
}

async function fetchSource(url) {
  const local = loadSource(url);
  if (local !== null) return local;
  const r = await fetchWithTimeout(url, {}, 60000);
  if (!r.ok) throw new Error("extension download failed: HTTP " + r.status);
  return await r.text();
}

let pkg = null;
const sandbox = {
  definePackage: (p) => { pkg = p; },
  ExtensionError,
  console: {
    log: (...a) => console.error("[ext]", ...a),
    info: (...a) => console.error("[ext]", ...a),
    warn: (...a) => console.error("[ext][warn]", ...a),
    error: (...a) => console.error("[ext][error]", ...a),
    debug: () => {}
  },
  setTimeout: (fn, ms) => setTimeout(fn, Math.min(ms || 0, 60000)),
  clearTimeout: (t) => clearTimeout(t),
  URL: URL,
  URLSearchParams: URLSearchParams,
  TextEncoder: TextEncoder,
  TextDecoder: TextDecoder,
  Buffer,
  atob: (s) => Buffer.from(String(s), "base64").toString("binary"),
  btoa: (s) => Buffer.from(String(s), "binary").toString("base64")
};

async function main() {
  if (!target) {
    emit({ ok: false, error: "缺少扩展地址" });
    if (CONFLUX_WORKER) return;
    process.exit(1);
  }
  const src = await fetchSource(target);
  const script = new vm.Script(src, { filename: "conflux-extension.js" });
  vm.createContext(sandbox);
  vm.runInContext("var module = undefined; var exports = undefined;", sandbox);
  await script.runInContext(sandbox, { timeout: 20000 });
  if (!pkg) throw new Error("扩展没有调用 definePackage()");

  const meta = {
    ok: true,
    meta: true,
    id: pkg.id,
    title: pkg.title,
    version: pkg.version,
    engine: pkg.engine,
    site: pkg.site,
    types: Array.from(new Set((pkg.extensions || []).map((e) => e.type))),
    extensions: (pkg.extensions || []).map((e) => ({ type: e.type, id: e.id, title: e.title }))
  };
  if (mode === "meta" || !mode) {
    emit(meta);
    return;
  }
  const exts = pkg.extensions || [];
  let ext = null;
  if (extId) ext = exts.find((e) => e.type === mode && String(e.id) === extId);
  if (!ext) ext = exts.find((e) => e.type === mode);
  if (!ext) throw new Error("扩展里没有类型为 " + mode + " 的入口");
  const payload = JSON.parse(input || "{}");
  let out;
  if (mode === "search") out = await ext.search(ctx, payload);
  else if (mode === "playback") out = await ext.sources(ctx, payload);
  else out = await ext.load(ctx, payload);
  emit({ ok: true, extType: mode, extId: ext.id, result: out });
}

main().catch((e) => {
  emit({ ok: false, error: String(e && e.message || e), code: e && e.code || "" });
  if (!CONFLUX_WORKER) process.exit(1);
});

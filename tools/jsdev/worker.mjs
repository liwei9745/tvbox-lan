#!/usr/bin/env node
/** JS 源检测执行器：给工作台提供 HTTP 接口，在 Node 里跑 CatVod/FongMi JS 源。
 *   GET  /health
 *   POST /test   { url? , script?, action?, args? }   -> 跑单个源
 *   POST /scan   { urls: [..], action? }              -> 批量跑
 *   POST /cancel { jobId }                          -> 取消排队或运行中的任务
 * 端口默认 18097（可用 PORT 覆盖）。
 */
import http from "node:http";
import net from "node:net";
import { execFile } from "node:child_process";
import vm from "node:vm";
import fs0 from "node:fs";
import crypto0 from "node:crypto";
import { createRequire } from "node:module";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";
import { fileURLToPath } from "node:url";
import os from "node:os";
import path from "node:path";
import { loadSpider, setProxy as setHostProxy } from "./lib/catvod-host.mjs";
import { syncFetch } from "./lib/sync-http.mjs";

if (process.env.TVBOX_JSDEV_EMBEDDED === "1") {
  try { process.chdir(process.env.TVBOX_JSDEV_HOME || process.env.HOME || process.env.TMPDIR || "/"); } catch {}
}

const require = createRequire(import.meta.url);
let esbuild = null;
try { esbuild = require("esbuild"); } catch { esbuild = null; }
let ProxyAgent = null, setGlobalDispatcher = null;
try {
  const undici = require("undici");
  ProxyAgent = undici.ProxyAgent;
  setGlobalDispatcher = undici.setGlobalDispatcher;
} catch { /* 未安装 undici 时不支持代理 */ }
let BASE_DISPATCHER = null;
function applyProxy(proxy) {
  const p = String(proxy || "").trim();
  CURRENT_PROXY = p;
  if (setHostProxy) setHostProxy(p);
  if (!ProxyAgent || !setGlobalDispatcher) return;
  try {
    if (p) {
      if (!BASE_DISPATCHER) BASE_DISPATCHER = new (require("undici").Agent)();
      setGlobalDispatcher(new ProxyAgent(p));
    } else if (BASE_DISPATCHER) {
      setGlobalDispatcher(BASE_DISPATCHER);
    }
  } catch { /* ignore */ }
}

let CURRENT_PROXY = "";
const WORKER_MAX_OLD_MB = Math.max(64, Number(process.env.JSDEV_WORKER_MAX_OLD_MB) || 256);
function boundedInt(name, fallback, min, max) {
  const raw = process.env[name];
  const n = raw ? Number(raw) : fallback;
  return Number.isInteger(n) ? Math.max(min, Math.min(max, n)) : fallback;
}
let JOB_ACTIVE = 0;
const JOB_LIMIT = boundedInt("JSDEV_MAX_CONCURRENT", 2, 1, 8);
const QUEUE_LIMIT = boundedInt("JSDEV_QUEUE_LIMIT", 8, 0, 32);
const QUEUE_TIMEOUT = boundedInt("JSDEV_QUEUE_TIMEOUT_MS", 60000, 10, 60000);
const JOB_WAITERS = [];
const JOBS = new Map();
const RECENT_JOB_LIMIT = 20;
const RECENT_JOBS = [];
function recordRecentJob(kind, outcome, enqueued, started) {
  const ended = performance.now();
  // 允许固定类别和耗时，绝不记录源地址、脚本、输入或原始异常。
  RECENT_JOBS.push({ kind, outcome, finishedAt: Date.now(),
    waitMs: Math.round((started ?? ended) - enqueued),
    runMs: started === null ? null : Math.round(ended - started) });
  if (RECENT_JOBS.length > RECENT_JOB_LIMIT) RECENT_JOBS.shift();
}
const JOB_ID = /^[A-Za-z0-9_-]{16,80}$/;
const JOB_STATS = { total: 0, succeeded: 0, failed: 0, cancelled: 0, lastMs: 0, lastAt: 0, lastError: "" };
const cancelled = () => ({ ok: false, code: "cancelled", error: "任务已取消" });
function jobError(status, code, message) {
  return Object.assign(new Error(message), { status, code });
}
function acquireSlot(signal) {
  if (signal.aborted) return Promise.resolve(false);
  if (JOB_ACTIVE < JOB_LIMIT) { JOB_ACTIVE++; return Promise.resolve(true); }
  if (JOB_WAITERS.length >= QUEUE_LIMIT) throw jobError(503, "queue_full", "JS 执行器队列已满，请稍后重试");
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", onAbort);
      const index = JOB_WAITERS.indexOf(grant);
      if (index !== -1) JOB_WAITERS.splice(index, 1);
    };
    const grant = () => { cleanup(); JOB_ACTIVE++; resolve(true); };
    const onAbort = () => { cleanup(); resolve(false); };
    const timer = setTimeout(() => {
      cleanup();
      reject(jobError(503, "queue_timeout", "等待 JS 执行器超时，请稍后重试"));
    }, QUEUE_TIMEOUT);
    JOB_WAITERS.push(grant);
    signal.addEventListener("abort", onAbort, { once: true });
  });
}
async function withJobSlot(fn, signal) {
  if (!await acquireSlot(signal)) return cancelled();
  const t0 = Date.now();
  const record = (error, wasCancelled) => {
    JOB_STATS.total++;
    JOB_STATS.lastMs = Date.now() - t0;
    JOB_STATS.lastAt = Date.now();
    JOB_STATS.lastError = String(error || "").slice(0, 200);
    if (wasCancelled) JOB_STATS.cancelled++;
    else if (error) JOB_STATS.failed++;
    else JOB_STATS.succeeded++;
  };
  try {
    const r = signal.aborted ? cancelled() : await fn(signal);
    const result = signal.aborted ? cancelled() : r;
    record(result?.ok === false ? (result.error || "failed") : "", signal.aborted);
    return result;
  } catch (e) {
    record(e?.message || "failed", signal.aborted);
    if (signal.aborted) return cancelled();
    throw e;
  } finally {
    JOB_ACTIVE--;
    JOB_WAITERS.shift()?.();
  }
}
function hasEmbeddedProxy() { return process.env.TVBOX_JSDEV_EMBEDDED === "1" && !!CURRENT_PROXY; }
function syncFetchResponse(url, init = {}) {
  const headers = {};
  const h = init.headers;
  if (h) {
    if (typeof h.forEach === "function") h.forEach((v, k) => { headers[k] = v; });
    else for (const [k, v] of Object.entries(h)) headers[k] = v;
  }
  const r = syncFetch(String(url), { method: init.method || "GET", headers, body: init.body, timeout: Number(init.timeout) || 25000, proxy: CURRENT_PROXY });
  if (r.error) throw new Error(r.error);
  return { ok: r.code >= 200 && r.code < 300, status: r.code, headers: { get: (k) => r.headers[String(k).toLowerCase()] ?? r.headers[k] ?? null },
           text: async () => r.content, arrayBuffer: async () => Buffer.from(r.content, "utf8"), json: async () => JSON.parse(r.content) };
}
const BUNDLE_CACHE = new Map();  // url -> { text, ts }
const CACHE_TTL = 6 * 3600 * 1000;
const UA = "Mozilla/5.0 (Linux; Android 11) AppleWebKit/537.36 TVBox-LAN-jsdev";
async function fetchText(url, timeout = 25000) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), timeout);
  try {
    const r = hasEmbeddedProxy() ? syncFetchResponse(url, { headers: { "User-Agent": UA }, timeout }) : await fetch(url, { headers: { "User-Agent": UA }, signal: ctl.signal });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return await r.text();
  } finally { clearTimeout(t); }
}

const STUB_AXIOS = [
  "const http = async (url, cfg = {}) => {",
  "  try {",
  "    const method = String((cfg && (cfg.method || cfg.type)) || 'get').toUpperCase();",
  "    const headers = (cfg && cfg.headers) || {};",
  "    let body;",
  "    if (cfg && cfg.data) body = typeof cfg.data === 'string' ? cfg.data : new URLSearchParams(cfg.data).toString();",
  "    const r = await fetch(url, { method, headers, body });",
  "    const text = await r.text();",
  "    let data = text;",
  "    try { data = JSON.parse(text); } catch {}",
  "    return { data, status: r.status, statusText: '', headers: {}, config: cfg };",
  "  } catch (e) {",
  "    const err = new Error(String(e && e.message || e));",
  "    err.response = null; err.config = cfg;",
  "    return { data: null, status: 0, headers: {}, config: cfg, error: err };",
  "  }",
  "};",
  "const axios = { get: http, post: http, request: http, create: () => axios, defaults: { headers: {} },",
  "  interceptors: { request: { use: () => {} }, response: { use: () => {} } } };",
  "export default axios; export const get = http; export const post = http; export const request = http;"
].join("\n");

const STUB_LOG4JS = [
  "const logger = { info: (...a) => {}, debug: (...a) => {}, warn: (...a) => {}, error: (...a) => {},",
  "  trace: (...a) => {}, fatal: (...a) => {} };",
  "const log4js = { getLogger: () => logger, configure: () => {}, shutdown: () => {} };",
  "export default log4js; export const getLogger = () => logger;"
].join("\n");

const STUB_LODASH = [
  "const _ = { isEmpty: (v) => v === undefined || v === null || (typeof v === 'string' && !v) ||",
  "  (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length),",
  "  get: (o, p, d) => { try { return p.split('.').reduce((a, k) => (a == null ? a : a[k]), o) ?? d; } catch { return d; } },",
  "  map: (arr, fn) => (arr || []).map(fn), each: (a, f) => { (a || []).forEach(f); }, uniq: (a) => Array.from(new Set(a || [])) };",
  "export default _; export const isEmpty = _.isEmpty; export const get = _.get;"
].join("\n");

const STUB_QS = [
  "const qs = { stringify: (o) => new URLSearchParams(o || {}).toString(),",
  "  parse: (s) => Object.fromEntries(new URLSearchParams(s || '')) };",
  "export default qs; export const stringify = qs.stringify; export const parse = qs.parse;"
].join("\n");

const STUB_CRYPTO = [
  "const noop = { toString: () => '', toString: () => '' };",
  "const CryptoJS = { MD5: (s) => ({ toString: () => s }), SHA1: (s) => ({ toString: () => s }),",
  "  AES: { encrypt: (s) => ({ toString: () => s }), decrypt: (s) => ({ toString: () => s }) } };",
  "export default CryptoJS; export const MD5 = CryptoJS.MD5; export const AES = CryptoJS.AES;"
].join("\n");

function stubFor(name) {
  const n = String(name || "").toLowerCase();
  if (n.startsWith("axios")) return STUB_AXIOS;
  if (n.startsWith("log4js")) return STUB_LOG4JS;
  if (n.startsWith("lodash")) return STUB_LODASH;
  if (n === "qs") return STUB_QS;
  if (n.includes("crypto-js")) return STUB_CRYPTO;
  return "export default {};";
}


async function bundleEsm(entryUrl) {
  if (!esbuild) return null;
  const hit = BUNDLE_CACHE.get(entryUrl);
  if (hit && Date.now() - hit.ts < CACHE_TTL) return { text: hit.text, warnings: hit.warnings || [], cached: true };
  const warnings = [];
  const result = await esbuild.build({
    entryPoints: [entryUrl],
    bundle: true,
    write: false,
    format: "iife",
    globalName: "__spider",
    platform: "neutral",
    target: "es2020",
    logLevel: "silent",
    plugins: [{
      name: "http-resolver",
      setup(build) {
        build.onResolve({ filter: /.*/ }, (args) => {
          if (args.path.startsWith("assets://")) return { path: args.path, namespace: "assets" };
          if (/^https?:\/\//.test(args.path)) return { path: args.path, namespace: "http" };
          if (args.kind === "entry-point") return { path: args.path, namespace: "http" };
          if (args.path.startsWith(".") || args.path.startsWith("/")) {
            try {
              const u = new URL(args.path, args.importer || entryUrl).href;
              return { path: u, namespace: "http" };
            } catch {}
          }
          warnings.push("外链依赖已置空：" + args.path);
          return { path: args.path, namespace: "stub" };
        });
        build.onLoad({ filter: /.*/, namespace: "http" }, async (args) => {
          try {
            const src = await fetchText(args.path);
            return { contents: src, loader: "js" };
          } catch (e) {
            warnings.push("模块下载失败：" + args.path + " (" + String(e.message).slice(0, 60) + ")");
            return { contents: "export default {};", loader: "js" };
          }
        });
        build.onLoad({ filter: /.*/, namespace: "stub" }, (args) => ({
          contents: stubFor(args.path), loader: "js"
        }));
        build.onLoad({ filter: /.*/, namespace: "assets" }, () => ({
          contents: "export const params = undefined; export const kind = 'js'; export const source = ''; export const js = ''; export const endpoint = ''; export const cheerio = {}; export default {};",
          loader: "js"
        }));
      }
    }]
  });
  const text = result.outputFiles[0].text;
  BUNDLE_CACHE.set(entryUrl, { text, warnings, ts: Date.now() });
  return { text, warnings };
}

const PORT = Number((process.env.TVBOX_JSDEV_EMBEDDED === "1" && process.env.TVBOX_JSDEV_PORT) || process.env.PORT || 18097);
const JSDEV_HOST = process.env.JSDEV_HOST || "127.0.0.1";
const JSDEV_TOKEN = process.env.JSDEV_TOKEN || "";
const ACTIONS = {
  home: ["homeContent", "home"],
  category: ["categoryContent", "category"],
  detail: ["detailContent", "detail"],
  search: ["searchContent", "search"],
  player: ["playerContent", "play"]
};
const CALL_SPEC = {
  categoryContent: ["tid", "pg", "filter", "extend"],
  detailContent: ["ids"],
  searchContent: ["wd", "quick"],
  playerContent: ["flag", "id", "vipFlags"]
};
const ALLOW_PRIVATE = process.env.ALLOW_PRIVATE === "1";
const MAX_SCRIPT = 16 * 1024 * 1024;
const RESULT_PREFIX = "__JSDEV_RESULT__";

function isPrivate(u) {
  try {
    const h = new URL(u).hostname;
    if (/^(127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|localhost$)/.test(h)) return true;
    if (h === "0.0.0.0" || h === "169.254.169.254") return true;
  } catch {}
  return false;
}

function freeTcpPort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.on("error", reject);
    s.listen(0, "127.0.0.1", () => {
      const p = s.address().port;
      s.close(() => resolve(p));
    });
  });
}

async function catpawFetchJson(url, timeoutMs) {
  try {
    const r = hasEmbeddedProxy() ? syncFetchResponse(url, { timeout: timeoutMs }) : await fetch(url, { signal: AbortSignal.timeout(timeoutMs) });
    const text = await r.text();
    let json = null;
    try { json = JSON.parse(text); } catch {}
    return { status: r.status, json, text: text.slice(0, 300) };
  } catch (e) {
    return { status: 0, json: null, error: String((e && e.message) || e).slice(0, 200) };
  }
}

async function runCatpawCompat(tmp, info) {
  const { name, url, t0 } = info;
  const logs = [];
  const origLog = console.log, origWarn = console.warn, origErr = console.error;
  const origPort = process.env.DEV_HTTP_PORT, origNodeEnv = process.env.NODE_ENV, origCache = process.env.CATPAW_CACHE_DIR;
  let mod = null, srv = null;
  let keptFactory, keptDart;
  try {
    const port = await freeTcpPort();
    process.env.DEV_HTTP_PORT = String(port);
    process.env.NODE_ENV = "development";
    process.env.CATPAW_CACHE_DIR = origCache || path.join(os.tmpdir(), "tvbox-jsdev-catpaw-cache");
    console.log = (...a) => logs.push(a.map(String).join(" ").slice(0, 500));
    console.warn = (...a) => logs.push(a.map(String).join(" ").slice(0, 500));
    console.error = (...a) => logs.push(a.map(String).join(" ").slice(0, 500));
    keptFactory = globalThis.catServerFactory; keptDart = globalThis.catDartServerPort;
    globalThis.catServerFactory = (handler) => { srv = http.createServer(handler); return srv; };
    globalThis.catDartServerPort = () => 0;
    const requireCjs = createRequire(import.meta.url);
    mod = requireCjs(tmp);
    if (!mod || typeof mod.start !== "function") {
      return { ok: false, catpaw: true, name, url, ms: Date.now() - t0,
               error: "CommonJS 脚本没有导出 start()", logs: logs.slice(-20) };
    }
    await mod.start({ sites: { list: [] } });
    for (let i = 0; i < 300 && !(srv && srv.listening); i++) await new Promise((r) => setTimeout(r, 100));
    if (!srv || !srv.listening) throw new Error("CatPaw 服务启动后未监听端口");
    const base = "http://127.0.0.1:" + ((srv.address() && srv.address().port) || port);
    const ck = await catpawFetchJson(base + "/check", 10000);
    if (ck.status !== 200 || !(ck.json && ck.json.run)) throw new Error("CatPaw /check 未通过：" + (ck.error || ck.text || ("HTTP " + ck.status)));
    const cfg = await catpawFetchJson(base + "/config", 20000);
    if (cfg.status !== 200 || !cfg.json) throw new Error("CatPaw /config 未返回配置：" + (cfg.error || cfg.text || ("HTTP " + cfg.status)));
    const groups = {};
    let names = [];
    for (const g of ["video", "read", "comic", "music", "pan"]) {
      const arr = cfg.json[g] && Array.isArray(cfg.json[g].sites) ? cfg.json[g].sites : [];
      if (arr.length) groups[g] = arr.length;
      for (const s of arr) if (s && (s.name || s.key)) names.push(String(s.name || s.key));
    }
    if (!names.length) throw new Error("CatPaw /config 没有站点");
    try { if (typeof mod.stop === "function") await mod.stop(); } catch {}
    return { ok: true, catpaw: true, name, url, fn: "catpaw.start", ms: Date.now() - t0,
             classes: names.length, sites: names.slice(0, 12), list: 0, title: "猫爪服务",
             passed: true, groups, warnings: [], logs: logs.slice(-20) };
  } catch (e) {
    return { ok: false, catpaw: true, name, url, ms: Date.now() - t0,
             error: "猫爪 CommonJS 启动失败：" + String((e && e.message) || e).slice(0, 240), logs: logs.slice(-20) };
  } finally {
    try { if (mod && typeof mod.stop === "function") await mod.stop(); } catch {}
    try { if (srv && srv.listening) srv.close(); } catch {}
    console.log = origLog; console.warn = origWarn; console.error = origErr;
    if (origPort === undefined) delete process.env.DEV_HTTP_PORT; else process.env.DEV_HTTP_PORT = origPort;
    if (origNodeEnv === undefined) delete process.env.NODE_ENV; else process.env.NODE_ENV = origNodeEnv;
    if (origCache === undefined) delete process.env.CATPAW_CACHE_DIR; else process.env.CATPAW_CACHE_DIR = origCache;
    if (keptFactory === undefined) delete globalThis.catServerFactory; else globalThis.catServerFactory = keptFactory;
    if (keptDart === undefined) delete globalThis.catDartServerPort; else globalThis.catDartServerPort = keptDart;
  }
}

async function runOne({ url, script, action = "home", args = {}, deep = false, proxy = "" }) {
  const t0 = Date.now();
  applyProxy(proxy);
  if (!url && !script) return { ok: false, error: "缺少 url 或 script" };
  if (url && !/^https?:\/\//i.test(url)) return { ok: false, error: "url 必须是 http(s)" };
  if (url && !ALLOW_PRIVATE && isPrivate(url)) return { ok: false, error: "拒绝访问内网地址" };
  let src = script;
  let name = "inline.js";
  if (url) {
    try {
      const r = hasEmbeddedProxy() ? syncFetchResponse(url, { headers: { "User-Agent": "TVBox-LAN-jsdev" }, timeout: 25000 }) : await fetch(url, { headers: { "User-Agent": "TVBox-LAN-jsdev" } });
      if (!r.ok) return { ok: false, error: "下载失败 HTTP " + r.status, url };
      const buf = Buffer.from(await r.arrayBuffer());
      if (buf.length > MAX_SCRIPT) return { ok: false, error: "脚本过大" };
      src = buf.toString("utf8");
      name = new URL(url).pathname.split("/").pop() || name;
    } catch (e) { return { ok: false, error: "下载失败 " + String(e.message).slice(0, 120), url }; }
  }
  // CatPaw / 猫爪源 CommonJS 引导壳：导出 {start, stop}，用 Node 内置模块下载并启动自己的 HTTP 服务。
  // 必须在 ESM 检测之前判断：10MB 级 bundle 的文档字符串里会出现 export/import 字样，会被逐行正则误判。
  if (/\bmodule\.exports\b|\bexports\./i.test(src) && /\brequire\s*\(/i.test(src) && /\bstart\b/i.test(src)) {
    const ctmp = path.join(os.tmpdir(), cryptoRandom() + "-" + name.replace(/[^\w.-]/g, "_"));
    const cfs = await import("node:fs");
    cfs.writeFileSync(ctmp, src, "utf8");
    try { return await runCatpawCompat(ctmp, { name, url, t0 }); }
    finally { try { cfs.unlinkSync(ctmp); } catch {} }
  }
  // ESM 源（import/export）：先用 esbuild 自动打包成单文件再执行
  let bundled = false, warnings = [];
  const isEsm = /^\s*(import|export)\s/m.test(src) || /\bexport\s+default\b/.test(src);
  if (isEsm) {
    if (!esbuild) {
      return { ok: false, esm: true, name, url,
               error: "ESM 源，但执行器没有 esbuild（在容器里 npm i esbuild 即可）" };
    }
    if (!url) {
      return { ok: false, esm: true, name, error: "内联 ESM 源不支持自动打包，请用 url 测试" };
    }
    try {
      const br = await bundleEsm(url);
      src = br.text;
      warnings = br.warnings || [];
      bundled = true;
    } catch (e) {
      return { ok: false, esm: true, name, url,
               error: "ESM 自动打包失败：" + String(e.message || e).slice(0, 180) };
    }
  }
  const tmp = path.join(os.tmpdir(), cryptoRandom() + "-" + name.replace(/[^\w.-]/g, "_"));
  const fs = await import("node:fs");
  fs.writeFileSync(tmp, src, "utf8");
  let sp;
  try {
    sp = await loadSpider(tmp);
  } catch (e) {
    const msg = String(e.message || e);
    const esm = /import statement|Unexpected token 'export'|Cannot use import/i.test(msg);
    return { ok: false, esm, name, url,
             error: esm ? "ESM 源（import/export），需先打包成单文件 JS" : ("脚本加载失败：" + msg.slice(0, 160)) };
  }
  // T3 形态：全局 __spider.__jsEvalReturn() 返回 {home, category, detail, play, search}
  const meta = vm.runInContext(`(() => {
    const out = { fns: Object.keys(globalThis).filter((k) => typeof globalThis[k] === "function") };
    const S = globalThis.__spider;
    try { globalThis.__dbgSpider = S && S.spider ? S.spider : null; } catch {}
    out.hasSpider = !!S;
    out.exports = S ? Object.keys(S) : [];
    out.spiderType = S && S.spider ? typeof S.spider : "none";
    let handlers = null;
    if (S) {
      try {
        if (typeof S.__jsEvalReturn === "function") handlers = S.__jsEvalReturn();
        else handlers = S;
      } catch (e) { out.evalError = String(e && e.message || e).slice(0, 160); }
    }
    if (handlers && typeof handlers === "object") {
      globalThis.__handlers = handlers;
      out.handlerNames = Object.keys(handlers).filter((k) => typeof handlers[k] === "function");
    }
    return out;
  })()`, sp.ctx);
  if (action === "rawcat") {
    try {
      const tidV = String(args.tid || "1");
      const pgV = String(args.pg || "1");
      const fV = args.filter || {};
      const eV = args.extend || {};
      var code = "(" + "async () => {"
        + " const s = globalThis.__dbgSpider; if (!s) return { error: \"no spider instance\" };"
        + " await s.setCategory(" + JSON.stringify(tidV) + ","
        + JSON.stringify(pgV) + "," + JSON.stringify(fV) + "," + JSON.stringify(eV) + ");"
        + " return { vodList: (s.vodList || []).length, classes: (s.classes || []).length };"
        + "})()";
      const rv = await vm.runInContext(code, sp.ctx);
      return { ok: true, name, url, rawcat: rv, logs: (sp.logs || []).slice(-20) };
    } catch (e) {
      return { ok: false, name, url, error: "rawcat 失败：" + String(e.message || e).slice(0, 400),
               stack: String(e.stack || "").split("\n").slice(0, 8).join(" | ").slice(0, 900),
               logs: (sp.logs || []).slice(-20) };
    }
  }
  const ALIAS = { home: ["home", "homeContent"], category: ["category", "categoryContent"],
                  detail: ["detail", "detailContent"], search: ["search", "searchContent"],
                  player: ["play", "playerContent"] };
  const want = ALIAS[action] || ALIAS.home;
  const directFn = want.find((n) => sp.fns.includes(n));
  const handlerFn = (meta.handlerNames || []).find((n) => want.includes(n));
  const fnName = handlerFn || directFn;
  if (!fnName) {
    return { ok: false, esm: isEsm, name, url,
             error: "不是标准 JS 爬虫（缺少 " + want.join("/") + "）" + (meta.evalError ? "；" + meta.evalError : ""),
             functions: (meta.handlerNames || sp.fns || []).slice(0, 30), ms: Date.now() - t0 };
  }
  // T3: 先 init() 再执行动作（TVSpider-js 类需要在 init 里初始化站点/分类）
  if (handlerFn && (meta.handlerNames || []).includes("init")) {
    try {
      await vm.runInContext("(async () => { return await globalThis.__handlers['init'](); })()", sp.ctx);
    } catch (e) {
      meta.initError = String(e && e.message || e).slice(0, 160);
    }
  }

  let result;
  try {
    const spec = CALL_SPEC[fnName] || [];
    const callTarget = handlerFn ? "globalThis.__handlers" : "globalThis";
    const argExpr = spec.length ? "(..." + JSON.stringify(spec.map((k) => args[k])) + ")" : "()";
    const expr = "return await " + callTarget + "[" + JSON.stringify(fnName) + "]" + argExpr + ";";
    result = await vm.runInContext("(async () => { " + expr + " })()", sp.ctx);
    if (typeof result === "string") {
      try { result = JSON.parse(result); } catch {}
    }
  } catch (e) {
    return { ok: false, esm: isEsm, error: "执行失败：" + String(e.message).slice(0, 160), name, url, fn: fnName, ms: Date.now() - t0 };
  }
  const classes = (result && result.class) || [];
  const list = (result && result.list) || [];
  const out = { ok: true, name, url, fn: fnName, ms: Date.now() - t0,
                classes: classes.length, sites: classes.slice(0, 12).map((c) => c.type_name),
                list: list.length, title: (sp.rule && sp.rule.title) || "",
                bundled, bundleBytes: bundled ? Buffer.byteLength(src) : 0,
                warnings: warnings.slice(0, 6), meta };
  // L2 协议校验：分类 → 详情 → 播放（deep 模式）
  if (deep && classes.length) {
    const l2 = { category: false, detail: false, player: false, step: "", error: "" };
    const call = async (target, fn, callArgs) => {
      const t = target === "h" ? "globalThis.__handlers" : "globalThis";
      const argExpr = callArgs && callArgs.length ? "(..." + JSON.stringify(callArgs) + ")" : "()";
      const expr = "return await " + t + "[" + JSON.stringify(fn) + "]" + argExpr + ";";
      let v = await vm.runInContext("(async () => { " + expr + " })()", sp.ctx);
      if (typeof v === "string") { try { v = JSON.parse(v); } catch {} }
      return v;
    };
    const hasHandlers = (meta.handlerNames || []).length > 0;
    const h = hasHandlers ? meta.handlerNames : sp.fns;
    const target = hasHandlers ? "h" : "g";
    try {
      const tid = classes[0].type_id || classes[0].type_name || "1";
      const catFn = ["category", "categoryContent"].find((n) => h.includes(n));
      if (catFn) {
        l2.step = "category";
        const cat = await call(target, catFn, [String(tid), "1", {}, {}]);
        const items = (cat && cat.list) || [];
        l2.category = Array.isArray(items) && items.length > 0;
        l2.categoryItems = items.length;
        const first = items[0] || {};
        const detFn = ["detail", "detailContent"].find((n) => h.includes(n));
        if (detFn && first.vod_id) {
          l2.step = "detail";
          const det = await call(target, detFn, [String(first.vod_id)]);
          const d0 = (det && (det.list || det)) ? ((det.list || [])[0] || {}) : {};
          const playUrl = String(d0.vod_play_url || "");
          l2.detail = !!(d0.vod_name || playUrl);
          const firstEp = playUrl.split("#")[0] || "";
          const epUrl = firstEp.indexOf("$") >= 0 ? firstEp.split("$")[1] : firstEp;
          const playFn = ["play", "playerContent"].find((n) => h.includes(n));
          if (playFn && epUrl) {
            l2.step = "player";
            const pl = await call(target, playFn, ["", epUrl, []]);
            l2.player = !!(pl && (pl.url || pl.parse === 1 || pl.parse === 0));
            l2.playUrl = String((pl && pl.url) || "").slice(0, 120);
          }
        }
      }
    } catch (e) {
      l2.error = String(e && e.message || e).slice(0, 160);
    }
    if (!l2.category) {
      l2.network = l2.error ? "error" : "empty_or_proxy";
      l2.hint = l2.error ? ("分类请求失败：" + l2.error) : "分类返回 0 条（源站可能需代理或分类限制）";
    }
    out.l2 = l2;
    out.passed = out.classes > 0 && l2.category;
  } else {
    out.passed = out.classes > 0;
  }
  try { fs.unlinkSync(tmp); } catch {}
  return out;
}

function cryptoRandom() { return Math.random().toString(36).slice(2, 10); }

const SELF = fileURLToPath(import.meta.url);
function runWorker(url, data, timeoutMs, label, signal) {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve(cancelled());
    let worker;
    try { worker = new Worker(url, { workerData: data, resourceLimits: { maxOldGenerationSizeMb: WORKER_MAX_OLD_MB } }); }
    catch (e) { return resolve({ ok: false, error: label + "启动失败：" + String(e.message).slice(-200) }); }
    let settled = false;
    const finish = async (result) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal.removeEventListener("abort", abort);
      try { await worker.terminate(); } catch {}
      resolve(result);
    };
    const abort = () => finish(cancelled());
    const timer = setTimeout(() => finish({ ok: false, error: label + "超时(" + Math.round(timeoutMs / 1000) + "s)", timeout: true }), timeoutMs);
    signal.addEventListener("abort", abort, { once: true });
    worker.once("message", finish);
    worker.once("error", (e) => finish({ ok: false, error: label + "异常：" + String(e.message).slice(-200) }));
    worker.once("exit", (code) => finish({ ok: false, error: label + "退出：" + code }));
  });
}

function runIsolatedThread(payload, timeoutMs, signal) {
  return runWorker(new URL(import.meta.url), { __jsdevSingle: true, payload }, timeoutMs, "内置执行线程", signal);
}

function execJob(args, options, signal, done) {
  const child = execFile(process.execPath, args, { ...options, killSignal: "SIGKILL" }, (...result) => {
    signal.removeEventListener("abort", abort);
    done(...result);
  });
  const abort = () => { try { child.kill("SIGKILL"); } catch {} };
  signal.addEventListener("abort", abort, { once: true });
  return child;
}

function runIsolated(payload, timeoutMs, signal) {
  if (signal.aborted) return Promise.resolve(cancelled());
  if (process.env.TVBOX_JSDEV_EMBEDDED === "1") return runIsolatedThread(payload, timeoutMs, signal);
  return new Promise((resolve) => {
    const child = execJob([SELF, "--single"],
      { timeout: timeoutMs, maxBuffer: 8 * 1024 * 1024 }, signal,
      (err, stdout, stderr) => {
        if (signal.aborted) return resolve(cancelled());
        if (err && err.killed) return resolve({ ok: false, error: "执行超时(" + Math.round(timeoutMs / 1000) + "s)", timeout: true });
        const outLines = String(stdout || "").trim().split(/\r?\n/);
        const marked = outLines.find((x) => x.startsWith(RESULT_PREFIX));
        const txt = marked ? marked.slice(RESULT_PREFIX.length) : (outLines.pop() || "");
        try { return resolve(JSON.parse(txt)); }
        catch { return resolve({ ok: false, error: "子进程输出异常：" + (String(stderr || "").slice(-120) || "empty") }); }
      });
    child.stdin.on("error", () => {});
    try { child.stdin.write(JSON.stringify(payload)); child.stdin.end(); } catch {}
  });
}

function runConflux(payload, timeoutMs, signal) {
  const runner = path.join(path.dirname(SELF), "conflux-run.mjs");
  const args = [runner, String(payload.url || "")];
  if (payload.extType) args.push("--type", String(payload.extType));
  if (payload.extId) args.push("--id", String(payload.extId));
  if (payload.input !== undefined && payload.input !== null && payload.input !== "") {
    args.push("--input", typeof payload.input === "string" ? payload.input : JSON.stringify(payload.input));
  }
  if (payload.proxy) args.push("--proxy", String(payload.proxy));
  if (signal.aborted) return Promise.resolve(cancelled());
  if (process.env.TVBOX_JSDEV_EMBEDDED === "1") {
    return runWorker(new URL("./conflux-run.mjs", import.meta.url), { __confluxWorker: true, args: args.slice(1) }, timeoutMs, "Conflux 执行线程", signal);
  }
  return new Promise((resolve) => {
    execJob(args, { timeout: timeoutMs, maxBuffer: 16 * 1024 * 1024 }, signal,
      (err, stdout, stderr) => {
        if (signal.aborted) return resolve(cancelled());
        if (err && err.killed) return resolve({ ok: false, error: "Conflux 扩展执行超时", timeout: true });
        const line = String(stdout || "").trim().split("\n").pop() || "";
        try { return resolve(JSON.parse(line)); }
        catch (e) { return resolve({ ok: false, error: "扩展输出异常：" + String(stderr || line).slice(-200) }); }
      });
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://x");
  const send = (code, obj) => {
    const b = Buffer.from(JSON.stringify(obj, null, 2));
    res.writeHead(code, { "Content-Type": "application/json; charset=utf-8", "Content-Length": b.length });
    res.end(b);
  };
  if (url.pathname === "/health") {
    const mm = process.memoryUsage();
    return send(200, { ok: true, service: "tvbox-jsdev", node: process.version, active: JOB_ACTIVE, queued: JOB_WAITERS.length, limit: JOB_LIMIT,
      queueLimit: QUEUE_LIMIT, queueTimeoutMs: QUEUE_TIMEOUT, jobCancellation: true,
      uptimeSec: Math.round(process.uptime()), startedAt: Math.round(Date.now() - process.uptime() * 1000), rssMb: Math.round(mm.rss / 1048576), heapUsedMb: Math.round(mm.heapUsed / 1048576), jobs: JOB_STATS, recentJobs: RECENT_JOBS });
  }
  if (JSDEV_TOKEN) {
    const got = String(req.headers["x-jsdev-token"] || "");
    const a = Buffer.from(got), b = Buffer.from(JSDEV_TOKEN);
    if (a.length !== b.length || !crypto0.timingSafeEqual(a, b)) return send(401, { error: "JSDEV_TOKEN 鉴权失败" });
  }
  if (req.method !== "POST") return send(405, { error: "只支持 POST" });
  let body = "";
  try {
    for await (const chunk of req) {
      body += chunk;
      if (body.length > 8 * 1024 * 1024) throw new Error("body too large");
    }
    const data = JSON.parse(body || "{}");
    if (!data || typeof data !== "object" || Array.isArray(data)) return send(400, { error: "需要 JSON 对象" });
    const jobId = data.jobId;
    if (jobId !== undefined && (typeof jobId !== "string" || !JOB_ID.test(jobId))) return send(400, { error: "无效的 jobId" });
    if (url.pathname === "/cancel") {
      const job = JOBS.get(jobId);
      if (!job) return send(404, { ok: false, code: "job_not_found", error: "任务未找到或已结束" });
      job.abort();
      return send(200, { ok: true });
    }
    if (!["/test", "/scan", "/conflux"].includes(url.pathname)) return send(404, { error: "not found" });
    if (jobId && JOBS.has(jobId)) return send(409, { ok: false, code: "job_exists", error: "任务编号已存在" });
    const job = new AbortController();
    if (jobId) JOBS.set(jobId, job);
    const onClose = () => job.abort();
    res.once("close", onClose);
    if (res.destroyed) job.abort();
    const enqueued = performance.now();
    let started = null;
    let outcome = "failed";
    try {
      const r = await withJobSlot(async (signal) => {
        started = performance.now();
        if (url.pathname === "/test") return runIsolated(data, 120000, signal);
        if (url.pathname === "/conflux") return runConflux(data, 150000, signal);
        const seen = new Set(), urls = [];
        let duplicates = 0;
        for (const u of (data.urls || []).filter((x) => typeof x === "string")) {
          let canon = u;
          try {
            const x = new URL(u);
            for (const k of ["t", "ts", "timestamp", "_"]) x.searchParams.delete(k);
            canon = x.toString();
          } catch {}
          if (seen.has(canon)) { duplicates++; continue; }
          seen.add(canon);
          if (urls.length < 40) urls.push(u);
        }
        const results = [];
        for (const u of urls) {
          if (signal.aborted) return cancelled();
          results.push(await runIsolated({ url: u, action: data.action || "home", deep: !!data.deep, proxy: data.proxy || "" }, 90000, signal));
        }
        return { ok: true, total: results.length, okCount: results.filter((r) => r.ok).length,
          passedCount: results.filter((r) => r.passed).length, duplicates, results };
      }, job.signal);
      outcome = job.signal.aborted ? "cancelled" : r?.timeout === true ? "execution_timeout"
        : r?.ok === false ? "failed" : url.pathname === "/scan" && r.okCount < r.total
          ? (r.okCount ? "partial" : "failed") : "succeeded";
      if (!res.destroyed) return send(200, r);
    } catch (e) {
      if (e.code === "queue_full" || e.code === "queue_timeout") outcome = e.code;
      throw e;
    } finally {
      recordRecentJob(url.pathname.slice(1), outcome, enqueued, started);
      if (jobId) JOBS.delete(jobId);
      res.removeListener("close", onClose);
    }
  } catch (e) {
    if (res.destroyed) return;
    if (e.code === "queue_full" || e.code === "queue_timeout") return send(503, { ok: false, code: e.code, error: e.message });
    return send(400, { error: String(e.message).slice(0, 200) });
  }
});
if (!isMainThread && workerData && workerData.__jsdevSingle) {
  try { parentPort.postMessage(await runOne(workerData.payload || {})); }
  catch (e) { parentPort.postMessage({ ok: false, error: String(e && e.message || e).slice(-300) }); }
} else if (process.argv.includes("--single")) {
  let buf = "";
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (c) => { buf += c; });
  process.stdin.on("end", async () => {
    let payload = {};
    try { payload = JSON.parse(buf || "{}"); } catch {}
    const r = await runOne(payload);
    process.stdout.write("\n" + RESULT_PREFIX + JSON.stringify(r) + "\n");
    process.exit(0);
  });
} else {
  server.listen(PORT, JSDEV_HOST, () => console.log("jsdev worker on " + JSDEV_HOST + ":" + PORT));
}

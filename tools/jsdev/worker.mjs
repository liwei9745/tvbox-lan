#!/usr/bin/env node
/** JS 源检测执行器：给工作台提供 HTTP 接口，在 Node 里跑 CatVod/FongMi JS 源。
 *   GET  /health
 *   POST /test   { url? , script?, action?, args? }   -> 跑单个源
 *   POST /scan   { urls: [..], action? }              -> 批量跑
 * 端口默认 18097（可用 PORT 覆盖）。
 */
import http from "node:http";
import vm from "node:vm";
import { loadSpider } from "./lib/catvod-host.mjs";

const PORT = Number(process.env.PORT || 18097);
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
const MAX_SCRIPT = 4 * 1024 * 1024;

function isPrivate(u) {
  try {
    const h = new URL(u).hostname;
    if (/^(127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|localhost$)/.test(h)) return true;
    if (h === "0.0.0.0" || h === "169.254.169.254") return true;
  } catch {}
  return false;
}

async function runOne({ url, script, action = "home", args = {} }) {
  const t0 = Date.now();
  if (!url && !script) return { ok: false, error: "缺少 url 或 script" };
  if (url && !/^https?:\/\//i.test(url)) return { ok: false, error: "url 必须是 http(s)" };
  if (url && !ALLOW_PRIVATE && isPrivate(url)) return { ok: false, error: "拒绝访问内网地址" };
  let src = script;
  let name = "inline.js";
  if (url) {
    try {
      const r = await fetch(url, { headers: { "User-Agent": "TVBox-LAN-jsdev" } });
      if (!r.ok) return { ok: false, error: "下载失败 HTTP " + r.status, url };
      const buf = Buffer.from(await r.arrayBuffer());
      if (buf.length > MAX_SCRIPT) return { ok: false, error: "脚本过大" };
      src = buf.toString("utf8");
      name = new URL(url).pathname.split("/").pop() || name;
    } catch (e) { return { ok: false, error: "下载失败 " + String(e.message).slice(0, 120), url }; }
  }
  // ESM 源（import/export）需要先打包成单文件才能被客户端/执行器加载
  if (/^\s*(import|export)\s/m.test(src) || /\bexport\s+default\b/.test(src)) {
    return { ok: false, esm: true, name, url,
             error: "ESM 源（import/export），需先打包成单文件 JS（TVSpider-js 的 build 或 esbuild）" };
  }
  const tmp = "/tmp/" + cryptoRandom() + "-" + name.replace(/[^\w.-]/g, "_");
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
  const fns = ACTIONS[action] || ACTIONS.home;
  const fnName = fns.find((n) => sp.fns.includes(n));
  if (!fnName) {
    return { ok: false, error: "不是标准 JS 爬虫（缺少 " + fns.join("/") + "）", name, url,
             functions: sp.fns.slice(0, 30), ms: Date.now() - t0 };
  }
  let result;
  try {
    const spec = CALL_SPEC[fnName] || [];
    const expr = spec.length
      ? "return await " + fnName + "(..." + JSON.stringify(spec.map((k) => args[k])) + ");"
      : "return await " + fnName + "();";
    result = await vm.runInContext("(async () => { " + expr + " })()", sp.ctx);
  } catch (e) {
    return { ok: false, error: "执行失败：" + String(e.message).slice(0, 160), name, url, fn: fnName, ms: Date.now() - t0 };
  }
  const classes = (result && result.class) || [];
  const list = (result && result.list) || [];
  const out = { ok: true, name, url, fn: fnName, ms: Date.now() - t0,
                classes: classes.length, sites: classes.slice(0, 12).map((c) => c.type_name),
                list: list.length, title: (sp.rule && sp.rule.title) || "" };
  try { fs.unlinkSync(tmp); } catch {}
  return out;
}

function cryptoRandom() { return Math.random().toString(36).slice(2, 10); }

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://x");
  const send = (code, obj) => {
    const b = Buffer.from(JSON.stringify(obj, null, 2));
    res.writeHead(code, { "Content-Type": "application/json; charset=utf-8", "Content-Length": b.length });
    res.end(b);
  };
  if (url.pathname === "/health") return send(200, { ok: true, service: "tvbox-jsdev", node: process.version });
  if (req.method !== "POST") return send(405, { error: "只支持 POST" });
  let body = "";
  try {
    for await (const chunk of req) {
      body += chunk;
      if (body.length > 8 * 1024 * 1024) throw new Error("body too large");
    }
    const data = JSON.parse(body || "{}");
    if (url.pathname === "/test") {
      const r = await runOne(data);
      return send(200, r);
    }
    if (url.pathname === "/scan") {
      const urls = (data.urls || []).filter((u) => typeof u === "string").slice(0, 40);
      const results = [];
      for (const u of urls) results.push(await runOne({ url: u, action: data.action || "home" }));
      const okCount = results.filter((r) => r.ok).length;
      return send(200, { ok: true, total: results.length, okCount, results });
    }
    return send(404, { error: "not found" });
  } catch (e) {
    return send(400, { error: String(e.message).slice(0, 200) });
  }
});
server.listen(PORT, "0.0.0.0", () => console.log("jsdev worker on :" + PORT));

#!/usr/bin/env node
// 扫码登录助手：用本机 Chrome（CDP）打开站点登录页 → 截图二维码 → 轮询 Cookie → 写入 TVBox-LAN 后台
// 用法: node qrlogin.mjs --site bilibili --key py_1155e56e --admin http://192.168.100.5:18090 --out ./qr.png --timeout 600
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

const CHROME = process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const args = {};
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i++) {
  if (argv[i].startsWith("--")) {
    const k = argv[i].slice(2);
    const v = argv[i + 1] && !argv[i + 1].startsWith("--") ? argv[++i] : "1";
    args[k] = v;
  }
}
const SITE = args.site || "bilibili";
const KEY = args.key || "";
const ADMIN = (args.admin || "http://192.168.100.5:18090").replace(/\/+$/, "");
const OUT = args.out || "qr.png";
const TIMEOUT = Number(args.timeout || 600);
const PORT = Number(args.port || 9501);

const SITES = {
  bilibili: { url: "https://passport.bilibili.com/login", cookies: ["SESSDATA"], domain: "bilibili.com" },
};
const cfg = SITES[SITE];
if (!cfg) { console.error("unknown site: " + SITE); process.exit(2); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ud = mkdtempSync(path.join(os.tmpdir(), "qrlogin-"));
const chrome = spawn(CHROME, [
  "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run", "--hide-scrollbars",
  "--window-size=1000,900", "--lang=zh-CN", "--remote-debugging-port=" + PORT, "--user-data-dir=" + ud,
  "about:blank",
], { stdio: "ignore" });

let target = null;
for (let i = 0; i < 60; i++) {
  try {
    const list = await (await fetch("http://127.0.0.1:" + PORT + "/json/list")).json();
    target = list.find((t) => t.type === "page");
    if (target) break;
  } catch (e) {}
  await sleep(300);
}
if (!target) { console.error("chrome not ready"); chrome.kill(); process.exit(3); }

const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
let id = 0;
const pending = new Map();
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
};
const send = (method, params) => {
  const i = ++id;
  ws.send(JSON.stringify({ id: i, method, params: params || {} }));
  return new Promise((r) => pending.set(i, r));
};
const ev = async (expr) => (await send("Runtime.evaluate", { expression: expr, returnByValue: true })).result?.result?.value;

await send("Page.enable");
await send("Runtime.enable");
await send("Network.enable");
await send("Page.navigate", { url: cfg.url });
await sleep(5000);

const FIND_QR = [
  "(function(){",
  "var els=[].slice.call(document.querySelectorAll('canvas, img'));",
  "var ok=els.filter(function(e){var r=e.getBoundingClientRect();return r.width>=120&&r.height>=120&&r.width<=420;});",
  "if(!ok.length)return null;",
  "ok.sort(function(a,b){var ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect();return rb.width*rb.height-ra.width*ra.height;});",
  "var r=ok[0].getBoundingClientRect();",
  "return {x:r.x+window.scrollX,y:r.y+window.scrollY,width:r.width,height:r.height};",
  "})()"
].join("");
const rect = await ev(FIND_QR);
if (!rect) { console.error("未找到二维码元素（登录页结构可能变了）"); chrome.kill(); process.exit(4); }

const shot = await send("Page.captureScreenshot", {
  format: "png",
  clip: { x: rect.x, y: rect.y, width: rect.width, height: rect.height, scale: 1 },
});
writeFileSync(OUT, Buffer.from(shot.result.data, "base64"));
console.log("QR_SAVED " + OUT + " " + Math.round(rect.width) + "x" + Math.round(rect.height));
await uploadQr(shot.result.data, "initial");

const deadline = Date.now() + TIMEOUT * 1000;
let ok = false;
let lastRefresh = Date.now();

async function uploadQr(dataUrl, tag) {
  try {
    const res = await fetch(ADMIN + "/api/qr", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: KEY || "qr", b64: dataUrl }),
    });
    const j = await res.json().catch(() => ({}));
    if (j.url) console.log("QR_URL " + j.url + " " + (tag || ""));
  } catch (e) {
    console.log("QR_URL_FAIL " + String(e).slice(0, 80));
  }
}

async function captureQr(tag) {
  const box = await ev(FIND_QR);
  if (!box) return false;
  const pic = await send("Page.captureScreenshot", {
    format: "png",
    clip: { x: box.x, y: box.y, width: box.width, height: box.height, scale: 1 },
  });
  writeFileSync(OUT, Buffer.from(pic.result.data, "base64"));
  await uploadQr(pic.result.data, tag);
  console.log("QR_SAVED " + OUT + " " + Math.round(box.width) + "x" + Math.round(box.height) + " " + tag);
  return true;
}

// B 站二维码 ~3 分钟过期，页面上会出现“已失效/点击刷新”
const QR_EXPIRED = "(function(){var t=document.body.innerText||\"\";return /二维码(已)?(失效|过期)/.test(t);})()";
const CLICK_REFRESH = "(function(){var els=[].slice.call(document.querySelectorAll(\"*\"));for(var i=0;i<els.length;i++){var e=els[i];var s=(e.innerText||\"\").trim();if(s===\"点击刷新\"||s===\"刷新\"||s===\"重新获取\"){e.click();return true;}}location.reload();return true;})()";

while (Date.now() < deadline) {
  await sleep(3000);
  const all = await send("Network.getAllCookies");
  const cookies = (all.result?.cookies || []).filter((c) => (c.domain || "").indexOf(cfg.domain) >= 0);
  const names = cookies.map((c) => c.name);
  const done = cfg.cookies.every((n) => names.indexOf(n) >= 0);
  // 二维码过期就自动刷新，重新出图
  const expired = await ev(QR_EXPIRED);
  if (expired && Date.now() - lastRefresh > 8000) {
    lastRefresh = Date.now();
    console.log("QR_EXPIRED 自动刷新");
    await ev(CLICK_REFRESH);
    await sleep(4000);
    await captureQr("refreshed");
  }
  if (done) {
    const str = cookies.map((c) => c.name + "=" + c.value).join("; ");
    console.log("LOGIN_OK cookies=" + cookies.length + " bytes=" + str.length);
    if (KEY) {
      const ua = await ev("navigator.userAgent");
      const res = await fetch(ADMIN + "/api/creds", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: KEY, cookie: str, ua: ua }),
      });
      const j = await res.json().catch(() => ({}));
      console.log("POST_CREDS " + res.status + " " + JSON.stringify(j));
    }
    ok = true;
    break;
  }
}
chrome.kill();
if (!ok) { console.log("TIMEOUT 未检测到登录 Cookie"); process.exit(5); }
process.exit(0);

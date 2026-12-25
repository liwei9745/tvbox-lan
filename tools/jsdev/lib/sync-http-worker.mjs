import http from "node:http";
import https from "node:https";
import tls from "node:tls";
import { workerData } from "node:worker_threads";
const { sab, url, opt } = workerData || {};
const ia = new Int32Array(sab, 0, 2);
function finish(state, obj) {
  let out = Buffer.from(JSON.stringify(obj), "utf8");
  const max = sab.byteLength - 8;
  if (out.length > max) out = Buffer.from(JSON.stringify({ error: "同步响应过大 (" + out.length + " bytes)" }), "utf8");
  const b = out.length > max ? out.subarray(0, max) : out;
  new Uint8Array(sab, 8, b.length).set(b);
  Atomics.store(ia, 1, b.length);
  Atomics.store(ia, 0, state);
  Atomics.notify(ia, 0, 1);
}
function collect(res) {
  return new Promise((resolve, reject) => {
    let size = 0; const chunks = [];
    res.on("data", (c) => {
      size += c.length;
      if (size > 32 * 1024 * 1024) { res.destroy(new Error("同步响应过大")); return; }
      chunks.push(c);
    });
    res.on("end", () => {
      const headers = {};
      for (const [k, v] of Object.entries(res.headers)) headers[k] = Array.isArray(v) ? v.join(", ") : String(v ?? "");
      resolve({ code: res.statusCode || 0, content: Buffer.concat(chunks).toString("utf8"), headers });
    });
    res.on("error", reject);
  });
}
function proxyAuth(pu) {
  if (!pu.username) return "";
  return "Basic " + Buffer.from(decodeURIComponent(pu.username) + ":" + decodeURIComponent(pu.password || "")).toString("base64");
}
function viaProxy(target, o, proxy) {
  return new Promise((resolve, reject) => {
    const t = new URL(target), pu = new URL(proxy);
    const timeout = Math.max(1000, Number(o.timeout) || 25000);
    const headers = Object.assign({}, o.headers || {});
    if (!Object.keys(headers).some((k) => k.toLowerCase() === "accept-encoding")) headers["Accept-Encoding"] = "identity";
    const auth = proxyAuth(pu);
    const body = o.body === null || o.body === undefined ? undefined : String(o.body);
    function fail(e) { reject(e instanceof Error ? e : new Error(String(e))); }
    if (t.protocol === "http:") {
      const h = Object.assign({}, headers);
      if (!Object.keys(h).some((k) => k.toLowerCase() === "host")) h.Host = t.host;
      if (auth) h["Proxy-Authorization"] = auth;
      const req = http.request({ hostname: pu.hostname, port: Number(pu.port) || 80, method: o.method || "GET", path: t.href, headers: h }, (res) => {
        collect(res).then(resolve, fail);
      });
      req.setTimeout(timeout, () => req.destroy(new Error("代理请求超时")));
      req.on("error", fail);
      if (body !== undefined) req.write(body);
      req.end();
      return;
    }
    if (t.protocol !== "https:") return reject(new Error("不支持的协议：" + t.protocol));
    const hp = t.hostname + ":" + (t.port || "443");
    const ch = { Host: hp };
    if (auth) ch["Proxy-Authorization"] = auth;
    const cr = http.request({ hostname: pu.hostname, port: Number(pu.port) || 80, method: "CONNECT", path: hp, headers: ch });
    cr.setTimeout(timeout, () => cr.destroy(new Error("代理 CONNECT 超时")));
    cr.on("connect", (cres, socket) => {
      if (cres.statusCode !== 200) { socket.destroy(); return fail(new Error("代理 CONNECT " + cres.statusCode)); }
      const tlsSock = tls.connect({ socket, servername: t.hostname });
      tlsSock.on("error", fail);
      const req = https.request({ hostname: t.hostname, port: Number(t.port) || 443, method: o.method || "GET", path: t.pathname + t.search, headers, agent: false, createConnection: () => tlsSock });
      req.setTimeout(timeout, () => req.destroy(new Error("代理请求超时")));
      req.on("response", (res) => collect(res).then(resolve, fail));
      req.on("error", fail);
      if (body !== undefined) req.write(body);
      req.end();
    });
    cr.on("error", fail);
    cr.end();
  });
}
async function viaProxyFollow(target, o, proxy, depth = 0) {
  const r = await viaProxy(target, o, proxy);
  if ([301, 302, 303, 307, 308].includes(r.code)) {
    const loc = r.headers.location || r.headers.Location;
    if (loc && depth < 5) {
      const no = Object.assign({}, o);
      if (r.code === 303) { no.method = "GET"; no.body = null; }
      return viaProxyFollow(new URL(loc, target).href, no, proxy, depth + 1);
    }
  }
  return r;
}
try {
  if (workerData && workerData.proxy) {
    const r = await viaProxyFollow(url, opt, workerData.proxy);
    finish(1, { code: r.code, content: r.content, headers: r.headers });
  } else {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), Math.max(1000, Number(opt.timeout) || 25000));
    const init = { method: opt.method || "GET", headers: opt.headers || {}, signal: ctl.signal, redirect: "follow" };
    if (opt.body !== null && opt.body !== undefined) init.body = opt.body;
    const r = await fetch(url, init);
    clearTimeout(timer);
    const content = await r.text();
    const headers = {};
    try { r.headers.forEach((v, k) => { headers[k] = v; }); } catch {}
    finish(1, { code: r.status, content, headers });
  }
} catch (e) {
  finish(2, { error: String(e && e.message || e).slice(0, 500) });
}

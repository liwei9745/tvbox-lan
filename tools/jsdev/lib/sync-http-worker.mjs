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
try {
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
} catch (e) {
  finish(2, { error: String(e && e.message || e).slice(0, 500) });
}

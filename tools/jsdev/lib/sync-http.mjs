import { Worker } from "node:worker_threads";

/** Synchronous fetch for Android embedded mode (no curl.exe / child_process). */
export function syncFetch(url, options = {}) {
  const opt = typeof options === "string" ? { method: options } : (options || {});
  const timeout = Math.max(1000, Number(opt.timeout) || 25000);
  const headers = {};
  for (const [k, v] of Object.entries(opt.headers || opt.header || {})) headers[String(k)] = String(v);
  let body = opt.data;
  if (body && typeof body === "object" && !Buffer.isBuffer(body)) {
    body = new URLSearchParams(body).toString();
    if (!Object.keys(headers).some((k) => k.toLowerCase() === "content-type")) headers["Content-Type"] = "application/x-www-form-urlencoded";
  }
  const sab = new SharedArrayBuffer(32 * 1024 * 1024);
  const ia = new Int32Array(sab, 0, 2);
  let w;
  try {
    w = new Worker(new URL("./sync-http-worker.mjs", import.meta.url), {
      workerData: { sab, url, proxy: String(opt.proxy || ''), opt: { method: String(opt.method || (body ? "POST" : "GET")).toUpperCase(), headers, body: body === undefined ? null : String(body), timeout } }
    });
  } catch (e) { return { code: 0, content: "", headers: {}, error: "同步请求线程启动失败：" + String(e && e.message || e).slice(0, 200) }; }
  const wait = Atomics.wait(ia, 0, 0, timeout + 5000);
  try { w.terminate(); } catch {}
  if (wait === "timed-out" || Atomics.load(ia, 0) === 0) return { code: 0, content: "", headers: {}, error: "同步请求超时" };
  const state = Atomics.load(ia, 0);
  const len = Atomics.load(ia, 1);
  let parsed = null;
  try { parsed = JSON.parse(Buffer.from(sab, 8, len).toString("utf8")); } catch {}
  if (state === 1 && parsed) return { code: parsed.code || 200, content: parsed.content || "", headers: parsed.headers || {}, error: "" };
  return { code: 0, content: "", headers: {}, error: String((parsed && parsed.error) || "同步请求失败").slice(0, 200) };
}

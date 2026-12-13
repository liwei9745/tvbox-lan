#!/usr/bin/env node
/** 本地托管 WebHome 构建产物 + 模拟客户端接口，便于用 Chrome 调试首页包。
 * 用法: node webhome/mock-host.mjs [port]
 */
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const dir = path.dirname(fileURLToPath(import.meta.url));
const port = Number(process.argv[2] || 18088);
const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".md5": "text/plain" };

http.createServer((req, res) => {
  const url = new URL(req.url, "http://x");
  if (url.pathname === "/api/mock") {
    res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ list: [
      { name: "演示影片一", desc: "mock 数据 · 来自本地服务" },
      { name: "演示影片二", desc: "mock 数据 · 可替换为真实接口" }
    ]}));
    return;
  }
  const rel = url.pathname === "/" ? "index.html" : url.pathname.replace(/^\//, "");
  const file = path.join(dir, "dist", rel);
  if (!file.startsWith(path.join(dir, "dist")) || !fs.existsSync(file)) {
    res.writeHead(404); res.end("not found"); return;
  }
  res.writeHead(200, { "Content-Type": types[path.extname(file)] || "application/octet-stream" });
  fs.createReadStream(file).pipe(res);
}).listen(port, () => console.log("WebHome mock: http://127.0.0.1:" + port + "/"));

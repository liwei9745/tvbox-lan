// TVBox-LAN 桌面客户端主进程
// - 首次启动自动发现局域网内的 TVBox-LAN 服务（UDP 广播 + 子网端口扫描）
// - 提供二维码（配置地址）生成：由 renderer 用 assets/qrcode.js 画，主进程只给候选地址
const { app, BrowserWindow, ipcMain, shell, Menu } = require("electron");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const dgram = require("node:dgram");
const http = require("node:http");

const CONFIG_FILE = () => path.join(app.getPath("userData"), "tvbox-lan-desktop.json");
const DEFAULT_CANDIDATES = [
  "http://192.168.100.5:18090",
  "http://127.0.0.1:18090"
];
const PROBE_PORT = 18090;
const PROBE_TIMEOUT = 900;

function loadConfig() {
  try { return JSON.parse(fs.readFileSync(CONFIG_FILE(), "utf8")); } catch { return {}; }
}
function saveConfig(cfg) {
  fs.mkdirSync(path.dirname(CONFIG_FILE()), { recursive: true });
  fs.writeFileSync(CONFIG_FILE(), JSON.stringify(cfg, null, 2));
}

let win = null;

function createWindow(serverUrl) {
  win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 1024, minHeight: 700,
    title: "TVBox-LAN", backgroundColor: "#0F172A",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true, nodeIntegration: false, sandbox: true
    }
  });
  win.loadFile(path.join(__dirname, "renderer", "index.html"), { query: { url: serverUrl || "" } });
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
}

function httpGetJson(url, timeoutMs) {
  return new Promise((resolve) => {
    const u = new URL(url);
    const req = http.get({ hostname: u.hostname, port: u.port || 80, path: u.pathname + u.search, timeout: timeoutMs || PROBE_TIMEOUT }, (res) => {
      let data = "";
      res.on("data", (c) => { data += c; if (data.length > 200000) req.destroy(); });
      res.on("end", () => {
        if (res.statusCode !== 200) return resolve(null);
        try { resolve(JSON.parse(data)); } catch { resolve(null); }
      });
    });
    req.on("timeout", () => { req.destroy(); resolve(null); });
    req.on("error", () => resolve(null));
  });
}

async function probe(base) {
  const b = String(base || "").replace(/\/+$/, "");
  if (!/^https?:\/\//.test(b)) return false;
  const r = await httpGetJson(b + "/api/state", 2500);
  return !!(r && Array.isArray(r.sites));
}

async function pickServer() {
  const cfg = loadConfig();
  if (cfg.server && await probe(cfg.server)) return cfg.server;
  for (const c of DEFAULT_CANDIDATES) {
    if (await probe(c)) { saveConfig({ ...cfg, server: c }); return c; }
  }
  return cfg.server || DEFAULT_CANDIDATES[0];
}

// ---- 局域网自动发现：UDP 广播 + 子网扫描 ----
function localSubnets() {
  const out = [];
  const ifs = os.networkInterfaces();
  for (const name of Object.keys(ifs)) {
    for (const it of ifs[name] || []) {
      if (it.family !== "IPv4" || it.internal) continue;
      const ip = it.address;
      const parts = ip.split(".");
      if (parts.length !== 4) continue;
      out.push(parts.slice(0, 3).join(".") + ".");
    }
  }
  return [...new Set(out)];
}

function udpDiscover(timeoutMs) {
  return new Promise((resolve) => {
    const found = new Set();
    let sock;
    try {
      sock = dgram.createSocket({ type: "udp4", reuseAddr: true });
    } catch { return resolve([]); }
    const finish = () => { try { sock.close(); } catch {} resolve([...found]); };
    const timer = setTimeout(finish, timeoutMs || 1500);
    sock.on("message", (msg) => {
      try {
        const j = JSON.parse(msg.toString("utf8"));
        if (j && j.name === "tvbox-lan" && j.url) found.add(String(j.url).replace(/\/+$/, ""));
      } catch {}
    });
    sock.on("error", () => { clearTimeout(timer); finish(); });
    sock.bind(0, () => {
      try {
        sock.setBroadcast(true);
        const payload = Buffer.from(JSON.stringify({ t: "tvbox-lan-discover", v: 1 }));
        sock.send(payload, 37020, "255.255.255.255");
      } catch {}
    });
  });
}

async function subnetScan() {
  const bases = localSubnets();
  const jobs = [];
  for (const b of bases) {
    for (let i = 1; i <= 254; i++) {
      jobs.push("http://" + b + i + ":" + PROBE_PORT);
    }
  }
  const found = [];
  const CONC = 64;
  let idx = 0;
  async function worker() {
    while (idx < jobs.length) {
      const url = jobs[idx++];
      if (await probe(url)) { found.push(url); }
    }
  }
  const ws = [];
  for (let i = 0; i < CONC; i++) ws.push(worker());
  await Promise.all(ws);
  return [...new Set(found)];
}

async function discover() {
  const udp = await udpDiscover(1500);
  if (udp.length) return udp;
  const scanned = await subnetScan();
  return [...new Set([...udp, ...scanned])];
}

ipcMain.handle("cfg:get", () => loadConfig());
ipcMain.handle("cfg:set", (_e, patch) => { const c = { ...loadConfig(), ...patch }; saveConfig(c); return c; });
ipcMain.handle("server:probe", async (_e, url) => probe(url));
ipcMain.handle("server:discover", async () => discover());
ipcMain.handle("server:local", async () => localSubnets().map(b => "http://" + b + "1:" + PROBE_PORT));
ipcMain.handle("open:external", (_e, url) => shell.openExternal(url));

app.whenReady().then(async () => {
  const server = await pickServer();
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: "文件", submenu: [{ role: "reload" }, { role: "toggleDevTools" }, { type: "separator" }, { role: "quit" }] },
    { label: "视图", submenu: [{ role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { role: "togglefullscreen" }] },
    { label: "帮助", submenu: [{ label: "TVBox-LAN 项目主页", click: () => shell.openExternal("https://github.com/liwei9745/tvbox-lan") }] }
  ]));
  createWindow(server);
  app.on("activate", () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(server); });
});
app.on("window-all-closed", () => { if (process.platform !== "darwin") app.quit(); });

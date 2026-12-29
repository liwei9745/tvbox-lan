// TVBox-LAN 一体化桌面客户端主进程
// - 内置服务端（PyInstaller 打包，resources/server）：启动时自动拉起（admin 18090 + player 18091），
//   就绪后直接在内置窗口中打开工作台；用户退出时回收子进程
// - 保留「启动页」：局域网自动发现、连接远程 NAS、二维码

// CI/DSH 环境可能设置了 ELECTRON_RUN_AS_NODE=1，会让 Electron 以 Node.js 模式启动而不渲染 GUI。
// 在最顶层清除它，确保始终以 GUI 模式运行。
delete process.env.ELECTRON_RUN_AS_NODE;

const { app, BrowserWindow, ipcMain, shell, Menu, Tray, nativeImage, dialog, utilityProcess } = require("electron");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const dgram = require("node:dgram");
const http = require("node:http");
const https = require("node:https");
const desktopBoot = require("./boot-startup");

// ---- 检查更新（打开内置版本更新中心并触发实时测速）----
async function checkForUpdates() {
  if (!win) createWindow();
  if (win.isMinimized()) win.restore();
  win.show();
  const url = LOCAL_BASE + "/app#/update";
  if (win.webContents.getURL() === url) {
    await win.webContents.executeJavaScript("window.__updCheck?.()");
  } else if (await startBundledServer()) {
    await win.loadURL(url);
  } else {
    dialog.showErrorBox("无法检查更新", "内置服务未启动，请重启应用后再试。");
  }
}

// This diagnostics-only process never accepts imported scripts or starts an HTTP listener.
let demoTask;
function checkOfflineDemo() {
  if (demoTask) return demoTask;
  demoTask = new Promise((resolve, reject) => {
    const script = app.isPackaged ? path.join(process.resourcesPath, "js-demo", "offline-demo.cjs")
                                  : path.join(__dirname, "offline-demo.cjs");
    const child = utilityProcess.fork(script, [], {serviceName:"TVBox offline demo", stdio:"ignore"});
    const timer = setTimeout(() => { child.kill(); reject(new Error("内置样例自检超时")); }, 10000);
    child.once("message", result => {
      clearTimeout(timer);
      if (result?.ok && result.profile === "offline-demo" && result.checks === 5) resolve(result);
      else reject(new Error("样例结果无效"));
      child.kill();
    });
    child.once("exit", () => { clearTimeout(timer); reject(new Error("样例进程已退出")); });
  }).finally(() => { demoTask = null; });
  return demoTask;
}

async function showOfflineDemo() {
  try {
    const result = await checkOfflineDemo();
    await dialog.showMessageBox(win, {type:"info", title:"JS 离线自检",
      message:`内置样例 5 项通过 · Node ${result.node}`,
      detail:"首页、分类、搜索、详情和播放地址解析正常。未联网、未运行外部源，不代表真实播放成功。"});
  } catch (err) { dialog.showErrorBox("JS 离线自检失败", err.message); }
}


const { spawn } = require("node:child_process");

const LOCAL_ADMIN_PORT = Number(process.env.TVBOX_ADMIN_PORT || 18090);
const LOCAL_PLAYER_PORT = Number(process.env.TVBOX_PLAYER_PORT || 18091);
const LOCAL_BASE = "http://127.0.0.1:" + LOCAL_ADMIN_PORT;
const DEFAULT_CANDIDATES = [
  "http://192.168.100.5:18090",
  LOCAL_BASE
];
const PROBE_PORT = 18090;
const PROBE_TIMEOUT = 900;

// --smoke-test：CI 用的 GUI 冒烟模式。启动内置服务 → 加载 /app → 截图 + 写结果 JSON → 退出
const IS_SMOKE = process.argv.includes("--smoke-test");
function smokeArg(prefix) {
  const found = process.argv.find((a) => a.startsWith(prefix + "="));
  return found ? found.slice(prefix.length + 1) : null;
}
const SMOKE_SHOT = smokeArg("--smoke-shot");
const SMOKE_RESULT = smokeArg("--smoke-result");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const CONFIG_FILE = () => path.join(app.getPath("userData"), "tvbox-lan-desktop.json");

function loadConfig() {
  try { return JSON.parse(fs.readFileSync(CONFIG_FILE(), "utf8")); } catch { return {}; }
}
function saveConfig(cfg) {
  fs.mkdirSync(path.dirname(CONFIG_FILE()), { recursive: true });
  fs.writeFileSync(CONFIG_FILE(), JSON.stringify(cfg, null, 2));
}

let win = null;
let serverProc = null;
let probeProc = null;
let tray = null;
let isQuitting = false;

// ---- Desktop boot preference ----
function desktopBootStatus() {
  try {
    if (process.platform === "win32") {
      const s = app.getLoginItemSettings({ path: process.execPath, args: ["--hidden"] });
      return { supported: true, enabled: !!s.openAtLogin };
    }
    if (process.platform === "linux") return { supported: true, enabled: desktopBoot.linuxAutostartEnabled() };
    return { supported: false, enabled: false };
  } catch (_) { return { supported: false, enabled: false }; }
}
function setDesktopBoot(enabled) {
  if (process.platform === "win32") {
    app.setLoginItemSettings({ openAtLogin: !!enabled, path: process.execPath, args: ["--hidden"] });
  } else if (process.platform === "linux") {
    desktopBoot.setLinuxAutostart(!!enabled);
  } else {
    return desktopBootStatus();
  }
  const cfg = loadConfig(); cfg.startAtBoot = !!enabled; saveConfig(cfg); return desktopBootStatus();
}

// 单实例：避免多个副本同时跑内置服务、也避免安装器遇到多个同名进程
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
}


// ---- 内置服务端定位与启动 ----
function serverExeIn(dir) {
  const name = process.platform === "win32" ? "tvbox-lan-server.exe" : "tvbox-lan-server";
  return path.join(dir, name);
}

function bundledServerDir() {
  const cands = [];
  if (app.isPackaged) cands.push(path.join(process.resourcesPath, "server"));
  // 开发/本地构建：仓库根的 dist/tvbox-lan-server 或 app 目录下 server-dist
  cands.push(path.join(__dirname, "..", "..", "dist", "tvbox-lan-server"));
  cands.push(path.join(__dirname, "server-dist"));
  for (const d of cands) {
    try { if (fs.existsSync(serverExeIn(d))) return d; } catch {}
  }
  return null;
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

async function waitReady(base, timeoutMs) {
  const t0 = Date.now();
  while (Date.now() - t0 < (timeoutMs || 25000)) {
    if (await probe(base)) return true;
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}

async function startBundledServer() {
  if (serverProc) return true;
  if (await probe(LOCAL_BASE)) return true; // 已有本地服务在跑
  const dir = bundledServerDir();
  if (!dir) return false;
  const exe = serverExeIn(dir);
  const dataDir = path.join(app.getPath("userData"), "server-data");
  try {
    const env = Object.assign({}, process.env, { TVBOX_DATA: dataDir, TVBOX_DESKTOP: "1" });
    // 内置浏览器嗅探：随包的 ms-playwright（headless shell）目录优先于系统安装
    const bundledBrowsers = path.join(dir, "ms-playwright");
    if (fs.existsSync(bundledBrowsers)) {
      env.PLAYWRIGHT_BROWSERS_PATH = env.PLAYWRIGHT_BROWSERS_PATH || bundledBrowsers;
      // 探针脚本与系统 Python 齐备时随桌面版一起拉起（best-effort，失败不影响主服务）
      const probePy = path.join(dir, "tools", "browser-probe.py");
      if (fs.existsSync(probePy) && !env.BROWSER_PROBE) {
        env.BROWSER_PROBE = "http://127.0.0.1:18093";
        if (!env.BROWSER_PROBE_TOKEN) env.BROWSER_PROBE_TOKEN = "tvboxlan-desktop";
        const py = process.platform === "win32"
          ? ["python", "python3"].find((c) => { try { require("node:child_process").execSync(c + " --version", { stdio: "ignore" }); return true; } catch { return false; } })
          : "python3";
        if (py) {
          try {
            const probe = spawn(py, ["-B", probePy, "--host", "127.0.0.1", "--port", "18093"], {
              cwd: dir, stdio: "ignore", windowsHide: true, env, detached: process.platform !== "win32"
            });
            probe.on("error", () => {});
            if (probeProc) try { probeProc.kill(); } catch {}
            probeProc = probe;
          } catch {}
        }
      }
    }
    serverProc = spawn(exe, ["--no-browser", "--port", String(LOCAL_ADMIN_PORT), "--player-port", String(LOCAL_PLAYER_PORT)], {
      cwd: dir,
      stdio: "ignore",
      windowsHide: true,
      env
    });
  } catch (e) {
    serverProc = null;
    return false;
  }
  serverProc.on("exit", (code) => {
    serverProc = null;
    // 数据保存目录切换后，内置服务以退出码 75 请求重启；这里自动重新拉起，保持进程可追踪
    if (code === 75 && !isQuitting && !IS_SMOKE) {
      setTimeout(() => { startBundledServer().catch(() => {}); }, 700);
    }
  });
  return await waitReady(LOCAL_BASE, 25000);
}

function stopBundledServer() {
  if (probeProc) { try { probeProc.kill(); } catch {} probeProc = null; }
  if (!serverProc) return;
  const pid = serverProc.pid;
  try {
    if (process.platform === "win32" && pid) {
      require("node:child_process").execFile("taskkill", ["/F", "/T", "/PID", String(pid)], () => {});
    } else {
      serverProc.kill();
    }
  } catch {}
  serverProc = null;
}

// ---- 窗口 ----
function createWindow() {
  win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 1024, minHeight: 700,
    title: "TVBox-LAN", backgroundColor: "#0F172A",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true, nodeIntegration: false, sandbox: true
    }
  });
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
  win.on("close", (e) => {
    if (!isQuitting && !IS_SMOKE) {
      e.preventDefault();
      win.hide();
    }
  });
  win.on("closed", () => { win = null; });
}

function loadLauncher(serverUrl) {
  if (!win) createWindow();
  win.loadFile(path.join(__dirname, "renderer", "index.html"), { query: { url: serverUrl || "" } });
}

function loadWorkbench(base) {
  if (!win) createWindow();
  win.loadURL((base || LOCAL_BASE) + "/app");
}

// ---- 启动页的局域网自动发现 ----
function localSubnets() {
  const out = [];
  const ifs = os.networkInterfaces();
  for (const name of Object.keys(ifs)) {
    for (const it of ifs[name] || []) {
      if (it.family !== "IPv4" || it.internal) continue;
      const parts = it.address.split(".");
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
    try { sock = dgram.createSocket({ type: "udp4", reuseAddr: true }); } catch { return resolve([]); }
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
        sock.send(Buffer.from(JSON.stringify({ t: "tvbox-lan-discover", v: 1 })), 37020, "255.255.255.255");
      } catch {}
    });
  });
}

async function subnetScan() {
  const jobs = [];
  for (const b of localSubnets()) for (let i = 1; i <= 254; i++) jobs.push("http://" + b + i + ":" + PROBE_PORT);
  const found = [];
  let idx = 0;
  async function worker() {
    while (idx < jobs.length) {
      const url = jobs[idx++];
      if (await probe(url)) found.push(url);
    }
  }
  const ws = [];
  for (let i = 0; i < 64; i++) ws.push(worker());
  await Promise.all(ws);
  return [...new Set(found)];
}

async function discover() {
  const udp = await udpDiscover(1500);
  if (udp.length) return udp;
  return await subnetScan();
}

async function pickServer() {
  const cfg = loadConfig();
  if (cfg.server && await probe(cfg.server)) return cfg.server;
  for (const c of DEFAULT_CANDIDATES) {
    if (await probe(c)) return c;
  }
  return cfg.server || LOCAL_BASE;
}

// ---- IPC ----
ipcMain.handle("cfg:get", () => loadConfig());
ipcMain.handle("cfg:set", (_e, patch) => { const c = { ...loadConfig(), ...patch }; saveConfig(c); return c; });
ipcMain.handle("server:probe", async (_e, url) => probe(url));
ipcMain.handle("server:discover", async () => discover());
ipcMain.handle("server:local", async () => localSubnets().map((b) => "http://" + b + "1:" + PROBE_PORT));
ipcMain.handle("server:bundled", () => ({ bundled: !!bundledServerDir(), dir: bundledServerDir() || "", running: !!serverProc, localReady: localSubnets().length > 0 }));
ipcMain.handle("server:start", async () => {
  const ok = await startBundledServer();
  return { ok, base: LOCAL_BASE };
});
ipcMain.handle("boot:status", () => desktopBootStatus());
ipcMain.handle("boot:set", (_e, enabled) => setDesktopBoot(enabled));
ipcMain.handle("server:stop", () => { stopBundledServer(); return true; });
ipcMain.handle("app:ladder", async () => { loadLauncher(await pickServer()); return true; });
ipcMain.handle("app:workbench", async (_e, base) => { loadWorkbench(base || LOCAL_BASE); return true; });
ipcMain.handle("open:external", (_e, url) => shell.openExternal(url));

// ---- 菜单 ----
function buildMenu() {
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: "文件", submenu: [
      { label: "打开工作台", click: () => loadWorkbench(LOCAL_BASE) },
      { label: "启动页（发现服务 / 二维码）", click: async () => loadLauncher(await pickServer()) },
      { type: "separator" },
      { role: "reload" },
      { role: "toggleDevTools" },
      { type: "separator" },
      { role: "quit" }
    ] },
    { label: "视图", submenu: [{ role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { role: "togglefullscreen" }] },
    { label: "帮助", submenu: [{ label: "检查更新...", click: () => checkForUpdates().catch(e => dialog.showErrorBox("检查更新失败", e.message)) }, { label: "JS 离线自检", click: showOfflineDemo }, { type: "separator" }, { label: "TVBox-LAN 项目主页", click: () => shell.openExternal("https://github.com/liwei9745/tvbox-lan") }] }
  ]));
}

// ---- GUI 冒烟（CI）：--smoke-test ----
async function runSmokeTest(serverOk) {
  const result = { ok: false, serverOk: !!serverOk, url: "", title: "", textLen: 0, shotBytes: 0, error: "" };
  try {
    if (!serverOk) throw new Error("bundled server not ready");
    if (!win) throw new Error("window missing");
    const deadline = Date.now() + 60000;
    while (Date.now() < deadline) {
      try {
        result.url = win.webContents.getURL();
        result.textLen = await win.webContents.executeJavaScript("document.body ? document.body.innerText.length : 0");
        if (result.url.includes("/app") && result.textLen > 200) break;
      } catch {}
      await sleep(500);
    }
    if (!result.url.includes("/app") || result.textLen <= 200) throw new Error("workbench did not load: url=" + result.url + " textLen=" + result.textLen);
    result.title = await win.webContents.executeJavaScript("document.title");
    result.jsDemo = await checkOfflineDemo();
    const png = (await win.webContents.capturePage()).toPNG();
    result.shotBytes = png.length;
    if (SMOKE_SHOT) fs.writeFileSync(SMOKE_SHOT, png);
    result.ok = result.url.includes("/app") && result.textLen > 200 && result.shotBytes > 5000;
    if (!result.ok) result.error = "smoke assertion failed";
  } catch (e) {
    result.error = String((e && e.stack) || e);
  }
  if (SMOKE_RESULT) fs.writeFileSync(SMOKE_RESULT, JSON.stringify(result, null, 2));
  console.log("TVBOX_GUI_SMOKE " + JSON.stringify(result));
  stopBundledServer();
  await sleep(800);
  app.exit(result.ok ? 0 : 1);
}

// ---- 生命周期 ----
app.whenReady().then(async () => {
  buildMenu();
  try {
    const iconPath = path.join(__dirname, "assets", "icon.png");
    const icon = nativeImage.createFromPath(iconPath);
    tray = new Tray(icon.isEmpty() ? nativeImage.createEmpty() : icon);
    tray.setToolTip("TVBox-LAN 一体化服务端");
    const contextMenu = Menu.buildFromTemplate([
      { label: "打开工作台", click: () => { if (win) { win.show(); win.focus(); } else { createWindow(); loadWorkbench(LOCAL_BASE); } } },
      { label: "局域网发现/启动页", click: async () => { if (win) { win.show(); win.focus(); } else { createWindow(); } loadLauncher(await pickServer()); } },
      { type: "separator" },
      { label: "退出 TVBox-LAN", click: () => { isQuitting = true; app.quit(); } }
    ]);
    tray.setContextMenu(contextMenu);
    tray.on("click", () => {
      if (win) {
        if (win.isVisible()) {
          if (win.isMinimized()) win.restore();
          win.focus();
        } else {
          win.show();
          win.focus();
        }
      } else {
        createWindow();
        loadWorkbench(LOCAL_BASE);
      }
    });
  } catch (e) {
    console.error("Tray init failed:", e);
  }
  createWindow();
  const ok = await startBundledServer();
  const launchedByBoot = process.argv.includes("--hidden");
  if (launchedByBoot) {
    // Keep the server alive in the tray; the workbench can be loaded from tray.
    win.hide();
    if (ok) win.loadURL(LOCAL_BASE + "/app");
  } else if (ok) {
    loadWorkbench(LOCAL_BASE);
  } else {
    loadLauncher(await pickServer());
  }
  app.on("activate", () => { if (BrowserWindow.getAllWindows().length === 0) { createWindow(); loadWorkbench(LOCAL_BASE); } });
  if (IS_SMOKE) await runSmokeTest(ok);
});
app.on("window-all-closed", () => { if (process.platform !== "darwin") app.quit(); });
app.on("before-quit", () => { stopBundledServer(); });
process.on("exit", () => { stopBundledServer(); });
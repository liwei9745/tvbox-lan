// TVBox-LAN 桌面客户端主进程
// - 打开一个窗口，加载服务器地址（可在设置里改）
// - 首次启动用内置默认地址，自动探测局域网内的 TVBox-LAN 服务
const { app, BrowserWindow, ipcMain, shell, Menu } = require("electron");
const path = require("node:path");
const fs = require("node:fs");

const CONFIG_FILE = () => path.join(app.getPath("userData"), "tvbox-lan-desktop.json");
const DEFAULT_CANDIDATES = [
  "http://192.168.100.5:18090",
  "http://127.0.0.1:18090"
];

function loadConfig() {
  try {
    return JSON.parse(fs.readFileSync(CONFIG_FILE(), "utf8"));
  } catch {
    return {};
  }
}
function saveConfig(cfg) {
  fs.mkdirSync(path.dirname(CONFIG_FILE()), { recursive: true });
  fs.writeFileSync(CONFIG_FILE(), JSON.stringify(cfg, null, 2));
}

let win = null;

function createWindow(serverUrl) {
  win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    title: "TVBox-LAN",
    backgroundColor: "#0F172A",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });
  win.loadFile(path.join(__dirname, "renderer", "index.html"), { query: { url: serverUrl || "" } });
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
}

async function probe(base) {
  try {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 2500);
    const r = await fetch(base.replace(/\/+$/, "") + "/api/state", { signal: ctrl.signal });
    clearTimeout(t);
    return r.ok;
  } catch { return false; }
}

async function pickServer() {
  const cfg = loadConfig();
  if (cfg.server && await probe(cfg.server)) return cfg.server;
  for (const c of DEFAULT_CANDIDATES) {
    if (await probe(c)) { saveConfig({ ...cfg, server: c }); return c; }
  }
  return cfg.server || DEFAULT_CANDIDATES[0];
}

ipcMain.handle("cfg:get", () => loadConfig());
ipcMain.handle("cfg:set", (_e, patch) => { const c = { ...loadConfig(), ...patch }; saveConfig(c); return c; });
ipcMain.handle("server:probe", async (_e, url) => probe(url));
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

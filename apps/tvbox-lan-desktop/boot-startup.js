// Pure helpers for desktop login/autostart; no Electron dependency so tests can exercise them.
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

function linuxAutostartDir() {
  return path.join(process.env.XDG_CONFIG_HOME || path.join(os.homedir(), ".config"), "autostart");
}

function linuxAutostartPath() {
  return path.join(linuxAutostartDir(), "tvbox-lan.desktop");
}

function quoteDesktopArg(value) {
  const raw = String(value);
  if (/[\r\n\0]/.test(raw)) throw new Error("可执行文件路径包含换行或 NUL 字符");
  let escaped = "";
  for (const ch of raw) {
    const code = ch.charCodeAt(0);
    if (code === 37) escaped += "%%";
    else if ([34, 36, 92, 96].includes(code)) escaped += String.fromCharCode(92) + ch;
    else escaped += ch;
  }
  return String.fromCharCode(34) + escaped + String.fromCharCode(34);
}

function buildDesktopEntry(execPath) {
  const exec = [quoteDesktopArg(execPath), "--hidden"].join(" ");
  return [
    "[Desktop Entry]",
    "Type=Application",
    "Name=TVBox-LAN",
    "Comment=TVBox-LAN local media service",
    "Exec=" + exec,
    "Terminal=false",
    "Hidden=false",
    "X-GNOME-Autostart-enabled=true",
    ""
  ].join("\n");
}

function linuxAutostartEnabled(file = linuxAutostartPath()) {
  try { return fs.statSync(file).isFile(); } catch (_) { return false; }
}

function setLinuxAutostart(enabled, options = {}) {
  const file = options.file || linuxAutostartPath();
  if (!enabled) {
    try { fs.unlinkSync(file); } catch (e) { if (e.code !== "ENOENT") throw e; }
    return false;
  }
  const execPath = options.execPath || process.env.APPIMAGE || process.execPath;
  if (!execPath) throw new Error("无法确定 TVBox-LAN 可执行文件路径");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const temp = file + ".tmp";
  fs.writeFileSync(temp, buildDesktopEntry(execPath), { encoding: "utf8", mode: 0o644 });
  fs.renameSync(temp, file);
  return true;
}

module.exports = { linuxAutostartDir, linuxAutostartPath, linuxAutostartEnabled, setLinuxAutostart, buildDesktopEntry, quoteDesktopArg };

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("tvboxlan", {
  getConfig: () => ipcRenderer.invoke("cfg:get"),
  setConfig: (patch) => ipcRenderer.invoke("cfg:set", patch),
  probeServer: (url) => ipcRenderer.invoke("server:probe", url),
  discoverServers: () => ipcRenderer.invoke("server:discover"),
  localCandidates: () => ipcRenderer.invoke("server:local"),
  bootStatus: () => ipcRenderer.invoke("boot:status"),
  setBoot: (enabled) => ipcRenderer.invoke("boot:set", !!enabled),
  openExternal: (url) => ipcRenderer.invoke("open:external", url),
  bundledInfo: () => ipcRenderer.invoke("server:bundled"),
  startBundled: () => ipcRenderer.invoke("server:start"),
  stopBundled: () => ipcRenderer.invoke("server:stop"),
  openLauncher: () => ipcRenderer.invoke("app:ladder"),
  openWorkbench: (base) => ipcRenderer.invoke("app:workbench", base)
});
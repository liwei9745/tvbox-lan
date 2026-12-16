const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("tvboxlan", {
  getConfig: () => ipcRenderer.invoke("cfg:get"),
  setConfig: (patch) => ipcRenderer.invoke("cfg:set", patch),
  probeServer: (url) => ipcRenderer.invoke("server:probe", url),
  discoverServers: () => ipcRenderer.invoke("server:discover"),
  localCandidates: () => ipcRenderer.invoke("server:local"),
  openExternal: (url) => ipcRenderer.invoke("open:external", url)
});

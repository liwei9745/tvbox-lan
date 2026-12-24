/* Shared local FongMi/OK-family player-client binding + Android cold-wake helpers. */
import { api } from "./core.js";

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function playerClientHost(){ return (typeof window !== "undefined" && window.TVBoxHost) || null; }

export function clientLabel(c){ return String((c && (c.name || ("端口 " + c.port))) || "FongMi 客户端"); }

function packageForClient(client){
  if(!client) return "";
  if(client.packageName) return String(client.packageName);
  const h = playerClientHost();
  if(h && client.uid !== undefined && client.uid !== null && typeof h.playerClientPackageForUid === "function"){
    try{ return String(h.playerClientPackageForUid(Number(client.uid)) || ""); }catch(_){}
  }
  if(typeof h?.playerClientCandidates === "function"){
    try{
      const arr = JSON.parse(h.playerClientCandidates() || "[]") || [];
      const hit = arr.find(x => Number(x.uid) === Number(client.uid));
      if(hit) return String(hit.packageName || "");
    }catch(_){}
  }
  return "";
}

export async function bindPlayerClient(client, opts = {}){
  if(!client || !client.port) throw new Error("没有可绑定的客户端");
  const pkg = opts.packageName || packageForClient(client);
  const payload = { port: Number(client.port), uuid: client.uuid || "", autoWake: opts.autoWake !== false };
  if(pkg) payload.packageName = pkg;
  const r = await api("/api/player-clients/bind", payload);
  return r.saved;
}

export async function setPlayerClientAutoWake(enabled){
  const r = await api("/api/player-clients/autowake", { autoWake: !!enabled });
  return r.saved;
}

export async function forgetPlayerClient(){
  await api("/api/player-clients/unbind", {});
}

export async function scanPlayerClientState(){
  return api("/api/player-clients/scan", {});
}

function chooseClient(clients, saved){
  if(!clients || !clients.length) return null;
  if(saved && saved.uuid){ const hit = clients.find(c => c.uuid === saved.uuid); if(hit) return hit; }
  return clients.find(c => Number(c.type) === 0) || clients[0];
}

/* Scan localhost and return a live, persisted client. If none is up, use the Android
   WebView bridge to launch an installed FongMi/OK-family client and wait for its API. */
export async function ensurePlayerClient(opts = {}){
  const maxWaitMs = Math.max(1000, Number(opts.maxWaitMs) || 15000);
  const status = typeof opts.status === "function" ? opts.status : (() => {});
  let s = await scanPlayerClientState();
  let clients = s.clients || [];
  let saved = s.saved || null;
  let client = chooseClient(clients, saved);
  let woke = false;
  let wokePkg = "";
  if(!client){
    if(opts.wake === false) return { ok:false, clients, saved, error:"本机未发现 FongMi 系客户端 API" };
    const h = playerClientHost();
    if(!h) return { ok:false, clients, saved, error:"未发现本机 FongMi 客户端 API。请打开支持本地服务的 FongMi / OK影视后重试。" };
    let pkg = saved && saved.packageName ? String(saved.packageName) : "";
    if(!pkg && typeof h.playerClientCandidates === "function"){
      try{
        const arr = JSON.parse(h.playerClientCandidates() || "[]") || [];
        const hit = arr.find(x => /fongmi/i.test(x.packageName || "")) || arr[0];
        if(hit) pkg = String(hit.packageName || "");
      }catch(_){}
    }
    let launched = false;
    if(pkg) wokePkg = pkg;
    try{ if(pkg && typeof h.launchPlayerClientPackage === "function") launched = !!h.launchPlayerClientPackage(pkg); }catch(_){}
    if(!launched && saved && saved.uid !== undefined && saved.uid !== null && typeof h.launchPlayerClient === "function"){
      try{ launched = !!h.launchPlayerClient(Number(saved.uid)); }catch(_){}
    }
    if(!launched && typeof h.launchKnownPlayerClient === "function"){ try{ launched = !!h.launchKnownPlayerClient(); }catch(_){} }
    if(!launched) return { ok:false, clients, saved, error:"本机没有可自动唤醒的客户端。请先安装 FongMi / OK影视，或手动打开其本地 HTTP 服务。" };
    woke = true;
    status("已唤醒客户端" + (pkg ? "（" + pkg + "）" : "") + "，等待本地 API 上线…");
    const deadline = Date.now() + maxWaitMs;
    while(Date.now() < deadline){
      await sleep(600);
      try{
        const st = await scanPlayerClientState();
        clients = st.clients || []; saved = st.saved || saved;
        client = chooseClient(clients, saved);
        if(client) break;
      }catch(_){}
    }
    if(!client) return { ok:false, clients:[], saved, woke:true, error:"已尝试唤醒本机客户端，但 " + Math.round(maxWaitMs / 1000) + " 秒内未发现本地 API。请确认客户端已开启其本地 HTTP 服务后重试。" };
  }
  const pkg = packageForClient(client) || (saved && saved.uuid === client.uuid ? (saved.packageName || "") : "") || wokePkg;
  let fresh = saved;
  if(!saved || saved.uuid !== client.uuid || Number(saved.port) !== Number(client.port) || !saved.packageName){
    fresh = await bindPlayerClient(client, { packageName: pkg, autoWake: saved ? saved.autoWake !== false : true });
  }else if(saved.online === false){
    fresh = await bindPlayerClient(client, { packageName: pkg, autoWake: saved.autoWake !== false });
  }
  return { ok:true, client, clients, saved:fresh || saved, woke };
}

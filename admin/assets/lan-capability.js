import { api } from "./core.js";

// Only a deliberate grant/check reads the peer. Initial render reads local state.
export function mountLanCapability(box, status){
  const host = box.querySelector("#lanCapability");
  if(!host) return;
  if(!host.childElementCount && ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)){
    mountStatus(host);
    mountRequest(host);
  }
  if(status?.available && status.platform !== "android" && !host.querySelector("#lanCreate")) mountOffer(host);
}

function mountRequest(host){
  const panel = document.createElement("details");
  panel.style.marginTop = "12px";
  panel.innerHTML = `<summary>请求协助端离线自检</summary>
    <p class="hint">请协助端先生成一次性授权码。只发送授权码，不传源、播放地址或登录信息。HTTP 无加密，限可信局域网。</p>
    <form id="lanRequest">
      <label class="field"><span>协助端地址</span><input required type="url" maxlength="48" autocomplete="off" placeholder="http://192.168.1.10:18080"></label>
      <label class="field"><span>8 位授权码</span><input required type="password" inputmode="numeric" autocomplete="off" pattern="[0-9]{8}" maxlength="8"></label>
      <button type="submit" class="btn ghost">请求一次自检</button>
    </form><p class="hint" role="status"></p>`;
  host.appendChild(panel);
  const [address, pin] = panel.querySelectorAll("input");
  const button = panel.querySelector("button"), note = panel.querySelector("[role=status]");
  panel.ontoggle = () => { if(!panel.open) pin.value = ""; };
  panel.querySelector("form").onsubmit = async event => {
    event.preventDefault();
    const peer = address.value.trim();
    if(button.disabled || !confirm(`请确认协助端：${peer}。只运行一次内置离线样例，不检测真实源。`)) return;
    const code = pin.value; pin.value = "";
    button.disabled = address.disabled = pin.disabled = true;
    note.textContent = "等待协助端离线自检…";
    try{
      const r = await api("/api/browser/lan-capability", {action:"selftest", peer, code, confirm:true});
      if(r.scope !== "offline_selftest" || r.passed !== true || r.playbackVerified !== false) throw Error("未收到有效结果");
      note.textContent = `${r.peer} 报告离线样例通过。未验证真实源播放。`;
    }catch(e){ note.textContent = `未能确认自检：${e.message}。请核对地址，必要时重新生成授权码。`; }
    finally{ button.disabled = address.disabled = pin.disabled = false; }
  };
}

function mountOffer(host){
  const panel = document.createElement("details");
  panel.style.marginTop = "12px";
  panel.innerHTML = `<summary>允许其他设备请求一次自检</summary>
    <p class="hint">授权码 2 分钟有效，只交给可信设备。对方只能触发一次离线浏览器样例，不能指定网址或读取源。收起时尝试撤销；已启动的自检只丢弃结果。</p>
    <div class="row" style="flex-wrap:wrap;gap:8px"><button class="btn ghost" id="lanCreate" type="button">生成一次性授权码</button>
    <strong class="mono"></strong><button class="btn ghost" id="lanRevoke" type="button">撤销授权码</button></div>
    <p class="hint" role="status"></p>`;
  host.appendChild(panel);
  const [create, revoke] = panel.querySelectorAll("button");
  const display = panel.querySelector("strong"), note = panel.querySelector("[role=status]");
  let current = null;
  revoke.disabled = true;
  function clear(grant, message){
    if(current !== grant) return;
    clearTimeout(grant.expiry); clearTimeout(grant.poll);
    display.textContent = ""; note.textContent = message;
    create.disabled = false; revoke.disabled = true; current = null;
    window.removeEventListener("hashchange", leave);
    window.removeEventListener("pagehide", leave);
  }
  // Silent same-origin management. A pagehide revoke may outlive the document.
  async function control(action, grant){
    const response = await fetch("/api/browser/lan-offer", {
      method:"POST", mode:"same-origin", redirect:"error", keepalive:action === "revoke",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action, offerId:grant.id})
    });
    if(!response.ok) throw Error();
    return response.json();
  }
  async function cancel(grant){
    if(current !== grant || grant.cancelling) return;
    grant.left = true; display.textContent = "";
    clearTimeout(grant.poll);
    if(!grant.id) return; // Creation still pending. Its response will revoke this ID.
    grant.cancelling = true; revoke.disabled = true;
    note.textContent = "正在撤销本次授权…";
    try{
      const r = await control("revoke", grant);
      if(r.ok !== true || typeof r.revoked !== "boolean") throw Error();
      clear(grant, r.revoked ? "已撤销本次授权。" : "本次授权已失效，无需撤销。");
    }catch(_){
      if(current !== grant) return;
      grant.cancelling = false; revoke.disabled = false;
      note.textContent = "撤销未确认，请重试或等授权到期。";
    }
  }
  function leave(){ if(current) void cancel(current); }
  async function inspectOffer(grant){
    if(current !== grant || grant.left) return;
    if(!panel.isConnected || !panel.open) return cancel(grant);
    try{
      const r = await control("status", grant);
      if(current !== grant || grant.left) return;
      if(r.ok !== true) throw Error();
      if(r.state === "inactive") return clear(grant, "授权码已使用或失效。");
      if(r.state === "expired") return clear(grant, "授权码已到期。");
      if(r.state === "running"){
        display.textContent = "";
        note.textContent = "授权码已使用，离线自检进行中。撤销可丢弃尚未返回的结果。";
      }else if(r.state !== "pending") throw Error();
      grant.poll = setTimeout(() => inspectOffer(grant), 3000);
    }catch(_){
      if(current === grant && !grant.left) await cancel(grant);
    }
  }
  panel.ontoggle = () => { if(!panel.open) leave(); };
  revoke.onclick = () => { if(current && confirm("撤销本次离线自检授权？")) void cancel(current); };
  create.onclick = async () => {
    if(current || !confirm("允许持码设备在 2 分钟内请求一次离线自检？")) return;
    const grant = {started:Date.now()}; current = grant;
    create.disabled = revoke.disabled = true;
    window.addEventListener("hashchange", leave);
    window.addEventListener("pagehide", leave);
    note.textContent = "正在申请授权码…";
    try{
      const r = await api("/api/browser/lan-offer", {action:"create", confirm:true, scoped:true});
      if(r.ok !== true || typeof r.offerId !== "string" || !/^[0-9a-f]{32}$/.test(r.offerId))
        throw Error("无法确认授权标识，请更新协助端或等待授权到期。");
      grant.id = r.offerId;
      const remaining = r.ttl * 1000 - Math.max(0, Date.now() - grant.started);
      if(!Number.isInteger(r.ttl) || r.ttl < 1 || r.ttl > 120 || remaining <= 0 ||
        r.scope !== "offline_selftest" || typeof r.code !== "string" || !/^[0-9]{8}$/.test(r.code))
        return cancel(grant);
      grant.expiry = setTimeout(() => clear(grant, "授权码已到期。"), remaining);
      if(grant.left || !panel.isConnected || !panel.open) return cancel(grant);
      revoke.disabled = false;
      display.textContent = r.code; note.textContent = "两分钟内可使用一次，使用后立即失效。";
      grant.poll = setTimeout(() => inspectOffer(grant), 3000);
    }catch(e){ clear(grant, e.message); }
  };
}

function mountStatus(host){
  host.innerHTML = `<details style="margin-top:12px">
    <summary>局域网协同 · 只读能力检查</summary>
    <p class="hint">只向指定的 TVBox-LAN 查询探针状态。授权 10 分钟，可随时撤销。不传登录信息、源列表或播放地址，不委托检测。HTTP 仅建议在可信局域网中使用。</p>
    <form><label class="field"><span>协助端工作台地址</span>
      <input type="url" required autocomplete="off" placeholder="http://192.168.1.10:18080" maxlength="48"></label>
      <div class="row" style="gap:8px;flex-wrap:wrap;margin-top:8px">
        <button class="btn ghost" type="submit" disabled>授权并检查</button>
        <button class="btn ghost" type="button" hidden>撤销授权</button>
      </div>
    </form>
    <div class="hint" role="status" style="margin-top:8px"></div>
  </details>`;
  const input = host.querySelector("input"), [check, revoke] = host.querySelectorAll("button");
  const note = host.querySelector("[role=status]");
  let peer = "", seq = 0, expiry;
  function reflect(state){
    clearTimeout(expiry);
    peer = state.peer || "";
    input.value = peer;
    input.readOnly = !!peer || !!input.dataset.tvLocked;
    input.disabled = !!peer;
    revoke.hidden = !peer;
    check.textContent = peer ? "重新检查" : "授权并检查";
    if(peer) expiry = setTimeout(() => {
      if(!host.isConnected) return;
      reflect({}); note.textContent = "授权已到期。";
    }, state.ttl * 1000);
  }
  async function send(body){
    const id = ++seq;
    check.disabled = true;
    note.textContent = body.action === "status" ? "读取本机授权…" : body.action === "revoke" ? "正在撤销…" : "读取协助端状态…";
    try{
      const data = await api("/api/browser/lan-capability", body);
      if(!host.isConnected || id !== seq) return;
      reflect(data);
      const c = data.capability;
      if(!peer){ note.textContent = body.action === "revoke" ? "已撤销授权。" : "未授权。"; return; }
      const duration = `授权剩余约 ${Math.ceil(data.ttl / 60)} 分钟。`;
      if(!c){ note.textContent = duration + "点击重新检查读取最新状态。"; return; }
      const usage = c.active != null && c.maxConcurrent != null ? ` · 并发 ${c.active}/${c.maxConcurrent}` : "";
      note.textContent = (c.available && c.playwright ? "协助端报告探针就绪" : "协助端探针未就绪") + usage + "。" + duration + "尚未验证播放。";
    }catch(e){
      if(id === seq && host.isConnected) note.textContent = e.message;
    }finally{ if(id === seq && host.isConnected) check.disabled = false; }
  }
  host.querySelector("form").onsubmit = event => {
    event.preventDefault();
    if(check.disabled) return;
    if(peer) return void send({action:"check", peer});
    const endpoint = input.value.trim();
    if(confirm(`仅授权查询 ${endpoint} 的探针状态，10 分钟后到期。继续吗？`))
      void send({action:"grant", peer:endpoint, confirm:true});
  };
  revoke.onclick = () => { void send({action:"revoke"}); };
  host.querySelector("details").addEventListener("toggle", e => {
    if(e.target.open) void send({action:"status"});
  });
  window.addEventListener("hashchange", () => clearTimeout(expiry), {once:true});
}

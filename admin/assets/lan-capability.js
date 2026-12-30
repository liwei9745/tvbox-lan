import { api } from "./core.js";

// Only a deliberate grant/check reads the peer. Initial render reads local state.
export function mountLanCapability(box){
  if(!["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) return;
  const host = box.querySelector("#lanCapability");
  if(!host) return;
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
    input.readOnly = !!peer;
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
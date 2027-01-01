/* ============ pages/devices.js：仅本机 SSH / ADB 设备连接测试 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";
import { ensurePlayerClient, bindPlayerClient, forgetPlayerClient, setPlayerClientAutoWake, scanPlayerClientState, clientLabel, playerSummary } from "../player-clients.js?v=20270101c";

/* P2-02：错误消息已经带终止标点时不再追加「。」，缺标点时只补一个，原因本身不改写。 */
const SENTENCE_END = /[。.！!？?；;]$/;
const DANGLING_END = /[，,、：:]+$/;
export function endSentence(message){
  const text = String(message == null ? "" : message).trim();
  if(!text) return "";
  if(SENTENCE_END.test(text)) return text;
  return text.replace(DANGLING_END, "") + "。";
}

function stamp(ts){ try{ return new Date(Number(ts || 0) * 1000).toLocaleString(); }catch(_){ return ""; } }

export default async function devicesPage(root){
  root.innerHTML = '<div id="adbPanel"></div><div class="settings-grid"><div id="devList"></div><div id="devForm"></div></div><div id="playerClients" style="margin-top:16px"></div>';
  const panel = root.querySelector("#adbPanel");
  let adb = null;
  const local = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
  let profiles = [];
  let editing = null;
  let allowed = false;
  let pendingDelete = null;

  function renderList(){
    const rows = profiles.map(p => {
      const last = p.lastTest;
      const mismatch = !!(last && last.hostKeyMismatch);
      const details = (last && last.details) || {};
      const pending = pendingDelete === p.id;
      const addr = esc(p.host) + ":" + esc(p.port||"");
      const mismatchBlock = mismatch ? (
        '<div style="margin-top:8px;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--surface-2)">' +
          '<div><b>需要你确认主机密钥</b></div>' +
          '<div class="hint">先在 Windows 本机核对下面两行。若这台 IP 确实是你自己的设备，例如刚重装过系统，再点确认；不确定请点取消或不要操作。</div>' +
          '<div class="hint mono" style="word-break:break-all;margin-top:4px">当前设备指纹（SHA256）：' + esc(details.hostKeySha256 || "未取得") + '</div>' +
          '<div class="hint mono" style="word-break:break-all">Windows 旧记录：' + esc(details.expectedHostKeySha256 || "无") + '</div>' +
          '<div class="hint">确认后会保存当前设备的主机密钥，并只用它验证后续连接。</div>' +
        '</div>'
      ) : '';
      const deleteBlock = pending ? (
        '<div style="margin-top:8px;padding:10px;border:1px solid var(--line);border-radius:8px">' +
          '<div><b>确认删除「' + esc(p.name || p.host) + '」？</b></div>' +
          '<div class="hint">会删除此连接及本机保存的密码、口令、私钥配置，不能撤销。</div>' +
          '<div class="row" style="gap:6px;margin-top:6px"><button class="btn primary sm" data-dev-del-yes="' + esc(p.id) + '" type="button">确认删除</button><button class="btn ghost sm" data-dev-del-no="' + esc(p.id) + '" type="button">取消</button></div>' +
        '</div>'
      ) : '';
      return '<div class="card flat" style="margin-top:10px">' +
        '<div class="row" style="gap:6px;flex-wrap:wrap">' + tag(p.kind === "adb" ? "Android ADB" : "Linux SSH") + '<b>' + esc(p.name || p.host) + '</b></div>' +
        '<div class="hint mono" style="margin-top:4px;word-break:break-all">' + addr + (p.username ? " · " + esc(p.username) : "") +
          (p.hasPassword ? " · 已保存密码" : "") + (p.hasPairCode ? " · 已保存配对码" : "") + '</div>' +
        '<div class="hint" style="margin-top:6px">' + (last ? tag(last.ok ? "通过" : "失败", last.ok ? "ok" : "bad") + " " + esc(last.message || "") + " · " + esc(stamp(last.ts)) : "尚未测试") + '</div>' +
        mismatchBlock +
        '<div class="row" style="gap:6px;flex-wrap:wrap;margin-top:8px">' +
          (mismatch ? '<button class="btn ghost sm" data-dev-trust="' + esc(p.id) + '" type="button">我已确认指纹，更新主机密钥并重试</button>' : '') +
          '<button class="btn ghost sm" data-dev-test="' + esc(p.id) + '" type="button">测试这条连接' + (p.kind === "adb" ? "并预览" : "") + '</button>' +
          '<button class="btn ghost sm" data-dev-edit="' + esc(p.id) + '" type="button">编辑</button>' +
          '<button class="btn ghost sm" data-dev-del="' + esc(p.id) + '" type="button">' + (pending ? "取消删除" : "删除") + '</button>' +
        '</div>' +
        deleteBlock +
        '</div>';
    }).join("");
    $("#devList").innerHTML = card("设备连接测试（仅本机）" + (profiles.length ? " · 已保存 " + profiles.length + " 条" : ""),
      '<div class="hint" style="line-height:1.6">只在运行管理台的 电脑上打开：<code>' + esc(location.origin + "/app#/devices") + '</code>。已保存的连接逐条显示，每条都有独立“测试这条连接”按钮；凭据保存在本机 <code>.private</code>，不进备份、不进 Git、不在页面回显；ADB 测试成功后会显示设备画面。安装或更新应用需要单独确认。</div>' +
      (rows || empty("还没有保存的连接", "已授权的 USB 或网络 ADB 设备可直接在上方预览，无需重复添加。")));
    root.querySelectorAll("[data-dev-test]").forEach(b => b.addEventListener("click", async () => {
      const old = b.textContent; b.disabled = true; b.textContent = "测试中…";
      const profile = profiles.find(p => p.id === b.dataset.devTest);
      const showTarget = profile?.kind === "adb" && adb?.beginTest();
      try{
        const r = await api("/api/device-connections/test", {id:b.dataset.devTest});
        if(!panel.isConnected) return;
        toast(r.ok ? "连接测试通过" : endSentence("连接测试失败：" + (r.message || "")), !r.ok);
        if(r.ok && showTarget) showTarget(r.details?.target);
        await load();
      }
      catch(e){ toast(e.message, true); b.disabled = false; b.textContent = old; }
    }));
    root.querySelectorAll("[data-dev-trust]").forEach(b => b.addEventListener("click", async () => {
      const p = profiles.find(x => x.id === b.dataset.devTrust); if(!p) return;
      const old = b.textContent; b.disabled = true; b.textContent = "正在更新并重试…";
      try{ const r = await api("/api/device-connections/test", {id:p.id, trustHostKey:true}); toast(r.ok ? "主机密钥已更新，连接测试通过" : endSentence("连接测试失败：" + (r.message || "")), !r.ok); await load(); }
      catch(e){ toast(e.message, true); b.disabled = false; b.textContent = old; }
    }));
    root.querySelectorAll("[data-dev-edit]").forEach(b => b.addEventListener("click", () => {
      const p = profiles.find(x => x.id === b.dataset.devEdit) || null; editing = p ? p.id : null; renderForm(p);
    }));
    root.querySelectorAll("[data-dev-del]").forEach(b => b.addEventListener("click", () => {
      pendingDelete = pendingDelete === b.dataset.devDel ? null : b.dataset.devDel; renderList();
    }));
    root.querySelectorAll("[data-dev-del-no]").forEach(b => b.addEventListener("click", () => { pendingDelete = null; renderList(); }));
    root.querySelectorAll("[data-dev-del-yes]").forEach(b => b.addEventListener("click", async () => {
      const id = b.dataset.devDelYes; const p = profiles.find(x => x.id === id); if(!p) return;
      b.disabled = true; b.textContent = "正在删除…";
      try{ await api("/api/device-connections/delete", {id:p.id}); if(editing === p.id){ editing = null; renderForm(null); } pendingDelete = null; await load(); }
      catch(e){ toast(e.message, true); b.disabled = false; b.textContent = "确认删除"; }
    }));
  }

  function syncKind(){
    const isAdb = $("#devKind").value === "adb";
    $("#devAdbFields").style.display = isAdb ? "" : "none";
    $("#devSshFields").style.display = isAdb ? "none" : "";
    $("#devPort").placeholder = isAdb ? "5555" : "22";
  }

  function bindRevealButtons(){
    root.querySelectorAll("[data-reveal]").forEach(btn => btn.addEventListener("click", () => {
      const inp = document.getElementById(btn.dataset.reveal); if(!inp) return;
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      btn.textContent = show ? "隐藏" : "显示";
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      btn.setAttribute("aria-label", (show ? "隐藏" : "显示") + "输入内容");
    }));
  }

  function renderForm(p){
    editing = p ? p.id : null;
    let pickedKey = null;
    $("#devForm").innerHTML = card(p ? "编辑设备连接" : "添加设备连接",
      '<label class="field"><span>连接类型</span><select id="devKind"><option value="adb">Android ADB（手机 / TV）</option><option value="ssh">Linux SSH（飞牛OS / iStoreOS / VPS）</option></select></label>' +
      '<label class="field"><span>名称</span><input id="devName" maxlength="60" autocomplete="off" placeholder="例如：Android 15 手机"></label>' +
      '<label class="field"><span>主机地址（只填 IP 或域名）</span><input id="devHost" autocomplete="off" placeholder="192.168.1.50"></label>' +
      '<label class="field"><span>端口</span><input id="devPort" type="number" min="1" max="65535" placeholder="5555"></label>' +
      '<div id="devAdbFields"><div class="hint">ADB 无线调试：填上方连接端口。首次配对再填配对端口与配对码，成功后配对码会自动清除。</div>' +
        '<label class="field"><span>配对端口（仅首次配对）</span><input id="devPairPort" type="number" min="1" max="65535" placeholder="例如 37123"></label>' +
        '<div class="field"><span>配对码（仅首次配对）</span><div class="row" style="gap:6px"><input id="devPairCode" style="flex:1" type="password" inputmode="numeric" autocomplete="off" placeholder="6 位数字"><button class="btn ghost sm" type="button" data-reveal="devPairCode" aria-pressed="false">显示</button></div></div></div>' +
      '<div id="devSshFields"><label class="field"><span>SSH 用户名</span><input id="devUser" autocomplete="off" placeholder="root"></label>' +
        '<div class="field"><span>SSH 密码（任选一种认证）</span><div class="row" style="gap:6px"><input id="devPassword" style="flex:1" type="password" autocomplete="off" placeholder="保存后不会回显，留空保持不变"><button class="btn ghost sm" type="button" data-reveal="devPassword" aria-pressed="false">显示</button></div></div>' +
        '<div class="field"><span>选择或填写私钥（任选一种认证）</span><div class="row" style="gap:6px"><input id="devKeyPath" style="flex:1" autocomplete="off" placeholder="手动填私钥路径，或点右侧按钮选择"><button class="btn ghost sm" id="devPickKey" type="button">选择本机密钥文件</button><input id="devKeyFile" type="file" style="display:none"></div><div id="devKeyPicked" class="hint">可选 OpenSSH 私钥（如 id_rsa、id_ed25519）；保存时复制到本机 .private/keys，页面不回显密钥内容；不支持 PuTTY .ppk。</div></div>' +
        '<div class="field"><span>私钥口令（没有可留空）</span><div class="row" style="gap:6px"><input id="devPassphrase" style="flex:1" type="password" autocomplete="off"><button class="btn ghost sm" type="button" data-reveal="devPassphrase" aria-pressed="false">显示</button></div></div></div>' +
      '<label id="devClearWrap" class="row hint" style="margin-top:8px;gap:6px"><input id="devClearSecrets" type="checkbox">清除这个连接已保存的密码、配对码和私钥设置</label>' +
      '<div class="hint" style="margin-top:8px">SSH 测试会运行固定只读命令：uname、系统名称、docker/compose --version。首次连接会自动信任主机密钥，请确认你填的是自己的设备。</div>' +
      '<div class="row" style="margin-top:10px"><button class="btn primary sm" id="devSave" type="button">保存连接</button><button class="btn ghost sm" id="devReset" type="button">' + (p ? "取消编辑" : "清空") + '</button></div>' +
      '<div id="devFormMsg" class="hint" role="status" style="margin-top:8px"></div>');
    $("#devKind").value = p ? p.kind : "adb";
    $("#devName").value = p ? (p.name || "") : "";
    $("#devHost").value = p ? (p.host || "") : "";
    $("#devPort").value = p ? (p.port || "") : "";
    if(p){
      $("#devUser").value = p.username || ""; $("#devKeyPath").value = p.keyPath || "";
      $("#devPairPort").value = p.pairPort || ""; $("#devPairCode").value = "";
      $("#devPassword").placeholder = p.hasPassword ? "已保存（留空保持，填入可替换）" : "保存后不会回显";
      $("#devPassphrase").placeholder = p.hasPassphrase ? "已保存（留空保持）" : "";
      $("#devPairCode").placeholder = p.hasPairCode ? "已保存（留空保持）" : "首次配对码，例如 123456";
      $("#devClearWrap").style.display = (p.hasPassword || p.hasPassphrase || p.hasPairCode || p.keyPath) ? "" : "none";
    }
    if(!p) $("#devClearWrap").style.display = "none";
    if(p && p.keyPath) $("#devKeyPicked").textContent = "已有私钥路径：" + p.keyPath + "；重新选择文件会在保存时替换。";
    syncKind();
    bindRevealButtons();
    $("#devKind").addEventListener("change", syncKind);
    $("#devReset").addEventListener("click", () => renderForm(null));
    const keyFile = $("#devKeyFile");
    $("#devPickKey").addEventListener("click", () => keyFile.click());
    keyFile.addEventListener("change", async () => {
      pickedKey = null;
      const f = keyFile.files && keyFile.files[0];
      if(!f){ $("#devKeyPicked").textContent = "未选择文件"; return; }
      if(f.size > 65536){ toast("密钥文件过大（最大 64 KB）", true); keyFile.value = ""; return; }
      try{ pickedKey = await f.text(); $("#devKeyPath").value = ""; $("#devKeyPicked").textContent = "已选择文件：" + f.name + "（保存时导入本机 .private/keys）"; }
      catch(e){ toast(endSentence("读取密钥文件失败：" + e.message), true); keyFile.value = ""; }
    });
    $("#devSave").addEventListener("click", async () => {
      const kind = $("#devKind").value;
      const payload = {kind, name:$("#devName").value.trim(), host:$("#devHost").value.trim(), port:$("#devPort").value.trim()};
      if(editing) payload.id = editing;
      if(kind === "adb"){ payload.pairPort = $("#devPairPort").value.trim(); payload.pairCode = $("#devPairCode").value.trim(); }
      else { payload.username = $("#devUser").value.trim(); payload.password = $("#devPassword").value; payload.keyPath = $("#devKeyPath").value.trim(); payload.passphrase = $("#devPassphrase").value; }
      if($("#devClearSecrets").checked) payload.clearSecrets = true;
      if(pickedKey) payload.keyData = pickedKey;
      try{ await api("/api/device-connections/save", payload); await load(); renderForm(null); toast("设备连接已保存，可继续添加下一条"); }
      catch(e){ $("#devFormMsg").textContent = endSentence(e.message); toast(endSentence(e.message), true); }
    });
  }

  async function load(){
    if(!panel.isConnected) return;
    try{
      if(!local) throw new Error("设备连接页只允许在本机访问");
      const r = await api("/api/device-connections");
      if(!panel.isConnected) return;
      if(!r.ok) throw new Error(r.error || "无法读取设备连接");
      profiles = r.profiles || []; allowed = true; renderList();
    }
    catch(e){
      if(!panel.isConnected) return;
      adb?.dispose(); adb = null; panel.textContent = "";
      allowed = false;
      $("#devList").innerHTML = card("设备连接测试（仅本机）", '<div class="hint" role="alert">' + esc(endSentence(e.message)) + '</div><div class="hint">请在本机打开 <code>' + esc("http://127.0.0.1" + (location.port ? ":" + location.port : "") + "/#/devices") + '</code>。</div>'); $("#devForm").innerHTML = "";
    }
  }

  const pcPanel = root.querySelector("#playerClients");
  const active = () => pcPanel.isConnected && /^#\/?devices(?:\?|$)/.test(location.hash);
  let pcClients = [];
  let pcSaved = null;
  let pcBusy = false;

  function pcMsg(text){ if(!active()) return; const m = $("#pcScanMsg"); if(m) m.textContent = playerSummary(text); }

  function pcRenderList(){
    const box = $("#pcListBox"); if(!box) return;
    if(!pcClients.length){ box.innerHTML = ""; return; }
    box.innerHTML = '<div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap">' + pcClients.map(c => {
      const bound = !!(pcSaved && pcSaved.uuid === c.uuid);
      return '<div class="card flat" style="flex:1;min-width:220px;margin:0">' + tag(bound ? "已绑定" : "FongMi API", bound ? "ok" : "") +
        ' <b>' + esc(clientLabel(c)) + '</b>' +
        '<div class="hint mono">端口 ' + esc(c.port) + ' · ' + esc(c.modeName || "") + '</div>' +
        (bound ? '<div class="hint">当前连接，已保存</div>' : '<button class="btn primary sm" type="button" data-pc-bind="' + esc(c.port) + '">连接这个客户端</button>') +
        '</div>';
    }).join('') + '</div>';
  }

  function pcShowSaved(){
    const box = $("#pcResult"); if(!box) return;
    box.innerHTML = pcSaved
      ? tag(pcSaved.online ? "已连接" : "已保存", pcSaved.online ? "ok" : "") + ' ' + esc(clientLabel(pcSaved)) +
        '<div class="hint">端口 ' + esc(pcSaved.port) + (pcSaved.packageName ? ' · ' + esc(pcSaved.packageName) : "") +
        ' · 下次打开自动' + (pcSaved.autoWake === false ? "唤醒已关闭" : "唤醒") + '</div>' +
        '<a class="btn primary" id="pcStage" style="margin-top:8px;min-height:max(44px,var(--tap-min))" href="#/stage?tv=1">去检测中心开始真机实测</a>'
      : "";
  }

  function pcApplySaved(saved){
    if(saved) pcSaved = saved;
    const cb = $("#pcAutoWake"); if(cb && pcSaved) cb.checked = pcSaved.autoWake !== false;
  }

  function renderPlayerClients(){
    $("#playerClients").innerHTML = card("本机播放器客户端自动连接",
      '<div class="hint" style="line-height:1.6">不需要 SSH / ADB。扫描本机回环 <code>127.0.0.1 / [::1]</code> 的 9978–9998 端口，识别 FongMi / OK影视系客户端本地 HTTP API。没发现时会在 Android 客户端内自动枚举已安装的 FongMi / OK系客户端并尝试唤醒，等本地 API 上线后自动绑定并保存；下次打开此页或开始真机实测会自动唤醒（客户端退出需你手动关闭）。<b>播放验证已全部移到检测中心：勾选「真机实测」会按每个源自动传入最终播放 URL，这里不再手填 URL。</b><br>注：影视仓/TVBox 的本地 Web 控制页只有 <code>/action</code>、没有 <code>/device</code>、<code>/media</code>，不能读回播放判定，不会列入。</div>' +
      '<div class="row" style="gap:6px;margin-top:8px"><button class="btn ghost sm" id="pcScan" type="button">扫描并唤醒本机客户端</button><button class="btn ghost sm" id="pcForget" type="button" style="display:none">解除绑定</button><span class="hint" id="pcScanMsg">正在检查已保存连接…</span></div>' +
      '<label class="row hint" style="gap:6px;margin-top:8px"><input type="checkbox" id="pcAutoWake" checked>下次打开自动唤醒已绑定的客户端</label>' +
      '<div id="pcListBox"></div><div id="pcResult" class="hint" role="status" style="margin-top:8px"></div>');
    $("#pcScan").addEventListener("click", () => scanPlayerClients(true));
    $("#pcListBox").addEventListener("click", e => { const b = e.target.closest("[data-pc-bind]"); if(b) bindFromButton(b); });
    $("#pcAutoWake").addEventListener("change", async () => {
      try{ pcSaved = await setPlayerClientAutoWake($("#pcAutoWake").checked); if(!active()) return; pcShowSaved(); toast(pcSaved.autoWake === false ? "已关闭自动唤醒" : "已开启自动唤醒"); }
      catch(e){ if(!active()) return; $("#pcAutoWake").checked = !$("#pcAutoWake").checked; toast(playerSummary(e.message), true); }
    });
    let pcForgetArmed = false;
    $("#pcForget").addEventListener("click", async () => {
      const fb = $("#pcForget");
      if(!pcForgetArmed){
        pcForgetArmed = true; fb.textContent = "再点一次确认解除";
        setTimeout(() => { if(fb.isConnected && pcForgetArmed){ pcForgetArmed = false; fb.textContent = "解除绑定"; } }, 4000);
        return;
      }
      pcForgetArmed = false; fb.textContent = "解除绑定";
      try{ await forgetPlayerClient(); if(!active()) return; pcSaved = null; pcClients = []; $("#pcListBox").innerHTML = ""; $("#pcResult").textContent = ""; $("#pcForget").style.display = "none"; pcMsg("已解除绑定"); toast("已解除客户端绑定"); }
      catch(e){ if(active()) toast(playerSummary(e.message), true); }
    });
    void resumePlayerClients();
  }

  async function resumePlayerClients(){
    try{
      const st = await scanPlayerClientState();
      if(!active()) return;
      pcClients = st.clients || []; pcSaved = st.saved || null;
      pcApplySaved(pcSaved);
      if(pcSaved){ $("#pcForget").style.display = ""; }
      pcRenderList(); pcShowSaved();
      if(pcSaved && pcSaved.autoWake !== false){
        await scanPlayerClients(false);
      }else if(pcSaved){ pcMsg("已保存客户端连接；自动唤醒已关闭，点扫描可手动连接"); }
      else pcMsg("尚未绑定。请扫描并绑定本机 OK影视 / FongMi 后再去真机实测");
    }catch(e){ pcMsg(endSentence("读取本机客户端状态失败：" + e.message)); }
  }

  async function scanPlayerClients(manual){
    if(pcBusy || !active()) return;
    pcBusy = true;
    const btn = $("#pcScan"); if(btn) btn.disabled = true;
    try{
      pcMsg(manual ? "正在扫描本机回环 9978–9998，必要时自动唤醒客户端…" : "正在自动恢复已保存的本机客户端…");
      const r = await ensurePlayerClient({ wake:true, status:pcMsg, active });
      if(!active()) return;
      pcClients = r.clients || []; if(r.saved) pcSaved = r.saved; else if(!r.ok) pcSaved = r.saved || pcSaved;
      pcApplySaved(pcSaved); pcRenderList(); pcShowSaved();
      if(r.ok){
        pcMsg(r.woke ? "已自动唤醒并连接：" + clientLabel(r.client) : "已连接：" + clientLabel(r.client));
        if(r.saved){ $("#pcForget").style.display = ""; }
        if(r.saved) toast(r.woke ? "客户端已自动唤醒并绑定" : "本机客户端已绑定");
      }else{
        pcMsg(r.error || "未发现 FongMi 系本机客户端 API");
        if(!r.woke) toast(playerSummary(r.error) || "未发现本机客户端", true);
      }
    }catch(e){ if(!active()) return; pcMsg(endSentence("扫描/唤醒失败：" + e.message)); toast(playerSummary(e.message), true); }
    finally{ pcBusy = false; if(btn) btn.disabled = false; }
  }

  async function bindFromButton(btn){
    if(!active()) return;
    const c = pcClients.find(x => String(x.port) === String(btn.dataset.pcBind)); if(!c) return;
    btn.disabled = true;
    try{
      pcSaved = await bindPlayerClient(c, {autoWake:$("#pcAutoWake").checked !== false});
      if(!active()) return;
      pcRenderList(); pcShowSaved(); $("#pcForget").style.display = "";
      toast("已连接并绑定：" + clientLabel(c));
    }catch(e){ if(!active()) return; btn.disabled = false; toast(playerSummary(e.message), true); }
  }

  // P2-02：Android/TV 运行端不显示桌面 URL / ADB 安装报错，也不发起桌面专属 ADB 枚举；保留本机播放器客户端绑定。
  let runtimeKind = "";
  try{
    const rt = await api("/api/runtime");
    runtimeKind = rt && typeof rt.kind === "string" ? rt.kind : "";
  }catch(_){ /* 运行端信息不可读时沿用桌面行为，保留原有错误提示 */ }
  if(runtimeKind === "android"){
    if(!panel.isConnected) return;
    $("#pageSub").textContent = "绑定本机 OK影视 / FongMi，无需 ADB";
    renderAndroidNotice();
    renderPlayerClients();
    return;
  }
  await load();
  if(!panel.isConnected) return;
  if(allowed) renderForm(null);
  renderPlayerClients();
  if(!allowed) return;
  try{
    const { mountAdbPanel } = await import("./adb-panel.js");
    if(panel.isConnected && allowed) adb = mountAdbPanel(panel);
  }catch(e){ if(panel.isConnected) toast(endSentence("无法加载 ADB 预览：" + e.message), true); }
}

function renderAndroidNotice(){
  const box = $("#devList");
  if(!box) return;
  box.innerHTML = card("设备连接与安装",
    '<div class="hint" style="line-height:1.6" id="androidDeviceNotice"><b>本机播放器真机实测</b>：App 不内置点播播放器，真实播放需安装 OK影视 / FongMi 并开启本地 HTTP API，无需 ADB 或 SSH。<br><b>桌面 ADB 控制</b>：设备连接测试、ADB 画面预览与应用安装/更新需在桌面管理台（电脑）上操作，Android/TV 本机工作台不提供这些功能。下方“本机播放器客户端自动连接”仍可扫描、唤醒并绑定本机客户端。</div>');
  const form = $("#devForm");
  if(form) form.style.display = "none";
}

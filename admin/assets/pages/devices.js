/* ============ pages/devices.js：仅本机 SSH / ADB 设备连接测试 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

function stamp(ts){ try{ return new Date(Number(ts || 0) * 1000).toLocaleString(); }catch(_){ return ""; } }

export default async function devicesPage(root){
  root.innerHTML = '<div class="settings-grid"><div id="devList"></div><div id="devForm"></div></div><div id="playerClients" style="margin-top:16px"></div>';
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
          '<button class="btn ghost sm" data-dev-test="' + esc(p.id) + '" type="button">测试这条连接</button>' +
          '<button class="btn ghost sm" data-dev-edit="' + esc(p.id) + '" type="button">编辑</button>' +
          '<button class="btn ghost sm" data-dev-del="' + esc(p.id) + '" type="button">' + (pending ? "取消删除" : "删除") + '</button>' +
        '</div>' +
        deleteBlock +
        '</div>';
    }).join("");
    $("#devList").innerHTML = card("设备连接测试（仅本机）" + (profiles.length ? " · 已保存 " + profiles.length + " 条" : ""),
      '<div class="hint" style="line-height:1.6">只在运行管理台的 Windows 本机打开：<code>' + esc(location.origin + "/#/devices") + '</code>。已保存的连接逐条显示，每条都有独立“测试这条连接”按钮；凭据保存在本机 <code>.private</code>，不进备份、不进 Git、不在页面回显；测试仅运行固定只读诊断命令。</div>' +
      (rows || empty("还没有连接", "在下方表单中添加第一条，保存后会出现在这里")));
    root.querySelectorAll("[data-dev-test]").forEach(b => b.addEventListener("click", async () => {
      const old = b.textContent; b.disabled = true; b.textContent = "测试中…";
      try{ const r = await api("/api/device-connections/test", {id:b.dataset.devTest}); toast(r.ok ? "连接测试通过" : ("连接测试失败：" + (r.message || "")), !r.ok); await load(); }
      catch(e){ toast(e.message, true); b.disabled = false; b.textContent = old; }
    }));
    root.querySelectorAll("[data-dev-trust]").forEach(b => b.addEventListener("click", async () => {
      const p = profiles.find(x => x.id === b.dataset.devTrust); if(!p) return;
      const old = b.textContent; b.disabled = true; b.textContent = "正在更新并重试…";
      try{ const r = await api("/api/device-connections/test", {id:p.id, trustHostKey:true}); toast(r.ok ? "主机密钥已更新，连接测试通过" : ("连接测试失败：" + (r.message || "")), !r.ok); await load(); }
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
      catch(e){ toast("读取密钥文件失败：" + e.message, true); keyFile.value = ""; }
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
      catch(e){ $("#devFormMsg").textContent = e.message; toast(e.message, true); }
    });
  }

  async function load(){
    try{ const r = await api("/api/device-connections"); profiles = r.profiles || []; allowed = true; renderList(); }
    catch(e){ allowed = false; $("#devList").innerHTML = card("设备连接测试（仅本机）", '<div class="hint" role="alert">' + esc(e.message) + '</div><div class="hint">请在本机打开 <code>' + esc(location.origin + "/#/devices") + '</code>。</div>'); $("#devForm").innerHTML = ""; }
  }

  function renderPlayerClients(){
    $("#playerClients").innerHTML = card("本机播放器客户端验证（可选）",
      '<div class="hint" style="line-height:1.6">不需要 SSH / ADB。仅访问本机回环 <code>127.0.0.1 / [::1]</code> 的 9978–9998 端口，扫描 FongMi / OK影视系客户端公开的本地 HTTP API；只有 <code>/device</code> 返回合法 JSON 才识别。<b>完整源解析仍用检测中心，这里只复测最终播放 URL 能否真正开始播放。</b>测试时会自动把客户端切到前台并推送，结束自动返回本页。<br>注：影视仓/TVBox 的本地 Web 控制页（如 9980）只有 <code>/action</code>，没有 <code>/device</code>、<code>/media</code>，只能触发不能读回判定，所以不会列入此处。</div>' +
      '<div class="row" style="gap:6px;margin-top:8px"><button class="btn ghost sm" id="pcScan" type="button">扫描本机客户端</button><span class="hint" id="pcScanMsg">尚未扫描</span></div>' +
      '<div id="pcListBox"></div>' +
      '<div class="field" style="margin-top:10px"><span>最终播放 URL（来自检测中心，仅 http/https）</span><input id="pcUrl" autocomplete="off" placeholder="https://example.com/video.m3u8"></div>' +
      '<label class="row hint" style="gap:6px"><input type="checkbox" id="pcAllowInterrupt">客户端正在播放时允许中断当前播放</label>' +
      '<div id="pcResult" class="hint" role="status" style="margin-top:8px"></div>');
    $("#pcScan").addEventListener("click", scanPlayerClients);
    $("#pcListBox").addEventListener("click", e => { const b=e.target.closest("[data-pc-test]"); if(b) testPlayerClient(b); });
  }
  async function scanPlayerClients(){
    const msg=$("#pcScanMsg"); msg.textContent="正在扫描本机回环 127.0.0.1 / [::1] 的 9978–9998…";
    try{
      const r=await api("/api/player-clients/scan", {});
      const clients=r.clients||[];
      if(!clients.length){
        $("#pcListBox").innerHTML='<div class="hint" style="margin-top:8px">未发现 FongMi 系本机客户端 API。请在运行客户端的同一台设备上使用此页（例如 TV 上的导入源界面），并确认已安装、打开支持本地服务的 FongMi / OK影视版本。</div>';
        msg.textContent="未发现"; return;
      }
      msg.textContent="发现 "+clients.length+" 个客户端";
      $("#pcListBox").innerHTML='<div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap">' + clients.map(c => { const uidAttr=(c.uid===undefined||c.uid===null)?'':' data-pc-uid="'+esc(String(c.uid))+'"'; return '<div class="card flat" style="flex:1;min-width:220px;margin:0">' + tag("FongMi API") + ' <b>' + esc(c.name || ("端口 "+c.port)) + '</b>' + '<div class="hint mono">端口 '+esc(c.port)+' · '+esc(c.modeName)+'</div><button class="btn primary sm" type="button" data-pc-test="'+esc(c.port)+'"'+uidAttr+'>用这个客户端测试播放</button></div>'; }).join("") + '</div>';
    }catch(e){ msg.textContent="扫描失败："+e.message; toast(e.message,true); }
  }
  async function testPlayerClient(btn){
    const url=$("#pcUrl").value.trim(); if(!url) return toast("先填最终播放 URL", true);
    const port=Number(btn.dataset.pcTest); const allow=$("#pcAllowInterrupt").checked;
    const uid=btn.dataset.pcUid ? Number(btn.dataset.pcUid) : null;
    const hasUidLaunch=uid!==null && window.TVBoxHost && typeof window.TVBoxHost.launchPlayerClient==="function";
    const hasNamedFallback=window.TVBoxHost && typeof window.TVBoxHost.launchKnownPlayerClient==="function";
    const canHandoff=!!(hasUidLaunch || hasNamedFallback);
    const old=btn.textContent; btn.disabled=true; btn.textContent="正在推送播放并检测…";
    let handoffStarted=false;
    try{
      const payload={port,url,allowInterrupt:allow,timeout:15};
      if(canHandoff) payload.handoffDelayMs=1500;
      const p=api("/api/player-clients/test", payload);
      if(canHandoff){
        $("#pcResult").textContent="正在切换到客户端前台并推送播放…";
        try{
          if(hasUidLaunch) handoffStarted=!!window.TVBoxHost.launchPlayerClient(uid);
          if(!handoffStarted && hasNamedFallback) handoffStarted=!!window.TVBoxHost.launchKnownPlayerClient();
        }catch(_){ handoffStarted=false; }
        if(!handoffStarted) $("#pcResult").textContent="无法自动切到客户端，继续等待播放状态…";
      } else {
        $("#pcResult").textContent="已向本机客户端推送，正在等待播放状态…";
      }
      const r=await p;
      const ok=!!r.ok;
      $("#pcResult").innerHTML=(ok?tag("播放通过","ok"):tag(r.verdict||"失败", r.verdict==="busy"?"warn":"bad"))+' '+esc(r.message||"")+'<div class="hint">耗时 '+(r.elapsedMs||0)+'ms'+(r.seenStates?' · 状态 '+esc((r.seenStates||[]).join("→")):"")+'</div>';
      toast(ok?"客户端已确认播放":"客户端播放验证未通过", !ok);
    }catch(e){ $("#pcResult").textContent="验证请求失败："+e.message; toast(e.message,true); }
    finally { btn.disabled=false; btn.textContent=old; if(handoffStarted){ try{ window.TVBoxHost.returnToApp(); }catch(_){} } }
  }

  await load();
  if(allowed) renderForm(null);
  renderPlayerClients();
}

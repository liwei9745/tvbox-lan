/* ============ pages/backup.js：备份中心（版本/数据/可勾选 ZIP/WebDAV/扫码配对） ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

function fmtSize(n){
  n = Number(n) || 0;
  if(n >= 1048576) return (n/1048576).toFixed(2) + " MB";
  if(n >= 1024) return (n/1024).toFixed(1) + " KB";
  return n + " B";
}
function fileToB64(f){
  return new Promise((res, rej) => {
    const fr = new FileReader();
    fr.onload = () => res(String(fr.result).split(",")[1] || "");
    fr.onerror = rej;
    fr.readAsDataURL(f);
  });
}
function ensureQrLib(){
  return new Promise((res, rej) => {
    if(window.qrcode) return res();
    const s = document.createElement("script");
    s.src = "/qrcode.js";
    s.onload = () => res();
    s.onerror = () => rej(new Error("qrcode.js 加载失败"));
    document.head.appendChild(s);
  });
}

export default async function backupPage(root, tvReady){
  root.innerHTML =
    '<div id="bkQuick" class="tv-only tv-quick-actions" role="group" aria-label="备份快捷操作">' +
      '<button class="btn primary" id="tvBkNow" type="button" data-tv-autofocus data-tv-right="#tvExpZip" data-tv-down="#bkNow">立即备份</button>' +
      '<a class="btn ghost" id="tvExpZip" href="/api/export?fmt=zip" data-tv-left="#tvBkNow" data-tv-right="#tvZipExport" data-tv-down="#expZip">导出 ZIP</a>' +
      '<button class="btn ghost" id="tvZipExport" type="button" data-tv-left="#tvExpZip" data-tv-down="#zipExport">导出所选 ZIP</button>' +
      '<span class="hint">电视快捷入口，复用下方相同操作</span>' +
    '</div>' +
    '<div id="cZip"></div><div id="cDav"></div><div id="cSync"></div>' +
    '<div class="settings-grid backup-tables"><div id="cVersions"></div><div id="cFiles"></div></div>';
  const zipPanel = $("#cZip");
  // 电视快捷入口只复用既有动作；挂载即绑定，避免初始 API 等待期间按键无响应。
  $("#tvBkNow").addEventListener("click", backupNow);
  $("#tvZipExport").addEventListener("click", exportSelectedZip);

  let zipData = null, zipInfo = null;
  const isTv = () => document.documentElement.classList.contains("tv-mode");
  const TV_PAGE = 5;
  let versions = [], backups = [], vPage = 0, bPage = 0;
  function pagerHtml(id, rangeId, label, down, up){
    const attrs = ' data-tv-down="' + down + '" data-tv-up="' + up + '"';
    return '<div id="' + id + '" class="tv-only bk-pager" role="group" aria-label="' + label + '" hidden>' +
      '<span id="' + rangeId + '" role="status"></span>' +
      '<button class="btn ghost sm" type="button" data-page="first"' + attrs + '>首页</button>' +
      '<button class="btn ghost sm" type="button" data-page="-1"' + attrs + '>上一页</button>' +
      '<button class="btn ghost sm" type="button" data-page="1"' + attrs + '>下一页</button>' +
      '<button class="btn ghost sm" type="button" data-page="last"' + attrs + '>末页</button>' +
      '</div>';
  }
  let GROUP_LIST = [];
  const GROUP_MAP = {};
  try{
    const gr = await api("/api/backup/groups");
    GROUP_LIST = gr.groups || [];
  }catch(e){}
  if(!zipPanel.isConnected) return;
  if(!GROUP_LIST.length){
    GROUP_LIST = [
      {id:"sites", name:"源配置", desc:"data/sites.json"},
      {id:"scripts", name:"源脚本", desc:"www/py / js / live"},
      {id:"settings", name:"设置与发布策略", desc:"settings / publish / split 等"},
      {id:"states", name:"停用源 / 候选 / 在线源 / 扩展", desc:"disabled / staging 等"},
      {id:"history", name:"检测与历史数据", desc:"检测记录 / 健康结果等"},
      {id:"secrets", name:"凭据（可选）", desc:"creds / github / webdav"}
    ];
  }
  GROUP_LIST.forEach(g => GROUP_MAP[g.id] = g.name);
  function groupNames(ids){ return (ids || []).map(id => GROUP_MAP[id] || id).join(" + "); }
  function scopeText(r){
    if(r.groups && r.groups.length) return groupNames(r.groups);
    return ({full:"全量", settings:"仅设置", sources:"源与爬虫"})[r.scope] || r.scope || "-";
  }

  const groupChecks = GROUP_LIST.map(g =>
    '<label style="display:flex;gap:8px;align-items:flex-start;padding:7px 9px;border:1px solid var(--line);border-radius:9px;background:var(--surface-2);cursor:pointer">' +
      '<input type="checkbox" data-bk-grp="' + esc(g.id) + '"' + (g.id === "secrets" ? "" : " checked") + ' style="margin-top:3px">' +
      '<span><b>' + esc(g.name) + '</b><br><span class="hint">' + esc(g.desc) + '</span></span></label>'
  ).join("");

  $("#cZip").innerHTML = card("可移植 ZIP 备份",
    '<div class="hint" style="line-height:1.6;margin-bottom:10px">' +
      '逐项勾选要备份的内容。ZIP 带 <code>manifest.json</code> + 每文件 SHA-256 校验，路径全部是 <code>data/…</code> / <code>www/…</code> 相对路径，' +
      '<b>不含盘符、/srv、/data/user/0 等本机绝对路径</b>，所以 Windows / macOS / Linux / Docker / Android 之间可以互相恢复。' +
    '</div>' +
    '<div class="row" style="gap:8px;align-items:center;margin-bottom:8px">' +
      '<label class="row hint" style="gap:6px"><input type="checkbox" id="zipAll" checked><b>全量备份（一键勾选全部 5 类，不含凭据）</b></label>' +
      '<span class="hint">新装程序 → 备份与回滚 → 选 ZIP → 恢复，即可恢复站点、脚本、设置与历史。</span>' +
    '</div>' +
    '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:8px">' + groupChecks + '</div>' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:12px">' +
      '<button class="btn primary sm" id="zipExport" type="button" data-tv-up="#tvZipExport">下载所选 ZIP 备份</button>' +
      '<span class="hint">不包含 data/backups、data/versions、data/apk、data/inbox、cache、tmp、www/android。</span>' +
    '</div>' +
    '<div class="hint" style="margin-top:6px">凭据：勾选后才会加入 creds.json / github.json / webdav.json；分享给他人前请确认可信。</div>' +
    '<hr style="border-color:var(--line);margin:14px 0">' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
      '<input type="file" id="zipFile" accept=".zip" style="max-width:300px">' +
      '<button class="btn ghost sm" id="zipInspect" type="button">检查备份</button>' +
      '<button class="btn primary sm" id="zipRestore" type="button" disabled>恢复这个 ZIP</button>' +
      '<label class="field" style="min-width:260px"><span>ZIP 恢复方式</span><select id="restoreMode">' +
        '<option value="overwrite">覆盖恢复 — 同名配置/脚本按备份覆盖</option>' +
        '<option value="merge">更新恢复 — sites/disabled 按 key 合并，保留当前多出的源/脚本</option>' +
      '</select></label>' +
    '</div>' +
    '<div class="hint" style="margin-top:6px"><b>覆盖恢复</b>：把备份中的同名文件写回当前（站点配置变回备份状态）。<b>更新恢复</b>：按 key 合并 sites.json / disabled.json（备份同名项更新、当前多出的源保留），其它文件照备份写回且不删除当前额外脚本。两种恢复前都会自动保留 sites 旧 JSON。</div>' +
    '<div id="zipInfo" class="hint" style="margin-top:8px">先选择一份 TVBox-LAN 可移植备份 ZIP，检查后再恢复。恢复前会自动保留 sites 旧 JSON。</div>');

  const SYNC_LABELS = { settings: "仅设置", sources: "源配置与脚本", "settings+sources": "设置 + 源配置与脚本" };
  let syncPreview = null;
  function invalidateSyncPreview(){
    syncPreview = null;
    $("#syncApply").disabled = true;
    $("#syncApply").textContent = "确认合并同步";
  }
  $("#cSync").innerHTML = card("NAS / 设备配置同步",
    '<div class="hint" style="line-height:1.6">输入 TVBox-LAN NAS 的管理台地址，先读取备份预览与 SHA-256；可选择“仅设置”“源配置与脚本”或两者。不会同步凭据和历史数据。</div>' +
    '<label class="field" style="margin-top:8px"><span>NAS 管理台地址</span><input id="syncPeer" type="url" inputmode="url" autocomplete="off" placeholder="https://nas.example:18090"></label>' +
    '<label class="field" style="margin-top:8px"><span>同步范围</span><select id="syncScope"><option value="settings">仅设置（settings）</option><option value="sources">源配置与脚本（sources）</option><option value="settings+sources">设置 + 源配置与脚本</option></select></label>' +
    '<label class="field" style="margin-top:8px"><span>NAS 管理密码（若管理台已设密码）</span><input id="syncPass" type="password" autocomplete="current-password" placeholder="只随本次同步请求发送，不保存"></label>' +
    '<div class="row" style="margin-top:8px"><button class="btn ghost sm" id="syncCheck" type="button">检查同步源</button><button class="btn ghost sm" id="syncStatus" type="button">刷新状态</button><button class="btn primary sm" id="syncApply" type="button" disabled>确认合并同步</button></div>' +
    '<div id="syncInfo" class="hint" role="status" style="margin-top:8px">先选择范围并检查同步源。冲突时需再次确认；应用前会为所选范围创建本地回滚 ZIP。密码不保存。</div>' + '\n    <div id="syncBackups" class="hint" style="margin-top:8px"></div>');
  $("#syncCheck").addEventListener("click", async () => {
    const url = $("#syncPeer").value.trim();
    if(!url) return toast("请输入 NAS 地址", true);
    const scope = $("#syncScope").value;
    invalidateSyncPreview();
    $("#syncInfo").textContent = "正在检查同步源…";
    try{
      const r = await api("/api/sync/check", {url, password:$("#syncPass").value, scope});
      const cmp = r.compare || {};
      syncPreview = {hash:r.hash || "", scope, conflict:!!cmp.conflict};
      $("#syncApply").disabled = false;
      $("#syncApply").textContent = cmp.conflict ? "确认覆盖冲突并同步" : "确认合并同步";
      let text = "远端备份可读 · " + (SYNC_LABELS[scope] || scope) + " · 文件 " + (r.preview?.summary?.files || 0) + " · SHA-256 " + String(r.hash || "").slice(0,12) + "… · 将更新 " + ((cmp.changed || []).length) + " · 远端新增 " + ((cmp.new || []).length) + " · 本机独有 " + ((cmp.removed || []).length);
      if(cmp.conflict){
        const diffs = [...(cmp.changed || []), ...(cmp.removed || [])];
        text += " · 需确认差异 " + diffs.slice(0,4).join("、") + (diffs.length > 4 ? " 等" : "");
      }
      $("#syncInfo").textContent = text;
    }catch(e){ invalidateSyncPreview(); $("#syncInfo").textContent = "同步检查失败：" + e.message; }
  });
  $("#syncApply").addEventListener("click", async () => {
    const url = $("#syncPeer").value.trim();
    if(!url) return toast("请输入 NAS 地址", true);
    if(!syncPreview || !syncPreview.hash) return toast("请先检查同步源", true);
    const scope = syncPreview.scope, conflict = !!syncPreview.conflict;
    const note = conflict
      ? "检测到本机与远端有差异。继续将用远端同名文件覆盖本机的冲突文件；本机独有且远端没有的文件会保留。"
      : "将应用所选范围，本机没有冲突。";
    if(!confirm(note + "\n应用前会在 data/backups 创建所选范围的完整回滚 ZIP。确认继续？")) return;
    $("#syncInfo").textContent = "正在应用同步…";
    try{
      const r = await api("/api/sync/apply", {url, password:$("#syncPass").value, scope, confirm:true, mode:"merge", hash:syncPreview.hash, force:conflict});
      $("#syncInfo").textContent = "同步完成 · 范围 " + (SYNC_LABELS[scope] || scope) + " · 文件 " + (r.result?.restored || 0) + " · 合并 " + ((r.result?.mergedFiles || []).length) + (r.preSyncBackup ? " · 回滚 ZIP：" + r.preSyncBackup : "");
      loadSyncBackups();
      invalidateSyncPreview();
      toast("配置同步完成");
    }catch(e){ $("#syncInfo").textContent = "未应用同步：" + e.message; }
  });
  ["#syncPeer", "#syncPass", "#syncScope"].forEach(sel => $(sel).addEventListener("input", invalidateSyncPreview));
  $("#syncScope").addEventListener("change", invalidateSyncPreview);
  $("#syncStatus").addEventListener("click", async () => {
    try{ const r = await api("/api/sync/status"); $("#syncInfo").textContent = "已记录设备 " + ((r.peers || []).length) + " 台 · 最近同步 " + (r.last?.result || "尚无"); }
    catch(e){ $("#syncInfo").textContent = "同步状态读取失败：" + e.message; }
  });

  async function loadSyncBackups(){
    try{
      const r = await api("/api/sync/backups"); const el = $("#syncBackups"); if(!el) return;
      const items = r.items || [];
      el.innerHTML = items.length ? "最近同步前回滚备份：" + items.slice(0,5).map(x => '<a href="/api/sync/backup?name=' + encodeURIComponent(x.name) + '">' + esc(x.name) + '</a>').join(" · ") : "尚无同步前回滚备份。";
    }catch(e){}
  }

  $("#cDav").innerHTML = card("WebDAV 在线备份 / 恢复",
    '<div class="hint" style="line-height:1.6;margin-bottom:10px">' +
      '填一个 WebDAV <b>目录地址</b>（Nextcloud、坚果云、AList、群晖等都可以），把 ZIP 上传到线上；另一台设备填同一地址即可在线恢复，实现多端快照同步。' +
      '账号和密码只保存在当前服务端的 data/webdav.json。' +
    '</div>' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:flex-end">' +
      '<label class="field" style="flex:0 0 105px"><span>协议</span><select id="davProto"><option value="https">https://</option><option value="http">http://</option></select></label>' +
      '<label class="field" style="flex:1;min-width:200px"><span>地址（只填 IP 或粘贴完整地址）</span><input id="davHost" placeholder="192.168.100.5 或 http://192.168.100.5" autocomplete="off"></label>' +
      '<label class="field" style="flex:1;min-width:200px"><span>路径（文件夹）</span><input id="davPath" placeholder="/dav/tvbox-backup/" autocomplete="off"></label>' +
    '</div>' +
    '<div class="hint" id="davUrlPreview" style="margin-top:6px;word-break:break-all"></div>' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;margin-top:8px">' +
      '<input id="davUser" placeholder="用户名" style="flex:1;min-width:140px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
      '<input id="davPass" type="password" placeholder="密码 / 应用密码" style="flex:1;min-width:140px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
      '<button class="btn ghost sm" id="davSave" type="button">保存 WebDAV 配置</button>' +
      '<button class="btn ghost sm" id="davTest" type="button">测试连接</button>' +
      '<button class="btn ghost sm" id="davPairBtn" type="button">📱 手机扫码填写</button>' +
    '</div>' +
    '<div id="davPairBox" style="margin-top:8px"></div>' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:9px">' +
      '<span class="hint">上传 / 恢复使用上方勾选的 ZIP 内容</span>' +
      '<button class="btn primary sm" id="davUpload" type="button">上传 ZIP 到 WebDAV</button>' +
      '<button class="btn ghost sm" id="davList" type="button">刷新远程备份列表</button>' +
    '</div>' +
    '<div id="davMsg" class="hint" style="margin-top:8px"></div>' +
    '<div id="davListBox" style="margin-top:8px"></div>');

  await load();
  if(!zipPanel.isConnected) return;
  await loadDavConfig();
  if(!zipPanel.isConnected) return;
  await loadSyncBackups();
  if(!zipPanel.isConnected) return;

  function checkedGroups(){
    return Array.from(document.querySelectorAll("[data-bk-grp]:checked")).map(x => x.dataset.bkGrp);
  }
  function syncZipAll(){
    const core = GROUP_LIST.filter(g => g.id !== "secrets").map(g => g.id);
    $("#zipAll").checked = core.length > 0 && core.every(id => {
      const c = document.querySelector('[data-bk-grp="' + id + '"]');
      return c && c.checked;
    });
  }
  $("#zipAll").addEventListener("change", () => {
    const on = $("#zipAll").checked;
    GROUP_LIST.filter(g => g.id !== "secrets").forEach(g => {
      const c = document.querySelector('[data-bk-grp="' + g.id + '"]');
      if(c) c.checked = on;
    });
  });
  document.querySelectorAll("[data-bk-grp]").forEach(c => c.addEventListener("change", syncZipAll));

  function pageFor(action, page, pages){
    const last = pages - 1;
    if(action === "first") return 0;
    if(action === "last") return last;
    return Math.max(0, Math.min(last, page + Number(action)));
  }
  function renderVersions(){
    const body = $("#vBody"), pager = $("#vPager");
    if(!body || !pager) return;
    const tv = isTv();
    const pages = tv ? Math.max(1, Math.ceil(versions.length / TV_PAGE)) : 1;
    vPage = Math.min(vPage, pages - 1);
    const start = tv ? vPage * TV_PAGE : 0;
    const end = tv ? Math.min(versions.length, start + TV_PAGE) : versions.length;
    body.innerHTML = versions.length ? versions.slice(start, end).map(v =>
      "<tr><td class='mono'>" + esc(v.id) + "</td><td>" + tag(v.tag || "-") + "</td>" +
      "<td class='mono' style='white-space:nowrap'>" + fmtTime(v.ts) + "</td>" +
      "<td>" + (((v.counts || {})["tvbox.json"]) || 0) + "</td>" +
      "<td class='mono' style='white-space:nowrap'>" + Math.round((v.size || 0) / 1024) + " KB</td>" +
      '<td><button class="btn ghost sm" data-rb="' + esc(v.id) + '">回滚</button></td></tr>').join("")
      : '<tr><td colspan="6">' + empty("还没有快照", "每次发布/编辑会自动生成") + "</td></tr>";
    pager.hidden = !tv || pages <= 1;
    if(tv && pages > 1){
      $("#vRange").textContent = "第 " + (vPage + 1) + " / " + pages + " 页 · " + (start + 1) + "–" + end + " / " + versions.length + " 条";
      pager.querySelectorAll("[data-page]").forEach(b => b.setAttribute("aria-disabled", String(pageFor(b.dataset.page, vPage, pages) === vPage)));
    }
  }
  function renderBackups(){
    const body = $("#bBody"), pager = $("#bPager");
    if(!body || !pager) return;
    const tv = isTv();
    const pages = tv ? Math.max(1, Math.ceil(backups.length / TV_PAGE)) : 1;
    bPage = Math.min(bPage, pages - 1);
    const start = tv ? bPage * TV_PAGE : 0;
    const end = tv ? Math.min(backups.length, start + TV_PAGE) : backups.length;
    body.innerHTML = backups.length ? backups.slice(start, end).map(b =>
      "<tr><td class='mono hint' style='word-break:break-all'>" + esc(b) + "</td>" +
      '<td><button class="btn ghost sm" data-restore="' + esc(b) + '">恢复</button></td></tr>').join("")
      : '<tr><td colspan="2">' + empty("没有备份") + "</td></tr>";
    pager.hidden = !tv || pages <= 1;
    if(tv && pages > 1){
      $("#bRange").textContent = "第 " + (bPage + 1) + " / " + pages + " 页 · " + (start + 1) + "–" + end + " / " + backups.length + " 条";
      pager.querySelectorAll("[data-page]").forEach(b => b.setAttribute("aria-disabled", String(pageFor(b.dataset.page, bPage, pages) === bPage)));
    }
  }
  async function load(){
    try{ versions = (await api("/api/versions")).items || []; }catch(e){}
    try{ backups = ((await api("/api/settings")).maintenance || {}).backups || []; }catch(e){}

    if(!zipPanel.isConnected) return;
    $("#cVersions").innerHTML = card("发布版本",
      '<div class="row" style="gap:6px">' + tag("共 " + versions.length + " 个快照") +
        '<span style="margin-left:auto"></span>' +
        '<a class="btn ghost sm" id="expZip" href="/api/export?fmt=zip" data-tv-up="#tvExpZip" data-tv-down="#btnExp">导出 zip</a></div>' +
      '<div class="row" style="margin-top:10px;gap:6px">' +
        '<span class="hint">单格式导出：</span>' +
        '<select id="expFmt" style="padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          '<option value="tvbox">tvbox.json</option><option value="ok">ok.json</option>' +
          '<option value="ok-safe">ok-safe.json</option><option value="ok-lab">ok-lab.json</option>' +
          '<option value="tgyy">tgyy.json</option><option value="catvod">catvod.json</option>' +
          '<option value="m3u">live.m3u</option><option value="txt">live.txt</option>' +
        '</select>' +
        '<button class="btn ghost sm" id="btnExp" data-tv-up="#expZip" data-tv-down="#vPager [data-page]">下载</button></div>' +
      pagerHtml("vPager", "vRange", "发布版本翻页", "#vBody [data-rb]", "#btnExp") +
      '<div class="scroll" style="overflow:auto;max-height:44vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th>版本</th><th>标签</th><th>时间</th><th>站数</th><th>大小</th><th>操作</th></tr></thead><tbody id="vBody"></tbody></table></div>' +
      '<div class="hint" style="margin-top:8px">回滚会把 www 发布文件切到该快照（不动机库数据），可随时再回滚。</div>');

    $("#cFiles").innerHTML = card("数据备份（自动 JSON）",
      '<div class="row" style="gap:6px">' + tag("共 " + backups.length + " 份") +
        '<span style="margin-left:auto"></span><button class="btn primary sm" id="bkNow" data-tv-left="#tvBkNow" data-tv-down="#bPager [data-page]">立即备份</button></div>' +
      pagerHtml("bPager", "bRange", "数据备份翻页", "#bBody [data-restore]", "#bkNow") +
      '<div class="scroll" style="overflow:auto;max-height:44vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th>文件</th><th>操作</th></tr></thead><tbody id="bBody"></tbody></table></div>' +
      '<div class="hint" style="margin-top:8px">恢复会用该备份覆盖当前配置（恢复前自动再备份一份）。</div>');

    renderVersions();
    renderBackups();
    if(!versions.length) $("#btnExp").dataset.tvDown = "#bkNow";
    $("#btnExp").addEventListener("click", () => { location.href = "/api/export?fmt=" + $("#expFmt").value; });
    $("#bkNow").addEventListener("click", backupNow);
  }
  async function backupNow(){
    try{ const r = await api("/api/backup", {}); toast("已备份 " + (r.name || "")); load(); }
    catch(e){ toast(e.message, true); }
  }
  $("#cVersions").addEventListener("click", async e => {
    const pager = e.target.closest("#vPager [data-page]");
    if(pager){
      if($("#vPager").hidden) return;
      const pages = Math.max(1, Math.ceil(versions.length / TV_PAGE));
      const next = pageFor(pager.dataset.page, vPage, pages);
      if(next !== vPage){ vPage = next; renderVersions(); }
      return;
    }
    const b = e.target.closest("[data-rb]");
    if(!b) return;
    const id = b.dataset.rb;
    if(!confirm("回滚到版本 " + id + "？")) return;
    try{ await api("/api/versions", { action:"rollback", id }); toast("已回滚到 " + id); }
    catch(e){ toast(e.message, true); }
  });
  $("#cFiles").addEventListener("click", async e => {
    const pager = e.target.closest("#bPager [data-page]");
    if(pager){
      if($("#bPager").hidden) return;
      const pages = Math.max(1, Math.ceil(backups.length / TV_PAGE));
      const next = pageFor(pager.dataset.page, bPage, pages);
      if(next !== bPage){ bPage = next; renderBackups(); }
      return;
    }
    const b = e.target.closest("[data-restore]");
    if(!b) return;
    const name = b.dataset.restore;
    if(!confirm("用备份 " + name + " 覆盖当前配置？")) return;
    try{ await api("/api/restore", { name }); toast("已恢复"); load(); }
    catch(e){ toast(e.message, true); }
  });

  // ---------- 可移植 ZIP ----------
  function zipQuery(){
    const gs = checkedGroups();
    if(!gs.length){ toast("请至少勾选一项备份内容", true); return null; }
    return "groups=" + encodeURIComponent(gs.join(","));
  }
  function exportSelectedZip(){
    const q = zipQuery(); if(!q) return;
    toast("正在打包所选内容，请稍候…");
    location.href = "/api/backup/zip?" + q;
  }
  $("#zipExport").addEventListener("click", exportSelectedZip);
  async function inspectZip(){
    const f = $("#zipFile").files[0];
    if(!f){ toast("先选择备份 ZIP 文件", true); return; }
    try{
      zipData = await fileToB64(f);
      const r = await api("/api/backup/zip/inspect", { data: zipData });
      zipInfo = r;
      $("#zipRestore").disabled = false;
      $("#zipInfo").innerHTML = '<div class="card flat">' +
        '<div class="row" style="gap:6px;flex-wrap:wrap">' + tag(scopeText(r), "ok") + tag("应用版本 " + esc(r.appVersion || "-")) +
          tag("文件 " + esc(r.fileCount)) + tag(fmtSize((r.summary || {}).bytes || 0)) + '</div>' +
        '<div class="hint" style="margin-top:6px">创建时间：' + esc(r.createdAt || "-") + ' · 来源平台：' + esc((r.sourcePlatform || {}).system || "-") + ' / ' + esc((r.sourcePlatform || {}).machine || "-") + '</div>' +
        (r.includeSecrets ? '<div class="hint" style="color:var(--warn-text,#ffd79a)">此包包含凭据文件，请确认来源可信。</div>' : '') +
        '<div class="hint" style="margin-top:6px">包含示例：' + esc((r.sampleFiles || []).slice(0, 6).join("、") || "-") + '</div>' +
        '<div class="hint" style="margin-top:6px">可跨 Windows / macOS / Linux / Docker / Android 恢复；恢复会覆盖对应文件。</div>' +
        '</div>';
    }catch(e){
      zipData = null; zipInfo = null; $("#zipRestore").disabled = true;
      $("#zipInfo").textContent = "检查失败：" + (e.message || String(e));
    }
  }
  $("#zipInspect").addEventListener("click", inspectZip);
  $("#zipFile").addEventListener("change", () => { $("#zipRestore").disabled = true; zipData = null; zipInfo = null; $("#zipInfo").textContent = "文件已选，请点「检查备份」。"; });
  $("#zipRestore").addEventListener("click", async () => {
    if(!zipData) return;
    const mode = $("#restoreMode").value;
    const ml = mode === "merge" ? "更新恢复（按 key 合并 sites/disabled，保留当前额外内容）" : "覆盖恢复（按备份覆盖当前同名配置/脚本）";
    if(!confirm(ml + "。确认恢复这份 ZIP 备份？恢复前会自动保留 sites 旧备份。")) return;
    try{
      const r = await api("/api/backup/zip/restore", { data: zipData, mode });
      toast(ml + "完成：" + r.restored + " 个文件，正在刷新…");
      setTimeout(() => location.reload(), 900);
    }catch(e){ toast(e.message, true); }
  });

  // ---------- WebDAV + 手机扫码填写 ----------
  function composeDavUrl(){
    let proto = $("#davProto").value || "https";
    let a = $("#davHost").value.trim();
    const m = a.match(/^(https?):\/\/(.*)$/i);
    if(m){ proto = m[1].toLowerCase(); a = m[2]; $("#davProto").value = proto; }
    a = a.replace(/\/+$/, "");
    const p = $("#davPath").value.trim().replace(/^\/+|\/+$/g, "");
    if(!a) throw new Error("请填写 WebDAV 地址");
    return proto + "://" + a + (p ? "/" + p : "") + "/";
  }
  function updateDavPreview(){
    try{ $("#davUrlPreview").textContent = "最终地址：" + composeDavUrl(); }
    catch(e){ $("#davUrlPreview").textContent = "最终地址：请填写主机地址"; }
  }
  ["#davProto","#davHost","#davPath"].forEach(id => $(id).addEventListener("input", updateDavPreview));
  ["#davProto","#davHost","#davPath"].forEach(id => $(id).addEventListener("change", updateDavPreview));

  function fillDavConfig(c){
    if(c.url){
      try{
        const u = new URL(c.url);
        $("#davProto").value = u.protocol.replace(":", "") || "https";
        $("#davHost").value = u.host;
        $("#davPath").value = u.pathname === "/" ? "" : u.pathname;
      }catch(e){ $("#davHost").value = c.url; }
    } else {
      $("#davHost").value = ""; $("#davPath").value = "";
    }
    $("#davUser").value = c.username || "";
    $("#davPass").value = c.password || "";
    updateDavPreview();
  }
  async function loadDavConfig(){
    try{
      const r = await api("/api/backup/webdav");
      if(zipPanel.isConnected) fillDavConfig(r.config || {});
    }catch(e){ if(zipPanel.isConnected) $("#davMsg").textContent = "WebDAV 配置读取失败：" + e.message; }
  }
  function davMsg(s, bad){
    $("#davMsg").textContent = s || "";
    $("#davMsg").style.color = bad ? "var(--bad)" : "var(--muted)";
  }
  function localDavConfig(){
    return { url: composeDavUrl(), username: $("#davUser").value.trim(), password: $("#davPass").value };
  }
  $("#davSave").addEventListener("click", async () => {
    try{
      const c = localDavConfig();
      await api("/api/backup/webdav", { action:"save", ...c });
      davMsg("WebDAV 配置已保存");
    }catch(e){ davMsg("保存失败：" + e.message, true); }
  });
  $("#davTest").addEventListener("click", async () => {
    davMsg("正在连接 WebDAV…");
    try{
      const r = await api("/api/backup/webdav", { action:"test" });
      davMsg("连接成功（HTTP " + (r.status || 207) + "）");
    }catch(e){ davMsg("连接失败：" + e.message, true); }
  });
  async function davList(){
    davMsg("正在读取远程目录…");
    try{
      const r = await api("/api/backup/webdav", { action:"list" });
      const items = r.items || [];
      $("#davListBox").innerHTML = items.length
        ? '<div class="scroll" style="overflow:auto;max-height:30vh"><table class="tbl"><thead><tr><th>远程 ZIP</th><th>大小</th><th>修改时间</th><th>操作</th></tr></thead><tbody>' +
          items.map(x => '<tr><td class="mono hint" style="word-break:break-all">' + esc(x.name) + '</td><td>' + fmtSize(x.size) + '</td>' +
            '<td class="mono" style="white-space:nowrap">' + esc(x.modified || '-') + '</td>' +
            '<td><button class="btn ghost sm" data-davrestore="' + esc(x.name) + '" data-davmode="overwrite">覆盖恢复</button> ' +
              '<button class="btn ghost sm" data-davrestore="' + esc(x.name) + '" data-davmode="merge">更新恢复</button></td></tr>').join("") +
          '</tbody></table></div>'
        : empty("远程目录没有 ZIP 备份", "上传一个或检查地址是否正确");
      $("#davListBox").querySelectorAll("[data-davrestore]").forEach(b => b.addEventListener("click", async () => {
        const name = b.dataset.davrestore;
        const mode = b.dataset.davmode || "overwrite";
        const ml = mode === "merge" ? "更新恢复（按 key 合并 sites/disabled，保留当前额外内容）" : "覆盖恢复（按备份覆盖当前同名配置/脚本）";
        if(!confirm("从 WebDAV 下载 " + name + " 并执行【" + ml + "】？恢复前会自动保留 sites 旧备份。")) return;
        davMsg("正在下载并" + ml + " ：" + name + "…");
        try{
          const r = await api("/api/backup/webdav", { action:"restore", name, mode });
          toast("WebDAV " + ml + "完成：" + r.restored + " 个文件，正在刷新…");
          setTimeout(() => location.reload(), 900);
        }catch(e){ davMsg("恢复失败：" + e.message, true); }
      }));
      davMsg("远程 ZIP 备份：" + items.length + " 个");
    }catch(e){ davMsg("读取失败：" + e.message, true); }
  }
  $("#davList").addEventListener("click", davList);
  $("#davUpload").addEventListener("click", async () => {
    const gs = checkedGroups();
    if(!gs.length){ davMsg("请先在上方勾选至少一项备份内容", true); return; }
    davMsg("正在打包并上传到 WebDAV，请稍候…");
    try{
      const r = await api("/api/backup/webdav", { action:"upload", groups:gs });
      davMsg("上传成功：" + r.name + "（" + fmtSize(r.size) + "）");
      toast("WebDAV 备份上传成功");
      davList();
    }catch(e){ davMsg("上传失败：" + e.message, true); }
  });

  let pairTimer = null, pairSeq = 0;
  function stopPair(){
    pairSeq++;
    clearTimeout(pairTimer);
    pairTimer = null;
  }
  function leaveBackup(){
    stopPair();
    window.removeEventListener("hashchange", leaveBackup);
    window.removeEventListener("pagehide", leaveBackup);
  }
  window.addEventListener("hashchange", leaveBackup);
  window.addEventListener("pagehide", leaveBackup);
  const validPair = seq => zipPanel.isConnected && seq === pairSeq;
  async function awaitPair(pid, seq){
    if(!validPair(seq)) return;
    try{
      const r = await api("/api/backup/webdav/pair", { action:"status", id:pid });
      if(!validPair(seq)) return;
      if(r.status === "done"){
        fillDavConfig(r.config || {});
        $("#davPairMsg").textContent = "已收到手机填写，WebDAV 配置已保存。";
        toast("手机填写已同步到本页");
        return;
      }
      if(r.status === "pending"){ pairTimer = setTimeout(() => awaitPair(pid, seq), 1500); return; }
      $("#davPairMsg").textContent = "扫码配对已过期，请重新点击「手机扫码填写」。";
    }catch(e){ if(validPair(seq)) pairTimer = setTimeout(() => awaitPair(pid, seq), 2000); }
  }
  $("#davPairBtn").addEventListener("click", async () => {
    stopPair();
    const seq = pairSeq;
    $("#davPairBox").textContent = "正在生成二维码…";
    try{
      await ensureQrLib();
      if(!validPair(seq)) return;
      const st = await api("/api/backup/webdav/pair", { action:"start" });
      if(!validPair(seq)) return;
      const qr = window.qrcode(0, "M");
      qr.addData(st.url); qr.make();
      $("#davPairBox").innerHTML = '<div class="card flat">' +
        '<div class="row" style="align-items:center"><b>用手机扫码填写 WebDAV</b>' +
          '<button class="btn ghost sm" id="davPairClose" type="button" style="margin-left:auto">收起二维码</button></div>' +
        '<div class="hint" style="margin-top:4px">手机扫下面的二维码 → 填地址、路径、账号密码 → 点「发送到设备」。</div>' +
        '<div id="davQr" style="margin:10px 0;background:white;display:inline-block;padding:6px;border-radius:8px">' + qr.createImgTag(5, 8) + '</div>' +
        '<div class="hint" style="word-break:break-all">' + esc(st.url) + '</div>' +
        '<div id="davPairMsg" class="hint" style="margin-top:6px">等待手机填写…（二维码 15 分钟内有效）</div>' +
      '</div>';
      $("#davPairClose").addEventListener("click", () => {
        if(!validPair(seq)) return;
        stopPair();
        $("#davPairBtn").focus();
        $("#davPairBox").innerHTML = '';
      });
      awaitPair(st.id, seq);
    }catch(e){ if(validPair(seq)) $("#davPairBox").textContent = "生成二维码失败，请重新扫码。"; }
  });
  if(!isTv()) tvReady?.then(() => { if(zipPanel.isConnected && isTv()){ renderVersions(); renderBackups(); } });
}

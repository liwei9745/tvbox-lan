/* ============ pages/backup.js：备份中心（版本/数据/可移植 ZIP/WebDAV） ============ */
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
function scopeLabel(s){ return ({full:"全量备份", settings:"仅设置", sources:"仅源与爬虫"})[s] || s; }

export default async function backupPage(root){
  root.innerHTML =
    '<div id="cZip"></div><div id="cDav"></div>' +
    '<div class="settings-grid"><div id="cVersions"></div><div id="cFiles"></div></div>';

  let zipData = null, zipInfo = null;
  let davItems = [];

  $("#cZip").innerHTML = card("可移植 ZIP 备份",
    '<div class="hint" style="line-height:1.6;margin-bottom:10px">' +
      '把配置/设置、源和检测数据打成一个 ZIP。ZIP 内使用 <code>data/…</code> 与 <code>www/…</code> 相对路径，不含盘符或本机绝对路径，' +
      '<b>Windows / macOS / Linux / Docker / Android 之间可以互相恢复</b>。' +
      '全量不包含 APK 缓存、版本快照、收件箱和临时缓存。' +
    '</div>' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
      '<label class="hint" for="zipScope">备份范围</label>' +
      '<select id="zipScope" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<option value="full">全量（设置 + 源 + 检测/历史数据）</option>' +
        '<option value="settings">仅设置（publish / split / views / proxy …）</option>' +
        '<option value="sources">仅源（sites / disabled / py / js / live …）</option>' +
      '</select>' +
      '<label class="row hint" style="gap:6px"><input type="checkbox" id="zipSecrets">包含凭据（creds/github/webdav，需自行保证安全）</label>' +
      '<button class="btn primary sm" id="zipExport" type="button">下载 ZIP 备份</button>' +
    '</div>' +
    '<div class="hint" style="margin-top:8px">全量备份不含 data/backups、data/versions、data/apk、data/inbox、cache、tmp 和 www/android；' +
      '手机/TV 的 APK 也是由同样的源生成。恢复后用当前环境重新发布即可。</div>' +
    '<hr style="border-color:var(--line);margin:14px 0">' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
      '<input type="file" id="zipFile" accept=".zip" style="max-width:300px">' +
      '<button class="btn ghost sm" id="zipInspect" type="button">检查备份</button>' +
      '<button class="btn primary sm" id="zipRestore" type="button" disabled>恢复这个 ZIP</button>' +
    '</div>' +
    '<div id="zipInfo" class="hint" style="margin-top:8px">先选择一份 TVBox-LAN 可移植备份 ZIP，检查后再恢复。恢复前会自动保留一份 sites 旧备份。</div>');

  $("#cDav").innerHTML = card("WebDAV 在线备份 / 恢复",
    '<div class="hint" style="line-height:1.6;margin-bottom:10px">' +
      '填写一个 WebDAV <b>目录地址</b>（Nextcloud、坚果云、AList、群晖等都可以），把 ZIP 备份直接上传到线上；换设备后填同一地址即可在线恢复。' +
      '账号和密码只保存在当前服务端的 data/webdav.json 中；分享备份清单时请自行决定是否包含凭据。' +
    '</div>' +
    '<div class="field"><span>WebDAV 目录地址</span><input id="davUrl" placeholder="https://example.com/dav/tvbox-backup/"></div>' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;margin-top:8px">' +
      '<input id="davUser" placeholder="用户名" style="flex:1;min-width:140px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
      '<input id="davPass" type="password" placeholder="密码 / 应用密码" style="flex:1;min-width:140px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
      '<button class="btn ghost sm" id="davSave" type="button">保存 WebDAV 配置</button>' +
      '<button class="btn ghost sm" id="davTest" type="button">测试连接</button>' +
    '</div>' +
    '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:9px">' +
      '<select id="davScope" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<option value="full">全量 ZIP</option><option value="settings">仅设置 ZIP</option><option value="sources">仅源 ZIP</option>' +
      '</select>' +
      '<label class="row hint" style="gap:6px"><input type="checkbox" id="davSecrets">包含凭据</label>' +
      '<button class="btn primary sm" id="davUpload" type="button">上传 ZIP 到 WebDAV</button>' +
      '<button class="btn ghost sm" id="davList" type="button">刷新远程备份列表</button>' +
    '</div>' +
    '<div id="davMsg" class="hint" style="margin-top:8px"></div>' +
    '<div id="davListBox" style="margin-top:8px"></div>');

  await load();
  await loadDavConfig();

  async function load(){
    let versions = [], backups = [];
    try{ versions = (await api("/api/versions")).items || []; }catch(e){}
    try{ backups = ((await api("/api/settings")).maintenance || {}).backups || []; }catch(e){}

    $("#cVersions").innerHTML = card("发布版本",
      '<div class="row" style="gap:6px">' + tag("共 " + versions.length + " 个快照") +
        '<span style="margin-left:auto"></span>' +
        '<a class="btn ghost sm" href="/api/export?fmt=zip">导出 zip</a></div>' +
      '<div class="row" style="margin-top:10px;gap:6px">' +
        '<span class="hint">单格式导出：</span>' +
        '<select id="expFmt" style="padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          '<option value="tvbox">tvbox.json</option><option value="ok">ok.json</option>' +
          '<option value="ok-safe">ok-safe.json</option><option value="ok-lab">ok-lab.json</option>' +
          '<option value="tgyy">tgyy.json</option><option value="catvod">catvod.json</option>' +
          '<option value="m3u">live.m3u</option><option value="txt">live.txt</option>' +
        '</select>' +
        '<button class="btn ghost sm" id="btnExp">下载</button></div>' +
      '<div class="scroll" style="overflow:auto;max-height:44vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th>版本</th><th>标签</th><th>时间</th><th>站数</th><th>大小</th><th>操作</th></tr></thead><tbody id="vBody"></tbody></table></div>' +
      '<div class="hint" style="margin-top:8px">回滚会把 www 发布文件切到该快照（不动机库数据），可随时再回滚。</div>');

    $("#vBody").innerHTML = versions.length ? versions.map(v =>
      "<tr><td class='mono'>" + esc(v.id) + "</td><td>" + tag(v.tag || "-") + "</td>" +
      "<td class='mono' style='white-space:nowrap'>" + fmtTime(v.ts) + "</td>" +
      "<td>" + (((v.counts || {})["tvbox.json"]) || 0) + "</td>" +
      "<td class='mono' style='white-space:nowrap'>" + Math.round((v.size || 0) / 1024) + " KB</td>" +
      '<td><button class="btn ghost sm" data-rb="' + esc(v.id) + '">回滚</button></td></tr>').join("")
      : '<tr><td colspan="6">' + empty("还没有快照", "每次发布/编辑会自动生成") + "</td></tr>";

    $("#cFiles").innerHTML = card("数据备份（自动 JSON）",
      '<div class="row" style="gap:6px">' + tag("共 " + backups.length + " 份") +
        '<span style="margin-left:auto"></span><button class="btn primary sm" id="bkNow">立即备份</button></div>' +
      '<div class="scroll" style="overflow:auto;max-height:44vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th>文件</th><th>操作</th></tr></thead><tbody id="bBody"></tbody></table></div>' +
      '<div class="hint" style="margin-top:8px">恢复会用该备份覆盖当前配置（恢复前自动再备份一份）。</div>');

    $("#bBody").innerHTML = backups.length ? backups.map(b =>
      "<tr><td class='mono hint' style='word-break:break-all'>" + esc(b) + "</td>" +
      '<td><button class="btn ghost sm" data-restore="' + esc(b) + '">恢复</button></td></tr>').join("")
      : '<tr><td colspan="2">' + empty("没有备份") + "</td></tr>";

    $("#vBody").querySelectorAll("[data-rb]").forEach(b => b.addEventListener("click", async () => {
      const id = b.dataset.rb;
      if(!confirm("回滚到版本 " + id + "？")) return;
      try{ await api("/api/versions", { action:"rollback", id }); toast("已回滚到 " + id); }
      catch(e){ toast(e.message, true); }
    }));
    $("#bBody").querySelectorAll("[data-restore]").forEach(b => b.addEventListener("click", async () => {
      const name = b.dataset.restore;
      if(!confirm("用备份 " + name + " 覆盖当前配置？")) return;
      try{ await api("/api/restore", { name }); toast("已恢复"); load(); }
      catch(e){ toast(e.message, true); }
    }));
    $("#btnExp").addEventListener("click", () => {
      location.href = "/api/export?fmt=" + $("#expFmt").value;
    });
    $("#bkNow").addEventListener("click", async () => {
      try{ const r = await api("/api/backup", {}); toast("已备份 " + (r.name || "")); load(); }
      catch(e){ toast(e.message, true); }
    });
  }

  // ---------- 可移植 ZIP ----------
  $("#zipExport").addEventListener("click", () => {
    const scope = $("#zipScope").value;
    const sec = $("#zipSecrets").checked ? "&secrets=1" : "";
    toast("正在打包 " + scopeLabel(scope) + "，请稍候…");
    location.href = "/api/backup/zip?scope=" + encodeURIComponent(scope) + sec;
  });
  async function inspectZip(){
    const f = $("#zipFile").files[0];
    if(!f){ toast("先选择备份 ZIP 文件", true); return; }
    try{
      zipData = await fileToB64(f);
      const r = await api("/api/backup/zip/inspect", { data: zipData });
      zipInfo = r;
      $("#zipRestore").disabled = false;
      $("#zipInfo").innerHTML = '<div class="card flat">' +
        '<div class="row" style="gap:6px;flex-wrap:wrap">' + tag(scopeLabel(r.scope), "ok") + tag("应用版本 " + esc(r.appVersion || "-")) +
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
    if(!confirm("恢复这份 ZIP 备份？将覆盖对应的 data/www 文件（会自动保留 sites 旧备份）。")) return;
    try{
      const r = await api("/api/backup/zip/restore", { data: zipData });
      toast("恢复完成：" + r.restored + " 个文件，正在刷新…");
      setTimeout(() => location.reload(), 900);
    }catch(e){ toast(e.message, true); }
  });

  // ---------- WebDAV ----------
  async function loadDavConfig(){
    try{
      const r = await api("/api/backup/webdav");
      const c = r.config || {};
      $("#davUrl").value = c.url || "";
      $("#davUser").value = c.username || "";
      $("#davPass").value = c.password || "";
    }catch(e){ $("#davMsg").textContent = "WebDAV 配置读取失败：" + e.message; }
  }
  function davMsg(s, bad){
    $("#davMsg").textContent = s || "";
    $("#davMsg").style.color = bad ? "var(--bad)" : "var(--muted)";
  }
  function localDavConfig(){
    return { url: $("#davUrl").value.trim(), username: $("#davUser").value.trim(), password: $("#davPass").value };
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
      davItems = r.items || [];
      $("#davListBox").innerHTML = davItems.length
        ? '<div class="scroll" style="overflow:auto;max-height:30vh"><table class="tbl"><thead><tr><th>远程 ZIP</th><th>大小</th><th>修改时间</th><th>操作</th></tr></thead><tbody>' +
          davItems.map(x => '<tr><td class="mono hint" style="word-break:break-all">' + esc(x.name) + '</td><td>' + fmtSize(x.size) + '</td>' +
            '<td class="mono" style="white-space:nowrap">' + esc(x.modified || '-') + '</td>' +
            '<td><button class="btn ghost sm" data-davrestore="' + esc(x.name) + '">在线恢复</button></td></tr>').join("") +
          '</tbody></table></div>'
        : empty("远程目录没有 ZIP 备份", "上传一个或检查地址是否正确");
      $("#davListBox").querySelectorAll("[data-davrestore]").forEach(b => b.addEventListener("click", async () => {
        const name = b.dataset.davrestore;
        if(!confirm("从 WebDAV 下载并恢复 " + name + "？将覆盖对应的 data/www 文件。")) return;
        davMsg("正在下载并恢复 " + name + "…");
        try{
          await api("/api/backup/webdav", { action:"restore", name });
          toast("WebDAV 备份恢复完成，正在刷新…");
          setTimeout(() => location.reload(), 900);
        }catch(e){ davMsg("恢复失败：" + e.message, true); }
      }));
      davMsg("远程 ZIP 备份：" + davItems.length + " 个");
    }catch(e){ davMsg("读取失败：" + e.message, true); }
  }
  $("#davList").addEventListener("click", davList);
  $("#davUpload").addEventListener("click", async () => {
    davMsg("正在打包并上传到 WebDAV，请稍候…");
    try{
      const r = await api("/api/backup/webdav", { action:"upload", scope:$("#davScope").value, includeSecrets:$("#davSecrets").checked });
      davMsg("上传成功：" + r.name + "（" + fmtSize(r.size) + "）");
      toast("WebDAV 备份上传成功");
      davList();
    }catch(e){ davMsg("上传失败：" + e.message, true); }
  });
}

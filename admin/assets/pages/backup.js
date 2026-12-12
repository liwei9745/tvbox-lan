/* ============ pages/backup.js：备份中心 ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

export default async function backupPage(root){
  root.innerHTML = '<div class="settings-grid"><div id="cVersions"></div><div id="cFiles"></div></div>';
  await load();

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

    $("#cFiles").innerHTML = card("数据备份",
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
}

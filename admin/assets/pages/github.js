/* ============ pages/github.js：GitHub 同步与推送 ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag } from "../ui.js";

function stateTag(st){
  if(st === "added") return tag("新增", "ok");
  if(st === "modified") return tag("修改", "warn");
  return tag(st, "");
}

export default async function githubPage(root){
  root.innerHTML =
    card("GitHub 仓库",
      '<div id="ghInfo"><div class="hint">读取中…</div></div>' +
      '<div class="row" style="gap:8px;margin-top:12px;flex-wrap:wrap">' +
        '<input id="ghToken" type="password" placeholder="粘贴 GitHub Token（Fine-grained: Contents 读写；或 Classic: repo）" style="flex:1;min-width:240px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn primary sm" id="ghSaveToken">保存 Token</button>' +
        '<button class="btn ghost sm" id="ghForget">清除 Token</button>' +
      '</div>' +
      '<div class="hint" style="margin-top:8px">Token 保存在 NAS 的 data/github.json（仅管理员可读），用于提交推送与 Star；不会发到浏览器以外的地方。</div>',
      '<span class="hint">/api/star</span>') +
    card("提交并推送",
      '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        '<span class="hint" id="ghHead">读取中…</span><span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="ghRefresh">刷新对比</button>' +
      '</div>' +
      '<div id="ghChanges" style="margin-top:10px"><div class="hint">读取中…</div></div>' +
      '<div style="margin-top:12px">' +
        '<label class="field"><span>提交说明（commit message）</span>' +
          '<input id="ghMsg" placeholder="例如：feat: 从工作台同步配置与脚本" value="chore: 从工作台同步更新" style="width:100%;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"></label>' +
      '</div>' +
      '<div class="row" style="gap:8px;margin-top:10px;align-items:center">' +
        '<button class="btn primary" id="ghPush">提交并推送</button>' +
        '<span class="hint">同步范围：admin/、tools/jsdev/、docs/（只增改，不删除远端已有文件）</span>' +
      '</div>' +
      '<div id="ghResult" style="margin-top:10px"></div>',
      '<span class="hint">GitHub Git Data API</span>');

  let STATUS = null;

  async function loadStar(){
    try{
      const r = await api("/api/star");
      const login = r.login || "未登录";
      $("#ghInfo").innerHTML =
        '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
          '<a href="https://github.com/' + esc(r.repo || "") + '" target="_blank" rel="noopener"><b>' + esc(r.repo || "") + "</b></a>" +
          (r.configured ? tag("Token 已配置 · " + login, "ok") : tag("未配置 Token", "bad")) +
          (r.count !== null && r.count !== undefined ? '<span class="hint">★ ' + r.count + "</span>" : "") +
          '<span style="margin-left:auto"></span>' +
          '<button class="btn ghost sm" id="ghStar">' + (r.starred ? "取消 Star" : "Star 仓库") + "</button>" +
        "</div>" +
        (r.error ? '<div class="hint" style="color:var(--bad);margin-top:6px">' + esc(r.error) + "</div>" : "");
      const sb = $("#ghStar");
      if(sb) sb.addEventListener("click", async () => {
        try{
          if(r.starred) await api("/api/star", { action:"unstar" });
          else await api("/api/star", { action:"star" });
          toast(r.starred ? "已取消 Star" : "已 Star"); loadStar();
        }catch(e){ toast(e.message, true); }
      });
    }catch(e){
      $("#ghInfo").innerHTML = '<div class="hint">读取失败：' + esc(e.message) + "</div>";
    }
  }

  async function loadStatus(){
    $("#ghChanges").innerHTML = '<div class="hint">对比中…</div>';
    try{
      const r = await api("/api/github/sync");
      STATUS = r;
      if(!r.ok){
        $("#ghHead").textContent = "对比失败";
        $("#ghChanges").innerHTML = '<div class="hint" style="color:var(--bad)">' + esc(r.error || "读取失败") + "</div>";
        return;
      }
      $("#ghHead").innerHTML = "分支 <b>main</b> · 最近提交 <span class='mono'>" + esc((r.head || "").slice(0, 8)) + "</span>" +
        " · " + esc(fmtTime(r.date * 1000 || r.date)) + " · " + esc((r.message || "").split("\n")[0].slice(0, 60));
      const rows = [];
      (r.added || []).forEach(p => rows.push({ st:"added", p }));
      (r.modified || []).forEach(p => rows.push({ st:"modified", p }));
      let html = "";
      if(!rows.length){
        html += '<div class="row" style="gap:8px"><span class="tag ok">已同步</span><span class="hint">工作台文件与 GitHub 一致，没有待提交变更</span></div>';
      }else{
        html += '<div class="row" style="gap:8px;margin-bottom:8px"><span class="tag warn">待提交 ' + rows.length + ' 个文件</span>' +
          '<span class="hint">新增 ' + (r.added || []).length + " · 修改 " + (r.modified || []).length + "</span></div>" +
          '<div class="scroll" style="overflow:auto;max-height:36vh"><table class="tbl"><thead><tr><th style="width:70px">状态</th><th>文件</th></tr></thead><tbody>' +
          rows.map(x => "<tr><td>" + stateTag(x.st) + '</td><td class="mono" style="word-break:break-all">' + esc(x.p) + "</td></tr>").join("") +
          "</tbody></table></div>";
      }
      const remoteOnly = r.remote_only || [];
      if(remoteOnly.length){
        html += '<details style="margin-top:8px"><summary class="hint">远端独有 ' + remoteOnly.length + ' 个文件（不会删除）</summary>' +
          '<div class="hint mono" style="margin-top:6px;word-break:break-all">' + remoteOnly.map(esc).join("<br>") + "</div></details>";
      }
      $("#ghChanges").innerHTML = html;
      $("#ghPush").disabled = !rows.length || !r.token;
      if(!r.token) $("#ghResult").innerHTML = '<div class="hint" style="color:var(--warn)">还没有配置 Token，先在上方保存后再推送。</div>';
    }catch(e){
      $("#ghChanges").innerHTML = '<div class="hint" style="color:var(--bad)">' + esc(e.message) + "</div>";
    }
  }

  $("#ghSaveToken").addEventListener("click", async () => {
    const token = $("#ghToken").value.trim();
    if(!token) return toast("先粘贴 Token", true);
    try{
      const r = await api("/api/star", { action:"token", token });
      toast("Token 已保存：" + (r.login || ""));
      $("#ghToken").value = "";
      await loadStar(); await loadStatus();
    }catch(e){ toast(e.message, true); }
  });
  $("#ghForget").addEventListener("click", async () => {
    if(!confirm("清除已保存的 GitHub Token？")) return;
    try{ await api("/api/star", { action:"forget" }); toast("已清除"); await loadStar(); await loadStatus(); }
    catch(e){ toast(e.message, true); }
  });
  $("#ghRefresh").addEventListener("click", loadStatus);
  $("#ghPush").addEventListener("click", async () => {
    if(!STATUS || !STATUS.count) return toast("没有待提交变更", true);
    const msg = $("#ghMsg").value.trim() || "chore: 从工作台同步更新";
    if(!confirm("提交并推送 " + STATUS.count + " 个文件到 GitHub？\n\n" + msg)) return;
    const b = $("#ghPush");
    b.disabled = true; b.textContent = "推送中…";
    $("#ghResult").innerHTML = '<div class="hint"><span class="spin"></span> 正在上传并创建提交…</div>';
    try{
      const r = await api("/api/github/sync", { action:"push", message: msg });
      if(r.ok && r.pushed){
        $("#ghResult").innerHTML = '<div class="row" style="gap:8px;flex-wrap:wrap"><span class="tag ok">推送成功</span>' +
          '<span class="hint">' + r.files + ' 个文件 · 提交 <span class="mono">' + esc((r.commit || "").slice(0, 8)) + "</span></span>" +
          '<a href="' + esc(r.url || "") + '" target="_blank" rel="noopener">查看提交 ↗</a></div>';
        toast("已推送到 GitHub");
        await loadStatus();
      }else if(r.ok && !r.pushed){
        toast(r.note || "没有变更"); await loadStatus();
      }else{
        $("#ghResult").innerHTML = '<div class="hint" style="color:var(--bad)">推送失败：' + esc(r.error || "未知错误") + "</div>";
        toast(r.error || "推送失败", true);
      }
    }catch(e){
      $("#ghResult").innerHTML = '<div class="hint" style="color:var(--bad)">推送失败：' + esc(e.message) + "</div>";
      toast(e.message, true);
    }
    b.disabled = false; b.textContent = "提交并推送";
  });

  await loadStar();
  await loadStatus();
}

/* ============ pages/sites.js：源管理（表格视图 + 批量选中） ============ */
import { api, esc, toast, $ , lanOrigin } from "../core.js";
import { card, tag, chips, empty, drawer } from "../ui.js";

const STAGES = [
  { id:"all", label:"全部" }, { id:"promoted", label:"已转正" }, { id:"candidate", label:"候选" },
  { id:"plain", label:"普通" }, { id:"rejected", label:"已拒绝" }
];
let SITES = [];
let SEL = new Set();
let LAST_IDX = -1;
const P = { q:"", stage:"all", group:"" };

export default async function sitesPage(root){
  root.innerHTML =
    card("源列表",
      '<div class="row" style="gap:8px;flex-wrap:wrap">' +
        '<input id="siteQ" placeholder="搜索名称 / key / 分组…" style="flex:1;min-width:200px;max-width:340px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<span class="hint" id="siteCount"></span><span style="margin-left:auto"></span>' +
        '<a class="btn ghost sm" href="#/library">卡片视图</a>' +
        '<button class="btn ghost sm" id="siteReload">刷新</button>' +
      "</div>" +
      '<div id="siteChips" style="margin-top:10px"></div>' +
      '<div id="groupChips" style="margin-top:8px"></div>' +
      '<div class="row" id="selBar" style="gap:6px;flex-wrap:wrap;margin-top:10px;align-items:center">' +
        '<span class="hint" id="selSummary">未选择</span>' +
        '<button class="btn ghost sm" id="selAll">全选筛选结果</button>' +
        '<button class="btn ghost sm" id="selInv">反选</button>' +
        '<button class="btn ghost sm" id="selNone">清空</button>' +
        '<span class="hint">按住 Shift 点击可连选一段</span>' +
        '<span style="margin-left:auto"></span>' +
        '<span id="selActs" class="row" style="gap:4px;display:none">' +
          '<button class="btn ghost sm batch-act" data-act="candidate">加入候选</button>' +
          '<button class="btn primary sm batch-act" data-act="promote">转正</button>' +
          '<button class="btn ghost sm batch-act" data-act="disable">停用</button>' +
          '<button class="btn danger sm batch-act" data-act="delete">删除</button>' +
        "</span>" +
      "</div>" +
      '<div class="scroll" style="overflow:auto;max-height:56vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr>' +
          '<th style="width:28px"><input type="checkbox" id="siteAll" title="全选 / 取消当前筛选结果"></th>' +
          '<th>名称</th><th>key</th><th>分组</th><th>类型</th><th>阶段</th><th>可搜</th><th>操作</th>' +
        "</tr></thead>" +
        '<tbody id="siteBody"></tbody></table></div>' +
      '<div class="row" id="siteBatch" style="display:none;position:sticky;bottom:12px;background:var(--surface-3);border:1px solid var(--line-2);border-radius:12px;padding:10px 14px;margin-top:10px">' +
        '<span class="hint" id="siteSel">已选 0</span><span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="batchClear">清空</button>' +
        '<button class="btn ghost sm batch-act" data-act="candidate">加入候选</button>' +
        '<button class="btn primary sm batch-act" data-act="promote">转正</button>' +
        '<button class="btn ghost sm batch-act" data-act="disable">停用</button>' +
        '<button class="btn danger sm batch-act" data-act="delete">删除</button>' +
      "</div>");

  let t = null;
  $("#siteQ").addEventListener("input", () => {
    clearTimeout(t); t = setTimeout(() => { P.q = $("#siteQ").value.trim(); LAST_IDX = -1; render(); }, 250);
  });
  $("#siteReload").addEventListener("click", () => load());
  $("#selAll").addEventListener("click", () => {
    const rows = filtered();
    rows.forEach(s => SEL.add(s.key));
    toast("已选筛选结果 " + rows.length + " 个");
    render();
  });
  $("#selInv").addEventListener("click", () => {
    const rows = filtered();
    rows.forEach(s => { if(SEL.has(s.key)) SEL.delete(s.key); else SEL.add(s.key); });
    render();
  });
  $("#selNone").addEventListener("click", () => { SEL = new Set(); LAST_IDX = -1; render(); });
  $("#batchClear").addEventListener("click", () => { SEL = new Set(); LAST_IDX = -1; render(); });
  document.querySelectorAll(".batch-act").forEach(b => b.addEventListener("click", () => batch(b.dataset.act)));
  $("#siteAll").addEventListener("change", () => {
    const rows = filtered();
    if($("#siteAll").checked) rows.forEach(s => SEL.add(s.key));
    else rows.forEach(s => SEL.delete(s.key));
    render();
  });
  await load();

  async function load(){
    try{
      const st = await api("/api/state");
      SITES = st.sites || [];
      P.group = "";
      render();
    }catch(e){
      $("#siteBody").innerHTML = '<tr><td colspan="8">' + empty("读取失败", e.message) + "</td></tr>";
    }
  }

  function filtered(){
    const q = P.q.toLowerCase();
    return SITES.filter(s => {
      if(P.stage !== "all" && (s.stage || "plain") !== P.stage) return false;
      if(P.group && (s.group || "") !== P.group) return false;
      if(!q) return true;
      return [s.name, s.key, s.group].some(v => String(v || "").toLowerCase().includes(q));
    });
  }

  function syncSel(){
    const rows = filtered();
    const vis = rows.map(s => s.key);
    const selVis = vis.filter(k => SEL.has(k)).length;
    const batch = $("#siteBatch");
    batch.style.display = SEL.size ? "" : "none";
    $("#siteSel").textContent = "已选 " + SEL.size + " 个";
    $("#selSummary").textContent = SEL.size
      ? ("已选 " + SEL.size + " 个（当前筛选 " + rows.length + " 个中已选 " + selVis + " 个）")
      : ("未选择 · 当前筛选 " + rows.length + " 个");
    $("#selActs").style.display = SEL.size ? "" : "none";
    const all = $("#siteAll");
    if(all){
      all.checked = rows.length > 0 && selVis === rows.length;
      all.indeterminate = selVis > 0 && selVis < rows.length;
    }
  }

  function render(){
    const groups = Array.from(new Set(SITES.map(s => s.group || "未分组")));
    const stageCount = (id) => id === "all" ? SITES.length : SITES.filter(s => (s.stage || "plain") === id).length;
    $("#siteChips").innerHTML = chips(STAGES.map(s => ({ id:s.id, label:s.label, count: stageCount(s.id) })), P.stage);
    $("#siteChips").querySelectorAll("[data-chip]").forEach(b => b.addEventListener("click", () => {
      P.stage = b.dataset.chip; LAST_IDX = -1; render();
    }));
    $("#groupChips").innerHTML = chips([{ id:"", label:"全部分组" }].concat(groups.map(g => ({ id:g, label:g }))), P.group);
    $("#groupChips").querySelectorAll("[data-chip]").forEach(b => b.addEventListener("click", () => {
      P.group = b.dataset.chip; LAST_IDX = -1; render();
    }));

    const rows = filtered();
    $("#siteCount").textContent = "显示 " + rows.length + " / " + SITES.length;
    $("#siteBody").innerHTML = rows.length ? rows.map((s, idx) =>
      "<tr>" +
        '<td><input type="checkbox" class="scb" data-k="' + esc(s.key) + '" data-i="' + idx + '"' + (SEL.has(s.key) ? " checked" : "") + "></td>" +
        '<td><b>' + esc(s.name) + "</b></td>" +
        '<td class="mono hint">' + esc(s.key) + "</td>" +
        "<td>" + esc(s.group || "-") + "</td>" +
        "<td>" + tag(typeName(s)) + "</td>" +
        "<td>" + tag(stageName(s.stage), s.stage === "promoted" ? "ok" : s.stage === "rejected" ? "bad" : "") + "</td>" +
        "<td>" + (s.searchable ? "✓" : "×") + "</td>" +
        '<td><div class="row" style="gap:4px">' +
          '<button class="btn ghost sm" data-edit="' + esc(s.key) + '">编辑</button>' +
          '<button class="btn ghost sm" data-cfg="' + esc(s.key) + '">接口</button>' +
          '<button class="btn ghost sm" data-off="' + esc(s.key) + '">停用</button>' +
        "</div></td></tr>").join("")
      : '<tr><td colspan="8">' + empty("没有匹配的源", "换个筛选条件试试") + "</td></tr>";

    $("#siteBody").querySelectorAll(".scb").forEach(cb => cb.addEventListener("click", (e) => {
      const idx = parseInt(cb.dataset.i, 10);
      const target = !SEL.has(cb.dataset.k);
      if(e.shiftKey && LAST_IDX >= 0 && LAST_IDX < rows.length){
        const a = Math.min(LAST_IDX, idx), b = Math.max(LAST_IDX, idx);
        for(let i = a; i <= b; i++){
          if(target) SEL.add(rows[i].key); else SEL.delete(rows[i].key);
        }
        toast("已连选 " + (b - a + 1) + " 个");
      }else{
        if(target) SEL.add(cb.dataset.k); else SEL.delete(cb.dataset.k);
      }
      LAST_IDX = idx;
      render();
    }));
    $("#siteBody").querySelectorAll("[data-edit]").forEach(b => b.addEventListener("click", () => edit(SITES.find(x => x.key === b.dataset.edit))));
    $("#siteBody").querySelectorAll("[data-cfg]").forEach(b => b.addEventListener("click", () => {
      copy(lanOrigin() + "/api/cfg/one?key=" + b.dataset.cfg); toast("已复制单源接口");
    }));
    $("#siteBody").querySelectorAll("[data-off]").forEach(b => b.addEventListener("click", async () => {
      if(!confirm("停用这个源？")) return;
      try{ await api("/api/sites", { action:"disable", key: b.dataset.off }); toast("已停用"); load(); }
      catch(e){ toast(e.message, true); }
    }));
    syncSel();
  }

  async function batch(action){
    if(!SEL.size) return toast("先勾选", true);
    const keys = [...SEL];
    const labels = { candidate:"加入候选", promote:"转正", disable:"停用", delete:"删除" };
    const label = labels[action] || action;
    if(action === "delete"){
      if(!confirm("删除选中的 " + keys.length + " 个源？此操作不可撤销（有备份可恢复）")) return;
      try{
        const r = await api("/api/sites/bulk", { action:"delete", keys, confirm:true });
        toast("已删除 " + (r.deleted || 0) + " 个源");
      }catch(e){ toast(e.message, true); return; }
    }else if(action === "disable"){
      if(!confirm("停用选中的 " + keys.length + " 个源？停用后不再发布，可在停用列表恢复")) return;
      try{
        const r = await api("/api/sites/bulk", { action:"disable", keys });
        toast("已停用 " + (r.moved || 0) + " 个源");
      }catch(e){ toast(e.message, true); return; }
    }else if(action === "promote"){
      if(!confirm("把选中的 " + keys.length + " 个源转正到发布配置？")) return;
      try{
        await api("/api/stage", { action:"promote", keys, view:"ok" });
        toast("已转正 " + keys.length + " 个源");
      }catch(e){ toast(e.message, true); return; }
    }else if(action === "candidate"){
      try{
        await api("/api/stage", { action:"candidate", keys });
        toast("已加入候选 " + keys.length + " 个源");
      }catch(e){ toast(e.message, true); return; }
    }
    SEL = new Set(); LAST_IDX = -1;
    await load();
  }

  function edit(s){
    if(!s) return;
    let dirty = false;
    const d = drawer({
      title: "编辑 · " + s.name,
      body: '<label class="field"><span>名称</span><input id="edName" value="' + esc(s.name) + '"></label>' +
            '<label class="field"><span>分组</span><input id="edGroup" value="' + esc(s.group || "") + '"></label>' +
            '<label class="row" style="gap:8px"><input type="checkbox" id="edSearch"' + (s.searchable ? " checked" : "") + "><span>参与搜索</span></label>" +
            '<div class="hint mono" style="word-break:break-all">' + esc(s.api) + "</div>",
      foot: '<button class="btn ghost" data-x>取消</button><button class="btn primary" data-save>保存</button>'
    });
    d.el.querySelectorAll("input").forEach(i => i.addEventListener("input", () => dirty = true));
    d.el.querySelector("[data-x]").addEventListener("click", () => { if(dirty && !confirm("有未保存修改，确定关闭？")) return; d.close(); });
    d.el.querySelector("[data-save]").addEventListener("click", async () => {
      try{
        await api("/api/sites", { action:"update", key: s.key,
          name: d.el.querySelector("#edName").value.trim(),
          group: d.el.querySelector("#edGroup").value.trim(),
          searchable: d.el.querySelector("#edSearch").checked ? 1 : 0 });
        toast("已保存"); d.close(); load();
      }catch(e){ toast(e.message, true); }
    });
  }
}

function typeName(s){
  const k = String(s.key || ""), api = String(s.api || "");
  if(k.startsWith("cms_")) return "CMS";
  if(k.startsWith("js_") || api.endsWith(".js")) return "JS";
  if(k.startsWith("cfx_")) return "扩展";
  if(k.startsWith("jar_")) return "jar";
  if(api.endsWith(".py")) return "py";
  if(s.type === 1) return "CMS";
  return "py";
}
function stageName(s){ return { promoted:"已转正", candidate:"候选", rejected:"已拒绝", plain:"普通" }[s] || "普通"; }
function copy(text){
  if(navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
}

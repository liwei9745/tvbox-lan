/* ============ pages/library.js：资源库 ============ */
import { api, esc, fmtTime, toast, state, $ , lanOrigin } from "../core.js";
import { card, tag, chips, skeletonRows, empty, drawer } from "../ui.js";
import { sparkline } from "../sparkline.js";

const FILTERS = [
  { id:"all", label:"全部" }, { id:"ok", label:"可用" }, { id:"client", label:"可解析" },
  { id:"pan", label:"网盘" }, { id:"dead", label:"失效" }, { id:"untested", label:"未检测" }
];
const SORTS = [
  { id:"name", label:"按名称" }, { id:"rate", label:"按可用率" }, { id:"health", label:"按健康分" }, { id:"stage", label:"按状态" }
];
const P = { q:"", f:"all", sort:"name", page:1, size:24, tag:"", js:"", mn:"" };
let SEL = new Set();
let CUR = [];

function readState(){
  const p = new URLSearchParams(location.hash.split("?")[1] || "");
  P.q = p.get("q") || "";
  P.f = FILTERS.some(x => x.id === p.get("f")) ? p.get("f") : "all";
  P.sort = SORTS.some(x => x.id === p.get("sort")) ? p.get("sort") : "name";
  P.page = Math.max(1, parseInt(p.get("page") || "1", 10) || 1);
  P.tag = p.get("tag") || "";
  P.js = p.get("js") || "";
  P.mn = p.get("mn") || "";
}
function writeState(){
  const p = new URLSearchParams();
  if(P.q) p.set("q", P.q);
  if(P.f !== "all") p.set("f", P.f);
  if(P.sort !== "name") p.set("sort", P.sort);
  if(P.page > 1) p.set("page", String(P.page));
  if(P.tag) p.set("tag", P.tag);
  if(P.js) p.set("js", P.js);
  if(P.mn) p.set("mn", P.mn);
  history.replaceState({}, "", "#/library" + (p.toString() ? "?" + p.toString() : ""));
}

function healthTag(it){
  const st = it.healthStatus || "unknown";
  const sc = it.healthScore;
  if(st === "unknown" || sc === null || sc === undefined){
    return '<span class="tag" title="健康分（影子模式，仅展示/排序，不参与发布）">健康 —</span>';
  }
  const cls = st === "good" ? "ok" : st === "warn" ? "warn" : "bad";
  return '<span class="tag ' + cls + '" title="健康分（影子模式，仅展示/排序，不参与发布）">健康 ' + sc + "</span>";
}

function healthDetail(it){
  const b = it.healthBreakdown || {};
  if(!b || !b.samples) return "暂无维度样本（需先检测一次）";
  const rec = Number(b.play_recency || 0);
  return "成功权重 " + (b.weighted_success || 0) + " / 失败权重 " + (b.weighted_fail || 0) +
    " · 基础 " + (b.base || 0) + " · 命中奖励 +" + (b.search_count_bonus || 0) +
    " · 搜索延迟 -" + (b.search_latency_penalty || 0) + " · 详情延迟 -" + (b.detail_latency_penalty || 0) +
    " · 最近播放 " + (rec >= 0 ? "+" : "") + rec + " · 样本 " + b.samples;
}

export default async function libraryPage(root){
  readState(); SEL = new Set();
  root.innerHTML =
    '<div class="card">' +
      '<div class="row" style="gap:8px">' +
        '<input type="search" id="libQ" placeholder="搜索名称或 key…" style="flex:1;min-width:200px;max-width:380px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<select id="libSort" style="padding:9px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          SORTS.map(s => '<option value="' + s.id + '">' + s.label + "</option>").join("") +
        "</select>" +
        '<select id="libTag" title="按来源筛选" style="padding:9px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          '<option value="">全部来源</option>' +
        "</select>" +
        '<span id="libTagOps" class="row" style="gap:4px"></span>' +
        '<select id="libJs" title="按 JS 判定筛选" style="padding:9px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          '<option value="">全部JS判定</option>' +
        "</select>" +
        '<select id="libMn" title="按外部拨测筛选" style="padding:9px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          '<option value="">全部拨测结论</option>' +
        "</select>" +
        '<span id="libJsOps" class="row" style="gap:4px"></span>' +
        '<span class="hint" id="libCount"></span>' +
        '<span style="margin-left:auto"></span>' +
        '<a class="btn ghost" href="#/sites" title="表格视图（批量启停/删除）">表格视图</a>' +
        '<button class="btn ghost" id="libSelAllTop" title="全选当前页的源">全选本页</button>' +
        '<button class="btn ghost" id="libRefresh">刷新</button>' +
      "</div>" +
      '<div id="libChips" style="margin-top:10px"></div>' +
    "</div>" +
    '<div class="tv-list-tools tv-only"><span class="hint" id="tvLibHint"></span><button class="btn ghost" type="button" id="tvShowAllLib" aria-expanded="false">显示本页全部</button></div>' +
    '<div id="libGrid" class="lib-grid"></div>' +
    '<div class="row" id="libPager" style="justify-content:center"></div>' +
    '<div class="row" id="libBatch" style="display:none;position:sticky;bottom:12px;background:var(--surface-3);border:1px solid var(--line-2);border-radius:12px;padding:10px 14px">' +
      '<span class="hint" id="libSelCount">已选 0</span><span style="margin-left:auto"></span>' +
      '<button class="btn ghost sm" id="libSelClear">清空</button>' +
      '<button class="btn ghost sm" id="libSelCand">加入候选</button>' +
      '<button class="btn primary sm" id="libSelProm">转正</button>' +
      '<button class="btn danger sm" id="libSelDel">删除所选</button>' +
    "</div>";

  const q = $("#libQ"); q.value = P.q;
  $("#libSort").value = P.sort;
  let t = null;
  q.addEventListener("input", () => {
    clearTimeout(t);
    t = setTimeout(() => { P.q = q.value.trim(); P.page = 1; writeState(); load(); }, 300);
  });
  q.addEventListener("keydown", (e) => { if(e.key === "Enter"){ P.q = q.value.trim(); P.page = 1; writeState(); load(); } });
  $("#libSort").addEventListener("change", (e) => { P.sort = e.target.value; P.page = 1; writeState(); load(); });
  $("#libRefresh").addEventListener("click", () => load());
  const tvShowLib = $("#tvShowAllLib");
  if(tvShowLib) tvShowLib.addEventListener("click", () => {
    const gridEl = $("#libGrid"); if(!gridEl) return;
    const open = gridEl.classList.toggle("tv-show-all");
    const n = tvShowLib.dataset.count || "";
    tvShowLib.setAttribute("aria-expanded", open ? "true" : "false");
    tvShowLib.textContent = open ? "收起列表" : "显示本页全部（" + n + "）";
    const hint = $("#tvLibHint");
    if(hint) hint.textContent = open ? "已显示本页全部 " + n + " 个" : "TV 精简视图：默认显示前 6 个，共 " + n + " 个";
  });
  $("#libJs").addEventListener("change", (e) => { P.js = e.target.value; P.page = 1; writeState(); load(); });
  $("#libMn").addEventListener("change", (e) => { P.mn = e.target.value; P.page = 1; writeState(); load(); });
  $("#libSelClear").addEventListener("click", () => { SEL = new Set(); renderSel(); });
  $("#libSelAllTop").addEventListener("click", () => {
    if(!CUR.length){ toast("当前页没有源", true); return; }
    SEL = new Set(CUR.map(x => x.key));
    document.querySelectorAll(".lib-cb").forEach(cb => { cb.checked = true; });
    renderSel();
    toast("已选本页 " + SEL.size + " 个");
  });
  $("#libSelDel").addEventListener("click", async () => {
    if(!SEL.size) return toast("先勾选", true);
    if(!confirm("删除选中的 " + SEL.size + " 个源？此操作不可撤销（有备份可恢复）")) return;
    try{
      const r = await api("/api/sites/bulk", { action:"delete", keys:[...SEL], confirm:true });
      toast("已删除 " + (r.deleted || 0) + " 个源");
      SEL = new Set(); load();
    }catch(e){ toast(e.message, true); }
  });
  $("#libSelCand").addEventListener("click", async () => {
    if(!SEL.size) return toast("先勾选", true);
    await api("/api/stage", { action:"candidate", keys:[...SEL] });
    toast("已加入候选 " + SEL.size); SEL = new Set(); load();
  });
  $("#libSelProm").addEventListener("click", async () => {
    if(!SEL.size) return toast("先勾选", true);
    if(!confirm("把选中的 " + SEL.size + " 个源转正到平衡版？")) return;
    await api("/api/stage", { action:"promote", keys:[...SEL], view:"ok" });
    toast("已转正 " + SEL.size); SEL = new Set(); load();
  });

  await load();

  async function load(){
    const grid = $("#libGrid");
    grid.innerHTML = '<div class="card" style="grid-column:1/-1">' +
      '<table class="tbl"><tbody>' + skeletonRows(3, 4) + "</tbody></table></div>";
    try{
      const qs = "?q=" + encodeURIComponent(P.q) + "&f=" + P.f + "&sort=" + P.sort +
                 "&tag=" + encodeURIComponent(P.tag) +
                 "&js=" + encodeURIComponent(P.js) +
                 "&mn=" + encodeURIComponent(P.mn) +
                 "&page=" + P.page + "&size=" + P.size;
      const d = await api("/api/library" + qs);
      const counts = d.counts || {};
      $("#libChips").innerHTML = chips(FILTERS.map(f => ({
        id:f.id, label:f.label,
        count: f.id === "all" ? counts.total : (counts[f.id] === undefined ? 0 : counts[f.id])
      })), P.f, null);
      $("#libChips").querySelectorAll("[data-chip]").forEach(b => b.addEventListener("click", () => {
        P.f = b.dataset.chip; P.page = 1; writeState(); load();
      }));
      const tagSel = $("#libTag");
      if(tagSel){
        const tags = d.tags || [];
        tagSel.innerHTML = '<option value="">全部来源</option>' +
          tags.map(t => '<option value="' + esc(t.tag) + '"' + (P.tag === t.tag ? " selected" : "") + ">" + esc(t.tag) + "（" + t.count + "）</option>").join("");
      }
      const jsSel = $("#libJs");
      const jsCounts = d.js_counts || {};
      if(jsSel){
        const LAB = { ok_full:"全通过", catpaw_ok:"猫爪服务可用", home_only:"仅首页", needs_proxy:"需代理", not_spider:"非JS爬虫", timeout:"JS超时" };
        jsSel.innerHTML = '<option value="">全部JS判定</option>' +
          Object.keys(jsCounts).map(k => '<option value="' + k + '"' + (P.js === k ? " selected" : "") + ">" +
            (LAB[k] || k) + "（" + jsCounts[k] + "）</option>").join("");
      }
      const jsOps = $("#libJsOps");
      if(jsOps){
        jsOps.innerHTML = P.js ? (
          '<button class="btn ghost sm" id="jsVerdictPromote">该判定全部转正</button>' +
          '<button class="btn ghost sm" id="jsVerdictDemote">该判定全部降级</button>' +
          '<button class="btn danger sm" id="jsVerdictDelete">该判定全部删除</button>') : "";
        const runVerdict = async (op, text) => {
          if(text && !confirm(text)) return;
          try{
            const r = await api("/api/sites", { action:"verdict_batch", verdict:P.js, op, confirm: op === "delete" });
            toast("已处理 " + (r.count || 0) + " 个");
            if(op !== "preview") load();
          }catch(e){ toast(e.message, true); }
        };
        $("#jsVerdictPromote")?.addEventListener("click", () => runVerdict("promote", "把判定为 " + P.js + " 的源全部转正？"));
        $("#jsVerdictDemote")?.addEventListener("click", () => runVerdict("demote"));
        $("#jsVerdictDelete")?.addEventListener("click", () => runVerdict("delete", "删除判定为 " + P.js + " 的所有源？不可撤销"));
      }
      const mnSel = $("#libMn");
      const mnCounts = d.mn_counts || {};
      if(mnSel){
        const MNLAB = { ok:"外部全通", overseas:"仅海外可达", partial:"部分可达", fail:"外部全挂" };
        const MNORDER = ["ok", "overseas", "partial", "fail"];
        mnSel.innerHTML = '<option value="">全部拨测结论</option>' +
          MNORDER.map(k => '<option value="' + k + '"' + (P.mn === k ? " selected" : "") + ">" +
            (MNLAB[k] || k) + "（" + (mnCounts[k] || 0) + "）</option>").join("");
      }
      const ops = $("#libTagOps");
      if(ops){
        ops.innerHTML = P.tag ? (
          '<button class="btn ghost sm" id="tagExport">导出该来源</button>' +
          '<button class="btn ghost sm" id="tagCheck">本来源全部检测</button>' +
          '<button class="btn ghost sm" id="tagPromote">全部转正</button>' +
          '<button class="btn danger sm" id="tagDelete">全部删除</button>') : "";
        const tag = P.tag;
        const runOp = async (op, confirmText) => {
          if(confirmText && !confirm(confirmText)) return;
          try{
            const r = await api("/api/sites", { action:"tag_batch", tag, op, confirm: op === "delete" });
            toast(op === "check" ? ("已开始检测 " + (r.count || 0) + " 个") : ("已处理 " + (r.count || 0) + " 个"));
            if(op !== "check") load();
          }catch(e){ toast(e.message, true); }
        };
        $("#tagExport")?.addEventListener("click", () => { location.href = "/api/export?fmt=tvbox&tag=" + encodeURIComponent(tag); });
        $("#tagCheck")?.addEventListener("click", () => runOp("check"));
        $("#tagPromote")?.addEventListener("click", () => runOp("promote", "把这个来源的 " + (d.total || 0) + " 个源全部转正？"));
        $("#tagDelete")?.addEventListener("click", () => runOp("delete", "删除这个来源的 " + (d.total || 0) + " 个源？此操作不可撤销"));
      }
      $("#libCount").textContent = "共 " + (d.total || 0) + " 个 · 第 " + (d.page || 1) + "/" + (d.pageCount || 1) + " 页";
      const items = d.items || [];
      CUR = items;
      grid.innerHTML = items.length ? items.map(cardHtml).join("")
        : '<div class="card" style="grid-column:1/-1">' + empty("没有匹配的源", "试试换个关键词或筛选条件") + "</div>";
      wire(items);
      pager(d);
    }catch(e){
      grid.innerHTML = '<div class="card" style="grid-column:1/-1">' + empty("加载失败", e.message) + "</div>";
      syncTvLibTools(0);
    }
    renderSel();
  }

  function cardHtml(it){
    const st = it.status || "untested";
    const tone = st === "ok" ? "ok" : st === "pan" ? "info" : st === "client" ? "warn" : st === "untested" ? "" : "bad";
    const stageTxt = it.stage === "promoted" ? "已转正" : it.stage === "candidate" ? "候选" : it.stage === "rejected" ? "已拒绝" : "普通";
    return '<article class="lib-card" data-k="' + esc(it.key) + '">' +
      '<label class="lib-check"><input type="checkbox" class="lib-cb" data-k="' + esc(it.key) + '"' + (SEL.has(it.key) ? " checked" : "") + "></label>" +
      '<div class="lib-head"><span class="led ' + (st === "ok" ? "on" : st === "dead" ? "bad" : "busy") + '"></span>' +
        '<b title="' + esc(it.name) + '">' + esc(it.name) + "</b>" +
        '<span class="tag ' + tone + '" style="margin-left:auto">' + esc(statusText(st)) + "</span></div>" +
      '<div class="hint mono lib-key">' + esc(it.key) + "</div>" +
      '<div class="row" style="gap:6px;margin-top:8px">' +
        '<span class="tag">' + esc(stageTxt) + "</span>" +
        (it.tag ? '<span class="tag" title="爬取来源">' + esc(it.tag) + "</span>" : "") +
        (it.js_verdict === "catpaw_ok" ? '<span class="tag ok" title="JS 源检测结论">猫爪服务可用</span>' : "") +
        (it.js_verdict && it.js_verdict !== "ok_full" && it.js_verdict !== "catpaw_ok" ? '<span class="tag warn" title="JS 源检测结论">' +
          ({ needs_proxy:"JS需代理", home_only:"JS仅首页", not_spider:"非JS爬虫", timeout:"JS超时" }[it.js_verdict] || it.js_verdict) + "</span>" : "") +
        '<span class="tag ' + (it.rate >= 90 ? "ok" : it.rate >= 50 ? "warn" : "bad") + '">' + (it.rate || 0) + "%</span>" +
        healthTag(it) +
        (it.mn_tag ? '<span class="tag ' + (it.mn_code === "ok" ? "ok" : it.mn_code === "fail" ? "bad" : "warn") + '" title="外部拨测 ' + (it.mn_ok || 0) + "/" + (it.mn_total || 0) + '">' + esc(it.mn_tag) + " " + (it.mn_ok || 0) + "/" + (it.mn_total || 0) + "</span>" : "") +
        (it.pan ? '<span class="tag warn">网盘</span>' : "") +
      "</div>" +
      (it.error ? '<div class="hint lib-err" title="' + esc(it.error) + '">' + esc(it.error) + "</div>" : "") +
      '<div class="row lib-acts" style="gap:4px;margin-top:10px">' +
        '<button class="btn ghost sm" data-detail="' + esc(it.key) + '">详情</button>' +
        '<button class="btn ghost sm tv-secondary" data-edit="' + esc(it.key) + '">编辑</button>' +
        '<button class="btn ghost sm tv-secondary" data-copy="' + esc(it.url || "") + '">复制接口</button>' +
        '<button class="btn ghost sm tv-secondary" data-mn="' + esc(it.key) + '" title="用 Globalping 从中国/香港/日本/美国节点拨测">拨测</button>' +
        '<button class="btn ghost sm tv-secondary" data-del="' + esc(it.key) + '" title="删除这个源">删除</button>' +
        '<button class="btn sm tv-secondary" data-promo="' + esc(it.key) + '" style="margin-left:auto">' + (it.stage === "promoted" ? "已转正" : "转正") + "</button>" +
        '<button class="btn ghost sm tv-action-more" type="button" data-tv-more aria-expanded="false">更多</button>' +
      "</div></article>";
  }

  function statusText(st){
    return { ok:"可用", client:"可解析", pan:"网盘", dead:"失效", untested:"未检测" }[st] || st;
  }

  /* TV 精简视图：每页默认显示前 6 张卡，可展开本页全部；非 TV 下工具条被隐藏。 */
  function syncTvLibTools(n){
    const grid = $("#libGrid"), btn = $("#tvShowAllLib"), hint = $("#tvLibHint");
    if(grid) grid.classList.remove("tv-show-all");
    if(!btn) return;
    btn.dataset.count = String(n);
    btn.setAttribute("aria-expanded", "false");
    btn.textContent = "显示本页全部（" + n + "）";
    btn.style.display = n > 6 ? "" : "none";
    if(hint) hint.textContent = n > 6 ? "TV 精简视图：默认显示前 6 个，共 " + n + " 个" : "";
  }
  function wire(items){
    syncTvLibTools(items.length);
    const byKey = {};
    items.forEach(it => byKey[it.key] = it);
    $("#libGrid").querySelectorAll("[data-detail]").forEach(b => b.addEventListener("click", () => openDetail(byKey[b.dataset.detail])));
    $("#libGrid").querySelectorAll("[data-edit]").forEach(b => b.addEventListener("click", () => openEdit(byKey[b.dataset.edit])));
    $("#libGrid").querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", () => {
      copyText(lanOrigin() + b.dataset.copy); toast("已复制单源接口");
    }));
    $("#libGrid").querySelectorAll("[data-mn]").forEach(b => b.addEventListener("click", async (e) => {
      e.stopPropagation();
      const k = b.dataset.mn;
      b.disabled = true; b.textContent = "拨测中…";
      try{
        const r = await api("/api/multinode/one", { key: k });
        if(!r || !r.ok){ toast((r && r.error) || "拨测失败", true); b.disabled = false; b.textContent = "拨测"; return; }
        toast("拨测完成：" + (r.verdict === "all_ok" ? "外部全通" : r.verdict === "partial" ? "部分可达" : "外部全挂") + "（" + (r.ok || 0) + "/" + (r.total || 0) + "）");
        load();
      }catch(err){ toast(err.message, true); b.disabled = false; b.textContent = "拨测"; }
    }));
    $("#libGrid").querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async (e) => {
      e.stopPropagation();
      const k = b.dataset.del;
      if(!confirm("删除这个源？不可撤销（有备份可恢复）")) return;
      try{
        const r = await api("/api/sites/bulk", { action:"delete", keys:[k], confirm:true });
        toast("已删除 " + (r.deleted || 0) + " 个源"); load();
      }catch(err){ toast(err.message, true); }
    }));
    $("#libGrid").querySelectorAll("[data-promo]").forEach(b => b.addEventListener("click", async (e) => {
      e.stopPropagation();
      const k = b.dataset.promo;
      await api("/api/stage", { action:"promote", keys:[k], view:"ok" });
      toast("已转正"); load();
    }));
    $("#libGrid").querySelectorAll(".lib-cb").forEach(cb => cb.addEventListener("change", () => {
      if(cb.checked) SEL.add(cb.dataset.k); else SEL.delete(cb.dataset.k);
      renderSel();
    }));
    $("#libGrid").querySelectorAll(".lib-card").forEach(c => c.addEventListener("click", (e) => {
      if(e.target.closest("button,label,input")) return;
      openDetail(byKey[c.dataset.k]);
    }));
  }

  function pager(d){
    const box = $("#libPager");
    const n = d.pageCount || 1, cur = d.page || 1;
    if(n <= 1){ box.innerHTML = ""; return; }
    const btn = (label, page, dis, on) =>
      '<button class="btn' + (on ? " primary" : " ghost") + ' sm" ' + (dis ? "disabled" : "") +
      ' data-page="' + page + '">' + label + "</button>";
    let html = btn("上一页", cur - 1, cur <= 1) ;
    const from = Math.max(1, cur - 2), to = Math.min(n, cur + 2);
    for(let i = from; i <= to; i++) html += btn(String(i), i, false, i === cur);
    html += btn("下一页", cur + 1, cur >= n);
    box.innerHTML = html;
    box.querySelectorAll("[data-page]").forEach(b => b.addEventListener("click", () => {
      P.page = parseInt(b.dataset.page, 10); writeState(); load();
      window.scrollTo({ top:0, behavior:"smooth" });
    }));
  }

  function renderSel(){
    $("#libBatch").style.display = SEL.size ? "" : "none";
    $("#libSelCount").textContent = "已选 " + SEL.size;
  }
}

function trendHtml(tr){
  if(!tr || !Array.isArray(tr.points) || !tr.points.length){
    return '<div class="hint">暂无历史快照（v0.5.0 起每日积累）</div>';
  }
  const delta = Number(tr.delta || 0);
  const color = delta > 0 ? "#35c98a" : delta < 0 ? "#ff6b6b" : "#5b8cff";
  const pts = tr.points;
  return '<div class="row" style="gap:10px;align-items:center;flex-wrap:wrap">' + sparkline(pts, { width: 160, height: 34, color }) +
    '<span class="hint">' + (delta > 0 ? "↑ +" : delta < 0 ? "↓ " : "") + delta.toFixed(1) + "（" + pts.length + " 天）</span></div>" +
    '<div class="hint" style="margin-top:4px">' + esc(pts[0].date) + " → " + esc(pts[pts.length - 1].date) + "</div>";
}

async function openDetail(it){
  const d = drawer({ title: it.name || it.key, body: '<div class="hint">读取中…</div>' });
  try{
    const [eng, st, tr] = await Promise.all([api("/api/engine"), api("/api/state"),
      api("/api/health/trend?key=" + encodeURIComponent(it.key) + "&days=30").catch(() => null)]);
    const e = (eng.items || {})[it.key] || {};
    const site = (st.sites || []).find(x => x.key === it.key) || {};
    d.body.innerHTML =
      '<div class="row" style="gap:8px">' +
        '<span class="tag ' + (it.status === "ok" ? "ok" : it.status === "dead" ? "bad" : "warn") + '">' + esc(it.status) + "</span>" +
        '<span class="tag">' + esc(it.stage || "plain") + "</span>" +
        '<span class="tag">可用率 ' + (it.rate || 0) + "%</span>" +
        healthTag(it) + "</div>" +
      '<div class="field"><span>健康分（影子模式）</span><div>' + esc(healthDetail(it)) + "</div></div>" +
      '<div class="field"><span>健康趋势（30 天）</span><div>' + trendHtml(tr) + "</div></div>" +
      '<div class="field"><span>key</span><div class="mono">' + esc(it.key) + "</div></div>" +
      '<div class="field"><span>分组</span><div>' + esc(site.group || "-") + "</div></div>" +
      '<div class="field"><span>接口</span><div class="mono" style="word-break:break-all">' + esc(site.api || "-") + "</div></div>" +
      (e.direct ? '<div class="field"><span>播放地址</span><div class="mono" style="word-break:break-all">' + esc(e.direct) + "</div></div>" : "") +
      (e.error ? '<div class="field"><span>最近失败原因</span><div style="color:var(--warn)">' + esc(e.error) + "</div></div>" : "") +
      '<div class="field"><span>可用率</span><div>' + (e.rate || 0) + "% · 引擎 " + (e.engine_ok ? "通过" : "未通过") + "</div></div>" +
      '<div class="row" style="gap:8px"><button class="btn ghost" data-copy2>复制单源接口</button><a class="btn ghost sm" href="#/trends">查看健康趋势</a></div>';
    d.body.querySelector("[data-copy2]").addEventListener("click", () => {
      copyText(lanOrigin() + (it.url || "")); toast("已复制");
    });
  }catch(e){ d.body.innerHTML = empty("读取失败", e.message); }
}

async function openEdit(it){
  const st = await api("/api/state").catch(() => ({ sites:[] }));
  const site = (st.sites || []).find(x => x.key === it.key) || {};
  let dirty = false;
  const d = drawer({
    title: "编辑 · " + (it.name || it.key),
    body:
      '<label class="field"><span>名称</span><input id="edName" value="' + esc(site.name || it.name || "") + '"></label>' +
      '<label class="field"><span>分组</span><input id="edGroup" value="' + esc(site.group || "") + '" placeholder="例如 影视 / 短剧 / CMS"></label>' +
      '<label class="row" style="gap:8px"><input type="checkbox" id="edSearch"' + (site.searchable ? " checked" : "") + "><span>参与搜索</span></label>",
    foot: '<button class="btn ghost" data-x>取消</button><button class="btn primary" data-save>保存</button>'
  });
  d.el.querySelectorAll("input").forEach(i => i.addEventListener("input", () => dirty = true));
  d.el.querySelector("[data-x]").addEventListener("click", () => {
    if(dirty && !confirm("有未保存的修改，确定关闭？")) return;
    d.close();
  });
  d.el.querySelector("[data-save]").addEventListener("click", async () => {
    try{
      await api("/api/sites", { action:"update", key: it.key,
        name: d.el.querySelector("#edName").value.trim(),
        group: d.el.querySelector("#edGroup").value.trim(),
        searchable: d.el.querySelector("#edSearch").checked ? 1 : 0 });
      toast("已保存"); d.close(); loadLibraryAfterEdit();
    }catch(e){ toast(e.message, true); }
  });
}

function loadLibraryAfterEdit(){
  const m = document.querySelector("#libRefresh");
  if(m) m.click();
}

function copyText(text){
  if(navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
  else { const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove(); }
}

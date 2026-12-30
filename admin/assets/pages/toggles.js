/* ============ pages/toggles.js：源开关（启用 / 停用） ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

function kindOf(key){
  const k = String(key || "");
  if(k.startsWith("py_")) return "py";
  if(k.startsWith("cms_")) return "CMS";
  if(k.startsWith("js_")) return "JS";
  if(k.startsWith("jar_")) return "jar";
  if(k.startsWith("csp_")) return "csp";
  return "其他";
}

export default async function togglesPage(root, tvReady){
  root.innerHTML =
    card("源开关",
      '<div class="hint" style="margin-bottom:10px;line-height:1.6">这里列出 <b>已启用</b> 和 <b>已停用</b> 的全部源。打开开关即启用（会重新进入 TVBox / OK影视 / 天光云影 / ArcaneTV 等发布配置），关闭即停用（不再发布）。从「导入源 → 从地址导入」导入 ArcaneTV 的 JSON 配置后，里面的源也会出现在这里。</div>' +
      '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        '<input id="tgQ" aria-label="搜索源名称、标识或分组" data-tv-down="#tgList [data-tg]:enabled" placeholder="搜索名称 / key / 分组…" style="flex:1;min-width:200px;max-width:320px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button id="tgClear" type="button" class="btn ghost sm tv-only" hidden>清空搜索</button>' +
        '<div class="seg" id="tgSeg">' +
          '<button class="seg-btn on" data-f="all">全部</button>' +
          '<button class="seg-btn" data-f="enabled">已启用</button>' +
          '<button class="seg-btn" data-f="disabled" data-tv-right="#tgReload">已停用</button>' +
        '</div>' +
        '<span class="hint" id="tgStats">读取中…</span>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="tgReload" data-tv-left="#tgSeg [data-f=disabled]" data-tv-right="#tgEnableAll">刷新</button>' +
        '<button class="btn ghost sm" id="tgEnableAll" data-tv-left="#tgReload">启用全部停用源</button>' +
      '</div>' +
      '<div id="tgPager" class="tv-only" role="group" aria-label="源列表翻页" hidden>' +
        '<span id="tgRange" role="status"></span>' +
        '<button class="btn ghost sm" type="button" data-page="first">首页</button>' +
        '<button class="btn ghost sm" type="button" data-page="-5">前 5 页</button>' +
        '<button class="btn ghost sm" type="button" data-page="-1" id="tgPrev">上一页</button>' +
        '<button class="btn ghost sm" type="button" data-page="1" id="tgNext">下一页</button>' +
        '<button class="btn ghost sm" type="button" data-page="5">后 5 页</button>' +
        '<button class="btn ghost sm" type="button" data-page="last" data-tv-down="#tgList tr:last-child [data-tg]">末页</button>' +
      '</div>' +
      '<div class="hint tv-only" id="tgTips" hidden>开关上按 → 选择页码，← 回底栏；翻页后按 ↓ 进入列表。</div>' +
      '<div id="tgList" style="margin-top:10px"><div class="hint">读取中…</div></div>',
      '<span class="hint">开关立即保存并重新生成发布配置</span>');

  const list = $("#tgList"), pager = $("#tgPager"), search = $("#tgQ");
  const isTv = () => document.documentElement.classList.contains("tv-mode");
  const pageSize = 8;
  let page = 0, lastPage = 0;
  let query = "", filter = "all";
  let ACTIVE = [], DISABLED = [], loadSeq = 0;

  function pageFor(action){
    if(action === "first") return 0;
    if(action === "last") return lastPage;
    return Math.max(0, Math.min(lastPage, page + Number(action)));
  }

  function updatePager(count){
    lastPage = isTv() ? Math.max(0, Math.ceil(count / pageSize) - 1) : 0;
    page = Math.min(page, lastPage);
    pager.hidden = $("#tgTips").hidden = !lastPage;
    if(!lastPage) return;
    const first = page * pageSize + 1, end = Math.min(count, first + pageSize - 1);
    $("#tgRange").textContent = `第 ${page+1} / ${lastPage+1} 页 · ${first}–${end} / ${count} 条`;
    for(const button of pager.querySelectorAll("[data-page]")){
      // At the boundary keep focus on a harmless button, never on a live switch.
      button.setAttribute("aria-disabled", String(pageFor(button.dataset.page) === page));
      button.dataset.tvUp = "#tgQ";
      if(button.dataset.page !== "last") button.dataset.tvDown = "#tgList [data-tg]:enabled";
    }
  }

  function navigate(action, index){
    const next = pageFor(action);
    if(next === page) return;
    page = next;
    renderList();
    if(index != null) focusRow(index);
  }

  function focusRow(index){
    const rows = list.querySelectorAll("[data-tg]");
    const target = rows[Math.min(index, rows.length - 1)] || search;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:"center", inline:"nearest"});
  }

  pager.addEventListener("click", e => {
    const button = e.target.closest("[data-page]");
    if(button && !pager.hidden) navigate(button.dataset.page);
  });
  list.addEventListener("keydown", e => {
    if(!isTv() || !e.target.matches("[data-tg]") || e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey) return;
    const key = ({PageDown:1, PageUp:-1, Home:"first", End:"last"})[e.key];
    if(!key || !lastPage) return;
    e.preventDefault();
    const index = Array.from(list.querySelectorAll("[data-tg]")).indexOf(e.target);
    if(key === "first" || key === "last"){
      navigate(key);
      focusRow(key === "first" ? 0 : pageSize - 1);
    }else navigate(key, index);
  });

  async function load(){
    const seq = ++loadSeq;
    try{
      const st = await api("/api/state");
      if(seq !== loadSeq || !list.isConnected) return;
      ACTIVE = (st.sites || []).map(x => Object.assign({}, x, { disabled: false }));
      DISABLED = (st.disabledSites || []).map(x => Object.assign({}, x, { disabled: true }));
      renderList();
    }catch(e){
      if(seq !== loadSeq || !list.isConnected) return;
      updatePager(0);
      list.innerHTML = empty("读取失败", e.message);
    }
  }

  function allRows(){
    return ACTIVE.concat(DISABLED);
  }

  function filtered(){
    const q = query.toLowerCase();
    let rows = allRows().filter(s => {
      if(filter === "enabled" && s.disabled) return false;
      if(filter === "disabled" && !s.disabled) return false;
      if(!q) return true;
      return [s.name, s.key, s.group, s.stage].some(v => String(v || "").toLowerCase().includes(q));
    });
    rows.sort((a, b) => Number(a.disabled) - Number(b.disabled) || String(a.name || "").localeCompare(String(b.name || ""), "zh"));
    return rows;
  }

  function renderList(){
    if(!list.isConnected) return;
    const box = list;
    const st = $("#tgStats");
    if(st) st.textContent = "已启用 " + ACTIVE.length + " · 已停用 " + DISABLED.length;
    const rows = filtered();
    updatePager(rows.length);
    const visible = isTv() ? rows.slice(page * pageSize, (page+1)*pageSize) : rows;
    if(!rows.length){ box.innerHTML = empty("没有匹配的源", "换个筛选或搜索词试试"); return; }
    box.innerHTML =
      '<div class="scroll" style="overflow:auto;max-height:62vh">' +
      '<table class="tbl"><thead><tr><th>源名称</th><th>类型</th><th>分组</th><th>状态</th><th style="text-align:right">启用</th></tr></thead><tbody>' +
      visible.map((s, index) => {
        const key = esc(s.key);
        const name = esc(s.name || s.key);
        const guide = isTv() ? ` data-tv-left=".bottomnav .bn-item.on" data-tv-right="${lastPage ? (page === lastPage ? "#tgPrev" : "#tgNext") : "#tgQ"}"` +
          (index === 0 ? ' data-tv-up="#tgQ"' : "") : "";
        return '<tr>' +
          '<td><div style="font-weight:600">' + name + '</div><div class="hint mono" style="font-size:11px">' + key + '</div></td>' +
          '<td>' + tag(kindOf(s.key)) + '</td>' +
          '<td class="hint">' + esc(s.group || "-") + '</td>' +
          '<td>' + (s.disabled ? tag("已停用", "bad") : tag("已启用", "ok")) + '</td>' +
          '<td style="text-align:right"><label class="switch" title="启用 / 停用"><input type="checkbox" data-tg="' + key + '" aria-label="启用：' + name + '"' + guide + (s.disabled ? "" : " checked") + '><i></i></label></td>' +
          '</tr>';
      }).join("") +
      '</tbody></table></div>' +
      (rows.length < allRows().length ? '<div class="hint" style="margin-top:6px">已筛选 ' + rows.length + ' / 共 ' + allRows().length + ' 个源</div>' : '');
  }

  list.addEventListener("change", async (e) => {
    const cb = e.target.closest && e.target.closest("input[data-tg]");
    if(!cb) return;
    const key = cb.dataset.tg;
    const enabling = cb.checked;
    const restore = isTv() && document.activeElement === cb;
    const index = restore ? Array.from(list.querySelectorAll("[data-tg]")).indexOf(cb) : -1;
    cb.disabled = true;
    try{
      if(enabling){
        await api("/api/sites", { action: "enable", key: key });
      }else{
        await api("/api/sites", { action: "disable", key: key });
      }
      toast(enabling ? "已启用" : "已停用");
      await load();
    }catch(err){
      cb.checked = !cb.checked;
      cb.disabled = false;
      toast(err.message || "操作失败", true);
    }finally{
      // 启停后列表会重排；留在原行附近，用户已移走或切页时不抢焦点。
      if(restore && list.isConnected && document.activeElement === document.body){
        focusRow(index);
      }
    }
  });

  $("#tgReload").addEventListener("click", () => load());
  let t = null;
  function applySearch(){
    if(!list.isConnected) return;
    query = search.value.trim();
    $("#tgClear").hidden = !query;
    page = 0;
    renderList();
  }
  search.addEventListener("input", () => {
    clearTimeout(t);
    if(isTv()) applySearch();
    else t = setTimeout(applySearch, 200);
  });
  $("#tgClear").addEventListener("click", () => {
    clearTimeout(t);
    search.value = "";
    search.focus();
    applySearch();
  });
  const filters = root.querySelectorAll("#tgSeg .seg-btn");
  filters.forEach(b => b.addEventListener("click", () => {
    filters.forEach(x => x.classList.toggle("on", x === b));
    filter = b.dataset.f;
    page = 0;
    renderList();
  }));
  // Direct links may render before the runtime has identified the TV.
  if(!isTv()) tvReady?.then(() => {
    if(isTv() && list.querySelector("[data-tg]")) renderList();
  });
  $("#tgEnableAll").addEventListener("click", async () => {
    if(!DISABLED.length){ toast("没有已停用的源"); return; }
    if(!confirm("启用全部 " + DISABLED.length + " 个已停用的源？")) return;
    try{
      const r = await api("/api/sites/bulk", { action: "enable", target: "all" });
      toast("已启用 " + (r.moved || 0) + " 个源");
      await load();
    }catch(e){ toast(e.message || "操作失败", true); }
  });

  await load();
}

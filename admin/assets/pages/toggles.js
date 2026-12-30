/* ============ pages/toggles.js：源开关（启用 / 停用） ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const P = { q: "", f: "all" };

function kindOf(key){
  const k = String(key || "");
  if(k.startsWith("py_")) return "py";
  if(k.startsWith("cms_")) return "CMS";
  if(k.startsWith("js_")) return "JS";
  if(k.startsWith("jar_")) return "jar";
  if(k.startsWith("csp_")) return "csp";
  return "其他";
}

export default async function togglesPage(root){
  root.innerHTML =
    card("源开关",
      '<div class="hint" style="margin-bottom:10px;line-height:1.6">这里列出 <b>已启用</b> 和 <b>已停用</b> 的全部源。打开开关即启用（会重新进入 TVBox / OK影视 / 天光云影 / ArcaneTV 等发布配置），关闭即停用（不再发布）。从「导入源 → 从地址导入」导入 ArcaneTV 的 JSON 配置后，里面的源也会出现在这里。</div>' +
      '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        '<input id="tgQ" data-tv-down="#tgList [data-tg]:enabled" placeholder="搜索名称 / key / 分组…" style="flex:1;min-width:200px;max-width:320px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<div class="seg" id="tgSeg">' +
          '<button class="seg-btn on" data-f="all">全部</button>' +
          '<button class="seg-btn" data-f="enabled">已启用</button>' +
          '<button class="seg-btn" data-f="disabled">已停用</button>' +
        '</div>' +
        '<span class="hint" id="tgStats">读取中…</span>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="tgReload">刷新</button>' +
        '<button class="btn ghost sm" id="tgEnableAll">启用全部停用源</button>' +
      '</div>' +
      '<div id="tgList" style="margin-top:10px"><div class="hint">读取中…</div></div>',
      '<span class="hint">开关立即保存并重新生成发布配置</span>');

  let ACTIVE = [], DISABLED = [], loading = false;

  async function load(){
    if(loading) return;
    loading = true;
    try{
      const st = await api("/api/state");
      ACTIVE = (st.sites || []).map(x => Object.assign({}, x, { disabled: false }));
      DISABLED = (st.disabledSites || []).map(x => Object.assign({}, x, { disabled: true }));
      renderList();
    }catch(e){
      $("#tgList").innerHTML = empty("读取失败", e.message);
    }finally{ loading = false; }
  }

  function allRows(){
    return ACTIVE.concat(DISABLED);
  }

  function filtered(){
    const q = P.q.toLowerCase();
    let rows = allRows().filter(s => {
      if(P.f === "enabled" && s.disabled) return false;
      if(P.f === "disabled" && !s.disabled) return false;
      if(!q) return true;
      return [s.name, s.key, s.group, s.stage].some(v => String(v || "").toLowerCase().includes(q));
    });
    rows.sort((a, b) => Number(a.disabled) - Number(b.disabled) || String(a.name || "").localeCompare(String(b.name || ""), "zh"));
    return rows;
  }

  function renderList(){
    const box = $("#tgList");
    if(!box) return;
    const st = $("#tgStats");
    if(st) st.textContent = "已启用 " + ACTIVE.length + " · 已停用 " + DISABLED.length;
    const rows = filtered();
    if(!rows.length){ box.innerHTML = empty("没有匹配的源", "换个筛选或搜索词试试"); return; }
    box.innerHTML =
      '<div class="scroll" style="overflow:auto;max-height:62vh">' +
      '<table class="tbl"><thead><tr><th>源名称</th><th>类型</th><th>分组</th><th>状态</th><th style="text-align:right">启用</th></tr></thead><tbody>' +
      rows.map(s => {
        const key = esc(s.key);
        const name = esc(s.name || s.key);
        return '<tr>' +
          '<td><div style="font-weight:600">' + name + '</div><div class="hint mono" style="font-size:11px">' + key + '</div></td>' +
          '<td>' + tag(kindOf(s.key)) + '</td>' +
          '<td class="hint">' + esc(s.group || "-") + '</td>' +
          '<td>' + (s.disabled ? tag("已停用", "bad") : tag("已启用", "ok")) + '</td>' +
          '<td style="text-align:right"><label class="switch" title="启用 / 停用"><input type="checkbox" data-tg="' + key + '"' + (s.disabled ? "" : " checked") + '><i></i></label></td>' +
          '</tr>';
      }).join("") +
      '</tbody></table></div>' +
      (rows.length < allRows().length ? '<div class="hint" style="margin-top:6px">已筛选 ' + rows.length + ' / 共 ' + allRows().length + ' 个源</div>' : '');
  }

  $("#tgList").addEventListener("change", async (e) => {
    const cb = e.target.closest && e.target.closest("input[data-tg]");
    if(!cb) return;
    const key = cb.dataset.tg;
    const enabling = cb.checked;
    const list = cb.closest("#tgList");
    const restore = window.__tvNav?.active && document.activeElement === cb;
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
        const rows = list.querySelectorAll("[data-tg]");
        const target = rows[Math.min(index, rows.length - 1)] || $("#tgQ");
        target.focus({preventScroll:true});
        target.scrollIntoView({block:"center", inline:"nearest"});
      }
    }
  });

  $("#tgReload").addEventListener("click", () => load());
  let t = null;
  $("#tgQ").addEventListener("input", (e) => {
    clearTimeout(t); t = setTimeout(() => { P.q = e.target.value.trim(); renderList(); }, 200);
  });
  document.querySelectorAll("#tgSeg .seg-btn").forEach(b => b.addEventListener("click", () => {
    document.querySelectorAll("#tgSeg .seg-btn").forEach(x => x.classList.remove("on"));
    b.classList.add("on");
    P.f = b.dataset.f;
    renderList();
  }));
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

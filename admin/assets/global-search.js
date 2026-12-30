/* ============ global-search.js：Ctrl+K 全局搜索 ============ */
import { api, esc, $ } from "./core.js";
import { trapFocus } from "./focus-trap.js";

const PAGES = [
  ["概览", "dashboard"], ["导入源", "import"], ["检测中心", "stage"],
  ["资源库", "library"], ["重复清理", "dedupe"], ["客户端订阅", "clients"], ["直播源", "live"], ["运行", "ops"],
  ["设置", "settings"], ["设备连接", "devices"], ["备份与回滚", "backup"], ["兼容与回滚", "compat"]
];

export function initSearch(){
  if(document.getElementById("gsModal")) return;
  document.body.insertAdjacentHTML("beforeend",
    '<div class="gs-mask" id="gsMask" hidden></div>' +
    '<div class="gs-modal" id="gsModal" role="dialog" aria-modal="true" aria-label="全局搜索" hidden>' +
      '<input id="gsInput" placeholder="搜索页面或源名…（Esc 关闭）" autocomplete="off">' +
      '<div id="gsList" class="gs-list"></div>' +
      '<div class="gs-foot hint">Ctrl/⌘ + K 打开 · ↑↓ 选择 · Enter 打开</div>' +
    "</div>");
  const mask = $("#gsMask"), modal = $("#gsModal"), input = $("#gsInput"), list = $("#gsList");
  let rows = [], idx = 0, timer = null;
  let trap = null, opener = null, searchToken = "", historyArmed = false;

  const isOpen = () => !modal.hidden;
  function onPop(){
    if(!isOpen()) return;
    if(history.state && history.state.__tvboxSearch === searchToken) return;
    close(true);
  }
  window.addEventListener("popstate", onPop);

  function open(){
    if(isOpen()) return;
    opener = document.activeElement;
    mask.hidden = false; modal.hidden = false;
    input.value = ""; render("");
    document.body.classList.add("gs-open");
    searchToken = "tvbox-search-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8);
    try {
      const old = history.state && typeof history.state === "object" ? history.state : {};
      history.pushState(Object.assign({}, old, { __tvboxSearch: searchToken }), "");
      historyArmed = true;
    } catch(_) { historyArmed = false; }
    trap = trapFocus(modal, { mask, opener, initial: input });
  }

  // fromHistory=true 表示 popstate 已处理过历史回退，不再调用 history.back()。
  function close(fromHistory = false, { restoreFocus = true } = {}){
    if(!isOpen()) return;
    const armed = historyArmed && history.state && history.state.__tvboxSearch === searchToken;
    mask.hidden = true; modal.hidden = true;
    document.body.classList.remove("gs-open");
    if(trap){ trap.release({ restore: restoreFocus }); trap = null; }
    historyArmed = false; searchToken = "";
    if(armed && !fromHistory){
      try { history.back(); } catch(_) {}
    }
  }

  function render(q){
    const ql = (q || "").trim().toLowerCase();
    const pageHits = PAGES.filter(([name]) => !ql || name.toLowerCase().includes(ql))
      .slice(0, 6).map(([name, route]) => ({ kind:"页面", label:name, sub:"#/" + route, href:"#/" + route }));
    rows = pageHits;
    paint(rows);
    if(ql){
      clearTimeout(timer);
      timer = setTimeout(async () => {
        try{
          const d = await api("/api/library?q=" + encodeURIComponent(ql) + "&size=8");
          const src = (d.items || []).map(it => ({
            kind:"源", label: it.name, sub: it.key + " · " + (it.status || ""),
            href: "#/library?q=" + encodeURIComponent(it.name)
          }));
          rows = pageHits.concat(src);
          idx = 0;
          paint(rows);
        }catch(e){}
      }, 220);
    }
  }
  function paint(rows){
    idx = Math.min(idx, Math.max(0, rows.length - 1));
    list.innerHTML = rows.length ? rows.map((r, i) =>
      '<div class="gs-item' + (i === idx ? " on" : "") + '" data-i="' + i + '">' +
        '<span class="gs-kind">' + esc(r.kind) + "</span>" +
        '<span class="gs-label">' + esc(r.label) + "</span>" +
        '<span class="hint gs-sub">' + esc(r.sub) + "</span></div>").join("")
      : '<div class="hint" style="padding:14px">没有匹配项</div>';
    list.querySelectorAll(".gs-item").forEach(el => el.addEventListener("click", () => go(+el.dataset.i)));
  }

  // 选择搜索结果：把本次搜索的 history 条目就地替换成目标路由，避免 Back 又回到空搜索层。
  function navigate(href){
    const wasArmed = historyArmed && history.state && history.state.__tvboxSearch === searchToken;
    mask.hidden = true; modal.hidden = true;
    document.body.classList.remove("gs-open");
    if(trap){ trap.release({ restore: false }); trap = null; }
    historyArmed = false; searchToken = "";
    if(wasArmed){
      try {
        const clean = Object.assign({}, history.state || {});
        delete clean.__tvboxSearch;
        history.replaceState(clean, "", href);
        window.dispatchEvent(new HashChangeEvent("hashchange"));
        return;
      } catch(_) {}
    }
    if(location.hash === href) window.dispatchEvent(new HashChangeEvent("hashchange"));
    else location.hash = href;
  }
  function go(i){
    const r = rows[i]; if(!r) return;
    navigate(r.href);
  }
  input.addEventListener("input", () => render(input.value));
  input.addEventListener("keydown", e => {
    if(e.key === "Escape"){ e.preventDefault(); e.stopPropagation(); return close(); }
    if(e.key === "ArrowDown"){ e.preventDefault(); idx = Math.min(rows.length - 1, idx + 1); paint(rows); }
    if(e.key === "ArrowUp"){ e.preventDefault(); idx = Math.max(0, idx - 1); paint(rows); }
    if(e.key === "Enter"){ e.preventDefault(); go(idx); }
  });
  mask.addEventListener("click", () => close());
  document.addEventListener("keydown", e => {
    if((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k"){ e.preventDefault(); isOpen() ? close() : open(); }
    else if(e.key === "Escape" && isOpen()){ e.preventDefault(); close(); }
  });
  window.__gsOpen = open;
}

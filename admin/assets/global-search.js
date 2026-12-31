/* ============ global-search.js：Ctrl+K 全局搜索 ============ */
import { api, esc, $ } from "./core.js";
import { trapFocus } from "./focus-trap.js";

const PAGES = [
  ["概览", "dashboard"], ["导入源", "import"], ["检测中心", "stage"],
  ["资源库", "library"], ["重复清理", "dedupe"], ["客户端订阅", "clients"], ["直播源", "live"], ["运行", "ops"],
  ["设置", "settings"], ["设备连接", "devices"], ["备份与回滚", "backup"], ["兼容与回滚", "compat"]
];

export function initSearch(tvReady){
  if(document.getElementById("gsModal")) return;
  document.body.insertAdjacentHTML("beforeend",
    '<div class="gs-mask" id="gsMask" hidden></div>' +
    '<div class="gs-modal" id="gsModal" role="dialog" aria-modal="true" aria-label="全局搜索" hidden>' +
      '<div class="gs-controls"><input id="gsInput" aria-label="搜索页面或源名" placeholder="搜索页面或源名…（Esc 关闭）" autocomplete="off">' +
        '<button class="btn ghost sm" type="button" id="gsClear" hidden>清空</button>' +
        '<button class="btn ghost sm" type="button" id="gsForget" hidden>清除最近</button>' +
        '<button class="btn ghost sm" type="button" id="gsClose" hidden>关闭</button></div>' +
      '<div id="gsRecent" class="gs-recents" role="group" aria-label="最近查询" hidden></div>' +
      '<div id="gsList" class="gs-list"></div>' +
      '<div class="gs-foot hint">Ctrl/⌘ + K 打开 · ↑↓ 选择 · Enter 打开</div>' +
    "</div>");
  const mask = $("#gsMask"), modal = $("#gsModal"), input = $("#gsInput"), list = $("#gsList"), recentBox = $("#gsRecent");
  const QUERY_KEY = "tvbox.search.recentQueries";
  let rows = [], idx = 0, timer = null;
  let trap = null, opener = null, searchToken = "", historyArmed = false;

  const tv = () => document.documentElement.classList.contains("tv-mode");
  const clear = $("#gsClear"), forget = $("#gsForget"), dismiss = $("#gsClose");
  let recent = [], sequence = 0;
  let recentQueries = loadRecentQueries();
  function loadRecentQueries(){
    try{
      const parsed = JSON.parse(localStorage.getItem(QUERY_KEY) || "[]");
      if(!Array.isArray(parsed)) return [];
      return parsed.filter(q => typeof q === "string" && q.trim()).map(q => q.trim().slice(0,64)).slice(0,6);
    }catch(_){ return []; }
  }
  function saveRecentQueries(){
    try{ localStorage.setItem(QUERY_KEY, JSON.stringify(recentQueries)); }catch(_){}
  }
  // Keep only page IDs chosen through this dialog, in memory for this tab.
  function pages(){
    const links = Array.from(document.querySelectorAll("#sideNav .nav a[data-route]"));
    if(!links.length) return PAGES;
    return links.map(a => [a.querySelector("span")?.textContent.trim() || a.dataset.route, a.dataset.route]);
  }
  function invalidate(){
    clearTimeout(timer);
    sequence++;
  }
  function focusItem(el){
    if(!el) return;
    el.focus({preventScroll:true});
    if(list.contains(el) || recentBox.contains(el)) el.scrollIntoView({block:"nearest", inline:"nearest"});
  }
  function clearSearch(){
    input.value = "";
    render("");
    focusItem(input);
  }
  clear.onclick = clearSearch;
  forget.onclick = () => { recent = []; recentQueries = []; saveRecentQueries(); clearSearch(); };
  dismiss.onclick = () => close();

  const isOpen = () => !modal.hidden;
  function onPop(){
    if(!isOpen()) return;
    if(history.state && history.state.__tvboxSearch === searchToken) return;
    close(true);
  }
  window.addEventListener("popstate", onPop);

  function configureMode(){
    const remote = tv();
    if(remote) modal.setAttribute("data-tv-modal", "search");
    dismiss.hidden = !remote;
    input.placeholder = remote ? "按确认输入，或按 ↓ 选择最近查询/页面" : "搜索页面或源名…（Esc 关闭）";
    modal.querySelector(".gs-foot").textContent = remote
      ? "↑↓ 选择 · 确认打开 · ← 回搜索 · 返回关闭 · 最近记录本机查询与已选页面"
      : "Ctrl/⌘ + K 打开 · ↑↓ 选择 · Enter 打开";
  }
  // The runtime may identify a TV after the user has opened the dialog.
  tvReady?.then(() => {
    if(!isOpen() || !tv() || modal.hasAttribute("data-tv-modal")) return;
    configureMode();
    render(input.value);
  });

  function open(){
    if(isOpen() || modal.closest("[inert]") || document.querySelector("[data-tv-modal]")) return;
    opener = document.activeElement;
    mask.hidden = false; modal.hidden = false;
    configureMode();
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
    invalidate();
    modal.removeAttribute("data-tv-modal");
    input.value = "";
    recentBox.innerHTML = "";
    list.textContent = "";
    rows = [];
    mask.hidden = true; modal.hidden = true;
    document.body.classList.remove("gs-open");
    if(trap){ trap.release({ restore: restoreFocus }); trap = null; }
    historyArmed = false; searchToken = "";
    if(armed && !fromHistory){
      try { history.back(); } catch(_) {}
    }
  }

  function paintRecent(){
    const visible = tv() && !input.value.trim() && recentQueries.length > 0;
    recentBox.hidden = !visible;
    if(!visible){ recentBox.innerHTML = ""; recentBox.scrollLeft = 0; return; }
    recentBox.innerHTML = '<span class="hint">最近查询</span>' + recentQueries.map(q =>
      '<button type="button" class="chip" data-q="' + esc(q) + '" aria-label="最近查询：' + esc(q) + '"><span class="gs-recent-label">' + esc(q) + '</span></button>').join("");
    recentBox.scrollLeft = 0;
  }
  recentBox.addEventListener("click", e => {
    const button = e.target.closest("button[data-q]");
    if(!button) return;
    input.value = button.dataset.q || "";
    render(input.value);
    focusItem(input);
  });
  function render(q){
    invalidate();
    const current = sequence;
    const ql = q.trim().toLowerCase();
    const catalog = pages();
    const ordered = tv() && !ql
      ? [...recent.map(id => catalog.find(([, route]) => id === route)).filter(Boolean),
         ...catalog.filter(([, route]) => !recent.includes(route))] : catalog;
    const matches = ordered.filter(([name, route]) => !ql || name.toLowerCase().includes(ql) || route.includes(ql));
    rows = matches.slice(0, tv() ? matches.length : 6).map(([label, route]) => ({
      label, route, kind:tv() && !ql && recent.includes(route) ? "最近" : "页面",
      sub:"#/" + route, href:"#/" + route
    }));
    idx = 0;
    clear.hidden = !tv() || !q;
    forget.hidden = !tv() || (!recent.length && !recentQueries.length) || !!q;
    paintRecent();
    paint();
    list.scrollTop = 0;
    if(!ql) return;
    timer = setTimeout(async () => {
      try{
        const d = await api("/api/library?q=" + encodeURIComponent(ql) + "&size=8");
        if(current !== sequence || !isOpen()) return;
        const src = (d.items || []).map(it => ({
          kind:"源", label:it.name, sub:it.key + " · " + (it.status || ""),
          href:"#/library?q=" + encodeURIComponent(it.name)
        }));
        const start = rows.length;
        rows = rows.concat(src);
        if(start && src.length) list.insertAdjacentHTML("beforeend", src.map((row, i) => itemHtml(row, start+i)).join(""));
        else if(!start) paint();
      }catch(_){
        if(current === sequence && isOpen() && !rows.length) list.textContent = "源搜索暂不可用，请重试";
      }
    }, 220);
  }
  function itemHtml(r, i){
    const element = tv() ? "button" : "div";
    const selected = !tv() && i === idx ? " on" : "";
    return `<${element} class="gs-item${selected}" data-i="${i}">` +
      '<span class="gs-kind">' + esc(r.kind) + "</span>" +
      '<span class="gs-label">' + esc(r.label) + "</span>" +
      '<span class="hint gs-sub">' + esc(r.sub) + `</span></${element}>`;
  }
  function paint(){
    list.innerHTML = rows.length ? rows.map(itemHtml).join("")
      : '<div class="hint" style="padding:14px">没有匹配项</div>';
  }
  list.addEventListener("click", e => {
    const item = e.target.closest(".gs-item");
    if(item) go(Number(item.dataset.i));
  });

  // 选择搜索结果：把本次搜索的 history 条目就地替换成目标路由，避免 Back 又回到空搜索层。
  function navigate(href){
    const wasArmed = historyArmed && history.state && history.state.__tvboxSearch === searchToken;
    close(true, {restoreFocus:false});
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
    if(tv()){
      const query = input.value.trim().slice(0, 64);
      if(query){
        recentQueries = [query, ...recentQueries.filter(q => q.toLowerCase() !== query.toLowerCase())].slice(0, 6);
        saveRecentQueries();
      }
      if(r.route) recent = [r.route, ...recent.filter(id => id !== r.route)].slice(0, 4);
    }
    navigate(r.href);
  }
  input.addEventListener("input", () => render(input.value));
  modal.addEventListener("keydown", e => {
    if(e.isComposing || e.keyCode === 229) return;
    if(e.key === "Escape"){ e.preventDefault(); e.stopPropagation(); return close(); }
    const active = document.activeElement;
    if(tv() && e.key?.startsWith("Arrow")){
      const vertical = e.key === "ArrowDown" || e.key === "ArrowUp";
      if(active === input && !input.readOnly && !vertical) return;
      e.preventDefault();
      if(recentBox.contains(active)){
        const chips = Array.from(recentBox.querySelectorAll("button"));
        const pos = chips.indexOf(active);
        if(e.key === "ArrowRight" && pos < chips.length - 1) focusItem(chips[pos + 1]);
        else if(e.key === "ArrowLeft") focusItem(pos > 0 ? chips[pos - 1] : input);
        else if(e.key === "ArrowUp") focusItem(input);
        else if(e.key === "ArrowDown") focusItem(list.querySelector("button") || (clear.hidden ? dismiss : clear));
      }else if(list.contains(active)){
        if(e.key === "ArrowUp"){
          const chips = recentBox.querySelectorAll("button");
          focusItem(active.previousElementSibling || (chips.length ? chips[chips.length - 1] : input));
        }
        else if(e.key === "ArrowDown") focusItem(active.nextElementSibling);
        else if(e.key === "ArrowLeft") focusItem(input);
        else focusItem(dismiss);
      }else if(e.key === "ArrowDown"){
        const chips = recentBox.querySelectorAll("button");
        focusItem((chips.length ? chips[0] : null) || list.querySelector("button") || (clear.hidden ? dismiss : clear));
      }else if(!vertical){
        const controls = [input, clear, forget, dismiss].filter(el => !el.hidden);
        focusItem(controls[controls.indexOf(active) + (e.key === "ArrowRight" ? 1 : -1)]);
      }
      return;
    }
    if(active !== input) return;
    if(e.key === "ArrowDown" || e.key === "ArrowUp"){
      e.preventDefault();
      idx = Math.max(0, Math.min(rows.length - 1, idx + (e.key === "ArrowDown" ? 1 : -1)));
      paint();
      list.querySelector(".on")?.scrollIntoView({block:"nearest"});
    }
    if(e.key === "Enter"){ e.preventDefault(); go(idx); }
  });
  mask.addEventListener("click", () => close());
  document.addEventListener("keydown", e => {
    if((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k"){ e.preventDefault(); isOpen() ? close() : open(); }
    else if(e.key === "Escape" && isOpen()){ e.preventDefault(); close(); }
  });
  window.__gsOpen = open;
}

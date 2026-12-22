/* ============ global-search.js：Ctrl+K 全局搜索 ============ */
import { api, esc, $ } from "./core.js";

const PAGES = [
  ["概览", "dashboard"], ["导入源", "import"], ["检测中心", "stage"],
  ["资源库", "library"], ["重复清理", "dedupe"], ["接口地址", "shell"],
  ["客户端配置", "clients"], ["直播源", "live"], ["运行", "ops"],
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

  function open(){
    mask.hidden = false; modal.hidden = false;
    input.value = ""; render(""); input.focus();
    document.body.classList.add("gs-open");
  }
  function close(){
    mask.hidden = true; modal.hidden = true; document.body.classList.remove("gs-open");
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
  function go(i){
    const r = rows[i]; if(!r) return;
    close();
    if(location.hash === r.href) window.dispatchEvent(new HashChangeEvent("hashchange"));
    else location.hash = r.href;
  }
  input.addEventListener("input", () => render(input.value));
  input.addEventListener("keydown", e => {
    if(e.key === "Escape") return close();
    if(e.key === "ArrowDown"){ e.preventDefault(); idx = Math.min(rows.length - 1, idx + 1); paint(rows); }
    if(e.key === "ArrowUp"){ e.preventDefault(); idx = Math.max(0, idx - 1); paint(rows); }
    if(e.key === "Enter"){ e.preventDefault(); go(idx); }
  });
  mask.addEventListener("click", close);
  document.addEventListener("keydown", e => {
    if((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k"){ e.preventDefault(); modal.hidden ? open() : close(); }
    else if(e.key === "Escape" && !modal.hidden) close();
  });
  window.__gsOpen = open;
}

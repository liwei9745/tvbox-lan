/* ============ ui.js：组件工厂 ============ */
import { esc, $ } from "./core.js";
import { trapFocus } from "./focus-trap.js";

export const kpi = (label, value, cls = "", sub = "") =>
  '<div class="kpi ' + cls + '"><div class="k">' + esc(label) + '</div><div class="v">' + esc(value) +
  '</div>' + (sub ? '<div class="sub">' + esc(sub) + "</div>" : "") + "</div>";

export const tag = (text, cls = "") => '<span class="tag ' + cls + '">' + esc(text) + "</span>";
export const led = (cls = "") => '<span class="led ' + cls + '"></span>';

export const card = (title, body, right = "") =>
  '<section class="card"><h3 class="card-title">' + esc(title) + (right || "") + "</h3>" + body + "</section>";

export function chips(items, active, onPick){
  return '<div class="chips">' + items.map(it =>
    '<button class="chip' + (it.id === active ? " on" : "") + '" data-chip="' + esc(it.id) + '">' +
    esc(it.label) + (it.count !== undefined ? " <b>" + it.count + "</b>" : "") + "</button>"
  ).join("") + "</div>";
}

export function skeletonRows(cols, rows = 3){
  let out = "";
  for(let i = 0; i < rows; i++){
    out += "<tr>";
    for(let c = 0; c < cols; c++){
      out += '<td><div class="skeleton" style="height:12px;width:' + (c === 0 ? 110 : 60) + 'px"></div></td>';
    }
    out += "</tr>";
  }
  return out;
}

export const empty = (title, desc = "", action = "") =>
  '<div class="empty"><div class="ico">∅</div><div class="t">' + esc(title) + "</div>" +
  (desc ? '<div class="d">' + esc(desc) + "</div>" : "") + action + "</div>";

/* 右侧抽屉 */
let _drawerSeq = 0;

export function drawer({ title, body, foot }){
  const mask = document.createElement("div");
  mask.className = "mask";
  const el = document.createElement("aside");
  el.className = "drawer";
  const token = "tvbox-drawer-" + (++_drawerSeq) + "-" + Date.now();
  const opener = document.activeElement;
  el.setAttribute("role", "dialog");
  el.setAttribute("aria-modal", "true");
  el.setAttribute("aria-label", String(title || "详情"));
  el.setAttribute("data-tv-modal", "1");
  el.innerHTML =
    '<div class="dhead"><b>' + esc(title) + '</b><button class="btn ghost sm" type="button" data-close aria-label="关闭" title="关闭">✕</button></div>' +
    '<div class="dbody">' + body + "</div>" +
    '<div class="dfoot">' + (foot || "") + '<button class="btn ghost sm" type="button" data-close aria-label="关闭">关闭</button></div>';
  document.body.appendChild(mask);
  document.body.appendChild(el);
  let closed = false;
  let historyArmed = false;
  let trap = null;
  try {
    const old = history.state && typeof history.state === "object" ? history.state : {};
    history.pushState(Object.assign({}, old, { __tvboxDrawer: token }), "");
    historyArmed = true;
  } catch (_) {}
  let close;
  function onPop(){ close(true); }
  function onKey(e){
    if(e.key === "Escape"){ e.preventDefault(); close(); }
  }
  close = (fromHistory) => {
    if(closed) return;
    closed = true;
    window.removeEventListener("popstate", onPop);
    document.removeEventListener("keydown", onKey);
    if(trap){ trap.release(); trap = null; }
    el.classList.remove("on"); mask.classList.remove("on");
    setTimeout(() => { el.remove(); mask.remove(); }, 280);
    try { if(opener && opener.isConnected && opener.focus) opener.focus({preventScroll:true}); } catch (_) {}
    if(historyArmed && !fromHistory && history.state && history.state.__tvboxDrawer === token){
      try { history.back(); } catch (_) {}
    }
  };
  window.addEventListener("popstate", onPop);
  mask.addEventListener("click", () => close());
  el.querySelectorAll("[data-close]").forEach(b => b.addEventListener("click", () => close()));
  document.addEventListener("keydown", onKey);
  requestAnimationFrame(() => {
    if(closed) return;
    mask.classList.add("on"); el.classList.add("on");
    const fb = el.querySelector("[data-close]");
    trap = trapFocus(el, { mask, opener, initial: fb });
    try { if(fb && document.activeElement !== fb) fb.focus({preventScroll:true}); } catch (_) {}
  });
  return { el, close, body: el.querySelector(".dbody"), foot: el.querySelector(".dfoot") };
}

/* ============ ui.js：组件工厂 ============ */
import { esc, $ } from "./core.js";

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
export function drawer({ title, body, foot }){
  const mask = document.createElement("div");
  mask.className = "mask";
  const el = document.createElement("aside");
  el.className = "drawer";
  el.innerHTML =
    '<div class="dhead"><b>' + esc(title) + '</b><button class="btn ghost sm" data-close>✕</button></div>' +
    '<div class="dbody">' + body + "</div>" +
    '<div class="dfoot">' + (foot || "") + "</div>";
  document.body.appendChild(mask);
  document.body.appendChild(el);
  const close = () => {
    el.classList.remove("on"); mask.classList.remove("on");
    setTimeout(() => { el.remove(); mask.remove(); }, 280);
  };
  mask.addEventListener("click", close);
  el.querySelector("[data-close]").addEventListener("click", close);
  document.addEventListener("keydown", function onKey(e){
    if(e.key === "Escape"){ document.removeEventListener("keydown", onKey); close(); }
  });
  requestAnimationFrame(() => { mask.classList.add("on"); el.classList.add("on"); });
  return { el, close, body: el.querySelector(".dbody"), foot: el.querySelector(".dfoot") };
}

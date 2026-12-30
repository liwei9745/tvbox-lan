/* ============ core.js：API / 路由 / 状态 / Toast ============ */
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
export const fmtTime = (ts) => ts ? new Date(ts * 1000).toLocaleString("zh-CN", { hour12:false }) : "-";
export const pct = (a, b) => (b ? Math.round(a * 100 / b) : 0);

export function lanOrigin(){
  const v = window.__TVBOX_PUBLIC_ORIGIN;
  if (typeof v === "string" && /^https?:\/\//.test(v)) return v.replace(/\/+$/, "");
  return location.origin;
}

/* ---- 顶部加载条 ---- */
let loadN = 0, loadTimer = null;
function loadStart(){
  loadN++;
  const box = $("#topload"), fill = $("#toploadFill");
  if(!box || !fill) return;
  box.classList.add("on");
  if(!fill.style.width || parseFloat(fill.style.width) >= 90) fill.style.width = "12%";
  if(loadTimer) return;
  loadTimer = setInterval(() => {
    const w = parseFloat(fill.style.width || "12");
    if(w < 90) fill.style.width = Math.min(90, w + (w < 45 ? 6 : w < 72 ? 3 : 1.2)) + "%";
  }, 90);
}
function loadEnd(){
  loadN = Math.max(0, loadN - 1);
  if(loadN) return;
  const box = $("#topload"), fill = $("#toploadFill");
  if(!box || !fill) return;
  if(loadTimer){ clearInterval(loadTimer); loadTimer = null; }
  fill.style.width = "100%";
  setTimeout(() => box.classList.remove("on"), 180);
  setTimeout(() => { fill.style.width = "0"; }, 380);
}

/* ---- API ---- */
export async function api(path, body){
  loadStart();
  try{
    const opt = body === undefined ? {} : {
      method:"POST", headers:{ "Content-Type":"application/json" }, body: JSON.stringify(body)
    };
    const r = await fetch(path, opt);
    const j = await r.json().catch(() => ({ error:"响应不是 JSON" }));
    if(!r.ok) throw new Error(j.error || ("HTTP " + r.status));
    return j;
  } finally { loadEnd(); }
}

/* ---- Toast ---- */
export function toast(msg, isErr){
  let box = $(".toast-wrap");
  if(!box){ box = document.createElement("div"); box.className = "toast-wrap"; document.body.appendChild(box); }
  const d = document.createElement("div");
  d.className = "toast" + (isErr ? " err" : "");
  d.textContent = msg;
  box.appendChild(d);
  setTimeout(() => d.remove(), 2600);
}

/* ---- 全局状态 ---- */
export const state = { nav:null, gov:null, job:null, shells:[] };

// 电视遥控器 / 键盘导航：当元素获得焦点时自动平滑滚动到视口中心，方便大屏浏览
// TV 10-foot 下滚动由 tv-nav.js 按安全区统一接管；这里跳过，避免 smooth 滚动打断点击/首屏焦点。
document.addEventListener("focusin", (e) => {
  if (document.documentElement.classList.contains("tv-mode")) return;
  if (e.target && typeof e.target.scrollIntoView === "function") {
    try {
      e.target.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
    } catch {}
  }
});

/* ---- Hash 路由 ---- */
const routes = new Map();
export function route(name, handler){ routes.set(name, handler); }
export function go(name){
  if(location.hash !== "#/" + name) location.hash = "#/" + name;
  else render();
}
const NAV_ALIAS = { sites: "library", web: "import", subscribe: "import", tools: "" };

let renderSeq = 0;
export async function render(){
  const seq = ++renderSeq;
  // Reset immediately: page() awaits API data and old scroll would crop the new header meanwhile.
  try { window.scrollTo(0, 0); } catch(e){}
  if (window.matchMedia("(max-width: 768px)").matches) {
    document.body.classList.remove("nav-open");
    const side = document.getElementById("sideNav"); if(side) side.classList.remove("open");
    const mask = document.getElementById("navMask"); if(mask) mask.hidden = true;
    const opener = document.getElementById("navOpen"); if(opener) opener.setAttribute("aria-expanded", "false");
  }
  const name = ((location.hash || "").replace(/^#\/?/, "") || "dashboard").split("?")[0];
  const handler = routes.get(name);
  const page = handler || routes.get("dashboard");
  const active = Object.prototype.hasOwnProperty.call(NAV_ALIAS, name) ? NAV_ALIAS[name] : name;
  $$(".nav a").forEach(a => {
    const on = a.dataset.route === active && !!active;
    a.classList.toggle("on", on);
    if(on) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
    if(on && typeof a.scrollIntoView === "function" && window.matchMedia("(max-width:768px)").matches){
      try{ a.scrollIntoView({ inline:"center", block:"nearest" }); }catch(e){}
    }
  });
  const box = $("#page");
  if(box) box.classList.remove("anim-in");
  await page(box);
  if(seq !== renderSeq) return;
  const noAnim = new URLSearchParams(location.search).get("nosse") === "1";
  if(box && !noAnim){ void box.offsetWidth; box.classList.add("anim-in"); }
  try { window.scrollTo(0, 0); } catch(e){}
}

/* ---- 事件总线：SSE 任务进度 ---- */
export function connectEvents(onMsg){
  if(typeof EventSource === "undefined") return null;
  const es = new EventSource("/api/events");
  es.onmessage = (ev) => { try{ onMsg(JSON.parse(ev.data)); }catch(e){} };
  return es;
}

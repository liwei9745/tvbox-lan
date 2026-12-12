/* ============ pages/logs.js：运行日志（SSE） ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, chips, empty } from "../ui.js";

const KINDS = [
  { id:"", label:"全部" }, { id:"engine", label:"引擎" }, { id:"cms", label:"CMS" },
  { id:"deep", label:"深度" }, { id:"stage", label:"候选" }, { id:"import", label:"导入" },
  { id:"task", label:"任务" }, { id:"publish", label:"发布" }
];
const MAX = 500;
let ROWS = [];
let ES = null;
let PAUSED = false;
let BUFFER = 0;
const P = { q:"" };

export default async function logsPage(root){
  const q = new URLSearchParams(location.hash.split("?")[1] || "");
  P.q = q.get("q") || "";
  ROWS = []; BUFFER = 0;
  root.innerHTML =
    card("实时日志",
      '<div class="row" style="gap:8px">' +
        '<input id="logQ" placeholder="搜索动作或详情…" value="' + esc(P.q) + '" style="flex:1;min-width:180px;padding:8px 11px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn ghost sm" id="logPause">暂停</button>' +
        '<a class="btn ghost sm" href="#/records">检测记录</a>' +
        '<button class="btn ghost sm" id="logClear">清屏</button>' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="logAuto" checked>自动滚底</label>' +
      "</div>" +
      '<div id="logChips" style="margin-top:10px"></div>' +
      '<div class="row" style="margin-top:8px"><span class="led on" id="logLed"></span><span class="hint" id="logStatus">连接中…</span>' +
        '<span class="hint" id="logCount" style="margin-left:auto"></span></div>' +
      '<div id="logBox" class="log-box mono"></div>');

  renderChips();
  const input = $("#logQ");
  let t = null;
  input.addEventListener("input", () => {
    clearTimeout(t);
    t = setTimeout(() => {
      P.q = input.value.trim();
      const params = new URLSearchParams();
      if(P.q) params.set("q", P.q);
      history.replaceState({}, "", "#/logs" + (params.toString() ? "?" + params.toString() : ""));
      loadHistory();
    }, 300);
  });
  $("#logPause").addEventListener("click", () => {
    PAUSED = !PAUSED;
    $("#logPause").textContent = PAUSED ? "继续" : "暂停";
    $("#logPause").classList.toggle("primary", PAUSED);
    if(!PAUSED && BUFFER){ BUFFER = 0; loadHistory(); }
    updateStatus();
  });
  $("#logClear").addEventListener("click", () => { ROWS = []; renderLog(); });
  $("#logAuto").addEventListener("change", () => { if($("#logAuto").checked) scrollBottom(); });

  await loadHistory();
  if(new URLSearchParams(location.search).get("nosse") !== "1") connect();
  else updateStatus("静态预览（已跳过实时连接）");

  function renderChips(){
    $("#logChips").innerHTML = chips(KINDS.map(k => ({ id:k.id, label:k.label })), "");
    $("#logChips").querySelectorAll("[data-chip]").forEach(b => b.addEventListener("click", () => {
      $("#logChips").querySelectorAll("[data-chip]").forEach(x => x.classList.toggle("on", x === b));
      loadHistory(b.dataset.chip);
    }));
  }

  async function loadHistory(kind){
    try{
      const d = await api("/api/logs?limit=200&kind=" + encodeURIComponent(kind || "") + "&q=" + encodeURIComponent(P.q));
      ROWS = (d.items || []).map(r => ({ ...r, _new:false }));
      renderLog();
    }catch(e){ toast(e.message, true); }
  }

  function connect(){
    if(ES) ES.close();
    ES = new EventSource("/api/logs/stream");
    ES.onopen = () => { $("#logLed").className = "led on"; updateStatus(); };
    ES.onerror = () => { $("#logLed").className = "led bad"; updateStatus("连接断开，5 秒后重连"); };
    ES.onmessage = (ev) => {
      try{
        const row = JSON.parse(ev.data);
        if(P.q && !(String(row.action || "") + " " + String(row.detail || "")).toLowerCase().includes(P.q.toLowerCase())) return;
        if(PAUSED){ BUFFER++; updateStatus(); return; }
        ROWS.unshift({ ...row, _new:true });
        if(ROWS.length > MAX) ROWS.length = MAX;
        renderLog();
      }catch(e){}
    };
  }

  function renderLog(){
    const box = $("#logBox");
    $("#logCount").textContent = ROWS.length + " 条";
    if(!ROWS.length){ box.innerHTML = empty("还没有日志", "执行任意操作后这里会实时出现"); return; }
    box.innerHTML = ROWS.map(r =>
      '<div class="log-line ' + (r._new ? "new" : "") + '">' +
        '<span class="log-time">' + esc((r.ts || "").slice(11)) + "</span>" +
        '<span class="log-act ' + (r.level === "bad" ? "bad" : r.level === "warn" ? "warn" : "") + '">' + esc(r.action || "") + "</span>" +
        '<span class="log-detail">' + esc(r.detail || "") + "</span></div>").join("");
    if($("#logAuto") && $("#logAuto").checked) scrollBottom();
  }

  function scrollBottom(){ const box = $("#logBox"); if(box) box.scrollTop = 0; }

  function updateStatus(msg){
    const st = $("#logStatus");
    if(!st) return;
    st.textContent = msg || (PAUSED ? ("已暂停" + (BUFFER ? " · 缓冲 " + BUFFER + " 条" : "")) : "实时");
  }
}

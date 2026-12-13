/* ============ pages/records.js：采集记录 ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, chips, empty, drawer } from "../ui.js";

const KINDS = [
  { id:"", label:"全部" }, { id:"engine", label:"引擎扫描" },
  { id:"cms", label:"CMS 检测" }, { id:"deep", label:"深度扫描" },
  { id:"js", label:"JS 预检" }
];
const P = { kind:"", limit:200 };
let DATA = [];

function readState(){
  const q = new URLSearchParams(location.hash.split("?")[1] || "");
  P.kind = KINDS.some(k => k.id === q.get("kind")) ? (q.get("kind") || "") : "";
}
function writeState(){
  const q = new URLSearchParams();
  if(P.kind) q.set("kind", P.kind);
  history.replaceState({}, "", "#/records" + (q.toString() ? "?" + q.toString() : ""));
}

export default async function recordsPage(root){
  readState();
  root.innerHTML =
    card("失败重试队列",
      '<div class="row"><span class="hint" id="rtHint">读取中…</span>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="rtRun">重试队列</button>' +
        '<button class="btn ghost sm" id="rtClear">清空</button></div>' +
      '<div id="rtList" style="margin-top:10px"><div class="hint">读取中…</div></div>') +
    card("历史任务",
      '<div class="row" style="margin-bottom:10px"><span class="hint" id="recHint">读取中…</span>' +
        '<span style="margin-left:auto"></span>' +
        '<a class="btn ghost sm" href="#/logs">运行日志</a>' +
        '<button class="btn ghost sm" id="recRefresh">刷新</button></div>' +
      '<div id="recChips"></div>' +
      '<div class="scroll" style="overflow:auto;max-height:62vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th>时间</th><th>类型</th><th>范围</th><th>总数</th><th>通过</th><th>失败</th><th>备注</th></tr></thead>' +
        '<tbody id="recBody"></tbody></table></div>');

  renderChips();
  $("#recRefresh").addEventListener("click", () => load());
  loadRetry();
  $("#rtRun").addEventListener("click", async () => {
    try{ const r = await api("/api/retry", { action:"run" }); toast(r.started ? "已开始重试 " + (r.keys || []).length + " 个" : (r.error || "未启动"), !r.started); loadRetry(); }
    catch(e){ toast(e.message, true); }
  });
  $("#rtClear").addEventListener("click", async () => {
    if(!confirm("清空重试队列？")) return;
    await api("/api/retry", { action:"clear" }); toast("已清空"); loadRetry();
  });
  await load();

  async function loadRetry(){
    try{
      const d = await api("/api/retry");
      const items = d.items || [];
      $("#rtHint").textContent = "共 " + items.length + " 个失败源待重试";
      $("#rtList").innerHTML = items.length ? items.slice(0, 12).map(x =>
        '<div class="row" style="justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--line)">' +
          '<span><b>' + esc(x.name) + '</b> <span class="hint mono">' + esc(x.key) + "</span></span>" +
          '<span class="hint">失败 ' + x.fails + " 次 · " + esc(x.checker) + " · " + fmtTime(x.last) + "</span></div>").join("")
        : '<div class="hint">队列为空，状态良好</div>';
    }catch(e){ $("#rtList").innerHTML = '<div class="hint">读取失败：' + esc(e.message) + "</div>"; }
  }

  function renderChips(){
    $("#recChips").innerHTML = chips(KINDS.map(k => ({ id: k.id, label: k.label })), P.kind, null);
    $("#recChips").querySelectorAll("[data-chip]").forEach(b => b.addEventListener("click", () => {
      P.kind = b.dataset.chip; writeState(); renderChips(); load();
    }));
  }

  async function load(){
    const body = $("#recBody");
    body.innerHTML = '<tr><td colspan="7"><div class="hint">读取中…</div></td></tr>';
    try{
      const d = await api("/api/records?kind=" + encodeURIComponent(P.kind) + "&limit=" + P.limit);
      DATA = d.items || [];
      $("#recHint").textContent = "共 " + DATA.length + " 条 · 新记录在前";
      if(!DATA.length){
        body.innerHTML = '<tr><td colspan="7">' + empty("还没有记录", "跑一次引擎扫描或 CMS 检测就会生成") + "</td></tr>";
        return;
      }
      body.innerHTML = DATA.map((r, i) => {
        const tone = r.fail === 0 ? "ok" : (r.ok > 0 ? "warn" : "bad");
        return "<tr data-i='" + i + "' style='cursor:pointer'>" +
          "<td class='mono'>" + fmtTime(r.ts) + "</td>" +
          "<td>" + tag(kindName(r.kind)) + "</td>" +
          "<td>" + tag(r.title || "-") + "</td>" +
          "<td class='mono'>" + (r.total || 0) + "</td>" +
          "<td><span class='tag ok'>" + (r.ok || 0) + "</span></td>" +
          "<td><span class='tag " + tone + "'>" + (r.fail || 0) + "</span></td>" +
          "<td class='hint'>" + esc(r.note || "") + "</td></tr>";
      }).join("");
      body.querySelectorAll("tr[data-i]").forEach(tr => tr.addEventListener("click", () => detail(DATA[+tr.dataset.i])));
    }catch(e){
      body.innerHTML = '<tr><td colspan="7">' + empty("读取失败", e.message) + "</td></tr>";
    }
  }

  function detail(r){
    const rate = r.total ? Math.round((r.ok || 0) * 100 / r.total) : 0;
    const d = drawer({
      title: "记录详情",
      body: '<div class="row" style="gap:6px">' + tag(kindName(r.kind)) + tag(r.title || "") + "</div>" +
        '<div class="field"><span>时间</span><div class="mono">' + fmtTime(r.ts) + "</div></div>" +
        '<div class="kpi-strip" style="grid-template-columns:repeat(3,1fr)">' +
          '<div class="kpi"><div class="k">总数</div><div class="v">' + (r.total || 0) + "</div></div>" +
          '<div class="kpi ok"><div class="k">通过</div><div class="v">' + (r.ok || 0) + "</div></div>" +
          '<div class="kpi bad"><div class="k">失败</div><div class="v">' + (r.fail || 0) + "</div></div>" +
        "</div>" +
        '<div class="field"><span>通过率</span><div>' + rate + "%</div><div class='pbar'><i style='width:" + rate + "%'></i></div></div>" +
        (r.note ? '<div class="field"><span>备注</span><div class="hint">' + esc(r.note) + "</div></div>" : "")
    });
    void d;
  }
}

function kindName(k){ return { engine:"引擎扫描", cms:"CMS 检测", deep:"深度扫描", tv:"真机验证" }[k] || k; }

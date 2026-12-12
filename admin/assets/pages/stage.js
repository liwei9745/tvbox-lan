/* ============ pages/stage.js：候选区（引擎 / 真机） ============ */
import { api, esc, fmtTime, toast, state, $ } from "../core.js";
import { kpi, tag, led, card, chips, skeletonRows, empty, drawer } from "../ui.js";

const FILTERS = [
  { id:"all", label:"全部" }, { id:"ok", label:"可播" }, { id:"client", label:"需客户端" },
  { id:"pan", label:"网盘源" }, { id:"dead", label:"失效" }
];
let MODE = "engine";
let FLT = "all";
let SEL = new Set();
let TIMER = null;

function readState(){
  const q = (location.hash.split("?")[1] || "");
  const p = new URLSearchParams(q);
  MODE = p.get("mode") === "adb" ? "adb" : "engine";
  FLT = FILTERS.some(f => f.id === p.get("f")) ? p.get("f") : "all";
}
function writeState(){
  const p = new URLSearchParams();
  if(MODE !== "engine") p.set("mode", MODE);
  if(FLT !== "all") p.set("f", FLT);
  const h = "#/stage" + (p.toString() ? "?" + p.toString() : "");
  history.replaceState({}, "", h);
}

export default async function stagePage(root){
  readState();
  SEL = new Set();
  root.innerHTML =
    '<div class="row" style="gap:8px">' +
      '<div class="seg" id="modeSeg">' +
        '<button class="seg-btn" data-mode="engine">引擎扫描</button>' +
        '<button class="seg-btn" data-mode="adb">电视真机</button>' +
      "</div>" +
      '<span class="hint" id="modeHint"></span>' +
    "</div>" +
    '<div class="card" id="enginePanel">' +
      '<div class="row"><span class="led" id="engLed"></span><b>引擎扫描</b>' +
        '<span class="hint" id="engMsg">读取中…</span><span style="margin-left:auto"></span>' +
        '<button class="btn primary" id="btnScan">开始扫描</button>' +
        '<button class="btn ghost" id="btnStop" style="display:none">停止</button>' +
        '<button class="btn ghost" id="btnCheckSel">单源检测</button>' +
        '<button class="btn ghost" id="btnDeep">深度扫描</button>' +
        '<button class="btn ghost" id="btnLive">一键测活</button>' +
        '<button class="btn ghost" id="btnPromoteOk">把通过源放进候选</button>' +
      "</div>" +
      '<div class="row" style="margin-top:10px;gap:12px;align-items:center">' +
        '<div class="pbar" style="flex:1"><i id="engBar"></i></div>' +
        '<span class="hint mono" id="engCount">0 / 0</span>' +
      "</div>" +
    "</div>" +
    '<div class="card" id="resultPanel">' +
      '<div class="row" style="margin-bottom:10px">' +
        '<b>扫描结果</b><span class="hint" id="resSummary"></span>' +
        '<span style="margin-left:auto"></span>' +
        '<span id="resChips"></span>' +
      "</div>" +
      '<div class="scroll" style="overflow:auto;max-height:56vh">' +
        '<table class="tbl"><thead id="resHead"></thead><tbody id="resBody"></tbody></table>' +
      "</div>" +
      '<div class="row" id="batchBar" style="display:none;margin-top:10px">' +
        '<span class="hint" id="selCount">已选 0</span><span style="margin-left:auto"></span>' +
        '<button class="btn ghost" id="btnSelClear">清空</button>' +
        '<button class="btn ghost" id="btnSelCand">加入候选</button>' +
        '<button class="btn primary" id="btnSelPromote">转正</button>' +
      "</div>" +
    "</div>";

  wireAdb();
  root.insertAdjacentHTML("beforeend",
    '<div class="card" id="adbPanel" style="display:none">' +
      '<div class="row"><b>ADB 真机控制</b><span class="led" id="adbLed" aria-hidden="true"></span><span class="hint" id="adbState">未连接</span>' +
        '<span style="margin-left:auto"></span>' +
        '<input id="adbHost" placeholder="电视 IP，如 192.168.100.158" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);width:190px">' +
        '<button class="btn primary sm" id="adbConn">连接</button>' +
        '<button class="btn ghost sm" id="adbDev">刷新状态</button>' +
        '<button class="btn ghost sm" id="adbLaunch">打开 OK影视</button>' +
        '<button class="btn ghost sm" id="adbShot">截屏</button></div>' +
      '<div class="row" style="margin-top:10px;gap:4px"><span class="hint">遥控：</span>' +
        '<button class="btn ghost sm" data-adbkey="19">↑</button>' +
        '<button class="btn ghost sm" data-adbkey="20">↓</button>' +
        '<button class="btn ghost sm" data-adbkey="21">←</button>' +
        '<button class="btn ghost sm" data-adbkey="22">→</button>' +
        '<button class="btn ghost sm" data-adbkey="23">确定</button>' +
        '<button class="btn ghost sm" data-adbkey="4">返回</button>' +
        '<button class="btn ghost sm" id="adbLog">读日志</button></div>' +
      '<div class="hint" style="margin-top:6px">电视需打开「ADB 网络调试」，首次连接会在电视上弹「允许调试」。</div>' +
      '<pre id="adbOut" class="mono" style="display:none;max-height:180px;overflow:auto;background:var(--surface-2);padding:8px;border-radius:8px;margin-top:8px"></pre>' +
      '<img id="adbImg" alt="电视截图" style="display:none;max-width:420px;border-radius:8px;margin-top:8px">' +
    "</div>");
  /* 模式切换 */
  root.querySelectorAll(".seg-btn").forEach(b => {
    b.classList.toggle("on", b.dataset.mode === MODE);
    b.addEventListener("click", () => {
      MODE = b.dataset.mode; writeState();
      root.querySelectorAll(".seg-btn").forEach(x => x.classList.toggle("on", x === b));
      refresh();
    });
  });

  $("#btnScan")?.addEventListener("click", async () => {
    try{
      const r = await api("/api/engine/scan", {});
      if(!r.started) toast("扫描已在运行", true);
      else toast("开始扫描 " + (r.total || 0) + " 个源");
      poll(root);
    }catch(e){ toast(e.message, true); }
  });
  $("#btnStop")?.addEventListener("click", async () => {
    try{ await api("/api/engine/scan/stop", {}); toast("已请求停止"); }catch(e){ toast(e.message, true); }
  });
  $("#btnCheckSel")?.addEventListener("click", async () => {
    if(!SEL.size) return toast("先在表格里勾选源", true);
    try{
      const r = await api("/api/stage", { action:"check", keys:[...SEL] });
      toast(r.started ? "已开始检测 " + SEL.size + " 个" : "检测未启动（可能已有任务）", !r.started);
    }catch(e){ toast(e.message, true); }
  });
  $("#btnDeep")?.addEventListener("click", async () => {
    try{
      const r = await api("/api/deepscan", { keys: SEL.size ? [...SEL] : undefined, force: true });
      toast(r.started ? "深度扫描已开始" : (r.error || "未启动"), !r.started);
    }catch(e){ toast(e.message, true); }
  });
  $("#btnLive")?.addEventListener("click", async () => {
    try{
      const r = await api("/api/liveness/start", {});
      toast(r.started ? ("测活已开始 " + (r.total || 0) + " 个") : "测活未启动", !r.started);
    }catch(e){ toast(e.message, true); }
  });

  $("#btnPromoteOk")?.addEventListener("click", async () => {
    try{
      const d = await api("/api/engine");
      const keys = Object.keys(d.items || {}).filter(k => (d.items[k] || {}).media_ok);
      if(!keys.length) return toast("没有通过引擎的源", true);
      if(!confirm("把 " + keys.length + " 个通过源放进候选区？")) return;
      await api("/api/stage", { action:"candidate", keys });
      toast("已放入候选 " + keys.length + " 个");
      refresh();
    }catch(e){ toast(e.message, true); }
  });
  $("#btnSelClear")?.addEventListener("click", () => { SEL = new Set(); renderSel(); });
  $("#btnSelCand")?.addEventListener("click", async () => {
    if(!SEL.size) return toast("先勾选", true);
    await api("/api/stage", { action:"candidate", keys:[...SEL] });
    toast("已加入候选 " + SEL.size + " 个"); SEL = new Set(); refresh();
  });
  $("#btnSelPromote")?.addEventListener("click", () => {
    if(!SEL.size) return toast("先勾选", true);
    promoteDialog([...SEL], root);
  });

  await refresh();
  poll(root);
}

function promoteDialog(keys, root){
  const d = drawer({
    title: "转正到哪个接口？",
    body: '<div class="field"><span>接口名称</span><input id="pvName" placeholder="留空则转正到平衡版（ok.json）"></div>' +
          '<div class="hint">转正后这些源会进入对应接口视图。</div>',
    foot: '<button class="btn ghost" data-x>取消</button><button class="btn primary" data-ok>确定转正</button>'
  });
  d.el.querySelector("[data-x]").addEventListener("click", d.close);
  d.el.querySelector("[data-ok]").addEventListener("click", async () => {
    const name = (d.el.querySelector("#pvName").value || "").trim();
    try{
      let view = "ok";
      if(name){
        const v = await api("/api/views", { action:"create", name, keys });
        view = v.id;
      }
      await api("/api/stage", { action:"promote", keys, view });
      toast("已转正 " + keys.length + " 个");
      d.close(); SEL = new Set(); refresh();
    }catch(e){ toast(e.message, true); }
  });
}

async function refresh(){
  const [st, gov, eng, tv] = await Promise.all([
    api("/api/stage").catch(() => ({})),
    api("/api/governance").catch(() => ({})),
    api("/api/engine").catch(() => ({ items:{} })),
    api("/api/tvverify").catch(() => ({ items:{} }))
  ]);
  await renderProgress();
  const engItems = eng.items || {};
  const tvItems = tv.items || {};
  const counts = st.counts || {};
  $("#resSummary").textContent = "可播 " + (gov.ok || 0) + " · 引擎 " + (gov.engine_ok || 0) +
    " · 网盘 " + (gov.pan || 0) + " · 已转正 " + (counts.promoted || 0);

  /* 过滤 chips */
  const byFlt = (k, f) => {
    f = f || FLT;
    if(f === "all") return true;
    const e = engItems[k] || {}, t = tvItems[k] || {};
    const ok = !!(e.media_ok) || t.verdict === "ok";
    const pan = !!e.pan;
    if(f === "ok") return ok;
    if(f === "pan") return pan;
    if(f === "client") return !ok && !pan && (e.engine_ok || false);
    if(f === "dead") return !ok && !pan && !e.engine_ok && !!e;
    return true;
  };
  const keys = Object.keys(engItems).filter(byFlt).slice(0, 300);
  const chipHtml = chips(FILTERS.map(f => ({
    id:f.id, label:f.label,
    count: f.id === "all" ? Object.keys(engItems).length : Object.keys(engItems).filter(k => byFlt(k, f.id)).length
  })), FLT, null);
  $("#resChips").innerHTML = chipHtml;
  $("#resChips").querySelectorAll("[data-chip]").forEach(b => b.addEventListener("click", () => {
    FLT = b.dataset.chip; writeState(); refresh();
  }));

  /* 表头 */
  const head = MODE === "adb"
    ? ["源","电视实测","帧数","播放位置","时间"]
    : ["源","引擎测试","成功率","服务器","跳转","片段","可用性","原因","操作"];
  $("#resHead").innerHTML = "<tr>" + head.map(h => "<th>" + h + "</th>").join("") + "</tr>";

  const body = $("#resBody");
  if(MODE === "adb"){
    const list = Object.keys(tvItems).slice(0, 300);
    body.innerHTML = list.length ? list.map(k => {
      const t = tvItems[k] || {};
      const v = t.verdict === "ok" ? tag("可播","ok") : t.verdict === "fail" ? tag("失败","bad") : tag("待定","warn");
      return "<tr><td>" + esc(t.name || k) + '<div class="hint mono">' + esc(k) + "</div></td><td>" + v +
        "</td><td>" + (t.frames || 0) + "</td><td class='mono'>" + (t.pos0 || 0) + " → " + (t.pos1 || 0) +
        "</td><td class='mono'>" + fmtTime(t.ts) + "</td></tr>";
    }).join("") : '<tr><td colspan="5">' + empty("还没有真机记录", "到电视上播放一个源，然后用旧版「检测当前播放」") + "</td></tr>";
  }else{
    body.innerHTML = keys.length ? keys.map(k => {
      const e = engItems[k] || {};
      const t = tvItems[k] || {};
      const ok = e.media_ok || t.verdict === "ok";
      const engTagHtml = e.media_ok ? tag("可播","ok") : e.pan ? tag("网盘源","warn")
        : e.engine_ok ? tag("需客户端","warn") : tag("失败","bad");
      const tier = e.media_ok ? "直连" : (e.engine_ok ? "需解析" : "失效");
      return "<tr>" +
        '<td><input type="checkbox" class="sel-cb" data-k="' + esc(k) + '"' + (SEL.has(k) ? " checked" : "") + "></td>" +
        '<td><b>' + esc(e.name || k) + '</b><div class="hint mono">' + esc(k) + "</div></td>" +
        "<td>" + engTagHtml + "</td>" +
        "<td>" + (e.media_ok ? '<span class="tag ok">100%</span>' : '<span class="hint">-</span>') + "</td>" +
        "<td>" + (ok ? "✓" : "×") + "</td><td>" + (e.direct ? "✓" : "×") + "</td>" +
        "<td>" + (e.engine_ok ? "✓" : "×") + "</td>" +
        "<td>" + tag(tier, ok ? "ok" : "warn") + "</td>" +
        '<td class="hint" style="max-width:260px">' + esc(e.error || "") + "</td>" +
        '<td><div class="row" style="gap:4px">' +
          '<button class="btn ghost sm" data-chk1="' + esc(k) + '">检测</button>' +
          '<button class="btn ghost sm" data-cand="' + esc(k) + '">入候选</button>' +
          '<button class="btn sm" data-prom="' + esc(k) + '">转正</button>' +
        "</div></td></tr>";
    }).join("") : "<tr><td colspan='9'>" + empty("没有结果", "点「开始扫描」跑一轮引擎检测") + "</td></tr>";

    body.querySelectorAll(".sel-cb").forEach(cb => cb.addEventListener("change", () => {
      if(cb.checked) SEL.add(cb.dataset.k); else SEL.delete(cb.dataset.k);
      renderSel(null);
    }));
    body.querySelectorAll("[data-chk1]").forEach(b => b.addEventListener("click", async () => {
      try{
        const r = await api("/api/stage", { action:"check", keys:[b.dataset.chk1] });
        toast(r.started ? "已开始检测 1 个" : "检测未启动", !r.started);
      }catch(e){ toast(e.message, true); }
    }));
    body.querySelectorAll("[data-cand]").forEach(b => b.addEventListener("click", async () => {
      await api("/api/stage", { action:"candidate", keys:[b.dataset.cand] });
      toast("已加入候选"); refresh();
    }));
    body.querySelectorAll("[data-prom]").forEach(b => b.addEventListener("click", () => promoteDialog([b.dataset.prom])));
  }
  renderSel();
  const adbPanel = $("#adbPanel");
  if(adbPanel) adbPanel.style.display = MODE === "adb" ? "" : "none";

}

async function renderProgress(){
  try{
    const j = await api("/api/engine/scan");
    const job = j.job || {}, sum = j.summary || {};
    const running = !!job.running;
    const pctv = job.total ? Math.round((job.done || 0) * 100 / job.total) : 0;
    const ledEl = $("#engLed"); if(ledEl) ledEl.className = "led " + (running ? "busy" : (sum.media_ok ? "on" : ""));
    const msg = $("#engMsg");
    if(msg) msg.textContent = running ? ("扫描中 · " + (job.current || "")) :
      ("空闲 · 可播 " + (sum.media_ok || 0) + " / " + (sum.total || 0));
    const bar = $("#engBar"); if(bar) bar.style.width = pctv + "%";
    const cnt = $("#engCount"); if(cnt) cnt.textContent = (job.done || 0) + " / " + (job.total || 0) + " · " + pctv + "%";
    const stopBtn = $("#btnStop"); if(stopBtn) stopBtn.style.display = running ? "" : "none";
    const scanBtn = $("#btnScan"); if(scanBtn) scanBtn.style.display = running ? "none" : "";
  }catch(e){}
}

function renderSel(){
  const bar = $("#batchBar");
  if(bar) bar.style.display = SEL.size ? "" : "none";
  const c = $("#selCount"); if(c) c.textContent = "已选 " + SEL.size;
}

function poll(root){
  clearTimeout(TIMER);
  TIMER = setTimeout(async () => {
    try{ await refresh(); }catch(e){}
    poll(root);
  }, 4000);
}

/* ---------- ADB 真机控制 ---------- */
function adbHostVal(){
  const el = $("#adbHost");
  const v = el ? el.value.trim() : "";
  if(v){ try{ localStorage.setItem("adbHost", v); }catch(e){} return v; }
  try{ return (localStorage.getItem("adbHost") || "").trim(); }catch(e){ return ""; }
}
async function adbCall(action, extra){
  const host = adbHostVal();
  if(!host){ toast("先填电视 IP", true); return null; }
  const r = await fetch("/api/adb?action=" + action + "&host=" + encodeURIComponent(host) + (extra || ""));
  try{ return await r.json(); }catch(e){ return { ok:false, error:"响应不是 JSON" }; }
}
function adbSet(state, cls){
  const s = $("#adbState"), l = $("#adbLed");
  if(s) s.textContent = state;
  if(l) l.className = "led " + (cls || "");
}
function wireAdb(){
  const el = $("#adbHost");
  if(el){ try{ el.value = localStorage.getItem("adbHost") || ""; }catch(e){} }
  const on = (id, fn) => { const b = $(id); if(b) b.addEventListener("click", fn); };
  on("#adbConn", async () => {
    const r = await adbCall("connect"); if(!r) return;
    adbSet(r.ok ? "已连接" : "连接失败", r.ok ? "on" : "bad");
    const out = $("#adbOut"); if(out){ out.style.display = "block"; out.textContent = (r.raw || r.error || "").slice(0, 400); }
    toast(r.ok ? "连接成功" : "连接失败", !r.ok);
  });
  on("#adbDev", async () => {
    const r = await adbCall("devices"); if(!r) return;
    const devs = r.devices || [];
    const online = devs.filter(d => d.state === "device");
    adbSet(online.length ? ("在线 " + online[0].serial) : "未连接", online.length ? "on" : "bad");
    const out = $("#adbOut"); if(out){ out.style.display = "block"; out.textContent = r.raw || r.error || ""; }
  });
  on("#adbLaunch", async () => { const r = await adbCall("launch"); if(r) toast(r.ok ? "已打开" : (r.error || "打开失败"), !r.ok); });
  on("#adbShot", () => {
    const host = adbHostVal(); if(!host) return toast("先填电视 IP", true);
    const img = $("#adbImg"); if(!img) return;
    img.src = "/api/adb?action=screencap&host=" + encodeURIComponent(host) + "&t=" + Date.now();
    img.style.display = "block";
    img.onerror = () => toast("截图失败（可能未授权/黑屏）", true);
  });
  on("#adbLog", async () => {
    const r = await adbCall("logcat", "&lines=200"); if(!r) return;
    const out = $("#adbOut"); if(out){ out.style.display = "block"; out.textContent = r.out || r.error || ""; }
  });
  document.querySelectorAll("[data-adbkey]").forEach(b => b.addEventListener("click", async () => {
    const r = await adbCall("key", "&code=" + b.dataset.adbkey);
    if(r && !r.ok) toast(r.error || "按键失败", true);
  }));
}

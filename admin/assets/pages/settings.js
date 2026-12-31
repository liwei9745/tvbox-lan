/* ============ pages/settings.js：设置（卡片化） ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, empty, drawer } from "../ui.js";

const MODES = [
  { id:"playable", label:"可播（最严，实测媒体通过）" },
  { id:"healthy", label:"健康（存活检测通过）" },
  { id:"all", label:"全部（不过滤）" }
];

const SET_TABS = [
  { id:"net", label:"网络与分流" },
  { id:"scan", label:"扫描与实机" },
  { id:"publish", label:"发布与通知" },
  { id:"source", label:"源登录" },
  { id:"diag", label:"状态诊断" },
  { id:"maint", label:"维护" }
];
function setTab(){
  const q = new URLSearchParams((location.hash.split("?")[1] || ""));
  const t = q.get("tab");
  return SET_TABS.some(x => x.id === t) ? t : "net";
}
function jsEngineStatus(je){
  const localWait = je.state === "starting" ? "内置 Node 启动中" : "内置 Node 待启动，首次运行 JS 检测时自动启动";
  const fallback = je.fallback ? " · 远程未连通，已切换到内置/本机 Node" : "";
  if(je.online) return (je.mode === "embedded" ? "内置 Node" : je.mode === "remote" ? "远程执行器" : "本机执行器") + (je.version ? " " + je.version : "") + " · 运行中" + (je.limit ? " · 并发 " + (je.active || 0) + "/" + je.limit : "") + ((je.queued || 0) > 0 ? " · 排队 " + je.queued : "") + (typeof je.rssMb === "number" ? " · 内存 " + je.rssMb + " MB" : "") + fallback;
  if(je.canStart === true) return localWait + fallback;
  const error = je.error ? " · " + je.error : "";
  if(je.state === "starting") return localWait + "（稍后刷新能力）" + fallback + error;
  if(je.mode === "embedded"){
    const state = {failed:"启动失败", exited:"已退出", unresponsive:"无响应"}[je.state] || "未就绪";
    return "内置 Node " + state + error;
  }
  return (je.mode === "remote" ? "远程执行器未连通" : "未就绪") + fallback + error;
}
function nodeStartupLabel(mode){
  return mode === "eager" ? "随服务启动" : mode === "on-demand" ? "按需启动" : "暂不可读";
}

let dataDirPollTimer = null, dataDirEpoch = 0;
function stopDataDirPoll(){
  dataDirEpoch++;
  clearTimeout(dataDirPollTimer);
  dataDirPollTimer = null;
}
async function fetchDataLocation(){
  const r = await fetch("/api/data-location", { cache: "no-store" });
  const j = await r.json().catch(() => ({ error: "响应不是 JSON" }));
  if(!r.ok) throw new Error(j.error || ("HTTP " + r.status));
  return j;
}
function dataDirShow(text, isErr){
  const el = document.getElementById("dataDirStatus") || document.getElementById("dataDirMsg");
  if(el){ el.textContent = text || ""; el.style.color = isErr ? "var(--bad, #f87171)" : ""; }
}
function dataDirFmtSize(n){
  n = Number(n) || 0;
  if(n >= 1073741824) return (n / 1073741824).toFixed(2) + " GB";
  if(n >= 1048576) return (n / 1048576).toFixed(1) + " MB";
  return Math.max(0, Math.round(n / 1024)) + " KB";
}
function openDataDirPicker(initialPath, currentRoot, onPick){
  let cur = "";
  let lastParent = "";
  let loading = false;
  const d = drawer({
    title: "选择宿主机文件夹",
    body:
      '<div class="dir-picker" id="dirPicker">' +
        '<div class="dir-picker-bar">' +
          '<button class="btn ghost sm" id="dirPickerUp" type="button" aria-label="上一级文件夹">↑ 上一级</button>' +
          '<input id="dirPickerPath" class="dir-picker-path" type="text" autocomplete="off" spellcheck="false" aria-label="当前文件夹路径" placeholder="输入宿主机绝对路径">' +
          '<button class="btn ghost sm" id="dirPickerGo" type="button">前往</button>' +
        '</div>' +
        '<div class="dir-picker-quick" id="dirPickerQuick" aria-label="快捷位置"></div>' +
        '<div class="dir-picker-list" id="dirPickerList" aria-label="子文件夹"><div class="dir-picker-msg">读取中…</div></div>' +
        '<div class="hint dir-picker-note" id="dirPickerNote" role="status" aria-live="polite"></div>' +
      '</div>',
    foot: '<button class="btn primary sm" id="dirPickerPick" type="button">选择此文件夹</button>'
  });
  d.el.classList.add("dir-drawer");
  const q = d.el.querySelector("#dirPickerQuick");
  const listEl = d.el.querySelector("#dirPickerList");
  const pathEl = d.el.querySelector("#dirPickerPath");
  const upEl = d.el.querySelector("#dirPickerUp");
  const noteEl = d.el.querySelector("#dirPickerNote");
  const goEl = d.el.querySelector("#dirPickerGo");
  const pickEl = d.el.querySelector("#dirPickerPick");
  function note(text, isErr){ noteEl.textContent = text || ""; noteEl.classList.toggle("err", !!isErr); }
  function renderQuick(items){
    q.innerHTML = (items || []).slice(0, 14).map(it =>
      '<button class="dir-quick-chip" type="button" data-dir-quick="' + esc(it.path) + '" title="' + esc(it.path) + '">' + esc(it.label) + "</button>"
    ).join("");
    q.querySelectorAll("[data-dir-quick]").forEach(b => b.addEventListener("click", () => load(b.getAttribute("data-dir-quick"))));
  }
  function renderDirs(r){
    const dirs = r.dirs || [];
    if(!dirs.length){
      listEl.innerHTML = '<div class="dir-picker-empty"><b>此文件夹下没有子文件夹</b><span>可以直接点击「选择此文件夹」选择当前位置。</span></div>';
      return;
    }
    listEl.innerHTML = dirs.map(it =>
      '<button class="dir-picker-item' + (it.hidden ? " is-hidden" : "") + '" type="button" data-dir-path="' + esc(it.path) + '" title="' + esc(it.path) + '">' +
        '<svg class="ico" aria-hidden="true" focusable="false"><use href="#i-folder"/></svg>' +
        '<span class="dir-picker-name">' + esc(it.name) + "</span>" +
        '<span class="dir-picker-chev" aria-hidden="true">›</span>' +
      "</button>").join("");
    listEl.querySelectorAll("[data-dir-path]").forEach(b => b.addEventListener("click", () => load(b.getAttribute("data-dir-path"))));
  }
  async function load(path, opts){
    opts = opts || {};
    if(loading) return;
    loading = true;
    note("正在读取文件夹…");
    try{
      const r = await api("/api/data-location/browse", { path: path || "" });
      cur = r.path || "";
      lastParent = r.parent || "";
      pathEl.value = cur;
      upEl.disabled = !lastParent;
      renderQuick(r.quick || []);
      renderDirs(r);
      listEl.scrollTop = 0;
      let msg = "当前位置：" + cur;
      if(r.truncated) msg += " · 子文件夹较多，仅显示前 " + (r.dirs || []).length + " 个，可直接输入路径进入";
      if(opts.fallbackNote) msg = "输入路径不可用，已定位到当前数据目录：" + cur;
      note(msg, !!opts.fallbackNote);
    }catch(e){
      if(opts.fallbackTo && path !== opts.fallbackTo){
        loading = false;
        await load(opts.fallbackTo, { fallbackNote: true });
        return;
      }
      note(e.message || "读取文件夹失败", true);
      pathEl.value = cur;
      if(!cur) listEl.innerHTML = '<div class="dir-picker-empty"><b>无法打开此文件夹</b><span>' + esc(e.message || "") + "</span></div>";
    }finally{
      loading = false;
    }
  }
  upEl.addEventListener("click", () => { if(lastParent) load(lastParent); });
  goEl.addEventListener("click", () => load(pathEl.value.trim()));
  pathEl.addEventListener("keydown", (ev) => { if(ev.key === "Enter"){ ev.preventDefault(); load(pathEl.value.trim()); } });
  pickEl.addEventListener("click", () => {
    if(!cur){ note("请先打开一个文件夹", true); return; }
    if(typeof onPick === "function") onPick(cur);
    d.close();
  });
  requestAnimationFrame(() => { try{ pathEl.focus({preventScroll:true}); pathEl.select(); }catch(_){} });
  const start = String(initialPath || "").trim() || currentRoot || "";
  load(start, { fallbackTo: currentRoot || "", fallbackNote: false });
}
function dataDirCardHtml(dl){
  const cur = esc(dl.current || "");
  if(dl.editable === false){
    return '<div class="card"><div class="card-h"><b>数据保存目录</b></div>' +
      '<div class="hint">当前目录：<span class="mono">' + cur + '</span></div>' +
      '<div class="hint" style="margin-top:6px">' + esc(dl.reason || "当前环境不支持修改数据目录") + '</div></div>';
  }
  const sug = dl.suggestions || [];
  let h = '<div class="hint">当前目录：<span class="mono">' + cur + '</span>' + (dl.label ? " · " + esc(dl.label) : "") + '</div>';
  if(dl.saved && !dl.savedInUse) h += '<div class="hint" style="margin-top:6px;color:var(--warn, #f59e0b)">已保存目录不可用，已回退到当前目录：' + esc(dl.saved) + '</div>';
  if(dl.previous) h += '<div class="hint" style="margin-top:6px">上次迁移前的旧目录（保留）：<span class="mono">' + esc(dl.previous) + '</span></div>';
  h += '<div class="field" style="margin-top:10px"><span>新的数据保存目录（绝对路径）</span>' +
    '<div class="dir-input-row">' +
      '<input id="dataDirInput" list="dataDirList" placeholder="例如 D:\\TVBox-LAN-Data 或 /vol1/1000/tvbox-lan-data" autocomplete="off">' +
      '<button class="btn ghost" id="btnPickDataDir" type="button" aria-haspopup="dialog" title="浏览宿主机文件夹">' +
        '<svg class="ico" aria-hidden="true" focusable="false"><use href="#i-folder"/></svg>浏览文件夹</button>' +
    '</div>' +
    '<div class="hint">可直接输入绝对路径；也可以打开宿主机文件夹，逐级浏览后选择位置。</div></div>';
  if(sug.length){
    h += '<datalist id="dataDirList">' + sug.map(s => '<option value="' + esc(s) + '"></option>').join("") + '</datalist>';
    h += '<div class="row" style="gap:6px;flex-wrap:wrap;margin-top:8px"><span class="hint">快速填入</span>' + sug.slice(0, 4).map(s => '<button class="btn ghost sm" type="button" data-datadir-fill="' + esc(s) + '">' + esc(s) + '</button>').join("") + '</div>';
  }
  h += '<label class="row hint" style="margin-top:10px;gap:6px"><input id="dataDirMigrate" type="checkbox" checked>迁移现有数据到新目录（整目录复制并校验，旧目录保留）</label>';
  h += '<div class="hint" style="margin-top:6px">勾选：目标目录必须为空或不存在，迁移完成后自动重启并改用新目录；不勾选：仅切换目录，新目录中已有的数据会被直接使用（适合切回旧目录）。</div>';
  h += '<div class="row" style="margin-top:12px"><button class="btn primary sm" id="btnApplyDataDir" type="button">应用并重启</button></div>';
  h += '<div id="dataDirStatus" class="hint" role="status" style="margin-top:8px"></div>';
  return card("数据保存目录", h);
}
function startDataDirPoll(){
  stopDataDirPoll();
  const epoch = dataDirEpoch;
  const tick = async () => {
    try{
      const dl = await fetchDataLocation();
      if(epoch !== dataDirEpoch) return;
      const m = dl.migration || {};
      if(m.state === "running"){
        dataDirShow("正在迁移：" + (m.phase || "复制中") + " · " + (m.files || 0) + "/" + (m.totalFiles || 0) + " 个文件 · " + (m.percent || 0) + "%（" + dataDirFmtSize(m.bytes) + " / " + dataDirFmtSize(m.totalBytes) + "）");
        dataDirPollTimer = setTimeout(tick, 800);
        return;
      }
      if(m.state === "error"){
        dataDirShow("迁移失败：" + (m.error || "未知错误"), true);
        const b = document.getElementById("btnApplyDataDir");
        if(b) b.removeAttribute("aria-disabled");
        return;
      }
      if(m.state === "done" || dl.switched){
        const rs = String(m.restart || "");
        if(rs === "manual" || rs.indexOf("手动") === 0){
          dataDirShow(rs === "manual" ? "数据目录已切换，请手动重启服务后生效。" : rs, true);
          return;
        }
        dataDirShow("迁移完成：" + (m.files || 0) + " 个文件（" + dataDirFmtSize(m.bytes) + "），正在重启服务…");
        waitDataDirRestart();
        return;
      }
      dataDirPollTimer = setTimeout(tick, 1000);
    }catch(e){
      if(epoch === dataDirEpoch) dataDirPollTimer = setTimeout(tick, 1200);
    }
  };
  tick();
}
function waitDataDirRestart(){
  stopDataDirPoll();
  const epoch = dataDirEpoch;
  const started = Date.now();
  let sawDown = false;
  let n = 0;
  const tick = async () => {
    n++;
    try{
      const dl = await fetchDataLocation();
      if(epoch !== dataDirEpoch) return;
      const m = dl.migration || {};
      const rs = String(m.restart || "");
      if(rs === "manual" || rs.indexOf("手动") === 0){
        dataDirShow(rs === "manual" ? "数据目录已切换，请手动重启服务后生效。" : rs, true);
        return;
      }
      if(dl && dl.ok && (sawDown || Date.now() - started > 4500)){
        dataDirShow("服务已就绪，正在刷新页面…");
        dataDirPollTimer = setTimeout(() => location.reload(), 600);
        return;
      }
    }catch(e){ if(epoch !== dataDirEpoch) return; sawDown = true; }
    if(n > 90){
      dataDirShow("服务未在预期时间内恢复，请手动重启（桌面版：关闭后重新打开；独立版：关闭窗口后重新运行）。", true);
      return;
    }
    dataDirPollTimer = setTimeout(tick, 1200);
  };
  dataDirPollTimer = setTimeout(tick, 1200);
}

export default async function settingsPage(root){
  const curTab = setTab();
  let svTimer = null;
  root.innerHTML =
    '<div class="subtabs" id="setTabs" role="tablist">' +
      SET_TABS.map(t => '<button class="subtab' + (t.id === curTab ? " on" : "") + '" role="tab" aria-selected="' + (t.id === curTab) + '" data-set="' + t.id + '">' + t.label + "</button>").join("") +
    "</div>" +
    '<div class="settings-grid" id="setGrid">' +
      '<div class="set-group" data-g="net"><div id="cNode" hidden></div><div id="cNet"></div><div id="cJsDev"></div><div id="cSplit"></div></div>' +
      '<div class="set-group" data-g="scan"><div id="cScan"></div><div id="cTv"></div><div id="cL5"></div></div>' +
      '<div class="set-group" data-g="publish"><div id="cPublish"></div><div id="cNotify"></div></div>' +
      '<div class="set-group" data-g="source"><div id="cCreds"></div><div id="cQr"></div></div>' +
      '<div class="set-group" data-g="diag"><div id="cDiagnostics"></div></div>' +
      '<div class="set-group" data-g="maint"><div id="cService"></div><div id="cDataDir"></div><div id="cMaint"></div></div>' +
    "</div>";
  const grid = $("#setGrid", root);
  let qrTimer = null;
  function leaveSettings(){
    clearInterval(svTimer);
    clearInterval(qrTimer);
    stopDataDirPoll();
    window.removeEventListener("hashchange", leaveSettings);
    window.removeEventListener("pagehide", leaveSettings);
  }
  window.addEventListener("hashchange", leaveSettings);
  window.addEventListener("pagehide", leaveSettings);
  function applySetTab(id){
    const q = new URLSearchParams((location.hash.split("?")[1] || ""));
    q.set("tab", id);
    history.replaceState({}, "", "#/settings?" + q.toString());
    root.querySelectorAll("#setTabs .subtab").forEach(b => {
      const on = b.dataset.set === id;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    root.querySelectorAll(".set-group").forEach(g => g.classList.toggle("on", g.dataset.g === id));
  }
    function diagTone(status){
      return ({ ok:"ok", warn:"warn", error:"bad", info:"info" })[status] || "info";
    }
    function diagBadge(status){
      return ({ ok:"正常", warn:"需关注", error:"异常", info:"提示" })[status] || "提示";
    }
  async function renderDiagnostics(){
    const box = $("#cDiagnostics");
    if(!box || box.dataset.loading === "1") return;
    const previous = $("#btnRefreshDiag", box);
    if(previous) previous.setAttribute("aria-busy", "true");
    const copy = $("#btnCopyDiag", box);
    if(copy) copy.disabled = true;
    let restoreFocus = false;
    box.dataset.loading = "1";
    const oldMsg = $("#diagMsg"); if(oldMsg) oldMsg.textContent = "读取中…";
    if(!previous) box.innerHTML = card("状态诊断", '<div class="hint" role="status">读取中…</div>');
    let report = null;
    try{
      const data = await api("/api/diagnostics");
      if(!box.isConnected) return;
      if(!data || typeof data !== "object" || !Array.isArray(data.checks) || data.checks.some(c => !c || typeof c !== "object") || typeof data.text !== "string" || !data.text.trim()){
        throw new Error("invalid diagnostics response");
      }
      const checks = data.checks.map(c =>
        '<div class="row" style="justify-content:space-between;align-items:flex-start;gap:12px;padding:10px 0;border-bottom:1px solid var(--line)">' +
          '<span class="row" style="gap:8px;flex-wrap:wrap">' + tag(diagBadge(c.status), diagTone(c.status)) + '<b>' + esc(c.title || "") + '</b></span>' +
          '<span class="hint" style="flex:1;min-width:180px;text-align:right">' + esc(c.detail || "") + '</span>' +
        '</div>').join("");
      restoreFocus = document.activeElement === previous;
      box.innerHTML = card("状态诊断",
        '<div class="row" style="gap:8px;flex-wrap:wrap">' + tag(diagBadge(data.summary?.status), diagTone(data.summary?.status)) +
          tag("运行端 " + (data.runtime?.label || data.runtime?.kind || "未知")) + tag("源 " + (data.sources?.total || 0)) + '</div>' +
        '<div class="hint" style="margin-top:8px">仅检查当前部署的数据目录、源配置、播放服务连接、解析任务与探针配置；不访问源站或外部浏览器探针。</div>' +
        '<div class="diag-report" style="margin-top:6px">' + checks + '</div>' +
        '<div class="hint" style="margin-top:8px">生成时间：' + esc(data.generatedText || "-") + ' · 版本 ' + esc(data.appVersion || "-") + '</div>' +
        '<div class="row" style="margin-top:12px;gap:8px;flex-wrap:wrap"><button class="btn ghost" id="btnRefreshDiag" type="button">重新诊断</button>' +
        '<button class="btn ghost" id="btnCopyDiag" type="button">复制诊断摘要</button></div>' +
        '<div id="diagMsg" class="hint" role="status" style="margin-top:8px"></div>');
      report = data;
    }catch(_){
      if(!box.isConnected) return;
      restoreFocus = document.activeElement === previous;
      box.innerHTML = card("状态诊断", '<div class="hint" id="diagMsg" role="status" style="color:var(--bad)">诊断摘要暂不可用，请稍后重试或查看运行日志。</div><div class="row" style="margin-top:12px"><button class="btn ghost" id="btnRefreshDiag" type="button">重新诊断</button></div>');
    }finally{
      delete box.dataset.loading;
      const refresh = box.isConnected && $("#btnRefreshDiag", box);
      if(refresh){
        refresh.addEventListener("click", () => renderDiagnostics());
        if(restoreFocus) refresh.focus();
      }
    }
    if(!report) return;
    const copyButton = $("#btnCopyDiag", box);
    copyButton?.addEventListener("click", async () => {
      const text = report.text || "";
      let ok = false;
      try{ if(navigator.clipboard && window.isSecureContext){ await navigator.clipboard.writeText(text); ok = true; } }catch(_){}
      if(!ok){
        const focused = document.activeElement, ta = document.createElement("textarea");
        try{ ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select(); ok = document.execCommand("copy"); }
        catch(_){}
        finally{ ta.remove(); focused?.focus({preventScroll:true}); }
      }
      if(!box.isConnected || !copyButton.isConnected) return;
      const m = $("#diagMsg", box); if(m) m.textContent = ok ? "已复制诊断摘要" : "复制失败，请检查浏览器剪贴板权限";
      toast(ok ? "已复制诊断摘要" : "复制失败", !ok);
    });
  }
  root.querySelectorAll("#setTabs .subtab").forEach(b => b.addEventListener("click", () => { applySetTab(b.dataset.set); if(b.dataset.set === "diag") renderDiagnostics(); }));
  applySetTab(curTab);
  if(curTab === "diag") renderDiagnostics();
  await load();

  async function refreshServiceStatus(){
    const healthEl=document.getElementById("svHealthText"), lifeEl=document.getElementById("svLifeStat");
    if(!healthEl || !lifeEl) return false;
    try{
      const resp=await fetch("/api/service/status", {cache:"no-store"}); const r=await resp.json();
      if(resp.ok && r.ok){
        healthEl.textContent="管理端 "+(r.health?.admin?"正常":"未就绪")+" · 播放端 "+(r.health?.player?"正常":"未就绪");
        lifeEl.textContent="运行时长："+Math.floor((r.uptime_ms||0)/60000)+" 分钟 · 重启次数 "+(r.restarts||0);
      }
    }catch(_){}
    return true;
  }
  async function load(){
    if(!grid.isConnected) return;
    clearInterval(qrTimer);
    if(svTimer){ clearInterval(svTimer); svTimer=null; }
    stopDataDirPoll();
    let st = {}, state = {}, pub = {}, creds = [], ro = {}, rt = {capabilities:{}}, dl = null;
    try{ st = await api("/api/settings"); }catch(e){}
    try{ state = await api("/api/state"); }catch(e){}
    try{ pub = await api("/api/publish"); }catch(e){}
    try{ creds = (await api("/api/creds")).items || []; }catch(e){}
    try{ ro = (await api("/api/rollout")).config || {}; }catch(e){}
    try{ rt = await api("/api/runtime"); }catch(e){}
    try{ dl = await fetchDataLocation(); }catch(e){}
    if(!grid.isConnected) return;

    const net = st.net || {}, scan = st.scan || {}, maint = st.maintenance || {}, tg = st.tg || {};
    const sites = state.sites || [];
    const split = (state.stats || {}).splits || {};
    const pst = pub.publish || {};
    const l5 = state.l5 || {};
    const android = rt.kind === "android" || !!st.node;
    const hasRemoteConfig = !android && (!!rt.kind || !!st.js);
    const copyDiagButton = '<button ' + (android ? 'class="btn ghost" style="min-height:48px"' : 'class="btn ghost sm"') + ' id="btnCopyJsDiag" type="button">复制 JS 诊断</button>';
    const nodeCard = $("#cNode");
    nodeCard.hidden = !android;
    nodeCard.innerHTML = android ? card("内置 Node",
      '<div id="jsDevState" role="status"></div>' +
      '<div id="nodeCurrentMode" class="hint" style="margin-top:8px"></div>' +
      '<div class="hint" style="margin-top:8px">Android 使用设备已内置的 Node 运行 JS，无需配置远程执行器。</div>' +
      '<div class="row" style="margin-top:12px;gap:8px;flex-wrap:wrap">' +
        '<button class="btn ghost" style="min-height:48px" id="btnRefreshNode" type="button">刷新状态</button>' + copyDiagButton +
        '<button class="btn ghost" style="min-height:48px" id="btnRestartNode" type="button">重启 App 重载内置 Node</button></div>' +
      '<div class="hint" id="nodeModeMsg" role="status" style="margin-top:8px"></div>') : "";

    $("#cNet").innerHTML = card("网络",
      '<div class="field"><span>代理地址（留空＝用分流配置）</span>' +
        '<input id="setProxy" value="' + esc(net.proxy_url || "") + '" placeholder="http://user:pass@192.168.100.2:7890"></div>' +
      '<div class="row" style="margin-top:8px">' + tag(net.mode === "override" ? "当前：自定义覆盖" : "当前：默认配置") +
        '<span class="hint" id="netEgress"></span></div>' +
      '<div class="row" style="margin-top:12px"><button class="btn ghost sm" id="btnTestNet">测试出网</button>' +
        '<button class="btn primary sm" id="btnSaveNet" style="margin-left:auto">保存</button></div>');
    const jsDevBox = $("#cJsDev");
    jsDevBox.hidden = !hasRemoteConfig;
    jsDevBox.innerHTML = hasRemoteConfig ? card("JS 执行器",
      '<div class="field"><span>远程 JS 执行器地址（可选，覆盖内置/本机）</span>' +
        '<input id="setJsDevUrl" value="' + esc((st.js || {}).dev_url || "") + '" placeholder="例如 http://192.168.100.5:18097"></div>' +
      '<div class="field" style="margin-top:10px"><span>JS 执行器令牌（可选，对应 JSDEV_TOKEN）</span>' +
        '<input id="setJsDevToken" type="password" value="' + esc((st.js || {}).token || "") + '" placeholder="未设置令牌可留空"></div>' +
      '<div class="hint" style="margin-top:8px">默认使用 JS_DEV 配置的本机执行器。需要覆盖时再填局域网 tvbox-jsdev 地址；宿主机需映射 18097 并建议设置 JSDEV_TOKEN。留空并保存即恢复本机执行器。</div>' +
      '<div id="jsDevState" class="hint" style="margin-top:6px"></div>' +
      '<div class="row" style="margin-top:6px">' + copyDiagButton + '</div>' +
      '<div class="row" style="margin-top:8px"><button class="btn ghost sm" id="btnSaveJsDev" type="button">保存并测试 JS 执行器</button><span class="hint" id="jsDevMsg" role="status"></span></div>'
    ) : "";

    const jsStateEl = $("#jsDevState");
    const nodeModeEl = $("#nodeCurrentMode");
    function showNodeStatus(je){
      jsStateEl.textContent = je ? jsEngineStatus(je) : "内置 Node 状态暂不可读";
      nodeModeEl.textContent = "当前启动方式：" + nodeStartupLabel(je?.startupMode || st.node?.startup_mode);
    }
    if(android) showNodeStatus(rt.capabilities?.jsEngine);
    else if(jsStateEl) jsStateEl.textContent = "当前 JS 引擎：" + jsEngineStatus(rt.capabilities?.jsEngine || {});

    $("#btnSaveJsDev")?.addEventListener("click", async (e) => {
      const button = e.currentTarget, msg = $("#jsDevMsg");
      if(button.getAttribute("aria-disabled") === "true") return;
      button.setAttribute("aria-disabled", "true");
      msg.textContent = "保存中…";
      const dev_url = $("#setJsDevUrl").value.trim();
      let saved = false;
      try{
        await api("/api/settings", { section:"js", values:{ dev_url, token: $("#setJsDevToken").value.trim() } });
        saved = true;
        msg.textContent = "已保存，正在检查执行器状态…";
        const {capabilities: caps = {}} = await api("/api/runtime");
        const je = caps.jsEngine || {};
        jsStateEl.textContent = "当前 JS 引擎：" + jsEngineStatus(je);
        const usable = !!(caps.nodeRunner || je.canStart === true);
        let result;
        if(je.fallback){
          result = "远程未连通；已回退内置/本机 Node";
        }else if(caps.nodeRunner){
          result = je.mode === "remote" ? "远程执行器已连接，JS 预检可用" : "JS 预检可用";
        }else if(je.canStart === true){
          result = jsEngineStatus(je);
        }else{
          result = dev_url ? "远程未连通：请检查地址、令牌和 18097 映射" : "内置/本机 JS 执行器未就绪";
        }
        msg.textContent = "已保存：" + result;
        toast(msg.textContent, !usable);
      }catch(e){
        msg.textContent = (saved ? "已保存，但无法检查执行器状态：" : "保存失败：") + e.message;
        toast(msg.textContent, true);
      }finally{ button.removeAttribute("aria-disabled"); }
    });
    const nodeMsg = $("#nodeModeMsg");
    $("#btnRefreshNode")?.addEventListener("click", async (e) => {
      const button = e.currentTarget;
      if(button.getAttribute("aria-disabled") === "true") return;
      button.setAttribute("aria-disabled", "true");
      nodeMsg.textContent = "正在刷新…";
      try {
        const {capabilities} = await api("/api/runtime");
        if(!capabilities?.jsEngine) throw new Error("内置 Node 状态暂不可读");
        showNodeStatus(capabilities.jsEngine);
        nodeMsg.textContent = "状态已刷新。";
      } catch (_) { nodeMsg.textContent = "暂时无法刷新，请稍后重试。"; }
      finally { button.removeAttribute("aria-disabled"); }
    });
    $("#btnRestartNode")?.addEventListener("click", () => {
      if(typeof window.TVBoxHost?.restartApp !== "function") { nodeMsg.textContent = "请在 Android App 中重启。"; return; }
      nodeMsg.textContent = "正在重载内置 Node…";
      try { if(!window.TVBoxHost.restartApp()) nodeMsg.textContent = "无法自动重载，请重新打开 App。"; }
      catch (_) { nodeMsg.textContent = "无法自动重载，请重新打开 App。"; }
    });
    $("#btnCopyJsDiag")?.addEventListener("click", async () => {
      let text;
      try { text = JSON.stringify(await api("/api/js/diagnostics"), null, 2); }
      catch (e) { toast("读取 JS 诊断失败：" + e.message, true); return; }
      let ok = false;
      try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); ok = true; } } catch (e) {}
      if (!ok) {
        const focused = document.activeElement, ta = document.createElement("textarea");
        try { ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select(); ok = document.execCommand("copy"); }
        catch (_) {}
        finally { ta.remove(); focused?.focus({preventScroll:true}); }
      }
      toast(ok ? "已复制 JS 诊断" : "复制失败，请从日志查看诊断", !ok);
    });

    $("#cScan").innerHTML = card("扫描",
      '<div class="field"><span>引擎自动扫描间隔（小时）</span>' +
        '<input id="setHours" type="number" min="0.5" max="168" step="0.5" value="' + esc(String(scan.auto_hours || 6)) + '"></div>' +
      '<div class="row" style="margin-top:8px">' + tag("默认 " + (scan.default_hours || 6) + " 小时") +
        tag("引擎超时 " + (scan.engine_timeout || 120) + "s") + tag("深度并发 " + (scan.deep_workers || 4)) + "</div>" +
      '<div class="field" style="margin-top:10px"><span>订阅爬取间隔（小时）</span>' +
        '<input id="setCrawl" type="number" min="1" max="168" step="1" value="' + esc(String((st.crawl || {}).interval_hours || 12)) + '"></div>' +
      '<div class="field" style="margin-top:10px"><span>暂停后多少小时自动探活恢复（0=不恢复）</span>' +
        '<input id="setResume" type="number" min="0" max="720" step="1" value="' + esc(String((st.crawl || {}).auto_resume_hours || 24)) + '"></div>' +
      '<div class="field" style="margin-top:10px"><span>连续失败多少次自动暂停任务（0=不暂停）</span>' +
        '<input id="setMaxFails" type="number" min="0" max="20" step="1" value="' + esc(String((st.crawl || {}).max_fails || 5)) + '"></div>' +
      '<div class="field" style="margin-top:10px"><span>每 N 次爬取自动清理失效源（0=关闭）</span>' +
        '<input id="setPrune" type="number" min="0" max="50" step="1" value="' + esc(String((st.crawl || {}).prune_every || 0)) + '"></div>' +
      ((st.crawl || {}).last_prune ? '<div class="hint" style="margin-top:6px">上次自动清理：' + fmtTime(st.crawl.last_prune.ts) + '，删除 ' + (st.crawl.last_prune.deleted || 0) + ' 个</div>' : "") +
      '<div class="row" style="margin-top:12px"><a class="btn ghost sm" href="#/tasks">定时任务</a>' +
        '<button class="btn primary sm" id="btnSaveScan" style="margin-left:auto">保存</button></div>');

    $("#cPublish").innerHTML = card("发布策略",
      '<div class="field"><span>过滤模式</span><select id="pubMode">' +
        MODES.map(m => '<option value="' + m.id + '"' + (pst.mode === m.id ? " selected" : "") + ">" + m.label + "</option>").join("") +
      "</select></div>" +
      '<div class="row" style="gap:10px;margin-top:10px">' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="pubDead"' + (pst.dropDead ? " checked" : "") + ">丢弃失效</label>" +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="pubUn"' + (pst.dropUnplayable ? " checked" : "") + ">丢弃不可播</label>" +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="pubWeak"' + (pst.dropWeak ? " checked" : "") + ">丢弃弱源</label>" +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="pubRisk"' + (pst.dropRisky ? " checked" : "") + ">丢弃高风险</label></div>" +
      '<div class="row" style="margin-top:10px">' + tag("发布 " + (pub.published || 0) + " / 总 " + (pub.total || 0)) +
        '<button class="btn primary sm" id="btnSavePub" style="margin-left:auto">保存并发布</button></div>' +
      '<div class="row" style="margin-top:10px;gap:8px;border-top:1px solid var(--line);padding-top:10px">' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="rollAuto"' + (ro.auto ? " checked" : "") + ">自动转正</label>" +
        '<span class="hint">连续 ' + (ro.days || 7) + ' 天 × ' + (ro.per_day || 3) + ' 次稳定后自动转正</span></div>');

    $("#cSplit").innerHTML =
      '<section class="card set-strip">' +
        '<div class="set-strip-main">' +
          '<span class="set-strip-title">分流</span>' +
          '<div class="row" style="gap:6px">' + tag("直连 " + (split.direct || 0)) + tag("代理 " + (split.proxy || 0)) + tag("未知 " + (split.unknown || 0)) + "</div>" +
          '<span class="hint">最近刷新：' + (state.stats && state.stats.splitTs ? fmtTime(state.stats.splitTs) : "未同步") + "</span>" +
        "</div>" +
        '<div class="row set-strip-actions"><button class="btn ghost sm" id="btnSplit">立即刷新</button>' +
          '<a class="btn ghost sm" href="#/tasks">定时任务</a></div>' +
      "</section>";

    $("#cCreds").innerHTML = card("凭据",
      '<div class="field"><span>源</span><select id="credKey">' +
        sites.map(s => '<option value="' + esc(s.key) + '">' + esc(s.name) + "</option>").join("") + "</select></div>" +
      '<label class="field"><span>Cookie（整段粘贴）</span><textarea id="credCookie" rows="3" placeholder="a=1; b=2"></textarea></label>' +
      '<div class="row" style="margin-top:10px">' +
        '<button class="btn ghost sm" id="btnCredTest">测试</button>' +
        '<button class="btn ghost sm" id="btnCredClear">清除</button>' +
        '<button class="btn primary sm" id="btnCredSave" style="margin-left:auto">保存</button></div>' +
      '<div class="hint" style="margin-top:8px">已保存：' +
        (creds.length ? creds.map(c => esc(c.name) + (c.has_cookie ? " ✓" : "")).join("、") : "无") + "</div>");

    $("#cQr").innerHTML = card("二维码登录",
      '<div class="hint">B站 / 网盘类源需要在手机上扫码登录。</div>' +
      '<div id="qrOut" class="qr-stage"><span>先在「凭据」卡选择源，再点击下方按钮生成 B站登录二维码。</span></div>' +
      '<div class="row" style="margin-top:12px"><button class="btn ghost sm" id="btnQr">生成 B站二维码</button></div>');

    const tv = st.tv || {};
    $("#cTv").innerHTML = card("真机实测",
      '<div class="field"><span>电视或模拟器 ADB 地址</span>' +
        '<input id="tvHost" placeholder="192.168.100.158 或 127.0.0.1:5556" value="' + esc(tv.host || "") + '"></div>' +
      '<div class="field" style="margin-top:10px"><span>实测客户端</span>' +
        '<select id="tvClient">' +
          '<option value="fongmi"' + ((tv.client || "fongmi") === "fongmi" ? " selected" : "") + '>TVBox / FongMi</option>' +
          '<option value="arcane"' + (tv.client === "arcane" ? " selected" : "") + '>ArcaneTV</option>' +
        '</select></div>' +
      '<div class="row" style="margin-top:10px;gap:14px;flex-wrap:wrap">' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="tvAuto"' + (tv.auto_tv ? " checked" : "") + ">一键检测时自动做真机实测</label>" +
        '<label class="row hint" style="gap:6px">每次最多 <input id="tvMax" type="number" min="1" max="20" value="' + esc(String(tv.max_tv || 6)) + '" style="width:64px;padding:4px 6px;border-radius:6px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"> 个</label>' +
      "</div>" +
      '<div class="hint" style="margin-top:8px">没电视时，可以在 NAS 上跑一个安卓模拟器容器，把它当成「电视」：</div>' +
      '<pre class="mono" style="margin-top:6px;background:var(--surface-2);padding:8px;border-radius:8px;font-size:11px;overflow:auto;white-space:pre-wrap">docker run -d --name tvbox-android --device /dev/kvm --privileged -p 5556:5555 -p 6081:6080 -e EMULATOR_DEVICE="Samsung Galaxy S10" -e WEB_VNC=true budtmo/docker-android:emulator_11.0</pre>' +
      '<div class="row" style="margin-top:10px;gap:6px;flex-wrap:wrap">' +
        '<button class="btn ghost sm" id="tvTest">测试连接</button>' +
        '<button class="btn ghost sm" id="emuUse">用模拟器</button>' +
        '<button class="btn ghost sm" id="emuStart">启动模拟器</button>' +
        '<button class="btn ghost sm" id="emuStop">停止模拟器</button>' +
        '<button class="btn ghost sm" id="emuInstall">安装 TVBox</button>' +
        '<button class="btn ghost sm" id="emuArcane">安装 ArcaneTV</button>' +
        '<button class="btn ghost sm" id="emuArcaneCfg">自动配置 ArcaneTV</button>' +
        '<button class="btn ghost sm" id="emuStatus">模拟器状态</button>' +
        '<button class="btn ghost sm" id="emuLand">横屏</button>' +
        '<button class="btn ghost sm" id="emuPort">竖屏</button>' +
        '<span class="hint" id="tvMsg"></span>' +
        '<button class="btn primary sm" id="tvSave" style="margin-left:auto">保存</button></div>' +
      '<div class="hint" id="emuMsg" style="margin-top:8px"></div>');
    $("#cL5").innerHTML =
      '<section class="card set-strip">' +
        '<div class="set-strip-main">' +
          '<span class="set-strip-title">L5 实机</span>' +
          '<div class="row" style="gap:6px">' + tag("可播 " + (l5.ok || 0), "ok") + tag("已记录 " + (l5.total || 0)) + "</div>" +
          '<span class="hint">真机实测记录，会进入「实机版」接口。</span>' +
        "</div>" +
        '<div class="row set-strip-actions"><a class="btn ghost sm" href="#/stage?mode=adb">去真机记录</a></div>' +
      "</section>";

    $("#cNotify").innerHTML = card("通知（Telegram）",
      '<div class="row" style="gap:10px"><label class="row hint" style="gap:6px"><input type="checkbox" id="tgOn"' + (tg.enabled ? " checked" : "") + ">启用扫描结果通知</label></div>" +
      '<label class="field" style="margin-top:10px"><span>Bot Token</span><input id="tgToken" value="' + esc(tg.bot_token || "") + '" placeholder="123456:ABC-DEF…"></label>' +
      '<label class="field"><span>Chat ID</span><input id="tgChat" value="' + esc(tg.chat_id || "") + '" placeholder="-1001234567890 或 私聊 id"></label>' +
      '<div class="row" style="margin-top:10px"><button class="btn ghost sm" id="tgTest">发送测试</button>' +
        '<button class="btn primary sm" id="tgSave" style="margin-left:auto">保存</button></div>' +
      '<div class="hint" id="tgMsg" style="margin-top:8px">扫描（引擎/CMS/深度）完成后会推送一条汇总。</div>');

    $("#cMaint").innerHTML =
      '<section class="card set-strip">' +
        '<div class="set-strip-main">' +
          '<span class="set-strip-title">维护</span>' +
          '<div class="row" style="gap:6px">' + tag("停用源 " + (maint.disabled || 0)) + tag("记录 " + (maint.records || 0)) + "</div>" +
          '<span class="hint">最近备份：' + ((maint.backups || []).length ? (maint.backups || []).slice(0, 3).map(esc).join("、") : "暂无") + "</span>" +
        "</div>" +
        '<div class="row set-strip-actions"><button class="btn danger sm" id="btnPrune">清理失效源</button>' +
          '<a class="btn ghost sm" href="#/backup">备份中心</a></div>' +
      "</section>";

    $("#cDataDir").innerHTML = dl ? dataDirCardHtml(dl) : "";
    if(dl){
      const box = $("#cDataDir");
      box.querySelectorAll("[data-datadir-fill]").forEach(b => b.addEventListener("click", () => {
        const inp = $("#dataDirInput");
        if(inp){ inp.value = b.getAttribute("data-datadir-fill") || ""; inp.focus(); }
      }));
      const pickBtn = $("#btnPickDataDir");
      if(pickBtn) pickBtn.addEventListener("click", () => {
        const inp = $("#dataDirInput");
        openDataDirPicker(((inp && inp.value) || "").trim(), dl.current || "", (path) => {
          if(inp) inp.value = path;
          dataDirShow("已选择目录：" + path + "，确认后点击「应用并重启」。");
          setTimeout(() => { const curInp = $("#dataDirInput"); if(curInp){ try{ curInp.focus(); }catch(_){} } }, 320);
        });
      });
      const btn = $("#btnApplyDataDir");
      if(btn) btn.addEventListener("click", async (ev) => {
        const button = ev.currentTarget;
        if(button.getAttribute("aria-disabled") === "true") return;
        const inp = $("#dataDirInput");
        const path = ((inp && inp.value) || "").trim();
        const migEl = $("#dataDirMigrate");
        const migrate = !!(migEl && migEl.checked);
        if(!path){ dataDirShow("请填写新的数据保存目录", true); return; }
        const tip = migrate ? "并迁移现有数据（复制到新目录，旧目录保留）" : "不迁移，直接使用该目录中已有的数据（若为空则从头开始）";
        if(!confirm("将数据保存目录切换为：\n" + path + "\n\n" + tip + "。\n\n服务会自动重启以生效，继续？")) return;
        button.setAttribute("aria-disabled", "true");
        dataDirShow("正在校验目标目录…");
        try{
          const r = await api("/api/data-location", { path, migrate });
          if(r.started) startDataDirPoll(); else waitDataDirRestart();
        }catch(e){
          dataDirShow("失败：" + e.message, true);
          toast(e.message, true);
          button.removeAttribute("aria-disabled");
        }
      });
      const m = dl.migration || {};
      if(m.state === "running"){ startDataDirPoll(); }
      else if(dl.switched){
        const rs = String(m.restart || "");
        if(rs === "manual" || rs.indexOf("手动") === 0){
          dataDirShow(rs === "manual" ? "数据目录已切换，请手动重启服务后生效。" : rs, true);
        } else { waitDataDirRestart(); }
      }
    }

    const svResult = await api("/api/service/status").catch(() => ({ok:false}));
    if(!grid.isConnected) return;
    const sv = svResult.ok === false ? {ok:false}: (svResult.ok ? svResult : {ok:false});
    const svPref = sv.ok ? Object.assign({}, sv) : {};
    $("#cService").innerHTML = card("服务与后台",
      '<div class="row" style="gap:6px">' + tag(sv.ok ? (sv.runtime?.label || "当前服务") : "服务状态不可读", sv.ok ? "ok" : "bad") +
      '<span class="hint" id="svHealthText">' + (sv.ok ? "管理端 " + (sv.health?.admin ? "正常" : "未就绪") + " · 播放端 " + (sv.health?.player ? "正常" : "未就绪") : "稍后刷新") + "</span></div>" +
      '<div class="hint" id="svLifeStat" style="margin-top:8px">运行时长：' + esc(Math.floor((sv.uptime_ms || 0) / 60000)) + " 分钟 · 重启次数 " + esc(sv.restarts || 0) + "</div>" +
      '<label class="row hint" style="margin-top:10px;gap:6px"><input id="svAuto" type="checkbox"' + (svPref.auto_recover !== false ? " checked" : "") + ">异常退出有限自动恢复</label>" +
      '<label class="field" style="margin-top:8px"><span>最多连续尝试</span><input id="svRetries" type="number" min="0" max="5" value="' + esc(svPref.max_retries ?? 3) + '"></label>' +
      '<div class="row" style="margin-top:10px"><button class="btn ghost sm" id="svRefresh">刷新状态</button><button class="btn primary sm" id="svSave" style="margin-left:auto">保存</button></div>' +
      '<div class="hint" style="margin-top:8px">' + esc(sv.actions?.reason || "服务启停需使用对应平台入口") + "</div>" +
      '<div class="hint" style="margin-top:6px">' + (sv.androidFgs?.limited ? "Android 15：前台服务 24 小时内最多 6 小时后需手动重启；不支持从开机广播自动启动，请手动打开应用启动服务" : "") + "</div>");
    if(window.tvboxlan?.bootStatus){
      window.tvboxlan.bootStatus().then(b => {
        const row = document.createElement("label"); row.className = "row hint"; row.style.marginTop = "10px"; row.style.gap = "6px";
        row.innerHTML = '<input id="svBoot" type="checkbox"' + (b.enabled ? " checked" : "") + (b.supported ? "" : " disabled") + ">Windows/Linux 开机启动" + (b.supported ? "" : "（当前平台不支持）");
        $("#cService .card")?.appendChild(row);
        $("#svBoot")?.addEventListener("change", async e => { const want=e.target.checked; try{ const r=await window.tvboxlan.setBoot(want); e.target.checked=!!r.enabled; if(!!r.enabled===want) toast(want ? "已开启开机启动" : "已关闭开机启动"); else toast("开机启动设置未生效，请检查系统登录项权限", true); }catch(err){ toast(err.message, true); e.target.checked=!want; } });
      }).catch(()=>{});
    }
    if(sv.dockerControl){
      $("#cService .card")?.insertAdjacentHTML("beforeend",
        '<div style="margin-top:12px"><div class="hint">Docker 服务控制（仅白名单容器）</div>' +
        '<div class="row" style="gap:6px;flex-wrap:wrap;margin-top:6px">' +
        '<button class="btn ghost sm" data-sv-docker="status" type="button">查看状态</button>' +
        '<button class="btn ghost sm" data-sv-docker="start" type="button">启动</button>' +
        '<button class="btn ghost sm" data-sv-docker="restart" type="button">重启</button>' +
        '<button class="btn ghost sm" data-sv-docker="stop" type="button">停止</button></div>' +
        '<div id="svDockerInfo" class="hint" role="status" style="margin-top:6px">控制对象：tvbox-admin、tvbox-player</div></div>');
      $("#cService").querySelectorAll("[data-sv-docker]").forEach(btn => btn.addEventListener("click", async () => {
        const action = btn.getAttribute("data-sv-docker");
        if((action === "stop" || action === "restart") && !confirm("将" + (action === "stop" ? "停止" : "重启") + " tvbox-admin 和 tvbox-player 容器，管理页可能暂时断开。继续？")) return;
        const box = $("#svDockerInfo");
        box.textContent = "正在请求 Docker…";
        try{
          const r = await api("/api/service/docker", {action});
          if(!r.ok) throw new Error(r.error || ("docker 返回 " + r.returncode));
          box.textContent = "Docker：" + action + (r.detail ? " · " + r.detail.replace(/\n/g, " / ") : "");
          toast("Docker 操作完成");
          if(action === "start" || action === "restart") setTimeout(() => load(), 1500);
        }catch(e){ box.textContent = "Docker 操作失败：" + e.message; toast(e.message, true); }
      }));
    } else if(sv.runtime?.kind === "docker"){
      $("#cService .card")?.insertAdjacentHTML("beforeend", '<div class="hint" style="margin-top:8px">Docker 控制未开启：需要挂载 /var/run/docker.sock，并设置环境变量 TVBOX_DOCKER_CONTROL=1。</div>');
    }
    svTimer=setInterval(async () => {
      if(!grid.isConnected || !document.getElementById("svLifeStat")){ clearInterval(svTimer); svTimer=null; return; }
      await refreshServiceStatus();
    }, 5000);
    $("#svRefresh").addEventListener("click", () => load());
    $("#svSave").addEventListener("click", async () => {
      try{ await api("/api/service/preferences", {auto_recover: $("#svAuto").checked, max_retries: Number($("#svRetries").value)}); toast("服务策略已保存"); load(); }
      catch(e){ toast(e.message, true); }
    });

    /* 事件 */
    $("#btnSaveNet").addEventListener("click", async () => {
      try{ await api("/api/settings", { section:"net", values:{ proxy_url: $("#setProxy").value.trim() } }); toast("已保存"); load(); }
      catch(e){ toast(e.message, true); }
    });
    $("#btnTestNet").addEventListener("click", async () => {
      const el = $("#netEgress"); el.textContent = "测试中…";
      try{
        const r = await api("/api/netprobe", {});
        const last = (r.config && r.config.last) || {};
        el.textContent = "直连 " + (last.direct || "?") + " · 代理 " + (last.proxy || "?");
      }catch(e){ el.textContent = "失败：" + e.message; }
    });
    $("#btnSaveScan").addEventListener("click", async () => {
      try{ await api("/api/settings", { section:"scan", values:{ auto_hours: $("#setHours").value } }); toast("已保存"); load(); }
      catch(e){ toast(e.message, true); }
    });
    $("#btnSavePub").addEventListener("click", async () => {
      try{
        const r = await api("/api/publish", { mode: $("#pubMode").value,
          dropDead: $("#pubDead").checked, dropUnplayable: $("#pubUn").checked,
          dropWeak: $("#pubWeak").checked, dropRisky: $("#pubRisk").checked });
        toast("已发布：" + ((r.publish || {}).published || 0) + " 站");
        load();
      }catch(e){ toast(e.message, true); }
    });
    $("#tvSave").addEventListener("click", async () => {
      try{
        await api("/api/settings", { section:"tv", values:{ host: $("#tvHost").value, auto_tv: $("#tvAuto").checked, max_tv: $("#tvMax").value, client: $("#tvClient").value } });
        toast("已保存电视/模拟器设置"); load();
      }catch(e){ toast(e.message, true); }
    });
    const emuCall = async (act) => {
      $("#emuMsg").textContent = "处理中…";
      try{
        const r = await api("/api/emulator/ctl?act=" + act);
        if(r.ok){
          $("#emuMsg").textContent = act === "status" ? ("模拟器：" + (r.container || "?") + " · ADB " + (r.adb ? "已连接" : "未连接") + " · TVBox " + (r.pkg ? "已安装" : "未安装") + " · " + (r.novnc || "")) :
            act === "landscape" ? "已切换横屏" : act === "portrait" ? "已切换竖屏" :
            (act === "start" ? "模拟器已启动，ADB " + (r.adb ? "已连接" : "还在启动") : act === "install" ? "TVBox 安装完成" : "已停止");
          if(r.novnc) $("#emuMsg").innerHTML += ' · <a href="' + r.novnc + '" target="_blank" rel="noopener">打开模拟器画面</a>';
        }else{ $("#emuMsg").textContent = "失败：" + (r.error || "未知错误"); }
      }catch(e){ $("#emuMsg").textContent = "失败：" + e.message; }
    };
    api("/api/emulator/ctl?act=status").then(r => {
      const el = $("#emuMsg");
      if(!el) return;
      el.textContent = r.ok ? ("模拟器运行中 · ADB 已连接 · TVBox " + (r.pkg ? "已安装" : "未安装") + (r.novnc ? " · " + r.novnc : "")) :
        ("模拟器未运行" + (r.container ? "（" + r.container + "）" : "（容器不存在）"));
    }).catch(()=>{});
    $("#emuUse").addEventListener("click", () => { $("#tvHost").value = "127.0.0.1:5556"; toast("已填入模拟器地址，记得点保存"); });
    $("#emuStart").addEventListener("click", () => emuCall("start"));
    $("#emuStop").addEventListener("click", () => emuCall("stop"));
    $("#emuInstall").addEventListener("click", () => emuCall("install"));
    $("#emuArcane").addEventListener("click", () => emuCall("install&apk=/vol1/1000/docker/tvbox-lan/data/apk/ArcaneTV-arm64.apk"));
    $("#emuArcaneCfg").addEventListener("click", async () => {
      $("#emuMsg").textContent = "写入 ArcaneTV 插件接口…";
      try{
        const r = await api("/api/emulator/ctl?act=arcane");
        $("#emuMsg").textContent = r.ok ? ("ArcaneTV 已自动配置：" + r.url + " · 已加载站点 " + (r.sites || 0) + " 个（全程无需手动操作）") : ("失败：" + (r.error || "未知错误"));
      }catch(e){ $("#emuMsg").textContent = "失败：" + e.message; }
    });
    $("#emuStatus").addEventListener("click", () => emuCall("status"));
    $("#emuLand").addEventListener("click", () => emuCall("landscape").then(() => setTimeout(() => emuCall("status"), 800)));
    $("#emuPort").addEventListener("click", () => emuCall("portrait"));
    $("#tvTest").addEventListener("click", async () => {
      $("#tvMsg").textContent = "检测中…";
      try{
        await api("/api/settings", { section:"tv", values:{ host: $("#tvHost").value, auto_tv: $("#tvAuto").checked, max_tv: $("#tvMax").value, client: $("#tvClient").value } });
        const r = await api("/api/emulator/status");
        $("#tvMsg").textContent = r.ok ? ("已连接 · " + (r.devices || []).filter(d => d.state === "device").map(d => d.serial).join(", ")) :
          ("未连接：" + (r.error || (r.connect && r.connect.error) || r.devices_error || "adb 没有发现设备"));
      }catch(e){ $("#tvMsg").textContent = "失败：" + e.message; }
    });
    $("#rollAuto").addEventListener("change", async () => {
      try{
        await api("/api/rollout", { auto: $("#rollAuto").checked });
        toast($("#rollAuto").checked ? "已开启自动转正" : "已关闭自动转正"); load();
      }catch(e){ toast(e.message, true); }
    });
    $("#btnSplit").addEventListener("click", async () => {
      try{ const r = await api("/api/monitor", {}); toast("已刷新 " + (r.checked || 0) + " 个"); load(); }
      catch(e){ toast(e.message, true); }
    });
    $("#btnCredSave").addEventListener("click", async () => {
      try{
        await api("/api/creds", { key: $("#credKey").value, cookie: $("#credCookie").value.trim() });
        toast("已保存凭据"); load();
      }catch(e){ toast(e.message, true); }
    });
    $("#btnCredClear").addEventListener("click", async () => {
      if(!confirm("清除这个源的凭据？")) return;
      try{ await api("/api/creds", { key: $("#credKey").value, action:"clear" }); toast("已清除"); load(); }
      catch(e){ toast(e.message, true); }
    });
    $("#btnCredTest").addEventListener("click", async () => {
      try{
        const r = await api("/api/creds", { key: $("#credKey").value, action:"test" });
        toast(r.ok ? "可用 · 分类 " + (r.classes || 0) + " · 列表 " + (r.list || 0) : "失败：" + (r.error || ""), !r.ok);
      }catch(e){ toast(e.message, true); }
    });
    $("#btnQr").addEventListener("click", async () => {
      const out = $("#qrOut");
      const key = ($("#credKey") || {}).value || "";
      if(!key){ out.textContent = "先在「凭据」卡选一个源"; return; }
      out.textContent = "生成中…";
      try{
        const r = await api("/api/qrlogin", { key, action:"start" });
        out.innerHTML = '二维码链接：<a href="' + esc(r.url || "") + '" target="_blank" rel="noopener">打开扫码页</a>' +
          '<br><span class="hint" id="qrState">等待扫码…</span>';
        let n = 0;
        if(!out.isConnected) return;
        clearInterval(qrTimer);
        const timer = qrTimer = setInterval(async () => {
          n++;
          if(n > 60){ clearInterval(timer); return; }
          try{
            const s = await api("/api/qrlogin/status?key=" + encodeURIComponent(key));
            if(!out.isConnected || qrTimer !== timer) return;
            const el = $("#qrState", out);
            if(el) el.textContent = (s.message || s.state || "") + "（" + n + "s）";
            if(s.state === "ok" || s.state === "expired" || s.state === "error" || !s.running){
              clearInterval(timer);
              if(s.state === "ok"){ toast("扫码登录成功，已保存凭据"); load(); }
              else if(s.state === "expired") toast("二维码已过期，请重新生成", true);
            }
          }catch(e){}
        }, 2000);
      }catch(e){ out.textContent = "失败：" + e.message; }
    });
    $("#tgSave").addEventListener("click", async () => {
      try{
        await api("/api/settings", { section:"tg", values:{ enabled: $("#tgOn").checked,
          bot_token: $("#tgToken").value.trim(), chat_id: $("#tgChat").value.trim() } });
        toast("通知设置已保存"); load();
      }catch(e){ toast(e.message, true); }
    });
    $("#tgTest").addEventListener("click", async () => {
      const m = $("#tgMsg"); m.textContent = "发送中…";
      try{
        const r = await api("/api/notify/test", {});
        m.textContent = r.ok ? "发送成功" : ("失败：" + (r.error || "未知") + (r.proxy ? "（已尝试代理）" : ""));
      }catch(e){ m.textContent = "失败：" + e.message; }
    });
    $("#btnPrune").addEventListener("click", async () => {
      try{
        const p = await api("/api/prune", {});
        const n = (p.candidates || []).length;
        if(!n) return toast("没有可清理的失效源");
        if(!confirm("将清理 " + n + " 个连续失败的失效源，确认？")) return;
        const r = await api("/api/prune", { confirm:true });
        toast("已清理 " + (r.deleted || n) + " 个"); load();
      }catch(e){ toast(e.message, true); }
    });
  }
}

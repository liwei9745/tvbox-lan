/* ============ pages/stage.js：检测中心（统一健康状态 + 一键检测 + 高级工具） ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { ensurePlayerClient, clientLabel, playerSummary } from "../player-clients.js?v=20270101c";
import { tag, empty, drawer, skeletonRows } from "../ui.js";
import { bindProbeCheck, bindMediaCheck, cancelMediaCheck, parseEvidence, parseCounts, parseSummary } from "../media-check.js?v=20270101c";

const STATUS = {
  ok:      { label: "可用",   tone: "ok"   },
  client:  { label: "可解析", tone: "warn" },
  pan:     { label: "网盘",   tone: "info" },
  dead:    { label: "失效",   tone: "bad"  },
  untested:{ label: "未检测", tone: ""     },
  searchbad:{ label: "搜索异常", tone: "bad" },
  unknown: { label: "待确认", tone: "warn" }
};
const FILTERS = [
  { id:"all", label:"全部" }, { id:"ok", label:"可用" }, { id:"client", label:"可解析" },
  { id:"pan", label:"网盘" }, { id:"dead", label:"失效" }, { id:"untested", label:"未检测" },
  { id:"searchbad", label:"搜索异常" }, { id:"unknown", label:"待确认" }
];
const KIND_LABELS = { py:"Python 源", js:"JS 源", cms:"CMS 源", jar:"JAR 源", conflux:"Conflux 扩展", pan:"网盘源", other:"其他源" };
let MODE = "engine";
let FLT = "all";
let Q = "";
let FLT_DATE = "";
let FLT_FROM = "";
let FLT_URL = "";
let FLT_KIND = "";
let FLT_LOCATION = "";
let SUMMARY = { items: [], counts: {}, total: 0 };
let QUICK_TIMER = null, advancedTimer = null;
let QUICK_DEVICE_PENDING = false;
let ADV_OPEN = false;
const TV_ROWS = 4;
let ROWS_PAGE = 0;
const JS_PRECHECKS = new Map();

function readState(){
  const p = new URLSearchParams(location.hash.split("?")[1] || "");
  MODE = p.get("mode") === "adb" ? "adb" : "engine";
  FLT = FILTERS.some(f => f.id === p.get("f")) ? p.get("f") : "all";
  Q = p.get("q") || "";
  FLT_DATE = p.get("date") || "";
  FLT_FROM = p.get("src") || "";
  FLT_URL = p.get("url") || "";
  FLT_KIND = p.get("kind") || "";
  FLT_LOCATION = p.get("location") || "";
  ADV_OPEN = p.get("adv") === "1";
}
function writeState(){
  const p = new URLSearchParams();
  if(MODE !== "engine") p.set("mode", MODE);
  if(FLT !== "all") p.set("f", FLT);
  if(Q) p.set("q", Q);
  if(FLT_DATE) p.set("date", FLT_DATE);
  if(FLT_FROM) p.set("src", FLT_FROM);
  if(FLT_URL) p.set("url", FLT_URL);
  if(FLT_KIND) p.set("kind", FLT_KIND);
  if(FLT_LOCATION) p.set("location", FLT_LOCATION);
  if(ADV_OPEN) p.set("adv", "1");
  history.replaceState({}, "", "#/stage" + (p.toString() ? "?" + p.toString() : ""));
}

function statusChip(st){ const s = STATUS[st] || STATUS.untested; return tag(s.label, s.tone); }
function stageText(st){
  return st === "promoted" ? "已转正" : st === "candidate" ? "候选" : st === "rejected" ? "已拒绝" : "普通";
}

let runtime = {};
function canRunJs(caps){
  return !!(caps?.nodeRunner || caps?.jsEngine?.canStart === true);
}
function coldJs(caps = runtime.capabilities){
  return !caps?.nodeRunner && caps?.jsEngine?.canStart === true;
}
function executionLabel(rt){
  const label = rt.label || "运行端未知";
  return rt.kind === "android" ? label + " 内置服务" : label + " 服务端";
}
function setQuickOptState(id, available, availableText, unavailableText){
  const box = $("#" + id), wrap = $("#" + id + "Wrap"), state = $("#" + id + "State");
  if(box) box.title = available ? availableText : unavailableText;
  if(wrap){ wrap.classList.toggle("is-available", !!available); wrap.classList.toggle("is-disabled", !available); }
  if(state) state.textContent = available ? availableText : unavailableText;
}
function syncQuickOpts(){
  const boxes = Array.from(document.querySelectorAll("#quickCard .quick-opt input[type=checkbox]"));
  let selected = 0;
  for(const box of boxes){
    const wrap = box.closest(".quick-opt");
    if(box.checked) selected++;
    if(wrap){
      wrap.classList.toggle("is-checked", box.checked);
      wrap.classList.toggle("is-disabled", box.disabled);
      wrap.classList.toggle("is-available", !box.disabled);
    }
  }
  const cnt = $("#quickOptCount");
  if(cnt) cnt.textContent = "已勾选 " + selected + " 项";
}

function setCapabilities(rt, initial){
  runtime = rt;
  const caps = rt.capabilities || {};
  const js = canRunJs(caps);
  const adb = $('[data-mode="adb"]');
  const android = rt.kind === "android";
  adb.style.display = android ? "none" : "";
  adb.disabled = android || !caps.adbControl;
  $("#adbHint").style.display = android ? "none" : "";
  if(android) $("#pageSub").textContent = "源检测与本机播放器真机实测";
  else if(!adb.dataset.wired){ wireAdb(); adb.dataset.wired = "1"; }
  if(adb.disabled && MODE === "adb"){ MODE = "engine"; writeState(); }
  const localClients = Number(caps.localPlayerClients || 0);
  const tvReady = android ? !!(localClients > 0 || caps.localPlayerClientSaved) : !!(caps.devicePlaybackTest && (localClients > 0 || caps.localPlayerClientSaved || caps.adbControl));
  for(const [id, enabled] of Object.entries({
    optJs:js, optTv:tvReady, optDeep:caps.pythonRuntime,
    btnJsScan:js, optJsDeep:js, optJsPromote:js,
    jsBatchRun:js, btnDeepAll:caps.pythonRuntime, btnScanAll:caps.cmsDirect
  })){
    const el = $("#" + id);
    el.disabled = !enabled;
    if(el.type === "checkbox"){
      if(!enabled) el.checked = false;
      else if(initial && ["optDeep", "optJs", "optJsPromote"].includes(id)) el.checked = true;
    }
  }
  const jeng = caps.jsEngine || null;
  const notes = [];
  if(!rt.capabilities) notes.push("能力读取失败，请刷新重试");
  else {
    if(!caps.pythonRuntime) notes.push("试播服务未就绪");
    if(caps.nodeRunner && jeng) notes.push("JS 引擎：" + (jeng.mode === "embedded" ? "内置 Node" : jeng.mode === "remote" ? "远程执行器" : "本机执行器") + (jeng.version ? " " + jeng.version : "") + " 运行中" + (jeng.fallback ? "（远程未连通，已自动回退）" : ""));
    if(!caps.nodeRunner){
      const fallback = jeng?.fallback ? "（远程未连通，已切换到内置 Node）" : "";
      if(coldJs(caps) && jeng.state === "dormant") notes.push("内置 Node 待启动：首次运行 JS 检测时自动启动" + fallback);
      else if(jeng?.mode === "embedded" && jeng.state === "starting") notes.push((js ? "内置 Node 启动中，JS 检测将等待就绪" : "内置 Node 启动中，稍后点刷新能力") + fallback);
      else if(jeng && jeng.error) notes.push("JS 预检未就绪：" + jeng.error);
      else notes.push(rt.kind === "android" ? "JS 预检未启用：内置 Node 尚未就绪（可重新打开 App 或配置远程 JS 执行器）" : "JS 预检不可用：未接入 Node 执行器（tools/jsdev）");
    }
    if(android) notes.push("App 不内置点播播放器，真机实测需本机 OK影视 / FongMi 的本地 API");
    else if(!caps.devicePlaybackTest) notes.push("真机实测不可用：请先在设备连接页 ADB 连接或扫描本机客户端");
    else if(localClients > 0) notes.push("已发现本机 FongMi API ×" + localClients);
    else if(caps.localPlayerClientSaved) notes.push("已绑定本机客户端" + (caps.localPlayerAutoWake ? "，可自动唤醒" : ""));
    else if(caps.adbConnected) notes.push("真机实测：ADB 已连接" + (caps.adbControl ? "" : "（ADB 真机控制服务未就绪）"));
  }
  const optTvBox = $("#optTv"), optJsBox = $("#optJs");
  if(optTvBox && !android) optTvBox.title = !caps.devicePlaybackTest
    ? "需先在设备连接页 ADB 连接设备，或扫描并绑定本机 FongMi 客户端"
    : (localClients > 0 ? "用本机 FongMi API 逐源推送真实播放；将尝试切回管理台，必要时请手动返回"
                        : (caps.localPlayerClientSaved ? "已绑定本机客户端：会先自动唤醒，再逐源推送真实播放" : "通过已连接的 ADB 设备做真机实测（需 ADB 真机控制服务可用）"));
  if(optJsBox) optJsBox.title = caps.nodeRunner
    ? "用 Node 执行器跑 JS 源首页，ESM 自动打包"
    : coldJs(caps) ? "JS 检测会自动启动内置 Node，并等待就绪"
    : "JS 预检需 Node 执行器 tools/jsdev/worker.mjs；Android/TV 请在 设置→网络与分流→远程 JS 执行器 填 LAN 地址并保存测试";
  // 一键检测的四个选项彼此独立，均可按需多选；不可用项直接写明缺少的运行条件。
  const baseOk = !!caps.cmsDirect;
  const baseState = $("#quickBaseState");
  if(baseState){
    baseState.textContent = baseOk ? "基础 CMS 直连：可用（始终执行，无需勾选）" : "基础 CMS 直连：不可用（检测服务未就绪或配置中没有 CMS 源）";
    baseState.classList.toggle("is-unavailable", !baseOk);
  }
  const quickBtn = $("#btnQuick");
  if(quickBtn) quickBtn.title = baseOk ? "执行基础 CMS 直连，并按勾选追加选中的检测项" : "基础 CMS 直连不可用，无法开始一键检测";
  setQuickOptState("optDeep", !!caps.pythonRuntime,
    "可用：试播服务就绪，会补查未通过的源",
    "不可用：试播服务未就绪（需先运行 tvbox-player）");
  setQuickOptState("optAuto", true,
    "可用：检测通过的源会自动转正；取消则只检测不发布", "");
  let tvState = "不可用：请先在「设备连接」连接 ADB，或扫描并绑定本机 FongMi 客户端";
  if(!tvReady && caps.devicePlaybackTest && caps.adbConnected && !caps.adbControl) tvState = "不可用：ADB 已连接，但 ADB 真机控制服务未就绪";
  else if(!tvReady && caps.devicePlaybackTest) tvState = "不可用：真机实测控制服务未就绪（请检查 ADB 控制或本机客户端）";
  if(tvReady){
    if(localClients > 0) tvState = "可用：发现本机 FongMi API ×" + localClients + "，会逐源推送真实播放";
    else if(caps.localPlayerClientSaved) tvState = "可用：已绑定本机客户端，将自动唤醒并逐源实播";
    else if(caps.adbConnected) tvState = "可用：ADB 已连接，将逐源做真机验证";
    else tvState = "可用：将逐源做真机实测";
  }
  if(android){
    tvState = tvReady ? "可用：使用本机 OK影视 / FongMi，按「一键检测」确认开始"
                      : "不可用：请先在「设备连接」扫描并绑定本机 OK影视 / FongMi";
    optTvBox.title = tvState;
  }
  if(tvReady && optTvBox.dataset.preselect){
    optTvBox.checked = true;
    delete optTvBox.dataset.preselect;
  }
  setQuickOptState("optTv", tvReady, tvState, tvState);
  let jsOn = "可用：Node 执行器就绪，将运行 JS 源首页测试";
  let jsOff = "不可用：未接入 Node 执行器（请启动 tools/jsdev 或配置远程 JS 执行器）";
  if(js && coldJs(caps) && jeng?.state === "dormant") jsOn = "可用：首次运行会自动启动内置 Node，并等待就绪";
  else if(js && (coldJs(caps) || jeng?.state === "starting")) jsOn = "可用：内置 Node 启动中，检测会自动等待就绪";
  else if(js && jeng?.mode === "remote") jsOn = "可用：远程 Node 执行器已连接" + (jeng.version ? "（" + jeng.version + "）" : "");
  else if(js && jeng?.mode === "embedded") jsOn = "可用：内置 Node " + (jeng.version || "") + " 运行中";
  if(jeng?.mode === "embedded" && jeng?.state === "starting") jsOff = "不可用：内置 Node 启动中，请稍后刷新状态";
  else if(jeng?.error) jsOff = "不可用：" + jeng.error;
  else if(rt.kind === "android") jsOff = "不可用：内置 Node 尚未就绪（可重新打开 App 或检查远程执行器）";
  setQuickOptState("optJs", js, jsOn, jsOff);
  $("#capInfo").textContent = "检测端：" + executionLabel(rt) + (notes.length ? " · " + notes.join(" · ") : " · 检测服务就绪");
  $("#btnQuick").disabled = !baseOk || $("#quickPbar").classList.contains("running");
  syncQuickOpts();
  paintMode();
}

async function refreshCapabilities(initial = false){
  const control = $("#capRefresh");
  control.disabled = true;
  let info;
  try{ info = await api("/api/runtime"); }catch(e){ info = {kind:runtime.kind}; }
  if(!control.isConnected) return;
  setCapabilities(info, initial);
  control.disabled = false;
  if(!initial) paintRows();
}

async function networkCheck(button){
  const key = button.dataset.network;
  const site = (SUMMARY.items || []).find(x => x.key === key);
  const panel = drawer({title:"网络检查 · " + (site?.name || key), body:"正在检查已登记的地址…"});
  const close = panel.el.querySelector("[data-close]");
  close.setAttribute("aria-label", "关闭网络检查");
  close.focus();
  panel.body.setAttribute("role", "status");
  button.disabled = true;
  try{
    const result = await api("/api/source/network", {key});
    const state = v => ({ok:"通过", error:"失败"})[v] || "未检查";
    const rows = [["检测端", executionLabel(result.runtime || runtime)],
      ["检查对象", ({api:"远程接口", js_md5:"本地 JS 与远程 index.js.md5"})[result.kind] || "本地或客户端源"],
      ["DNS", state(result.dns)], ["TLS 证书", state(result.tls)],
      ["HTTP 状态", result.http_status ?? "未收到响应"], ["重定向", result.redirects + " 次"],
      ["总耗时", result.elapsed_ms + " ms"]];
    if(result.kind === "js_md5" || result.static_signature != null){
      rows.push(["MD5 校验", result.md5_match == null ? "未完成" : result.md5_match ? "一致" : "不一致"],
        ["JS 静态特征", result.static_signature == null ? "未检查" : result.static_signature ? "已发现" : "未发现"]);
    }
    panel.body.innerHTML = tag(({ok:"检查通过", error:"检查未通过"})[result.status] || "不适用",
      result.status === "ok" ? "ok" : result.status === "error" ? "warn" : "") +
      "<p>" + esc(result.message) + "</p>" + rows.map(([label, value]) =>
        '<div class="kv"><span>' + esc(label) + "</span><b>" + esc(value) + "</b></div>").join("") +
      '<p class="hint">仅检查公网连通性或文件一致性，不执行脚本，不验证播放，不改变源状态。检查从上方检测端发出，不从浏览器发出。</p>';
  }catch(e){ panel.body.textContent = "网络检查失败：" + e.message; }
  finally{ button.disabled = false; }
}

export default async function stagePage(root, tvReady){
  clearTimeout(QUICK_TIMER);
  ROWS_PAGE = 0;
  readState();
  root.innerHTML =
    /* P2-01：默认焦点落在激活的检测模式页签（只切换视图，不发起检测）；#btnQuick 仍可一键到达。 */
    '<div class="row" style="gap:10px;flex-wrap:wrap">' +
      '<div class="seg" id="modeSeg">' +
        '<button class="seg-btn' + (MODE === "engine" ? " on" : "") + '" data-mode="engine" data-tv-autofocus data-tv-down="#btnQuick">源检测</button>' +
        '<button class="seg-btn" data-mode="adb" style="display:none" disabled data-tv-down="#btnQuick">真机测试</button>' +
      "</div>" +
      '<span class="hint" id="modeHint"></span>' +
    "</div>" +
    '<div class="row" style="flex-wrap:wrap;gap:8px"><span id="capInfo" class="hint" role="status" style="flex:1 1 12em;min-width:0;line-height:1.6">正在确认检测端…</span><button class="btn ghost sm" style="min-height:max(44px,var(--tap-min))" id="capRefresh" data-tv-down="#btnQuick" data-tv-left="[data-mode].on">刷新能力</button></div>' +
      '<div class="row" id="quickBar" role="status" style="display:none;margin-top:10px;gap:12px;align-items:center">' +
        '<span class="spin" id="quickSpin"></span>' +
        '<div class="pbar" id="quickPbar" role="progressbar" aria-label="检测进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" style="flex:1"><i id="quickFill"></i></div>' +
        '<span class="hint mono" id="quickText">0 / 0</span>' +
      "</div>" +
    '<div id="deviceLog" role="log" aria-label="真机实测日志" aria-live="polite" tabindex="0" hidden></div>' +
    '<div class="card" id="quickCard">' +
      '<div class="quick-head">' +
        '<div class="quick-heading"><b>一键检测</b><span class="hint" id="healthMsg">读取中…</span></div>' +
        '<div class="quick-head-actions">' +
          '<button class="btn primary" id="btnQuick" disabled data-tv-up="#capRefresh" data-tv-left="[data-mode].on" data-tv-right="#btnAdv" data-tv-down=".quick-opt input:not(:disabled)"><svg class="ico" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="#i-play"/></svg>一键检测</button>' +
          '<button class="btn ghost" id="btnAdv" aria-expanded="false" aria-controls="advCard" data-tv-left="#btnQuick" data-tv-up="[data-mode].on"><svg class="ico" aria-hidden="true" viewBox="0 0 24 24"><use href="#i-sliders"/></svg>高级工具</button>' +
        '</div>' +
      '</div>' +
      '<div class="quick-opts" role="group" aria-labelledby="quickOptsTitle" aria-describedby="quickOptsHelp">' +
        '<div class="quick-opts-head"><b id="quickOptsTitle">可选检测项</b><span class="hint">可多选，互不影响</span><span class="quick-opt-count" id="quickOptCount">已勾选 1 项</span></div>' +
        '<p class="hint quick-opts-help" id="quickOptsHelp">点「一键检测」时，基础 CMS 直连始终执行；下面各项按需勾选、可多选且互不影响。灰色项表示当前缺少条件，不可用原因写在对应卡片里。</p>' +
        '<div class="quick-opt-grid">' +
          '<label class="quick-opt" id="optDeepWrap" for="optDeep"><input type="checkbox" id="optDeep" disabled data-tv-up="#btnQuick"><span class="quick-opt-text"><b>深度复核</b><span class="quick-opt-desc">对未通过的源补查分类 / 详情 / 播放</span><span class="quick-opt-state" id="optDeepState">读取中…</span></span></label>' +
          '<label class="quick-opt" id="optAutoWrap" for="optAuto"><input type="checkbox" id="optAuto" checked data-tv-up="#btnQuick"><span class="quick-opt-text"><b>自动转正</b><span class="quick-opt-desc">检测通过的候选源自动发布</span><span class="quick-opt-state" id="optAutoState">可用：可取消，仅检测则不发布</span></span></label>' +
          '<label class="quick-opt" id="optTvWrap" for="optTv"><input type="checkbox" id="optTv" disabled><span class="quick-opt-text"><b>真机实测</b><span class="quick-opt-desc">逐源推送真实播放（较慢）</span><span class="quick-opt-state" id="optTvState">读取中…</span></span></label>' +
          '<label class="quick-opt" id="optJsWrap" for="optJs"><input type="checkbox" id="optJs" disabled><span class="quick-opt-text"><b>JS 预检</b><span class="quick-opt-desc">运行 JS / Conflux 源首页测试</span><span class="quick-opt-state" id="optJsState">读取中…</span></span></label>' +
        '</div>' +
      '</div>' +
      '<div class="hint quick-base-state" id="quickBaseState">基础 CMS 直连：读取中…</div>' +
      '<div id="healthChips" role="group" aria-label="按检测状态筛选" style="margin-top:12px"></div>' +
      '<details id="provFilters"' + (window.matchMedia("(max-width: 768px)").matches ? "" : " open") + '>' +
        '<summary data-tv-down="#fltDate"><b>分类筛选</b> <span class="hint" id="provCount"></span></summary>' +
        '<div class="row">' +
        '<label class="row hint" style="gap:4px">导入日期 <select id="fltDate" data-tv-up="#provFilters > summary" style="padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="">全部日期</option></select></label>' +
        '<label class="row hint" style="gap:4px">导入方式 <select id="fltFrom" style="padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="">全部方式</option></select></label>' +
        '<label class="row hint" style="gap:4px">导入来源 <select id="fltUrl" style="max-width:270px;padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="">全部来源</option></select></label>' +
        '<label class="row hint" style="gap:4px">源类型 <select id="fltKind" style="padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="">全部类型</option></select></label>' +
        '<label class="row hint" style="gap:4px">存储位置 <select id="fltLocation" style="padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="">全部位置</option><option value="local">本地文件</option><option value="remote">远程地址</option><option value="client">客户端类源</option></select></label>' +
        '<button class="btn ghost sm" id="provReset" type="button">清除分类</button>' +
        '</div>' +
      '</details>' +
      '<div class="hint" style="margin-top:8px">基础检查始终从 CMS 直连开始；上面四项是彼此独立的可选附加检测或发布策略，可任意组合。</div>' +
    "</div>" +
    '<div class="card" id="advCard" style="display:none">' +
      '<div class="adv-head">' +
        '<span class="adv-head-ico" aria-hidden="true"><svg class="ico" viewBox="0 0 24 24"><use href="#i-sliders"/></svg></span>' +
        '<div class="adv-heading"><b>高级工具</b><span>批量检测与专项操作，按需使用</span></div>' +
        '<span class="adv-head-tip">不影响日常「一键检测」</span>' +
      "</div>" +
      '<div class="adv-body">' +
        '<div class="adv-grid">' +
          '<button type="button" class="adv-tile" id="btnScanAll" title="对全部 CMS 源直连 API 检测（不依赖引擎）">' +
            '<span class="adv-tile-ico" aria-hidden="true"><svg class="ico" viewBox="0 0 24 24"><use href="#i-database"/></svg></span>' +
            '<span class="adv-tile-text"><span class="adv-tile-title">CMS 直连检测</span><span class="adv-tile-desc">全部 CMS 源直连 API 探测，不依赖引擎</span></span>' +
          "</button>" +
          '<button type="button" class="adv-tile" id="btnDeepAll" title="对全部源运行深度扫描（分类/详情/播放复核）">' +
            '<span class="adv-tile-ico" aria-hidden="true"><svg class="ico" viewBox="0 0 24 24"><use href="#i-layers"/></svg></span>' +
            '<span class="adv-tile-text"><span class="adv-tile-title">深度扫描全部</span><span class="adv-tile-desc">分类 / 详情 / 播放逐层复核，耗时较长</span></span>' +
          "</button>" +
          '<button type="button" class="adv-tile" id="btnMulti" title="用 Globalping 从中国/香港/日本/美国节点探测故障源">' +
            '<span class="adv-tile-ico" aria-hidden="true"><svg class="ico" viewBox="0 0 24 24"><use href="#i-broadcast"/></svg></span>' +
            '<span class="adv-tile-text"><span class="adv-tile-title">外部拨测（故障源）</span><span class="adv-tile-desc">多地区节点探测，判断网络/地区限制</span></span>' +
          "</button>" +
          '<button type="button" class="adv-tile adv-tile-accent" id="btnBrowser" title="自动检测本地 Python 源，无需填写地址，不验证实播">' +
            '<span class="adv-tile-ico" aria-hidden="true"><svg class="ico" viewBox="0 0 24 24"><use href="#i-panel"/></svg></span>' +
            '<span class="adv-tile-text"><span class="adv-tile-title">浏览器嗅探 <span class="adv-badge">自动检测</span></span><span class="adv-tile-desc">自动检查首页、详情和播放页</span></span>' +
          "</button>" +
          '<button type="button" class="adv-tile" id="btnLive" title="重新测活全部站点（更新存活结果）">' +
            '<span class="adv-tile-ico" aria-hidden="true"><svg class="ico" viewBox="0 0 24 24"><use href="#i-clock"/></svg></span>' +
            '<span class="adv-tile-text"><span class="adv-tile-title">测活</span><span class="adv-tile-desc">重新探测全部站点存活，更新测活结果</span></span>' +
          "</button>" +
        "</div>" +
        '<div class="adv-js">' +
          '<div class="adv-js-head"><b>JS 源本地测试</b><span>执行 Node / Conflux 源的首页测试</span></div>' +
          '<div class="adv-js-opts">' +
            '<label class="adv-check" title="JS 测试通过即自动转正"><input type="checkbox" id="optJsPromote" checked><span>通过即转正</span></label>' +
            '<label class="adv-check" title="再跑分类/详情/播放，耗时更长"><input type="checkbox" id="optJsDeep"><span>深度校验（分类/详情/播放）</span></label>' +
            '<button type="button" class="btn primary" id="btnJsScan"><svg class="ico" aria-hidden="true" viewBox="0 0 24 24"><use href="#i-terminal"/></svg>运行 JS 源本地测试</button>' +
          "</div>" +
        "</div>" +
        '<p class="adv-foot">单源检测、转正等操作在结果行右侧。<span id="adbHint" style="display:none">真机测试请切换到上方「真机测试」标签页。</span>以上工具均为可选，不影响日常一键检测。</p>' +
      "</div>" +
    "</div>" +
    '<div class="card" id="jsCard" style="display:none">' +
      '<div class="row"><b>JS 源本地测试</b><span class="hint" id="jsMsg"></span><span style="margin-left:auto"></span>' +
        '<button class="btn primary sm" id="jsImport" style="display:none">导入勾选</button>' +
        '<button class="btn ghost sm" id="jsClose">收起</button></div>' +
      '<div class="row" style="gap:8px;margin-top:10px;align-items:flex-start">' +
        '<textarea id="jsBatchUrls" placeholder="批量测试任意 spider.js（每行一个 URL，可先测再导入）" ' +
          'style="flex:1;min-height:56px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);font-family:var(--mono,monospace);font-size:12px"></textarea>' +
        '<button class="btn ghost sm" id="jsBatchRun">批量测 URL</button>' +
      "</div>" +
      '<div class="scroll" style="overflow:auto;max-height:40vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th style="width:28px"></th><th>源</th><th>结果</th><th>站点数</th><th>耗时</th><th>说明</th></tr></thead>' +
        '<tbody id="jsBody"></tbody></table></div>' +
    "</div>" +
    '<div class="card" id="brCard" style="display:none">' +
      '<div class="row"><b>浏览器嗅探</b><span class="hint" id="brMsg">读取中…</span>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="brStatus">打开嗅探页</button>' +
        '<button class="btn ghost sm" id="brClose">收起</button></div>' +
      '<div class="hint" style="margin-top:8px">不用填写地址：点「自动检测待解析源」会自动挑选可解析的本地 Python 源，逐个检查首页、详情和播放页。不改变转正或发布状态，发现媒体也不代表实播成功。仅支持本地 Python 源，CMS 源请用「CMS 直连检测」，JS 源请用「JS 源本地测试」。' +
        '<span id="brProbeNote"></span></div>' +
      '<div id="brProbeCheck"></div><div id="brMediaCheck"></div>' +
      '<div class="row" style="gap:8px;margin-top:10px;flex-wrap:wrap;align-items:center">' +
        '<button class="btn primary sm" id="brAuto">自动检测待解析源</button>' +
        '<button class="btn ghost sm" id="brAll">检测全部本地源</button>' +
        '<button class="btn ghost sm" id="brStop">停止</button>' +
        '<button class="btn ghost sm" id="brRefreshParse">刷新结果</button>' +
        '<span class="hint" id="brProgress">尚未运行</span>' +
      "</div>" +
      '<div class="parse-monitor" id="brMonitor">' +
        '<div class="parse-monitor-head"><span class="parse-state idle" id="brParseState">尚未运行</span><span class="hint" id="brPercent">0%</span></div>' +
        '<div class="pbar parse-bar" id="brBar" role="progressbar" aria-label="自动检测进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><i id="brBarFill"></i></div>' +
        '<div class="parse-log" id="brParseLog" role="log" aria-live="polite" aria-label="自动检测运行日志"></div>' +
      '</div>' +
      '<div id="brResult" style="margin-top:10px"></div>' +
    "</div>" +
    '<div class="card" id="mnCard" style="display:none">' +
      '<div class="row"><b>外部拨测（Globalping 多节点）</b><span class="hint" id="mnMsg"></span><span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="mnClose">收起</button></div>' +
      '<div class="scroll" style="overflow:auto;max-height:40vh;margin-top:8px">' +
        '<table class="tbl"><thead><tr><th>源</th><th>结论</th><th>节点结果</th></tr></thead><tbody id="mnBody"></tbody></table></div>' +
    "</div>" +
    '<div class="card" id="resCard">' +
      '<div class="row">' +
        "<b>检测结果</b>" +
        '<input type="search" id="resQ" data-tv-right="#tvRowsTools [data-page]" data-tv-down="#resBody tr.tv-page-current [data-check]:enabled, #resBody tr.tv-page-current .tv-action-more" aria-label="搜索源名或标识" placeholder="搜索源名或标识…">' +
        '<span class="hint" id="resCount"></span>' +
        '<span id="resChips"></span>' +
      "</div>" +
      '<div class="tv-list-tools tv-only" id="tvRowsTools" role="group" aria-label="检测结果翻页" hidden>' +
        '<span class="hint" id="tvRowsHint" role="status"></span>' +
        '<button class="btn ghost sm" type="button" data-page="first" data-tv-up="#resQ" data-tv-down="#resBody tr.tv-page-current [data-check]:enabled, #resBody tr.tv-page-current .tv-action-more">首页</button>' +
        '<button class="btn ghost sm" type="button" data-page="-1" data-tv-up="#resQ" data-tv-down="#resBody tr.tv-page-current [data-check]:enabled, #resBody tr.tv-page-current .tv-action-more">上一页</button>' +
        '<button class="btn ghost sm" type="button" data-page="1" data-tv-up="#resQ" data-tv-down="#resBody tr.tv-page-current [data-check]:enabled, #resBody tr.tv-page-current .tv-action-more">下一页</button>' +
        '<button class="btn ghost sm" type="button" data-page="last" data-tv-up="#resQ" data-tv-down="#resBody tr.tv-page-current [data-check]:enabled, #resBody tr.tv-page-current .tv-action-more">末页</button>' +
      '</div>' +
      '<div class="scroll">' +
        '<table class="tbl" aria-label="检测结果"><thead><tr><th scope="col">源</th><th scope="col">状态</th><th scope="col">说明</th><th scope="col">操作</th></tr></thead>' +
        '<tbody id="resBody"></tbody></table>' +
      "</div>" +
    "</div>" +
    '<div id="adbPane" style="display:none">' +
      '<div class="card">' +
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
          '<button class="btn ghost sm" id="adbLog">读日志</button>' +
          '<button class="btn ghost sm" id="adbVerify" style="margin-left:auto">真机实测可用源</button></div>' +
        '<div class="hint" style="margin-top:6px">电视需打开「ADB 网络调试」，首次连接会在电视上弹「允许调试」。</div>' +
        '<pre id="adbOut" class="mono" style="display:none;max-height:160px;overflow:auto;background:var(--surface-2);padding:8px;border-radius:8px;margin-top:8px"></pre>' +
        '<img id="adbImg" alt="电视截图" style="display:none;max-width:420px;border-radius:8px;margin-top:8px">' +
      "</div>" +
      '<div class="card" style="margin-top:12px"><b>真机实测记录</b>' +
        '<div class="scroll" style="overflow:auto;max-height:40vh;margin-top:10px">' +
          '<table class="tbl"><thead><tr><th>源</th><th>结论</th><th>帧数</th><th>时间</th></tr></thead><tbody id="tvBody"></tbody></table>' +
        "</div></div>" +
    "</div>";

  $("#quickBar").style.setProperty("--bar-top", ($(".topbar")?.offsetHeight || 64) + "px");
  const stageBody = $("#resBody");
  stageBody.pendingChecks = new Set();
  let multiTimer, runTimer, mnTimer;
  // TV 导航在 document 捕获方向键；仅在日志还有可滚动内容时消费上下键。
  function scrollLog(e){
    const log = e.target;
    if(log.id !== "deviceLog" || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if(!step) return;
    const before = log.scrollTop;
    log.scrollTop += step * Math.max(40, log.clientHeight - 40);
    if(log.scrollTop !== before) e.preventDefault();
  }
  window.addEventListener("keydown", scrollLog, true);
  const stageLog = $("#deviceLog");
  function leaveStage(){
    stageLog.dataset.closed = "1";
    window.removeEventListener("keydown", scrollLog, true);
    ++statusSeq; ++brSeq;
    brStopPoll();
    clearTimeout(QUICK_TIMER);
    clearTimeout(advancedTimer);
    clearTimeout(multiTimer);
    clearTimeout(runTimer);
    clearTimeout(mnTimer);
    QUICK_DEVICE_PENDING = false;
    for(const job of JS_PRECHECKS.values()) clearInterval(job.timer);
    window.removeEventListener("hashchange", leaveStage);
    window.removeEventListener("pagehide", leaveStage);
  }
  window.addEventListener("hashchange", leaveStage);
  window.addEventListener("pagehide", leaveStage);
  const fromPlayer = new URLSearchParams(location.hash.split("?")[1]).get("tv") === "1";
  if(fromPlayer){
    $("#optTv").dataset.preselect = "1";
    MODE = "engine";
    writeState();
  }
  $("#btnAdv").setAttribute("aria-expanded", ADV_OPEN ? "true" : "false");
  if(ADV_OPEN){ $("#advCard").style.display = ""; }
  function syncAdvNav(){
    const b = $("#btnAdv"); if(!b) return;
    // 展开时 ↓ 直接进入高级工具首项；收起时 ↓ 回到可选检测项。
    b.dataset.tvDown = ADV_OPEN ? "#btnScanAll" : ".quick-opt input:not(:disabled)";
  }
  syncAdvNav();
  $("#btnAdv").addEventListener("click", () => {
    ADV_OPEN = !ADV_OPEN; $("#advCard").style.display = ADV_OPEN ? "" : "none";
    $("#btnAdv").setAttribute("aria-expanded", ADV_OPEN ? "true" : "false"); syncAdvNav(); writeState();
  });
  $("#modeSeg").querySelectorAll("[data-mode]").forEach(b => b.addEventListener("click", () => {
    MODE = b.dataset.mode; writeState(); paintMode();
  }));
  $("#btnQuick").addEventListener("click", startQuick);
  document.querySelectorAll("#quickCard .quick-opt input[type=checkbox]").forEach(box => box.addEventListener("change", syncQuickOpts));
  syncQuickOpts();
  $("#btnScanAll").addEventListener("click", async () => {
    const b = $("#btnScanAll");
    const label = b.querySelector(".adv-tile-title");
    b.disabled = true; b.setAttribute("aria-busy", "true");
    if(label) label.textContent = "CMS 检测中…";
    try{
      const r = await api("/api/cms/scan", {});
      toast("CMS 直连检测完成：接口可用 " + (r.okCount || 0) + " / " + (r.total || 0) + "，可播 " + (r.mediaCount || 0));
      await loadSummary();
    }catch(e){ toast(e.message, true); }
    if(label) label.textContent = "CMS 直连检测";
    b.removeAttribute("aria-busy");
    b.disabled = !((runtime.capabilities || {}).cmsDirect);
  });
  $("#btnDeepAll").addEventListener("click", async () => {
    try{ const r = await api("/api/deepscan", { force:true }); toast(r.started ? "深度扫描已开始" : (r.error || "未启动"), !r.started); pollAdvanced(); }
    catch(e){ toast(e.message, true); }
  });
  $("#btnLive").addEventListener("click", async () => {
    try{ const r = await api("/api/liveness/start", {}); toast(r.started ? "测活已开始" : "未启动", !r.started); }
    catch(e){ toast(e.message, true); }
  });
  $("#btnJsScan").addEventListener("click", runJsScan);
  function mnTag(m){
    if(m.verdict === "all_ok") return tag("全节点可达", "ok");
    if(m.verdict === "partial") return tag("部分可达", "warn");
    if(m.verdict === "all_fail") return tag("全部不可达", "bad");
    return tag("未知", "");
  }
  function paintMultinode(items){
    const rows = Object.values(items || {}).filter(x => x && x.key);
    rows.sort((a,b) => (b.ok || 0) - (a.ok || 0));
    $("#mnBody").innerHTML = rows.map(x => {
      const nodes = (x.nodes || []).map(n => (n.country || "?") + " " + (n.ok ? (n.code + " " + n.ms + "ms") : ("✗ " + (n.error || n.code || "")))).join(" · ");
      return "<tr><td>" + esc(x.name || x.key) + "</td><td>" + mnTag(x) + " <span class='hint'>" + (x.ok || 0) + "/" + (x.total || 0) + "</span></td><td class='hint'>" + esc(nodes) + "</td></tr>";
    }).join("") || '<tr><td colspan="3" class="hint">没有拨测结果</td></tr>';
  }
  async function pollMultinode(){
    try{
      const d = await api("/api/multinode");
      if(!stageBody.isConnected) return;
      const j = d.job || {};
      if(j.running){
        $("#mnMsg").textContent = "拨测中 " + (j.done || 0) + " / " + (j.total || 0) + (j.current ? " · " + j.current : "");
        paintMultinode(d.items || {});
        clearTimeout(multiTimer);
        multiTimer = setTimeout(pollMultinode, 3000);
        return;
      }
      $("#mnMsg").textContent = "拨测完成（" + Object.keys(d.items || {}).length + " 个源）";
      paintMultinode(d.items || {});
      toast("外部拨测完成");
      await loadSummary();
    }catch(e){ if(stageBody.isConnected) $("#mnMsg").textContent = "失败：" + e.message; }
  }
  async function runMultinode(){
    $("#mnCard").style.display = "";
    $("#mnMsg").textContent = "启动拨测…";
    $("#mnBody").innerHTML = "";
    try{
      const r = await api("/api/multinode/scan", {});
      if(!stageBody.isConnected) return;
      if(!r.ok){ $("#mnMsg").textContent = r.note || r.error || "未启动"; return; }
      if(!r.started){ $("#mnMsg").textContent = r.note || "没有需要拨测的源"; await pollMultinode(); return; }
      $("#mnMsg").textContent = "拨测中 " + (r.total || 0) + " 个源…";
      pollMultinode();
    }catch(e){ if(stageBody.isConnected) $("#mnMsg").textContent = "失败：" + e.message; }
  }
  $("#mnClose").addEventListener("click", () => { $("#mnCard").style.display = "none"; });
  $("#btnMulti").addEventListener("click", runMultinode);

  /* ---- 浏览器嗅探 / 自动检测源 ---- */
  let brParseData = null;
  let brParseTimer = null;
  const mediaHolder = $("#brMediaCheck");
  const probeHolder = $("#brProbeCheck");
  let statusSeq = 0;
  const browserCard = $("#brCard");
  async function refreshBrowserStatus(){
    const seq = ++statusSeq;
    const msg = $("#brMsg"), note = $("#brProbeNote");
    try{
      const s = await api("/api/browser/status");
      if(seq !== statusSeq || !browserCard.isConnected) return;
      bindProbeCheck(probeHolder, s, refreshBrowserStatus);
      const android = s.platform === "android";
      if(android) bindMediaCheck(mediaHolder);
      const offline = s.configured ? "外部探针已配置但未连接" : (android ? "在线探针未启用" : "未启用");
      if(msg) msg.textContent = s.available
        ? "探针已连接 · Playwright " + (s.playwright ? "就绪" : "未就绪") + " · 并发 " + (Number(s.active) || 0) + "/" + (Number(s.max_concurrent) || 0)
        : offline;
      if(note){
        const scan = s.parseBridgeConfigured
          ? "可尝试通过已配置的解析桥查找媒体候选。"
          : (android && !s.available ? "未配置解析桥，自动检测只检查能否取得播放地址，不验证实播。" : "");
        const probe = s.available ? "可用外部探针查找媒体候选。" : "未连接外部探针，不据此判定源失效。";
        note.textContent = scan + probe + (android ? "本机 WebView 仅用于离线自检。" : "");
      }
    }catch(e2){
      if(seq !== statusSeq || !browserCard.isConnected) return;
      bindProbeCheck(probeHolder, null, refreshBrowserStatus);
      if(msg) msg.textContent = "状态读取失败：" + e2.message;
      if(note) note.textContent = "";
    }
  }
  function brStamp(v){
    if(typeof v === "number") return fmtTime(v);
    const s = String(v || "");
    if(s.length === 15 && s.charAt(8) === "-"){
      return s.slice(0,4) + "/" + s.slice(4,6) + "/" + s.slice(6,8) + " " + s.slice(9,11) + ":" + s.slice(11,13) + ":" + s.slice(13,15);
    }
    return s || "-";
  }
  function brScopeLabel(d){
    return ({auto:"自动挑选", "auto-all":"自动挑选（全部本地源）", all:"全部源", custom:"指定源"})[d.scope] || "";
  }

  function brParseInfo(){
    const d = brParseData || {};
    const c = parseCounts(d);
    const total = Number(d.total) || 0, done = Number(d.done) || 0;
    const summary = parseSummary(c);
    const scope = d.scope ? brScopeLabel(d) + "，" : "";
    let percent = 0, state = "idle", label = "尚未运行", text = "尚未运行";
    if(d.running){
      state = "running"; label = "进行中";
      percent = total ? Math.min(99, Math.max(5, Math.round(done * 100 / total))) : 5;
      text = "进行中：" + done + " / " + total + " · " + summary;
    } else if(d.error && !done && !Object.keys(d.results || {}).length){
      state = "error"; label = "失败"; percent = 0; text = d.error;
    } else if(d.cancelled){
      state = "cancelled"; label = "已停止"; percent = total ? Math.round(done * 100 / total) : 0;
      text = "已停止：" + done + " / " + total + " · " + summary;
    } else if(d.finished){
      state = "done"; label = "已完成"; percent = total ? Math.round(done * 100 / total) : 100;
      text = "上次完成：" + brStamp(d.finished) + "（" + scope + "共 " + Object.keys(d.results || {}).length + " 个结果） · " + summary;
    }
    return { state, label, percent, text, counts: c, done, total, found:c.bridged + c.browser };
  }
  function brParseProgress(){ return brParseInfo().text; }
  function brPaintParseProgress(){
    const info = brParseInfo();
    const prog = $("#brProgress");
    if(prog) prog.textContent = info.text;
    const st = $("#brParseState");
    if(st){ st.textContent = info.label; st.className = "parse-state " + info.state; }
    const pct = $("#brPercent");
    if(pct) pct.textContent = info.percent + "%";
    const bar = $("#brBar");
    if(bar){
      bar.setAttribute("aria-valuenow", String(info.percent));
      bar.setAttribute("aria-valuetext", info.label + " " + info.percent + "%");
      bar.classList.toggle("running", info.state === "running");
      bar.classList.toggle("done", info.state === "done");
      bar.classList.toggle("error", info.state === "error");
    }
    const fill = $("#brBarFill");
    if(fill) fill.style.width = info.percent + "%";
    return info;
  }
  function brParseLogLine(ev){
    const t = ev && ev.ts ? new Date(Number(ev.ts)).toLocaleTimeString("zh-CN", { hour12: false }) : "";
    const time = '<span class="parse-log-time">' + esc(t) + '</span>';
    if(ev && ev.kind === "result"){
      const meta = parseEvidence(brParseData?.results?.[ev.key] || ev);
      return '<div class="parse-log-line">' + time +
        '<span class="parse-log-tag ' + meta.tone + '">' + esc(meta.label) + '</span>' +
        '<span class="parse-log-main"><b>' + esc(ev.name || ev.key || "") + '</b>' +
        (ev.step ? ' <span class="hint">[' + esc(ev.step) + ']</span>' : '') +
        (ev.error ? ' <span class="hint">' + esc(ev.error) + '</span>' : '') + '</span></div>';
    }
    const kind = ev && ev.kind ? ev.kind : "info";
    const cls = kind === "error" ? "error" : (kind === "done" ? "done" : (kind === "cancelled" ? "stop" : "info"));
    return '<div class="parse-log-line parse-log-' + cls + '">' + time +
      '<span class="parse-log-main">' + esc((ev && ev.message) || "") + '</span></div>';
  }
  function brPaintParseLog(){
    const el = $("#brParseLog");
    if(!el) return;
    const evs = Array.isArray((brParseData || {}).events) ? brParseData.events : [];
    if(!evs.length){
      el.innerHTML = '<div class="parse-log-empty">开始后将在此显示实时日志：开始 → 每个源的结果 → 完成 / 停止。</div>';
      return;
    }
    el.innerHTML = evs.slice(-200).map(brParseLogLine).join("");
    el.scrollTop = el.scrollHeight;
  }
  function brParseTable(){
    const d = brParseData || {};
    const results = d.results || {};
    const keys = Object.keys(results);
    if(!keys.length) return '<div class="hint">还没有检测结果。点「自动检测待解析源」即可开始，无需填写地址。</div>';
    const nameOf = k => { const it = (SUMMARY.items || []).find(x => x.key === k); return (it && it.name) || k; };

    const rows = keys.map(k => {
      const r = results[k] || {};
      const st = r.status || "fail";
      const meta = parseEvidence(r);
      const ev = r.browser || null;
      let mediaText = r.media ? String(r.media) : (r.error || "");
      if(st === "browser" && ev) mediaText = ev.best_redacted || ((ev.media || [])[0] || mediaText);
      let note = "";
      if(ev){
        const bOk = meta.level === "media_found", v = ev.video || {};
        note = '<div class="hint" style="margin-top:4px">浏览器：' + esc(bOk ? "发现媒体" : (ev.error_code || "未发现")) + " · " + (Number(ev.elapsed_ms) || 0) + " ms" + (bOk && v.found ? " · video readyState=" + (Number(v.ready_state) || 0) : "") + "</div>";
      }
      return '<tr><td><div>' + esc(nameOf(k)) + '</div><div class="hint mono">' + esc(k) + '</div></td><td>' + tag(meta.label, meta.tone) + '<div class="hint">' + esc(meta.note) + '</div></td><td>' + esc(r.step || "-") + '</td><td style="word-break:break-all">' + esc(mediaText || "-") + note + '</td></tr>';
    }).join("");
    return '<div class="scroll" style="overflow:auto;max-height:40vh"><table class="tbl"><thead><tr><th>源</th><th>结果</th><th>步骤</th><th>媒体 / 说明（browser 结果已脱敏）</th></tr></thead><tbody>' + rows + '</tbody></table></div>';
  }
  function brPaintParse(){
    const box = $("#brResult");
    if(box) box.innerHTML = brParseTable();
    brPaintParseProgress();
    brPaintParseLog();
    const running = !!(brParseData && brParseData.running);
    const auto = $("#brAuto"), all = $("#brAll"), stop = $("#brStop");
    const current = document.activeElement;
    if(auto) auto.disabled = running;
    if(all) all.disabled = running;
    if(stop) stop.disabled = !running;
    if(current?.disabled && browserCard.contains(current) && brVisible()){
      (running ? stop : auto)?.focus();
    }
  }
  function brStopPoll(){
    if(brParseTimer){ clearTimeout(brParseTimer); brParseTimer = null; }
  }
  function brVisible(){
    return browserCard.isConnected && browserCard.getClientRects().length > 0;
  }
  function brSchedulePoll(){
    brStopPoll();
    if(brVisible() && brParseData?.running) brParseTimer = setTimeout(brRefreshParse, 1500);
  }
  let brSeq = 0;
  async function brRefreshParse(){
    if(!brVisible()) return;
    const seq = ++brSeq;
    let next;
    try{ next = await api("/api/parsecheck"); }catch(_){ /* keep previous */ }
    if(!brVisible() || seq !== brSeq) return;
    if(next) brParseData = next;
    brPaintParse();
    brSchedulePoll();
  }
  function closeBrowserCard(){
    const card = $("#brCard");
    ++brSeq;
    card.dataset.open = "0";
    card.style.display = "none";
    brStopPoll();
    cancelMediaCheck(mediaHolder);
    const opener = $("#btnBrowser");
    (opener.getClientRects().length ? opener : $("#btnQuick")).focus();
  }
  $("#brClose").addEventListener("click", closeBrowserCard);
  $("#brStatus").addEventListener("click", () => { location.hash = "#/browser"; });
  $("#btnBrowser").addEventListener("click", async () => {
    const card2 = $("#brCard");
    const show = card2.style.display === "none";
    card2.dataset.open = show ? "1" : "0";
    card2.style.display = show ? "" : "none";
    if(show){
      ($("#brAuto").disabled ? $("#brStop") : $("#brAuto")).focus();
      refreshBrowserStatus();
      await brRefreshParse();
    } else {
      closeBrowserCard();
    }
  });
  $("#brAuto").addEventListener("click", async () => {
    try{
      const r = await api("/api/parsecheck", { scope: "auto" });
      if(r.started) toast("已开始自动检测（" + (Number(r.total) || 0) + " 个源）");
      else toast(r.error || "已有解析检查在运行，请稍候", true);
    }catch(e2){ toast("启动检测失败：" + e2.message, true); }
    await brRefreshParse();
  });
  $("#brAll").addEventListener("click", async () => {
    if(!confirm("将逐个检测全部本地 Python 源，不验证实播。检测可能耗时较长，可随时点「停止」。继续？")) return;
    try{
      const r = await api("/api/parsecheck", { scope: "all" });
      if(r.started) toast("已开始检测全部本地源（" + (Number(r.total) || 0) + " 个）");
      else toast(r.error || "已有解析检查在运行，请稍候", true);
    }catch(e2){ toast("启动检测失败：" + e2.message, true); }
    await brRefreshParse();
  });
  $("#brStop").addEventListener("click", async () => {
    try{
      const r = await api("/api/parsecheck", { action: "cancel" });
      toast(r.cancelled ? "正在停止检测…" : "当前没有运行中的检测");
    }catch(e2){ toast("停止失败：" + e2.message, true); }
    await brRefreshParse();
  });
  $("#brRefreshParse").addEventListener("click", () => brRefreshParse());
  refreshBrowserStatus();


  $("#jsBatchRun").addEventListener("click", runJsBatch);
  $("#jsImport").addEventListener("click", importJsSelected);
  $("#jsClose").addEventListener("click", () => { $("#jsCard").style.display = "none"; });
  $("#resQ").addEventListener("input", () => { Q = $("#resQ").value.trim(); writeState(); paintRows(); });
  $("#resQ").value = Q;
  $("#fltDate").addEventListener("change", () => { FLT_DATE = $("#fltDate").value; writeState(); paintRows(); });
  $("#fltFrom").addEventListener("change", () => { FLT_FROM = $("#fltFrom").value; writeState(); paintRows(); });
  $("#fltUrl").addEventListener("change", () => { FLT_URL = $("#fltUrl").value; writeState(); paintRows(); });
  $("#fltKind").addEventListener("change", () => { FLT_KIND = $("#fltKind").value; writeState(); paintRows(); });
  $("#fltLocation").addEventListener("change", () => { FLT_LOCATION = $("#fltLocation").value; writeState(); paintRows(); });
  $("#provReset").addEventListener("click", () => { FLT_DATE = ""; FLT_FROM = ""; FLT_URL = ""; FLT_KIND = ""; FLT_LOCATION = ""; $("#fltLocation").value = ""; $("#fltDate").value = ""; $("#fltFrom").value = ""; $("#fltUrl").value = ""; $("#fltKind").value = ""; writeState(); paintRows(); });

  const tvRowsPager = $("#tvRowsTools");
  if(tvRowsPager) tvRowsPager.addEventListener("click", e => {
    const button = e.target.closest("[data-page]");
    if(!button || tvRowsPager.hidden) return;
    const all = Array.from($("#resBody").querySelectorAll("tr"));
    const pages = Math.max(1, Math.ceil(all.length / TV_ROWS));
    const next = pageFor(button.dataset.page, ROWS_PAGE, pages);
    if(next === ROWS_PAGE) return;
    ROWS_PAGE = next;
    applyTvRowPage();
  });
  $("#capRefresh").addEventListener("click", () => refreshCapabilities());
  await refreshCapabilities(true);
  if(!stageBody.isConnected) return;
  await loadSummary();
  if(!stageBody.isConnected) return;
  if(!fromPlayer) attachQuickProgress();
  const hp = new URLSearchParams(location.hash.split("?")[1] || "");
  if(hp.get("br") === "1"){
    $("#brCard").dataset.open = "1";
    $("#brCard").style.display = "";
    brRefreshParse();
    refreshBrowserStatus();
    if(brVisible()) $("#brAuto").focus();
  }
  if(hp.get("js") === "1" && canRunJs(runtime.capabilities)){
    if(hp.get("deep") === "1" && $("#optJsDeep")) $("#optJsDeep").checked = true;
    runJsScan();
  }
  if(hp.get("run") === "1") runTimer = setTimeout(() => { if(stageBody.isConnected) $("#btnQuick").click(); }, 800);
  if(hp.get("mn") === "1") mnTimer = setTimeout(() => { if(stageBody.isConnected) $("#btnMulti").click(); }, 900);
  if(hp.get("batch") === "1" && canRunJs(runtime.capabilities)){
    $("#jsBatchUrls").value = "http://192.168.100.5:18080/js/spider-demo.js";
    runJsBatch();
  }
  if(!document.documentElement.classList.contains("tv-mode")) tvReady?.then(() => {
    if(document.documentElement.classList.contains("tv-mode")) applyTvRowPage();
  });
}

function paintMode(){
  const engine = MODE === "engine";
  $("#quickCard").style.display = engine ? "" : "none";
  $("#quickBar").hidden = !engine;
  $("#deviceLog").hidden = !engine || !$("#deviceLog").childElementCount;
  $("#advCard").style.display = engine && ADV_OPEN ? "" : "none";
  $("#resCard").style.display = engine ? "" : "none";
  const brCard = $("#brCard");
  if(brCard) brCard.style.display = (engine && brCard.dataset.open === "1") ? "" : "none";
  if(!engine) cancelMediaCheck($("#brMediaCheck"));
  $("#adbPane").style.display = engine ? "none" : "";
  const modeTabs = Array.from($("#modeSeg").querySelectorAll("[data-mode]"));
  modeTabs.forEach(b => {
    const active = b.dataset.mode === MODE;
    b.classList.toggle("on", active);
    // P2-01：只有当前激活且可用的模式页签携带自动聚焦标记，禁用页签（真机测试未就绪时）永不成为默认焦点。
    if(active && !b.disabled) b.setAttribute("data-tv-autofocus", "");
    else b.removeAttribute("data-tv-autofocus");
  });
  // 能力刷新/深链切换导致激活页签变化时，仅当焦点原本就在模式页签上才跟随到新的激活页签，不抢其它焦点。
  const current = document.activeElement;
  if(current && current.matches && current.matches("#modeSeg [data-mode]") && !current.classList.contains("on")){
    const activeTab = modeTabs.find(b => b.classList.contains("on") && !b.disabled);
    if(activeTab){ try{ activeTab.focus({preventScroll:true}); }catch(_){ activeTab.focus(); } }
  }
  $("#modeHint").textContent = engine ? "按状态筛选检测结果" : "接真机做真机检测与控制";
  if(!engine) loadTv();
}

async function loadSummary(active = () => true){
  const body = $("#resBody");
  if(!body) return;
  try{
    const d = await api("/api/health/summary");
    if(!body.isConnected || !active()) return;
    SUMMARY = d || { items: [], counts: {}, total: 0 };
    paintChips(); paintProvFilters(); paintRows();
    $("#healthMsg").textContent = "共 " + (SUMMARY.total || 0) + " 个源";
    const ts = SUMMARY.engine_ts ? fmtTime(SUMMARY.engine_ts) : "从未";
    $("#resCount").textContent = "最近检测：" + ts;
    return true;
  }catch(e){
    if(body.isConnected && active()) $("#healthMsg").textContent = "读取失败：" + playerSummary(e.message);
  }
}

function paintChips(){
  const group = $("#healthChips");
  // 筛选项固定，汇总回包只改计数和选中态，不替换用户正在操作的按钮。
  if(!group.firstElementChild){
    group.innerHTML = '<div class="chips">' + FILTERS.map(f =>
      '<button type="button" class="chip" data-chip="' + f.id + '"><span>' + esc(f.label) + '</span> <b></b></button>'
    ).join("") + "</div>";
    group.querySelectorAll("[data-chip]").forEach(b => b.addEventListener("click", () => {
      FLT = b.dataset.chip; writeState(); paintChips(); paintRows();
    }));
  }
  const counts = SUMMARY.counts || {};
  group.querySelectorAll("[data-chip]").forEach(b => {
    const id = b.dataset.chip;
    b.classList.toggle("on", id === FLT);
    b.setAttribute("aria-pressed", String(id === FLT));
    $("b", b).textContent = (id === "all" ? SUMMARY.total : counts[id]) || 0;
  });
  $("#resChips").innerHTML = "";
}

function sourceEntries(x){
  if(x.importSources && x.importSources.length) return x.importSources;
  return x.importUrl ? [{id:x.importUrl, url:x.importUrl, name:x.importName || x.importUrl}] : [];
}

function kindLabel(k){ return KIND_LABELS[k] || k || "其他源"; }

function paintProvFilters(){
  const dc = {}, fc = {}, uc = {}, ul = {}, kc = {};
  (SUMMARY.items || []).forEach(x => {
    const d = x.importDate || "__none__"; dc[d] = (dc[d] || 0) + 1;
    const f = x.importFrom || "未分类"; fc[f] = (fc[f] || 0) + 1;
    const sources = sourceEntries(x);
    (sources.length ? sources : [{id:"__none__"}]).forEach(e => {
      const u = e.id; uc[u] = (uc[u] || 0) + 1; ul[u] = e.name || e.url;
    });
    const k = x.sourceType || "other"; kc[k] = (kc[k] || 0) + 1;
  });
  const dates = Object.keys(dc).sort((a,b) => a === "__none__" ? 1 : b === "__none__" ? -1 : b.localeCompare(a));
  const froms = Object.keys(fc).sort((a,b) => fc[b] - fc[a] || a.localeCompare(b));
  const urls = Object.keys(uc).sort((a,b) => a === "__none__" ? 1 : b === "__none__" ? -1 : uc[b] - uc[a] || a.localeCompare(b));
  const kinds = Object.keys(kc).sort((a,b) => kc[b] - kc[a] || a.localeCompare(b));
  if(FLT_DATE && !dc[FLT_DATE]) FLT_DATE = "";
  if(FLT_FROM && !fc[FLT_FROM]) FLT_FROM = "";
  if(FLT_URL && !uc[FLT_URL]) FLT_URL = "";
  if(FLT_KIND && !kc[FLT_KIND]) FLT_KIND = "";
  const total = SUMMARY.total || 0;
  $("#fltDate").innerHTML = '<option value="">全部日期（' + total + '）</option>' + dates.map(d =>
    '<option value="' + esc(d) + '">' + esc(d === "__none__" ? "日期未记录" : d) + '（' + dc[d] + '）</option>').join("");
  $("#fltFrom").innerHTML = '<option value="">全部方式（' + total + '）</option>' + froms.map(f =>
    '<option value="' + esc(f) + '">' + esc(f) + '（' + fc[f] + '）</option>').join("");
  $("#fltUrl").innerHTML = '<option value="">全部来源（' + total + '）</option>' + urls.map(u => {
    const lab = u === "__none__" ? "来源未记录" : (ul[u] || u);
    return '<option value="' + esc(u) + '" title="' + esc(u === "__none__" ? "" : u) + '">' + esc(lab) + '（' + uc[u] + '）</option>';
  }).join("");
  $("#fltKind").innerHTML = '<option value="">全部类型（' + total + '）</option>' + kinds.map(k =>
    '<option value="' + esc(k) + '">' + esc(kindLabel(k)) + '（' + kc[k] + '）</option>').join("");
  $("#fltDate").value = FLT_DATE; $("#fltFrom").value = FLT_FROM;
  $("#fltUrl").value = FLT_URL; $("#fltKind").value = FLT_KIND;
  $("#fltLocation").value = FLT_LOCATION;
}

function filtered(){
  let items = SUMMARY.items || [];
  if(FLT !== "all") items = items.filter(x => x.status === FLT);
  if(FLT_DATE) items = items.filter(x => (x.importDate || "__none__") === FLT_DATE);
  if(FLT_FROM) items = items.filter(x => (x.importFrom || "未分类") === FLT_FROM);
  if(FLT_URL) items = items.filter(x => FLT_URL === "__none__" ? !sourceEntries(x).length : sourceEntries(x).some(e => e.id === FLT_URL));
  if(FLT_LOCATION) items = items.filter(x => x.sourceLocation === FLT_LOCATION);
  if(FLT_KIND) items = items.filter(x => (x.sourceType || "other") === FLT_KIND);
  if(Q) items = items.filter(x => (x.name || "").toLowerCase().includes(Q.toLowerCase()) || (x.key || "").includes(Q));
  return items;
}

function canRun(x){
  const caps = runtime.capabilities || {};
  if(x.sourceType === "cms") return caps.cmsDirect;
  if(x.sourceType === "js") return canRunJs(caps);
  return x.sourceType === "py" && x.sourceLocation === "local" && caps.pythonRuntime;
}

async function localPlaybackCheck(button){
  // 表格重绘会替换按钮；检测中心实例和本次操作共同确定回调归属。
  const log = $("#deviceLog");
  if(!button.isConnected || !log || log.dataset.closed) return;
  const run = Symbol();
  log.singleRun = run;
  const active = () => log.isConnected && !log.dataset.closed && log.singleRun === run && /^#\/?stage(?:\?|$)/.test(location.hash);
  const key = button.dataset.playback;
  const oldText = button.textContent;
  button.disabled = true; button.textContent = "本机实播中…";
  let handoffStarted = false;
  try{
    const ens = await ensurePlayerClient({ wake:true, active, status:t => {
      if(active()) toast(playerSummary(t));
    } });
    if(!active()) return;
    if(!ens.ok) throw new Error(ens.error || "本机未发现 FongMi 兼容客户端");
    const prep = await api("/api/player-clients/source-context", {key});
    if(!active()) return;
    const clients = prep.clients || [];
    const client = clients.find(c => c.uid !== undefined && c.uid !== null) || clients[0];
    if(!client) throw new Error("本机未发现 FongMi 兼容客户端");
    const hasUidLaunch = client.uid !== undefined && client.uid !== null && window.TVBoxHost && typeof window.TVBoxHost.launchPlayerClient === "function";
    const hasNamedFallback = window.TVBoxHost && typeof window.TVBoxHost.launchKnownPlayerClient === "function";
    const canHandoff = !!(hasUidLaunch || hasNamedFallback);
    const payload = {port: client.port, url: prep.url, timeout: 15, sourceKey: key, allowInterrupt: false};
    if(canHandoff) payload.handoffDelayMs = 1500;
    if(!active()) return;
    const pending = api("/api/player-clients/test", payload);
    if(active() && canHandoff){
      try{
        if(hasUidLaunch) handoffStarted = !!window.TVBoxHost.launchPlayerClient(client.uid);
        if(active() && !handoffStarted && hasNamedFallback) handoffStarted = !!window.TVBoxHost.launchKnownPlayerClient();
      }catch(_){ handoffStarted = false; }
    }
    const r = await pending;
    if(!active()) return;
    await loadSummary(active);
    if(!active()) return;
    const passed = r?.ok === true;
    const detail = playerSummary(r?.message || r?.verdict || r?.error);
    toast((passed ? "本机实播通过" : "本机实播未通过") + (detail ? "：" + detail : ""), !passed);
  }catch(e){
    if(active()) toast("本机实播未通过：" + playerSummary(e.message), true);
  }finally{
    if(button.isConnected){ button.disabled = false; button.textContent = oldText; }
    if(active() && handoffStarted){ try{ window.TVBoxHost.returnToApp(); }catch(_){} }
  }
}

function updateJsPrecheck(key, finalMessage = ""){
  const job = JS_PRECHECKS.get(key);
  const rows = $("#resBody");
  if(!rows) return;
  for(const button of rows.querySelectorAll("[data-js-precheck]")){
    if(button.dataset.check !== key) continue;
    const row = button.closest("td");
    const status = row.querySelector("[data-js-status]");
    const elapsed = row.querySelector("[data-js-elapsed]");
    const item = SUMMARY.items.find(x => x.key === key);
    button.disabled = !job && (!item || !canRun(item));
    button.setAttribute("aria-disabled", String(!!job && (!job.id || job.cancelling)));
    button.textContent = job ? (job.cancelling ? "正在取消…" : job.id ? "取消预检" : "预检中…") : "检测";
    const label = job ? (job.cancelling ? "正在取消 JS 预检" : job.cold ? "首次 JS 预检可能需要等待内置 Node 启动" : "等待 JS 预检结果") : finalMessage;
    if(status.textContent !== label) status.textContent = label;
    elapsed.textContent = job ? " · 已等 " + Math.floor((Date.now() - job.started) / 1000) + " 秒" : "";
    break;
  }
}

async function runJsPrecheck(key){
  const active = JS_PRECHECKS.get(key);
  if(active){
    if(!active.id || active.cancelling) return;
    active.cancelling = true;
    updateJsPrecheck(key);
    try{
      const r = await api("/api/js/cancel", {jobId:active.id});
      if(!r.ok) throw new Error(r.error || "取消未被确认");
      // 执行器接受取消不等于任务已经退出；由原请求确认最终结果。
    }catch(e){
      if(JS_PRECHECKS.get(key) === active){
        active.cancelling = false;
        updateJsPrecheck(key);
        toast("未能取消：" + e.message, true);
      }
    }
    return;
  }
  const id = runtime.capabilities?.jsEngine?.jobCancellation === true && globalThis.crypto?.getRandomValues
    ? Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("") : "";
  const job = {id, started:Date.now(), cancelling:false, cold:coldJs()};
  JS_PRECHECKS.set(key, job);
  updateJsPrecheck(key);
  job.timer = setInterval(() => updateJsPrecheck(key), 1000);
  let message = "";
  try{
    const r = await api("/api/js/scan", {keys:[key], promote:false, demote_bad:false, ...(id ? {jobId:id} : {})});
    if(r.code === "cancelled") message = "JS 预检已取消";
    else if(!r.ok) throw new Error(r.error || "预检未完成");
    else message = r.okCount ? "JS 首页预检通过，尚未验证播放" : "JS 首页预检未通过";
    toast(message, r.code !== "cancelled" && !r.okCount);
  }catch(e){
    message = e.message;
    toast(message, true);
  }finally{
    clearInterval(job.timer);
    JS_PRECHECKS.delete(key);
    updateJsPrecheck(key, message);
  }
}

async function runOne(button){
  const key = button.dataset.check;
  const item = SUMMARY.items.find(x => x.key === key);
  if(!item) return;
  if(item.sourceType === "js" && (JS_PRECHECKS.has(key) || canRun(item))) return runJsPrecheck(key);
  if(!canRun(item)) return;
  const body = $("#resBody");
  if(body.pendingChecks.has(key)) return;
  body.pendingChecks.add(key);
  markChecking(button, true);
  try{
    if(item.sourceType === "cms"){
      const r = await api("/api/cms/scan", {keys:[key]});
      if(!body.isConnected) return;
      toast(r.total ? "CMS 直连检测完成" : "没有匹配的 CMS 接口", !r.total);
      await loadSummary();
    }else{
      const r = await api("/api/stage", {action:"check", keys:[key]});
      if(body.isConnected) toast(r.started ? "已开始单源检测" : "检测未启动", !r.started);
    }
  }catch(_){ if(body.isConnected) toast("单源检测失败，请稍后重试", true); }
  finally{
    body.pendingChecks.delete(key);
    const current = Array.from(body.querySelectorAll("[data-check]")).find(b => b.dataset.check === key);
    if(current) markChecking(current, false);
  }
}

function markChecking(button, busy){
  // 保留遥控焦点，连按由同一列表上的任务集合拦截。
  button.setAttribute("aria-busy", String(busy));
  button.setAttribute("aria-disabled", String(busy || button.disabled));
  button.textContent = busy ? "检测中…" : "检测";
}

/* TV 检测结果分页：所有行保留在 DOM 中，只给当前页加类；非 TV 不受影响。 */
function pageFor(action, page, pages){
  const last = pages - 1;
  if(action === "first") return 0;
  if(action === "last") return last;
  return Math.max(0, Math.min(last, page + Number(action)));
}
function applyTvRowPage(){
  const body = $("#resBody"), pager = $("#tvRowsTools"), hint = $("#tvRowsHint");
  if(!body || !pager || !hint) return;
  const tv = document.documentElement.classList.contains("tv-mode");
  const rows = Array.from(body.querySelectorAll("tr"));
  const pages = Math.max(1, Math.ceil(rows.length / TV_ROWS));
  ROWS_PAGE = Math.min(ROWS_PAGE, pages - 1);
  rows.forEach((tr, i) => tr.classList.toggle("tv-page-current", Math.floor(i / TV_ROWS) === ROWS_PAGE));
  pager.hidden = !tv || pages <= 1;
  if(!tv || pages <= 1) return;
  const start = ROWS_PAGE * TV_ROWS + 1, end = Math.min(rows.length, (ROWS_PAGE + 1) * TV_ROWS);
  hint.textContent = "第 " + (ROWS_PAGE + 1) + " / " + pages + " 页 · " + start + "–" + end + " / " + rows.length + " 条";
  pager.querySelectorAll("[data-page]").forEach(b => b.setAttribute("aria-disabled", String(pageFor(b.dataset.page, ROWS_PAGE, pages) === ROWS_PAGE)));
}
function paintRows(){
  const items = filtered();
  const pc = $("#provCount");
  if(pc) pc.textContent = "当前筛选：" + items.length + " / " + (SUMMARY.total || 0) + " 个源";
  const body = $("#resBody");
  if(!body) return;
  const filters = JSON.stringify([FLT, Q, FLT_DATE, FLT_FROM, FLT_URL, FLT_KIND, FLT_LOCATION]);
  if(body.filters !== filters){ ROWS_PAGE = 0; body.filters = filters; }
  const active = body.contains(document.activeElement) ? document.activeElement : null;
  const key = active?.closest("tr")?.querySelector("[data-check]")?.dataset.check;
  const action = active && ["check", "network", "playback", "shot", "promote", "tv-more"].find(id => active.hasAttribute("data-" + id));
  const expanded = new Set(Array.from(body.querySelectorAll(".tv-actions-open [data-check]"), b => b.dataset.check));
  if(!items.length){
    body.innerHTML = '<tr><td colspan="4">' + empty("没有匹配的源", "换个筛选或搜索词试试") + "</td></tr>";
    applyTvRowPage();
    if(active) $("#resQ").focus();
    return;
  }
  body.innerHTML = items.slice(0, 400).map(x => {
    const st = STATUS[x.status] || STATUS.untested;
    return "<tr>" +
      '<td><div class="row" style="gap:6px"><span class="led ' + (x.status === "ok" ? "on" : x.status === "dead" ? "bad" : "idle") + '"></span>' +
        "<div><b>" + esc(playerSummary(x.name)) + "</b>" +
        '<div class="hint mono" style="font-size:11px">' + esc(playerSummary(x.key)) + (x.tag ? " · " + esc(x.tag) : "") +
        (x.importFrom ? " · " + esc(x.importFrom) : "") + " · " + esc(kindLabel(x.sourceType)) +
        (x.importName ? " · " + esc(x.importName) : "") + (x.importDate ? " · " + (x.importDateEst ? "≈" : "") + esc(x.importDate) : "") + "</div></div></div></td>" +
      "<td>" + tag(st.label, st.tone) + "</td>" +
      '<td class="hint">' + esc(playerSummary(x.reason)) + (x.stage === "promoted" ? ' <span class="tag ok">已转正</span>' : "") + (x.playbackOk ? ' <span class="tag ok">本机实播通过</span>' : "") + (x.playback && !x.playbackOk ? ' <span class="tag warn">实播待复测</span>' : "") + "</td>" +
      '<td><div class="row tv-actions">' +
        '<button class="btn ghost sm" data-check="' + esc(x.key) + '"' + (x.sourceType === "js" ? ' data-js-precheck style="min-height:max(44px,var(--tap-min))"' : '') + (canRun(x) ? "" : ' disabled title="此类型需要相应执行器或播放客户端，可查看网络检查说明"') + '>检测</button>' +
        '<button class="btn ghost sm tv-secondary" data-network="' + esc(x.key) + '"' + (runtime.capabilities?.httpProbe ? "" : " disabled") + '>网络</button>' +
        (x.hasPlaybackCandidate && runtime.capabilities?.localPlaybackTest ? '<button class="btn ghost sm tv-secondary" data-playback="' + esc(x.key) + '">本机实播</button>' : "") +
        '<button class="btn ghost sm tv-secondary" data-shot="' + esc(x.key) + '">详情</button>' +
        (x.status === "ok" && x.stage !== "promoted" ? '<button class="btn primary sm tv-secondary" data-promote="' + esc(x.key) + '">转正</button>' : "") +
        '<button class="btn ghost sm tv-action-more" type="button" data-tv-more aria-expanded="false">更多</button>' +
      "</div>" + (x.sourceType === "js" ? '<div class="hint"><span data-js-status role="status"></span><span data-js-elapsed aria-hidden="true"></span></div>' : "") + "</td></tr>";
  }).join("");
  const checks = Array.from(body.querySelectorAll("[data-check]"));
  checks.forEach(b => {
    if(body.pendingChecks.has(b.dataset.check)) markChecking(b, true);
    if(!expanded.has(b.dataset.check)) return;
    b.parentElement.classList.add("tv-actions-open");
    const more = b.parentElement.querySelector("[data-tv-more]");
    more.setAttribute("aria-expanded", "true"); more.textContent = "收起";
  });
  // 只跟随仍在结果区的焦点。等待时已翻页或编辑筛选的用户不应被拉回。
  const index = checks.findIndex(b => b.dataset.check === key);
  if(index >= 0) ROWS_PAGE = Math.floor(index / TV_ROWS);
  applyTvRowPage();
  if(action){
    const group = index >= 0 ? checks[index].parentElement : body.querySelector(".tv-page-current .tv-actions");
    const same = group?.querySelector("[data-" + action + "]:enabled");
    const next = same?.getClientRects().length ? same : Array.from(group?.querySelectorAll("button:enabled") || []).find(b => b.getClientRects().length);
    if(next){ next.focus({preventScroll:true}); next.scrollIntoView({block:"center",inline:"nearest"}); }
  }
  body.querySelectorAll("[data-network]").forEach(b => b.addEventListener("click", () => networkCheck(b)));
  body.querySelectorAll("[data-check]").forEach(b => b.addEventListener("click", () => runOne(b)));
  for(const key of JS_PRECHECKS.keys()) updateJsPrecheck(key);
  body.querySelectorAll("[data-promote]").forEach(b => b.addEventListener("click", async () => {
    try{ await api("/api/stage", { action:"promote", keys:[b.dataset.promote], view:"ok-manual" }); toast("已转正"); loadSummary(); }
    catch(e){ toast(e.message, true); }
  }));
  body.querySelectorAll("[data-shot]").forEach(b => b.addEventListener("click", () => showDetail(b.dataset.shot)));
  body.querySelectorAll("[data-playback]").forEach(b => b.addEventListener("click", () => localPlaybackCheck(b)));
}

async function runAgentDiagnose(x, panel, btn){
  const box = panel.body.querySelector("#agentResult");
  btn.disabled = true; const old = btn.textContent; btn.textContent = "Agent 分析中…";
  try{
    const r = await api("/api/source-agent/diagnose", {key: x.key});
    box.innerHTML = '<div class="row" style="gap:6px">' + tag(r.title || "诊断建议", r.priority === "high" ? "bad" : "warn") + '<span class="hint">' + esc(r.mode || "rules") + " · 只读建议</span></div>" +
      "<p>" + esc(r.hypothesis || "") + "</p>" +
      (r.actions && r.actions.length ? "<ul>" + r.actions.map(a => "<li>" + esc(a) + "</li>").join("") + "</ul>" : "") +
      '<div class="hint">证据：' + esc((r.evidence || []).join(" · ") || "暂无") + "<br>不改变状态、不自动转正/标死。</div>";
  }catch(e){ box.textContent = "Agent 诊断失败：" + e.message; }
  finally{ btn.disabled = false; btn.textContent = old; }
}

function showDetail(key){
  const x = (SUMMARY.items || []).find(i => i.key === key) || { key };
  const panel = drawer({title:"源详情：" + (x.name || key), body:
    '<div class="kv"><span>Key</span><b class="mono">' + esc(x.key) + "</b></div>" +
    '<div class="kv"><span>统一状态</span><b>' + esc((STATUS[x.status] || STATUS.untested).label) + "</b></div>" +
    '<div class="kv"><span>说明</span><b>' + esc(x.reason || "") + "</b></div>" +
    '<div class="kv"><span>阶段</span><b>' + stageText(x.stage) + "</b></div>" +
    '<div class="kv"><span>引擎</span><b>' + (x.engine_ok ? "通过" : "未通过") + " · 播放地址 " + (x.media_ok ? "有" : "无") + " · 播放尝试 " + (x.plays || 0) + "</b></div>" +
    '<div class="kv"><span>深度</span><b>' + esc(x.tier || "未做") + "</b></div>" +
    '<div class="kv"><span>搜索验证</span><b>' + esc(({ok:"通过",polluting:"搜索污染",unsearchable:"搜不到内容",list_only:"搜索接口不可用",unknown:"待复测",unchecked:"未验证"})[x.searchState] || "未验证") + (x.searchItems ? " · 命中 " + x.searchItems + " 条" : "") + (x.pollutionItems ? " · 垃圾词命中 " + x.pollutionItems + " 条" : "") + (x.searchError ? " · " + esc(x.searchError) : "") + "</b></div>" +
    '<div class="kv"><span>本机实播</span><b>' + (x.playback ? (x.playback.ok ? "通过" : esc(x.playback.verdict || "未通过")) + " · " + (x.playback.checkedAt ? fmtTime(x.playback.checkedAt) : "") + (x.playback.positionMs ? " · 已播 " + Math.round(x.playback.positionMs / 1000) + " 秒" : "") + (x.playback.stateSeq?.length ? " · 状态 " + esc(x.playback.stateSeq.join("→")) : "") : "未测") + "</b></div>" +
    '<div class="kv"><span>真机实测</span><b>' + esc(x.tv || "未测") + "</b></div>" +
    '<div class="kv"><span>来源</span><b>' + esc(x.tag || "手动") + "</b></div>" +
    '<div class="kv"><span>导入时间</span><b>' + esc((x.importDateEst ? "≈ " : "") + (x.importDate || "日期未记录")) + "</b></div>" +
    '<div class="kv"><span>导入方式</span><b>' + esc(x.importFrom || "未分类") + "</b></div>" +
    '<div class="kv"><span>源类型</span><b>' + esc(kindLabel(x.sourceType)) + "</b></div>" +
    '<div class="kv"><span>导入来源</span><b style="word-break:break-all">' + (sourceEntries(x).map(e => esc(e.name || e.url) + '<br><span class="hint">' + esc(e.url) + '</span>').join("<br>") || "未记录") + "</b></div>" +
    '<div class="row" style="margin-top:10px"><a class="btn ghost sm" href="/api/cfg/one?key=' + encodeURIComponent(x.key) + '" target="_blank" rel="noopener">查看接口</a><button class="btn ghost sm" type="button" id="agentDiag">Agent 诊断（只读建议）</button></div>' +
    '<div id="agentResult" class="hint" role="status" style="margin-top:10px"></div>'
  });
  const ab = panel.body.querySelector("#agentDiag");
  if(ab) ab.addEventListener("click", () => runAgentDiagnose(x, panel, ab));
}

async function startQuick(){
  const quick = $("#btnQuick");
  const deep = $("#optDeep").checked;
  const auto = $("#optAuto").checked;
  const tv = $("#optTv").checked;
  const js = $("#optJs").checked;
  let localTv = runtime.kind === "android" || Number(runtime.capabilities?.localPlayerClients || 0) > 0;
  if(tv && !localTv && !runtime.capabilities?.localPlayerClientSaved && !runtime.capabilities?.adbControl){
    toast("未发现本机 FongMi API，ADB 真机控制服务也未就绪；请先到设备连接页扫描并绑定本机客户端", true);
    return;
  }
  if(tv && !confirm(localTv
    ? "真机实测会用本机 FongMi 客户端逐个推送候选源真实播放，每个源最多 15 秒，将尝试切回管理台，必要时请手动返回。后台能否继续播放取决于系统和播放器。确定继续？"
    : (runtime.capabilities?.localPlayerClientSaved
        ? "已绑定本机客户端，将先自动唤醒它，然后按源逐个推送候选源真实播放，每个源最多 15 秒。确定继续？"
        : "真机实测会通过 ADB 在已连接的电视上逐个打开源验证，速度较慢，确定继续？"))) return;
  $("#deviceLog").singleRun = null;
  if(tv && !localTv){
    $("#healthMsg").textContent = "正在扫描/自动唤醒本机客户端…";
    const health = $("#healthMsg");
    try{
      const ens = await ensurePlayerClient({ wake:true, active:() => quick.isConnected, status:t => { health.textContent = playerSummary(t); } });
      if(!quick.isConnected) return;
      if(ens.ok){ localTv = true; runtime.capabilities.localPlayerClients = (ens.clients || []).length; }
      else if(!runtime.capabilities?.adbControl){ $("#healthMsg").textContent = playerSummary(ens.error) || "未发现本机 FongMi API"; toast(playerSummary(ens.error) || "未发现本机 FongMi API", true); return; }
    }catch(err){ if(!quick.isConnected) return; if(!runtime.capabilities?.adbControl){ toast(playerSummary(err.message), true); return; } }
  }
  try{
    $("#btnQuick").disabled = true;
    const r = await api("/api/check/quick", { deep, auto_promote: auto, tv: tv && !localTv, js });
    if(!quick.isConnected) return;
    if(!r.started){ toast(playerSummary(r.error) || "已有检测在运行", true); pollQuick(); return; }
    $("#deviceLog").textContent = "";
    $("#deviceLog").hidden = true;
    QUICK_DEVICE_PENDING = tv && localTv;
    $("#btnQuick").disabled = true;
    if(r.state?.skipped?.length) $("#healthMsg").textContent = "已跳过：" + r.state.skipped.join("；");
    $("#quickBar").style.display = "";
    $("#quickPbar").setAttribute("aria-valuenow", "0");
    $("#quickFill").style.width = "0%";
    $("#quickPbar").classList.add("running");
    if($("#quickSpin")) $("#quickSpin").style.display = "";
    $("#quickText").textContent = "准备中… 0%";

    pollQuick();
  }catch(e){ if(quick.isConnected){ quick.disabled = false; toast(playerSummary(e.message), true); } }
}

async function attachQuickProgress(){
  const bar = $("#quickBar");
  try{
    const d = await api("/api/check/quick");
    if(!bar?.isConnected) return;
    const st = d.state || {};
    if(st.running){
      $("#quickBar").style.display = "";
      $("#btnQuick").disabled = true;
      $("#quickPbar").classList.add("running");
      if($("#quickSpin")) $("#quickSpin").style.display = "";
      pollQuick();
    }
  }catch(e){}
}

async function runTrueDeviceBatch(){
  const log = $("#deviceLog"), bar = $("#quickPbar"), text = $("#quickText");
  if(!log || bar.classList.contains("running")) return;
  log.singleRun = null;
  const active = () => log.isConnected && !log.dataset.closed;
  const health = $("#healthMsg"), button = $("#btnQuick"), fill = $("#quickFill");
  button.disabled = true;
  bar.classList.add("running");
  $("#quickBar").style.display = "";
  log.hidden = MODE !== "engine";
  function append(message){
    if(!active()) return;
    const line = document.createElement("div");
    line.textContent = new Date().toTimeString().slice(0, 8) + " · " + playerSummary(message);
    const follow = log.scrollHeight - log.scrollTop <= log.clientHeight + 2;
    log.appendChild(line);
    if(follow) log.scrollTop = log.scrollHeight;
  }
  function progress(percent){
    fill.style.width = percent + "%";
    bar.setAttribute("aria-valuenow", String(percent));
  }
  progress(0);
  text.textContent = "真机实测 · 准备候选源";
  try{
    let limit = 6;
    try{ const st = await api("/api/settings"); limit = Number((st.tv || {}).max_tv) || 6; }catch(_){}
    limit = Math.max(1, Math.min(30, Math.floor(limit)));
    const all = (SUMMARY.items || []).filter(x => x.hasPlaybackCandidate);
    const fresh = all.filter(x => (x.stage || "") !== "promoted");
    const cand = (fresh.length ? fresh : all).slice(0, limit);
    if(!active()) return;
    if(!cand.length) throw new Error("没有可播放候选，请先完成一次源检测");
    append(`批次开始 · 共 ${cand.length} 个候选源 · 将启动或唤醒本机 OK影视 / FongMi，等待本地 API 判定`);
    const ens = await ensurePlayerClient({ wake:true, status:append, active });
    if(!active()) return;
    if(!ens.ok) throw new Error(ens.error || "未发现本机播放器，请打开 OK影视 / FongMi 的本地服务");
    const client0 = ens.client;
    append("使用客户端：" + clientLabel(client0));
    let passed = 0, failed = 0;
    for(let i = 0; i < cand.length; i++){
      if(!active()) return;
      const item = cand[i], key = item.key;
      const source = `第 ${i + 1}/${cand.length} 个源 · ${playerSummary(item.name || key)}`;
      progress(Math.round(i * 100 / cand.length));
      text.textContent = source;
      append(source);
      let handoff = false;
      try{
        const prep = await api("/api/player-clients/source-context", { key });
        if(!active()) return;
        append("正在启动或联系播放器，等待结果（本机 API 最多 15 秒）。若未自动切回，请手动返回管理台");
        const c = (prep.clients || []).find(x => x.uid === client0.uid && x.uid !== undefined)
          || (prep.clients || []).find(x => x.port === client0.port) || (prep.clients || [])[0] || client0;
        const hasUid = c.uid !== undefined && c.uid !== null && window.TVBoxHost && typeof window.TVBoxHost.launchPlayerClient === "function";
        const hasNamed = window.TVBoxHost && typeof window.TVBoxHost.launchKnownPlayerClient === "function";
        const canHandoff = !!(hasUid || hasNamed);
        const payload = { port: c.port, url: prep.url, timeout: 15, sourceKey: key, allowInterrupt: true };
        if(canHandoff) payload.handoffDelayMs = 1500;
        const pending = api("/api/player-clients/test", payload);
        if(canHandoff){
          try{
            if(hasUid) handoff = !!window.TVBoxHost.launchPlayerClient(c.uid);
            if(!handoff && hasNamed) handoff = !!window.TVBoxHost.launchKnownPlayerClient();
          }catch(_){ handoff = false; }
          if(!handoff) append("未能启动播放器，仍等待本机 API 判定");
        }
        const r = await pending;
        if(!active()) return;
        if(r?.ok === true){
          passed++;
          append("通过：" + (r.message || r.verdict || "本机 API 判定通过"));
        }else{
          failed++;
          append("未通过：" + (r?.message || r?.verdict || r?.error || "未收到有效判定"));
        }
      }catch(e){ failed++; append("未通过：" + e.message); }
      finally{
        if(active()) progress(Math.round((i + 1) * 100 / cand.length));
        if(handoff && active()){
          try{ window.TVBoxHost.returnToApp(); }catch(_){}
          await new Promise(resolve => setTimeout(resolve, 800));
        }
      }
    }
    if(!active()) return;
    const refreshed = await loadSummary(active);
    if(!active()) return;
    text.textContent = `真机实测完成：通过 ${passed} / 未通过 ${failed} / 共 ${cand.length}`;
    health.textContent = text.textContent + (refreshed ? " · 已刷新证据列表" : " · 证据列表刷新失败");
    append(health.textContent);
    toast(text.textContent);
  }catch(e){
    if(!active()) return;
    text.textContent = health.textContent = "真机实测未完成：" + playerSummary(e.message);
    append(text.textContent);
    toast(text.textContent, true);
  }finally{
    button.disabled = !runtime.capabilities?.cmsDirect;
    bar.classList.remove("running");
  }
}

function quickPhaseText(phase){
  return { engine:"引擎扫描", "engine-busy":"引擎扫描（等待中）", deep:"深度复核", tv:"真机实测", js:"JS 预检", conflux:"扩展检测", "cms-scan":"CMS 直连检测", promote:"自动转正", done:"完成" }[phase] || phase;
}

async function pollQuick(){
  const bar = $("#quickBar");
  if(!bar) return;
  clearTimeout(QUICK_TIMER);
  try{
    const d = await api("/api/check/quick");
    if(!bar.isConnected) return;
    const st = d.state || {};
    if(st.running){
      $("#quickBar").style.display = "";
      const pct = st.total ? Math.min(100, Math.round((st.done || 0) * 100 / st.total)) : 0;
      $("#quickPbar").classList.add("running");
      if($("#quickSpin")) $("#quickSpin").style.display = "";
      $("#quickPbar").setAttribute("aria-valuenow", String(pct));
      $("#quickFill").style.width = pct + "%";
      $("#quickText").textContent = quickPhaseText(st.phase) + " · " + pct + "% · " + (st.done || 0) + " / " + (st.total || 0);
      QUICK_TIMER = setTimeout(pollQuick, 2000);
      return;
    }
    $("#quickPbar").classList.remove("running");
    if($("#quickSpin")) $("#quickSpin").style.display = "none";
    $("#quickPbar").setAttribute("aria-valuenow", "100");
    $("#quickFill").style.width = "100%";
    $("#quickText").textContent = "完成 · 100%";
    const finishedBar = $("#quickBar");
    if(!QUICK_DEVICE_PENDING) setTimeout(() => { if(finishedBar.isConnected && !$("#deviceLog").childElementCount && !$("#quickPbar").classList.contains("running")) finishedBar.style.display = "none"; }, 1200);
    $("#btnQuick").disabled = !runtime.capabilities?.cmsDirect;
    if(st.finished && st.result && st.result.total !== undefined){
      SUMMARY = st.result;
      paintChips(); paintProvFilters(); paintRows();
      $("#healthMsg").textContent = "检测完成 · 共 " + SUMMARY.total + " 个源 · 可用 " + ((SUMMARY.counts || {}).ok || 0);
      if(st.result.js_error) $("#healthMsg").textContent += " · JS 预检未完成";
      if(st.skipped?.length) $("#healthMsg").textContent += " · 已跳过：" + st.skipped.join("；");
      toast("检测完成" + (st.result.promoted ? "，自动转正 " + st.result.promoted + " 个" : ""));
    }else{
      await loadSummary();
    }
    if(bar.isConnected && QUICK_DEVICE_PENDING){ QUICK_DEVICE_PENDING = false; await runTrueDeviceBatch(); }
  }catch(e){
    if(!bar.isConnected) return;
    $("#quickText").textContent = "进度连接中断，正在重试…";
    QUICK_TIMER = setTimeout(pollQuick, 4000);
  }
}

async function pollAdvanced(){
  const stop = $("#btnStopScan");
  if(!stop) return;
  clearTimeout(advancedTimer);
  try{
    const d = await api("/api/engine/scan");
    if(!stop.isConnected) return;
    const job = d.job || d || {};
    if(job.running){
      $("#btnStopScan").style.display = "";
      advancedTimer = setTimeout(pollAdvanced, 2500);
    }else{
      $("#btnStopScan").style.display = "none";
      toast("引擎扫描结束"); loadSummary();
    }
  }catch(e){ if(stop.isConnected) loadSummary(); }
}

async function loadTv(){
  try{
    const d = await api("/api/tvverify");
    const items = d.items || {};
    const rows = Object.values(items).slice(0, 200);
    $("#tvBody").innerHTML = rows.length ? rows.map(x =>
      "<tr><td>" + esc(x.name || x.key) + "</td><td>" + tag(x.verdict === "ok" ? "可播" : (x.verdict || "待定"), x.verdict === "ok" ? "ok" : "warn") +
      "</td><td class=\"hint\">" + (x.frames || 0) + "</td><td class=\"hint\">" + (x.checked ? fmtTime(x.checked) : "") + "</td></tr>").join("")
      : '<tr><td colspan="4">' + empty("还没有真机实测记录", "点右上角「真机实测可用源」开始") + "</td></tr>";
  }catch(e){}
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
    if(r.ok) await refreshCapabilities();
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
  on("#adbVerify", async () => {
    const host = adbHostVal(); if(!host) return toast("先填电视 IP", true);
    try{
      const r = await api("/api/tvverify", { host: host.indexOf(":") > 0 ? host : host + ":5555" });
      toast(r.started ? "真机实测已开始" : (r.error || "未启动"), !r.started);
      setTimeout(loadTv, 3000);
    }catch(e){ toast(e.message, true); }
  });
  document.querySelectorAll("[data-adbkey]").forEach(b => b.addEventListener("click", async () => {
    const r = await adbCall("key", "&code=" + b.dataset.adbkey);
    if(r && !r.ok) toast(r.error || "按键失败", true);
  }));
}

/* ---------- JS 源本地测试（Node 执行器） ---------- */
function jsVerdictTag(x){
  return (x.verdict === "catpaw_ok" ? tag("猫爪服务可用", "ok") :
    x.verdict === "ok_full" ? tag("全通过", "ok") :
    x.verdict === "needs_proxy" ? tag("需代理", "warn") :
    x.verdict === "home_only" ? tag("仅首页", "warn") :
    x.verdict === "timeout" ? tag("超时", "warn") :
    x.ok ? tag("可运行", "ok") : x.esm ? tag("需构建", "warn") : tag("不可运行", "bad"));
}

function jsRow(x){
  const url = x.url || "";
  const canImport = !!url && x.verdict === "ok_full";
  return "<tr><td>" + (url ? '<input type="checkbox" class="jsPick" data-url="' + esc(url) + '"' + (canImport ? "" : " disabled") + ">" : "") + "</td>" +
    "<td>" + esc(x.siteName || x.name || x.url || "") + "</td>" +
    "<td>" + jsVerdictTag(x) + "</td>" +
    "<td>" + (x.classes || 0) + "</td>" +
    '<td class="hint">' + (x.ms || 0) + "ms</td>" +
    '<td class="hint">' + esc(x.ok ? ((x.l2 ? ("分类" + (x.l2.category ? "✓" : "✗") + " 详情" + (x.l2.detail ? "✓" : "✗") + " 播放" + (x.l2.player ? "✓" : "✗") + (x.l2.hint ? "（" + x.l2.hint + "）" : "") + " · ") : "") + "站点：" + (x.sites || []).slice(0, 4).join("、")) : (x.error || "")) + "</td></tr>";
}

function paintJs(results){
  $("#jsBody").innerHTML = (results || []).map(jsRow).join("");
  const n = (results || []).filter(x => x.verdict === "ok_full" && x.url).length;
  const btn = $("#jsImport");
  if(btn){ btn.style.display = n ? "" : "none"; btn.textContent = "导入勾选（" + n + " 可导入）"; }
}

async function runJsScan(){
  if(!canRunJs(runtime.capabilities)) return;
  const card = $("#jsCard"), msg = $("#jsMsg");
  card.style.display = "";
  msg.textContent = coldJs() ? "正在检测，首次运行可能需要等待内置 Node 启动…" : "执行中（Node 本地跑 homeContent）…";
  $("#jsBody").innerHTML = "";
  try{
    const r = await api("/api/js/scan", { promote: $("#optJsPromote").checked, deep: $("#optJsDeep").checked });
    if(!r.ok){ msg.textContent = "失败：" + (r.error || "未知错误"); return; }
    if(!r.total){ msg.textContent = (r.note || "配置里没有 JS 源"); return; }
    paintJs(r.results || []);
    const esmN = (r.results || []).filter(x => x.esm).length;
    msg.textContent = "共 " + r.total + " 个 · 通过 " + r.okCount + (r.duplicates ? " · 去重 " + r.duplicates : "") + (esmN ? " · 需构建 " + esmN : "") + (r.promoted ? " · 已转正 " + r.promoted : "");
    toast("JS 源测试完成：" + r.okCount + "/" + r.total);
    loadSummary();
  }catch(e){
    msg.textContent = "失败：" + e.message;
  }
}

async function runJsBatch(){
  if(!canRunJs(runtime.capabilities)) return;
  const card = $("#jsCard"), msg = $("#jsMsg");
  card.style.display = "";
  const urls = ($("#jsBatchUrls").value || "").split("\n").map(x => x.trim()).filter(x => /^https?:/.test(x));
  if(!urls.length){ toast("先贴至少一个 http(s) 的 spider.js 地址", true); return; }
  msg.textContent = "批量测试 " + urls.length + " 个 URL（单源隔离，最长 90s/个）…" + (coldJs() ? " 首次运行可能需要等待内置 Node 启动。" : "");
  $("#jsBody").innerHTML = "";
  try{
    const r = await api("/api/js/batch", { urls, deep: true });
    if(!r.ok){ msg.textContent = "失败：" + (r.error || "未知错误"); return; }
    paintJs(r.results || []);
    const c = r.counts || {};
    msg.textContent = "批量完成 · 共 " + (r.total || 0) + " 个 " + Object.keys(c).map(k => k + " " + c[k]).join(" · ");
    toast("批量测试完成");
  }catch(e){
    msg.textContent = "失败：" + e.message;
  }
}

async function importJsSelected(){
  const picks = Array.from(document.querySelectorAll(".jsPick:checked")).map(x => x.dataset.url).filter(Boolean);
  if(!picks.length){ toast("先勾选要导入的源（仅「全通过」可导入）", true); return; }
  try{
    const r = await api("/api/import-js", { urls: picks, precheck: true });
    const added = (r.added || []).length;
    toast(added ? ("已导入 " + added + " 个 JS 源") : "没有新增（可能已存在）", !added);
    if(added) loadSummary();
  }catch(e){ toast(e.message, true); }
}

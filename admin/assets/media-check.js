import { api } from "./core.js";

// Health is a dependency inventory, not a playback or runtime verdict.
export function probeCheckLabel(status){
  const d = status?.diagnostic;
  if(!d) return "未提供离线自检记录";
  if(d.state === "running") return "离线自检中…";
  if(!["passed", "failed"].includes(d.state) || !d.checkedAt) return "尚未验证 Chromium 启动";
  const stamp = new Date(d.checkedAt * 1000).toLocaleString();
  const elapsed = Number.isFinite(d.elapsedMs) ? ` · ${d.elapsedMs} ms` : "";
  return `上次离线自检${d.state === "passed" ? "通过" : "失败"} · ${stamp}${elapsed}`;
}

export function bindProbeCheck(holder, status, refresh){
  if(!holder?.isConnected || holder.dataset.checking) return;
  holder.textContent = "";
  if(!status?.diagnostic) return;
  const row = document.createElement("div");
  row.className = "row";
  row.style.cssText = "gap:10px;margin-top:10px;flex-wrap:wrap";
  const note = document.createElement("span");
  note.className = "hint";
  note.setAttribute("role", "status");
  note.textContent = probeCheckLabel(status) + "。仅验证本机浏览器，不代表源可播放。";
  if(status.canSelftest){
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn ghost sm";
    button.textContent = "服务端 Chromium 自检";
    button.onclick = async () => {
      if(holder.dataset.checking || !holder.isConnected || document.hidden) return;
      holder.dataset.checking = "1";
      button.setAttribute("aria-disabled", "true");
      note.textContent = "正在启动服务端 Chromium，验证离线样例…";
      let error = "";
      try{
        const response = await api("/api/browser/selftest", {confirm:true});
        if(!response.ok || response.scope !== "offline_selftest" || response.passed !== true || response.playbackVerified !== false) throw Error("未收到有效的自检结果");
        note.textContent = "离线样例通过，未验证源播放。";
      }catch(e){ error = e.message || "无法确认离线自检结果。"; }
      finally{
        delete holder.dataset.checking;
        button.removeAttribute("aria-disabled");
      }
      if(!holder.isConnected) return;
      if(error){ note.textContent = error + " 本次检查不影响源状态。"; return; }
      const focused = document.activeElement === button;
      await refresh();
      if(focused && holder.isConnected && holder.getClientRects().length && document.activeElement === document.body){
        holder.querySelector("button")?.focus({preventScroll:true});
      }
    };
    row.appendChild(button);
  }
  row.appendChild(note);
  holder.appendChild(row);
}

// Offline WebView readiness never promotes a source or enables the desktop probe.
let activeCheck = null;

export function bindMediaCheck(holder){
  if(!holder || !holder.isConnected || holder.childElementCount) return;
  if(window.TVBoxAndroid?.startMediaCheck){ mount(holder); return; }
  if(holder.dataset.waitBridge) return;
  holder.dataset.waitBridge = "1";
  function detach(){
    delete holder.dataset.waitBridge;
    window.removeEventListener("tvbox-media-ready", ready);
    window.removeEventListener("hashchange", detach);
  }
  function ready(){ detach(); if(holder.isConnected) mount(holder); }
  window.addEventListener("tvbox-media-ready", ready);
  window.addEventListener("hashchange", detach);
}

export function cancelMediaCheck(holder){
  if(activeCheck && activeCheck.holder === holder) activeCheck.leave();
}

function mount(holder){
  let bridge = window.TVBoxAndroid;
  if(holder.childElementCount ||
     !["startMediaCheck", "mediaCheckStatus", "cancelMediaCheck"].every(k => typeof bridge?.[k] === "function")) return;
  // WebView 83 lacks flex gap. Keep the halo clear even when the status wraps.
  holder.innerHTML = '<div class="row" style="gap:0"><button class="btn ghost sm" type="button" style="margin:12px 16px 0 0">本机 WebView 自检</button>' +
    '<span class="hint" role="status" style="margin-top:12px">仅检查内置静音样例和离线清单，不联网、不检测你的源。</span></div>';
  const button = holder.querySelector("button"), note = holder.querySelector("[role=status]");
  let timer = null;
  function finish(text, cancel = false){
    clearInterval(timer);
    if(activeCheck?.holder === holder) activeCheck = null;
    timer = null;
    if(cancel){ try{ bridge.cancelMediaCheck(); }catch(_){} }
    button.textContent = "本机 WebView 自检";
    note.textContent = text;
    window.removeEventListener("hashchange", leave);
    window.removeEventListener("pagehide", leave);
    window.removeEventListener("tvbox-media-ready", changed);
    document.removeEventListener("visibilitychange", hide);
  }
  function changed(){
    if(window.TVBoxAndroid !== bridge) finish("本机接口已刷新，请重新自检。", true);
  }
  function leave(){ finish("已取消本机自检。", true); }
  function hide(){ if(document.hidden) leave(); }
  button.onclick = () => {
    if(timer !== null){ leave(); return; }
    if(document.hidden || !holder.isConnected || !holder.getClientRects().length) return;
    activeCheck?.leave();
    bridge = window.TVBoxAndroid;
    activeCheck = {holder, leave};
    const read = () => JSON.parse(bridge.mediaCheckStatus() || "{}");
    let previous;
    try{ previous = read().run || 0; bridge.startMediaCheck(); }
    catch(_){ finish("无法启动自检，请重试。", true); return; }
    button.textContent = "取消自检";
    note.textContent = "正在验证本机页面加载、媒体请求与时长…";
    const deadline = performance.now() + 18000;
    window.addEventListener("tvbox-media-ready", changed);
    window.addEventListener("hashchange", leave);
    window.addEventListener("pagehide", leave);
    document.addEventListener("visibilitychange", hide);
    timer = setInterval(() => {
      if(!holder.isConnected || !holder.getClientRects().length || document.hidden){ leave(); return; }
      if(window.TVBoxAndroid !== bridge){ changed(); return; }
      if(performance.now() >= deadline){ finish("自检超时，未能确认本机能力。", true); return; }
      let result;
      try{ result = read(); }catch(_){ finish("未收到有效自检结果。", true); return; }
      if(!result || !Number.isSafeInteger(result.run) || !(result.run > previous) || result.status === "running") return;
      const duration = Number.isSafeInteger(result.elapsedMs) && result.elapsedMs >= 0 ? ` · ${result.elapsedMs} ms` : "";
      const suffix = (result.provider ? " · WebView " + result.provider : "") + duration;
      if(result.status === "pass" && result.page === true && result.request === true){
        // An incomplete new report must never fall back to the older WAV-only verdict.
        const fields = ["manifestSuite", "hls", "dash", "rejectedFake", "denied", "playbackVerified"];
        const extended = fields.some(key => Object.prototype.hasOwnProperty.call(result, key));
        if(extended && !(result.manifestSuite === 1 && result.hls === true && result.dash === true &&
                         result.rejectedFake === true && result.denied === true && result.playbackVerified === false)){
          finish("清单自检证据不完整，未确认本机能力。" + suffix);
          return;
        }
        const detail = extended ? " · 离线 HLS / DASH、伪媒体与拒绝检查通过。" : "";
        finish("自检通过：已验证静音样例请求和时长，未验证实际源播放。" + suffix + detail);
        return;
      }
      const waiting = result.errorStage === "page-load" ? " · 等待主页面加载"
        : result.errorStage === "page-title" ? " · 等待页面标题"
        : result.errorStage === "probe-state" ? " · 等待媒体与清单判定" : "";
      const reasons = {cancelled:"已取消自检", timeout:"自检超时" + waiting, "asset-error":"缺少本地样例",
        "webview-error":"WebView 运行异常，请检查系统 WebView 后重试",
        "page-load-error":"主页面加载失败" + (Number.isInteger(result.errorCode) ? " · 错误码 " + result.errorCode : ""),
        "page-http-error":"主页面 HTTP 错误" + (Number.isInteger(result.httpStatus) ? " " + result.httpStatus : ""),
        "manifest-error":"离线清单或拒绝检查失败",
        "state-error":"页面状态异常", "media-error":"样例媒体加载失败", "missing-request":"未观察到样例请求"};
      finish((reasons[result.status] || "本机能力未确认") + suffix);
    }, 300);
  };
}

// Legacy results are classified from their own fields, never from the current device.
export function parseEvidence(row){
  const ev = row.evidence || {};
  let level = ev.level;
  if(!level){
    const usable = text => typeof text === "string" && text.trim() && text.trim() !== "[url]";
    if(row.status === "bridged" && usable(row.media)) level = "media_found";
    else if(row.status === "browser" && row.browser?.ok === true && usable(row.media) &&
            Array.isArray(row.browser.media) && row.browser.media.some(usable)) level = "media_found";
    else if(["PROBE_UNAVAILABLE", "BROWSER_UNAVAILABLE"].includes(row.browser?.error_code || row.probe_error_code)) level = "environment_unavailable";
    else if(row.status === "fail") level = "failed";
    else if(row.status === "skip") level = "unsupported";
  }
  if(level === "media_found") return {level, label:row.status === "bridged" ? "解析桥发现媒体" : "浏览器发现媒体", tone:"info", note:"未验证实际播放"};
  if(level === "environment_unavailable") return {level, label:"环境不足", tone:"warn", note:"浏览器回退不可用，不代表源失效"};
  if(level === "unsupported") return {level, label:"不支持此检测", tone:"warn", note:"请使用对应类型的检测工具"};
  if(level === "failed") return {level, label:"检测失败", tone:"bad", note:"本次检测未完成"};
  const reasons = {busy:"服务繁忙", timeout:"等待超时", url_blocked:"地址受限", no_media:"未发现媒体",
                   invalid_url:"地址格式无效", browser_error:"浏览器异常"};
  return {level:"inconclusive", label:"待确认", tone:"warn", note:reasons[ev.reason] || "没有充分的播放证据"};
}

export function parseCounts(data){
  const counts = {browser:0, bridged:0, unavailable:0, pending:0, failed:0, unsupported:0};
  for(const row of Object.values(data?.results || {})){
    const r = row || {};
    const evidence = parseEvidence(r);
    if(evidence.level === "media_found") counts[r.status === "bridged" ? "bridged" : "browser"]++;
    else if(evidence.level === "environment_unavailable") counts.unavailable++;
    else if(evidence.level === "unsupported") counts.unsupported++;
    else if(evidence.level === "failed") counts.failed++;
    else counts.pending++;
  }
  return counts;
}

export function parseSummary(c){
  return [["发现媒体（未实播）", c.browser + c.bridged], ["环境不足", c.unavailable],
          ["待确认", c.pending], ["不支持", c.unsupported], ["检测失败", c.failed]]
    .filter(([, count], index) => index === 0 || count).map(([label, count]) => label + " " + count).join(" · ");
}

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
  const bridge = window.TVBoxAndroid;
  if(holder.childElementCount ||
     !["startMediaCheck", "mediaCheckStatus", "cancelMediaCheck"].every(k => typeof bridge?.[k] === "function")) return;
  holder.innerHTML = '<div class="row" style="margin-top:12px;gap:10px"><button class="btn ghost sm" type="button">本机 WebView 自检</button>' +
    '<span class="hint" role="status">仅检查内置静音样例，不联网、不检测你的源。</span></div>';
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
    document.removeEventListener("visibilitychange", hide);
  }
  function leave(){ finish("已取消本机自检。", true); }
  function hide(){ if(document.hidden) leave(); }
  button.onclick = () => {
    if(timer !== null){ leave(); return; }
    if(document.hidden || !holder.isConnected || !holder.getClientRects().length) return;
    activeCheck?.leave();
    activeCheck = {holder, leave};
    const read = () => JSON.parse(bridge.mediaCheckStatus() || "{}");
    let previous;
    try{ previous = read().run || 0; bridge.startMediaCheck(); }
    catch(_){ finish("无法启动自检，请重试。", true); return; }
    button.textContent = "取消自检";
    note.textContent = "正在验证本机页面加载、媒体请求与时长…";
    const deadline = Date.now() + 18000;
    window.addEventListener("hashchange", leave);
    window.addEventListener("pagehide", leave);
    document.addEventListener("visibilitychange", hide);
    timer = setInterval(() => {
      if(!holder.isConnected || !holder.getClientRects().length || document.hidden){ leave(); return; }
      if(Date.now() > deadline){ finish("自检超时，未能确认本机能力。", true); return; }
      let result;
      try{ result = read(); }catch(_){ finish("未收到有效自检结果。", true); return; }
      if(!result || !Number.isSafeInteger(result.run) || !(result.run > previous) || result.status === "running") return;
      const suffix = result.provider ? " · WebView " + result.provider : "";
      if(result.status === "pass" && result.page === true && result.request === true){
        finish("自检通过：已验证静音样例请求和时长，未验证实际源播放。" + suffix);
        return;
      }
      const reasons = {cancelled:"已取消自检", timeout:"自检超时", "asset-error":"缺少本地样例",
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

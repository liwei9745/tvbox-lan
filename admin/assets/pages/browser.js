/* ============ pages/browser.js：浏览器嗅探（自动检测源为主，手动 URL 仅高级调试） ============ */
import { api, esc, fmtTime, toast } from "../core.js";
import { card, tag, empty } from "../ui.js";

const ERR_LABEL = {
  OK: "成功",
  NO_MEDIA: "未发现媒体",
  NAVIGATION_TIMEOUT: "页面加载超时",
  INVALID_URL: "地址非法",
  URL_BLOCKED: "地址被拦截（私网/本机）",
  BROWSER_ERROR: "浏览器错误",
  BROWSER_UNAVAILABLE: "浏览器不可用",
  PROBE_UNAVAILABLE: "嗅探服务不可用",
  BUSY: "服务繁忙，请稍后重试"
};
const PARSE_STATUS = {
  bridged: { label: "解析桥出媒体", cls: "ok" },
  browser: { label: "浏览器发现", cls: "ok" },
  weak: { label: "weak", cls: "warn" },
  skip: { label: "不支持", cls: "warn" },
  fail: { label: "fail", cls: "bad" }
};
const SCOPE_LABEL = { auto: "自动挑选", "auto-all": "自动挑选（回退全部非网盘）", all: "全部源", custom: "指定源" };

function mountMediaCheck(box){
  const holder = box.querySelector("#nativeMediaCheck");
  const bridge = window.TVBoxAndroid;
  if(!box.isConnected || !holder || holder.childElementCount ||
     !["startMediaCheck", "mediaCheckStatus", "cancelMediaCheck"].every(k => typeof bridge?.[k] === "function")) return;
  holder.innerHTML = '<div class="row" style="margin-top:12px;gap:10px"><button class="btn ghost sm" type="button">本机 WebView 自检</button>' +
    '<span class="hint" role="status">仅检查内置静音样例，不联网、不检测你的源。</span></div>';
  const button = holder.querySelector("button"), note = holder.querySelector("[role=status]");
  let timer = null;
  function finish(text, cancel = false){
    clearInterval(timer);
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
      if(!box.isConnected || document.hidden){ leave(); return; }
      if(Date.now() > deadline){ finish("自检超时，未能确认本机能力。", true); return; }
      let result;
      try{ result = read(); }catch(_){ finish("未收到有效自检结果。", true); return; }
      if(!result || !(result.run > previous) || result.status === "running") return;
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

export default async function browserPage(root){
  const box = document.createElement("div");
  root.textContent = "";
  root.appendChild(box);
  let status = null;
  let sites = {};
  let parseData = null;
  let lastResult = null;
  let pollTimer = null;

  function errLabel(code){
    return ERR_LABEL[code] || code || "失败";
  }

  function statusHtml(){
    if(!status) return '<div class="hint">读取中…</div>';
    if(status.available){
      return '<div class="row" style="gap:8px;flex-wrap:wrap">' + tag("可用", "ok") +
        tag("Playwright " + (status.playwright ? "就绪" : "未就绪")) +
        tag((status.browser || "chromium") + (status.version ? " " + status.version : "")) +
        tag("并发 " + (Number(status.active) || 0) + "/" + (Number(status.max_concurrent) || 0)) +
        '</div><div class="hint" style="margin-top:8px">已连接：<span class="mono">' + esc(status.base || "") + '</span>。自动检测时，解析桥没出媒体的源会交给无头浏览器回退；只保存脱敏证据，不自动改变转正/发布。</div>';
    }
    if(status.platform === "android"){
      return '<div class="row" style="gap:8px;flex-wrap:wrap">' + tag("Android 端未内置浏览器", "warn") + '</div>' +
        '<div class="hint" style="margin-top:8px">Android 电视 / 手机端没有桌面 Chromium，因此不提供浏览器回退；自动检测仍可运行（只做解析桥步骤），不影响解析候选与检测结果。</div>';
    }
    const base = status.base || "未配置 BROWSER_PROBE";
    const err = status.error ? "：" + esc(status.error) : "";
    const probeUrl = esc("http://<NAS>:18093");
    return '<div class="row" style="gap:8px;flex-wrap:wrap">' + tag("未连接", "warn") + '</div>' +
      '<div class="hint" style="margin-top:8px">未检测到浏览器嗅探服务（<span class="mono">' + esc(base) + '</span>）' + err + '。自动检测仍可运行（只做解析桥检查，没有浏览器回退）；主服务不受影响。</div>' +
      '<div class="hint" style="margin-top:10px">可选安装/启动探针：</div>' +
      '<pre class="mono" style="background:var(--surface-2);border:1px solid var(--line);border-radius:8px;padding:10px;overflow:auto;margin:6px 0;font-size:12px">pip install -r tools/requirements-browser.txt' + String.fromCharCode(10) + 'playwright install chromium' + String.fromCharCode(10) + 'BROWSER_PROBE_TOKEN=... python tools/browser-probe.py</pre>' +
      '<div class="hint" style="margin-top:6px">然后在主服务环境设置 <span class="mono">BROWSER_PROBE=' + probeUrl + '</span> 与相同的 <span class="mono">BROWSER_PROBE_TOKEN</span>，重启主服务后点「刷新状态」。Docker / 独立 zip / 桌面一体版已内置，通常无需手动安装。</div>';
  }

  function sniffResultHtml(){
    const r = lastResult;
    if(!r) return "";
    const code = String(r.error_code || "");
    const ok = !!r.ok;
    let h = '<div class="row" style="gap:8px;flex-wrap:wrap">' + tag(ok ? "成功" : errLabel(code), ok ? "ok" : "warn") +
      tag("耗时 " + (Number(r.elapsed_ms) || 0) + " ms") +
      (r.requests ? tag("请求 " + r.requests) : "") +
      (r.title ? tag(String(r.title)) : "") + '</div>';
    if(r.page) h += '<div class="hint" style="margin-top:6px">页面：<span class="mono">' + esc(r.page) + '</span></div>';
    if(r.error) h += '<div class="hint" style="margin-top:6px;color:var(--warn)">' + esc(r.error) + '</div>';
    const media = Array.isArray(r.media) ? r.media : [];
    if(media.length){
      const best = r.best && r.best.redacted ? '；最佳：<span class="mono">' + esc(r.best.redacted) + '</span>' : '';
      h += '<div class="hint" style="margin-top:10px">发现 ' + media.length + ' 个媒体候选' + best + '</div>' +
        '<div class="scroll" style="overflow:auto;margin-top:6px"><table class="tbl"><thead><tr><th>类型</th><th>状态</th><th>Content-Type</th><th>来源</th><th>媒体地址（脱敏）</th></tr></thead><tbody>' +
        media.map(m => '<tr><td>' + esc(m.kind || "-") + '</td><td>' + (Number(m.status) || "-") + '</td><td class="hint">' + esc(m.content_type || "-") + '</td><td>' + esc(m.source || "-") + '</td><td class="mono" style="word-break:break-all">' + esc(m.redacted || "-") + '</td></tr>').join("") +
        '</tbody></table></div>';
    } else {
      h += '<div class="hint" style="margin-top:8px">未发现 .m3u8/.mp4/.flv/.mpd 媒体请求。可能是登录/验证码/反爬页面，或需要更长的等待时间；这不代表源失效。</div>';
    }
    const v = r.video || {};
    if(v.found || v.ready_state || v.error){
      h += '<div class="hint" style="margin-top:8px">video：found=' + (v.found ? "true" : "false") + ' · readyState=' + (Number(v.ready_state) || 0) +
        ' · currentTime=' + (Number(v.current_time) || 0) + 's · paused=' + (v.paused ? "true" : "false") +
        (v.error ? ' · error=' + esc(v.error) : '') + '</div>';
    }
    return h;
  }

  function fmtStamp(v){
    if(typeof v === "number") return fmtTime(v);
    const s = String(v || "");
    if(s.length === 15 && s.charAt(8) === "-"){
      return s.slice(0,4) + "/" + s.slice(4,6) + "/" + s.slice(6,8) + " " + s.slice(9,11) + ":" + s.slice(11,13) + ":" + s.slice(13,15);
    }
    return s || "-";
  }

  function parseStats(d){
    const counts = { bridged: 0, browser: 0, weak: 0, fail: 0 };
    Object.values((d || {}).results || {}).forEach(r => {
      const st = (r && r.status) || "fail";
      if(st in counts) counts[st] += 1;
    });
    return counts;
  }

  function parseInfo(){
    const d = parseData || {};
    const c = parseStats(d);
    const total = Number(d.total) || 0;
    const done = Number(d.done) || 0;
    const found = c.bridged + c.browser;
    let percent = 0, state = "idle", label = "尚未运行", text = "尚未运行";
    if(d.running){
      state = "running"; label = "进行中";
      percent = total ? Math.min(99, Math.max(5, Math.round(done * 100 / total))) : 5;
      text = "进行中：" + done + " / " + total + " · 浏览器发现 " + c.browser + " · 解析桥出媒体 " + c.bridged + " · weak " + c.weak + " · fail " + c.fail;
    } else if(d.error && !done && !Object.keys(d.results || {}).length){
      state = "error"; label = "失败"; percent = 0; text = d.error;
    } else if(d.cancelled){
      state = "cancelled"; label = "已停止"; percent = total ? Math.round(done * 100 / total) : 0;
      text = "已停止：" + done + " / " + total + "，发现媒体 " + found;
    } else if(d.finished){
      state = "done"; label = "已完成"; percent = total ? Math.round(done * 100 / total) : 100;
      const scope = d.scope ? (SCOPE_LABEL[d.scope] || d.scope) + "，" : "";
      text = "上次完成：" + fmtStamp(d.finished) + "（" + scope + "共 " + Object.keys(d.results || {}).length + " 个结果，发现媒体 " + found + "）";
    }
    return { state, label, percent, text, counts: c, done, total, found };
  }
  function parseProgress(){
    return parseInfo().text;
  }
  function paintParseProgress(){
    const info = parseInfo();
    const prog = box.querySelector("#parseProgress");
    if(prog) prog.textContent = info.text;
    const stateEl = box.querySelector("#parseState");
    if(stateEl){ stateEl.textContent = info.label; stateEl.className = "parse-state " + info.state; }
    const pctEl = box.querySelector("#parsePercent");
    if(pctEl) pctEl.textContent = info.percent + "%";
    const bar = box.querySelector("#parseBar");
    if(bar){
      bar.setAttribute("aria-valuenow", String(info.percent));
      bar.setAttribute("aria-valuetext", info.label + " " + info.percent + "%");
      bar.classList.toggle("running", info.state === "running");
      bar.classList.toggle("done", info.state === "done");
      bar.classList.toggle("error", info.state === "error");
    }
    const fill = box.querySelector("#parseBarFill");
    if(fill) fill.style.width = info.percent + "%";
    return info;
  }
  function parseLogLine(ev){
    const t = ev && ev.ts ? new Date(Number(ev.ts)).toLocaleTimeString("zh-CN", { hour12: false }) : "";
    const time = '<span class="parse-log-time">' + esc(t) + '</span>';
    if(ev && ev.kind === "result"){
      const meta = PARSE_STATUS[ev.status] || { label: ev.status || "fail", cls: "warn" };
      return '<div class="parse-log-line">' + time +
        '<span class="parse-log-tag ' + esc(meta.cls) + '">' + esc(meta.label) + '</span>' +
        '<span class="parse-log-main"><b>' + esc(ev.name || ev.key || "") + '</b>' +
        (ev.step ? ' <span class="hint">[' + esc(ev.step) + ']</span>' : '') +
        (ev.error ? ' <span class="hint">' + esc(ev.error) + '</span>' : '') + '</span></div>';
    }
    const kind = ev && ev.kind ? ev.kind : "info";
    const cls = kind === "error" ? "error" : (kind === "done" ? "done" : (kind === "cancelled" ? "stop" : "info"));
    return '<div class="parse-log-line parse-log-' + cls + '">' + time +
      '<span class="parse-log-main">' + esc((ev && ev.message) || "") + '</span></div>';
  }
  function paintParseLog(){
    const el = box.querySelector("#parseLog");
    if(!el) return;
    const evs = Array.isArray((parseData || {}).events) ? parseData.events : [];
    if(!evs.length){
      el.innerHTML = '<div class="parse-log-empty">开始后将在此显示实时日志：开始 → 每个源的检测结果 → 完成 / 停止。</div>';
      return;
    }
    el.innerHTML = evs.slice(-200).map(parseLogLine).join("");
    el.scrollTop = el.scrollHeight;
  }

  function parseTableHtml(){
    const d = parseData || {};
    const results = d.results || {};
    const keys = Object.keys(results);
    if(!keys.length) return empty("暂无检测结果", "点「自动检测待解析源」即可开始，无需填写地址。自动检测只覆盖本地 Python 源（CMS 源请用「CMS 直连检测」，JS 源请用「JS 源本地测试」）；默认挑选状态为「可解析」的本地 Python 源和常见分享页候选，没有匹配时会检测全部本地 Python 源。");
    const rows = keys.map(k => {
      const r = results[k] || {};
      const st = r.status || "fail";
      const meta = PARSE_STATUS[st] || { label: st, cls: "warn" };
      const ev = r.browser || null;
      let mediaText = r.media ? String(r.media) : (r.error || "");
      if(st === "browser" && ev) mediaText = ev.best_redacted || ((ev.media || [])[0] || mediaText);
      let browserNote = "";
      if(ev){
        const bOk = !!ev.ok;
        const v = ev.video || {};
        browserNote = '<div class="hint" style="margin-top:4px">浏览器：' + esc(bOk ? "发现媒体" : errLabel(ev.error_code)) +
          ' · ' + (Number(ev.elapsed_ms) || 0) + " ms" + (bOk && v.found ? ' · video readyState=' + (Number(v.ready_state) || 0) : '') + '</div>';
      }
      return '<tr><td><div>' + esc(sites[k] || k) + '</div><div class="hint mono">' + esc(k) + '</div></td>' +
        '<td>' + tag(meta.label, meta.cls) + '</td>' +
        '<td>' + esc(r.step || "-") + '</td>' +
        '<td style="word-break:break-all">' + esc(mediaText || "-") + browserNote + '</td></tr>';
    }).join("");
    return '<div class="scroll" style="overflow:auto"><table class="tbl"><thead><tr><th>源</th><th>结果</th><th>步骤</th><th>媒体 / 说明（browser 结果已脱敏）</th></tr></thead><tbody>' + rows + '</tbody></table></div>';
  }

  function shell(){
    const dis = !(status && status.available);
    return card("浏览器嗅探服务", '<div id="browserStatus">' + statusHtml() + '</div><div id="nativeMediaCheck"></div>',
        '<button type="button" class="btn ghost sm" data-refresh-status>刷新状态</button>') +
      card("自动检测源",
        '<div class="hint" style="margin-bottom:8px">不用填写地址：点一下自动挑选候选源，按「首页 → 详情 → 播放 → 解析桥」逐个检测；解析桥没出媒体时，用无头浏览器加载播放页寻找 m3u8/mp4 等媒体并标记「浏览器发现」。只做检测，不改变转正/发布。</div>' +
        '<div class="hint">自动检测只覆盖<b>本地 Python 源</b>（CMS/远程 API 源请用「CMS 直连检测」，JS 源请用「JS 源本地测试」）。默认挑选状态为「可解析」的本地 Python 源和常见分享页候选；没有匹配时会检测全部本地 Python 源。每个源最长约 1–2 分钟，可随时停止。</div>' +
        '<div class="row" style="gap:8px;flex-wrap:wrap;margin-top:10px">' +
          '<button type="button" class="btn primary" id="btnParseScan" data-parse-auto>自动检测待解析源</button>' +
          '<button type="button" class="btn ghost" id="btnParseAll" data-parse-all>检测全部本地源</button>' +
          '<button type="button" class="btn ghost" id="btnParseStop" data-parse-stop>停止</button>' +
          '<button type="button" class="btn ghost sm" data-refresh-parse>刷新结果</button>' +
          '<span class="hint" id="parseProgress" style="align-self:center">' + parseProgress() + '</span>' +
        '</div>' +
        '<div class="parse-monitor" id="parseMonitor">' +
          '<div class="parse-monitor-head"><span class="parse-state idle" id="parseState">尚未运行</span><span class="hint" id="parsePercent">0%</span></div>' +
          '<div class="pbar parse-bar" id="parseBar" role="progressbar" aria-label="自动检测进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><i id="parseBarFill"></i></div>' +
          '<div class="parse-log" id="parseLog" role="log" aria-live="polite" aria-label="自动检测运行日志"></div>' +
        '</div>' +
        (dis ? (status && status.platform === "android" ? '<div class="hint" style="margin-top:8px">Android 端未内置浏览器：自动检测仍可运行，但只有解析桥步骤、没有浏览器回退。</div>' : '<div class="hint" style="margin-top:8px">浏览器嗅探服务未连接：自动检测仍可运行，但只有解析桥步骤、没有浏览器回退。</div>') : '') +
        '<div id="parsePanel" style="margin-top:10px">' + parseTableHtml() + '</div>') +
      '<details class="card" style="margin-top:12px"><summary style="cursor:pointer;font-weight:600">高级：手动 URL 嗅探（调试用，通常不需要）</summary>' +
        '<div style="margin-top:10px">' +
        '<div class="row" style="gap:10px;align-items:flex-end;flex-wrap:wrap">' +
          '<label class="field" style="flex:1;min-width:260px"><span>播放页 / 分享页 URL（仅 http/https）</span><input id="sniffUrl" type="url" inputmode="url" autocomplete="off" placeholder="https://example.com/share/xxxx"></label>' +
          '<label class="field" style="width:120px"><span>总超时（秒）</span><input id="sniffTimeout" type="number" min="5" max="60" value="20"></label>' +
          '<label class="field" style="width:120px"><span>等待媒体（秒）</span><input id="sniffWait" type="number" min="0" max="40" value="8"></label>' +
          '<button type="button" class="btn" id="btnSniff" data-sniff' + (dis ? ' disabled' : '') + '>开始嗅探</button>' +
        '</div>' +
        '<div id="sniffDisabledHint" style="margin-top:8px">' +
          (dis ? '<div class="hint">服务未连接，手动嗅探已禁用。启动 browser-probe 后点「刷新状态」。</div>'
               : '<div class="hint">真实加载页面并自动尝试点击播放；只保存脱敏后的媒体地址（host/path），不保存 query token、Cookie 或请求头。</div>') +
        '</div>' +
        '<div id="sniffResult" style="margin-top:12px">' + sniffResultHtml() + '</div>' +
        '</div></details>';
  }

  async function refreshStatus(){
    try{
      status = await api("/api/browser/status");
    }catch(e){
      status = { available: false, configured: false, base: "", error: e.message };
    }
  }

  async function loadParsecheck(){
    try{ parseData = await api("/api/parsecheck"); }catch(e){ /* keep previous */ }
  }

  async function loadSites(){
    try{
      const st = await api("/api/state");
      sites = {};
      (st.sites || []).forEach(s => { if(s && s.key) sites[s.key] = s.name || s.key; });
    }catch(e){ /* names fall back to key */ }
  }

  function syncStatusUi(){
    const holder = box.querySelector("#browserStatus");
    if(holder) holder.innerHTML = statusHtml();
    const btn = box.querySelector("#btnSniff");
    const avail = !!(status && status.available);
    if(btn) btn.disabled = !avail;
    const hint = box.querySelector("#sniffDisabledHint");
    if(hint) hint.innerHTML = avail
      ? '<div class="hint">真实加载页面并自动尝试点击播放；只保存脱敏后的媒体地址（host/path），不保存 query token、Cookie 或请求头。</div>'
      : '<div class="hint">服务未连接，手动嗅探已禁用。启动 browser-probe 后点「刷新状态」。</div>';
  }

  function syncParseControls(){
    const running = !!(parseData && parseData.running);
    ["#btnParseScan", "#btnParseAll"].forEach(sel => {
      const b = box.querySelector(sel);
      if(b) b.disabled = running;
    });
    const stop = box.querySelector("#btnParseStop");
    if(stop) stop.disabled = !running;
    paintParseProgress();
  }

  async function refreshParse(){
    await loadParsecheck();
    if(!box.isConnected) return;
    const panel = box.querySelector("#parsePanel");
    if(panel) panel.innerHTML = parseTableHtml();
    paintParseProgress();
    paintParseLog();
    syncParseControls();
  }

  function schedulePoll(){
    clearTimeout(pollTimer);
    pollTimer = null;
    if(!box.isConnected) return;
    if(parseData && parseData.running){
      pollTimer = setTimeout(async () => {
        if(!box.isConnected) return;
        await refreshParse();
        schedulePoll();
      }, 1000);
    }
  }

  async function doSniff(){
    const url = ((box.querySelector("#sniffUrl") || {}).value || "").trim();
    const low = url.toLowerCase();
    if(!(low.startsWith("http://") || low.startsWith("https://"))){
      toast("请输入 http/https 播放页地址", true);
      return;
    }
    const btn = box.querySelector("#btnSniff");
    const target = box.querySelector("#sniffResult");
    let timeout = Number((box.querySelector("#sniffTimeout") || {}).value) || 20;
    timeout = Math.max(5, Math.min(60, timeout));
    let wait = Number((box.querySelector("#sniffWait") || {}).value);
    if(!Number.isFinite(wait)) wait = 8;
    wait = Math.max(0, Math.min(40, wait));
    if(btn){ btn.disabled = true; btn.textContent = "嗅探中…"; }
    if(target) target.innerHTML = '<div class="hint">浏览器加载页面中，最长约 ' + timeout + ' 秒…</div>';
    try{
      lastResult = await api("/api/browser/sniff", { url: url, timeout: timeout, wait: wait });
    }catch(e){
      lastResult = { ok: false, error_code: "BROWSER_ERROR", error: e.message, media: [], elapsed_ms: 0 };
    }
    if(!box.isConnected) return;
    const t2 = box.querySelector("#sniffResult");
    if(t2) t2.innerHTML = sniffResultHtml();
    const b2 = box.querySelector("#btnSniff");
    if(b2){ b2.textContent = "开始嗅探"; b2.disabled = !(status && status.available); }
    if(lastResult && lastResult.error_code === "PROBE_UNAVAILABLE"){
      await refreshStatus();
      syncStatusUi();
      toast("浏览器嗅探服务不可用，已刷新状态", true);
    }
  }

  async function startParseScan(scope){
    if(scope === "all" && !confirm("将逐个检测全部源（首页/详情/播放/解析桥，必要时浏览器回退），可能耗时较长；运行中可随时点「停止」。继续？")) return;
    try{
      const r = await api("/api/parsecheck", { scope });
      if(r.started){
        toast(scope === "all" ? "已开始检测全部源（" + (Number(r.total) || 0) + " 个）" : "已开始自动检测（" + (Number(r.total) || 0) + " 个源）");
      } else {
        toast(r.error || "已有解析检查在运行，请稍候", true);
      }
    }catch(e){
      toast("启动检测失败：" + e.message, true);
    }
    if(!box.isConnected) return;
    await refreshParse();
    schedulePoll();
  }

  async function stopParseScan(){
    try{
      const r = await api("/api/parsecheck", { action: "cancel" });
      toast(r.cancelled ? "正在停止检测…" : "当前没有运行中的检测");
    }catch(e){ toast("停止失败：" + e.message, true); }
    if(!box.isConnected) return;
    await refreshParse();
    schedulePoll();
  }

  box.addEventListener("click", async (ev) => {
    if(ev.target.closest("[data-refresh-status]")){
      await refreshStatus();
      syncStatusUi();
      return;
    }
    if(ev.target.closest("[data-parse-auto]")){ await startParseScan("auto"); return; }
    if(ev.target.closest("[data-parse-all]")){ await startParseScan("all"); return; }
    if(ev.target.closest("[data-parse-stop]")){ await stopParseScan(); return; }
    if(ev.target.closest("[data-refresh-parse]")){ await refreshParse(); schedulePoll(); return; }
    if(ev.target.closest("[data-sniff]")){ await doSniff(); return; }
  });
  box.addEventListener("keydown", (ev) => {
    if(ev.key === "Enter" && ev.target && ev.target.id === "sniffUrl"){
      ev.preventDefault();
      if(status && status.available) doSniff();
    }
  });

  box.innerHTML = '<div class="hint">读取浏览器嗅探服务状态…</div>';
  await Promise.all([refreshStatus(), loadParsecheck(), loadSites()]);
  if(!box.isConnected) return;
  box.innerHTML = shell();
  if(status?.platform === "android"){
    if(window.TVBoxAndroid?.startMediaCheck) mountMediaCheck(box);
    else {
      const ready = () => { window.removeEventListener("hashchange", detach); mountMediaCheck(box); };
      const detach = () => window.removeEventListener("tvbox-media-ready", ready);
      window.addEventListener("tvbox-media-ready", ready, {once:true});
      window.addEventListener("hashchange", detach, {once:true});
    }
  }
  paintParseLog();
  syncParseControls();
  schedulePoll();
}

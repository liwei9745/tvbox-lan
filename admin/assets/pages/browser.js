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
  fail: { label: "fail", cls: "bad" }
};
const SCOPE_LABEL = { auto: "自动挑选", "auto-all": "自动挑选（回退全部非网盘）", all: "全部源", custom: "指定源" };

export default async function browserPage(root){
  const box = document.createElement("div");
  root.replaceChildren(box);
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

  function parseProgress(){
    const d = parseData || {};
    const c = parseStats(d);
    const found = c.bridged + c.browser;
    const scope = d.scope ? (SCOPE_LABEL[d.scope] || d.scope) + "，" : "";
    if(d.running) return "进行中：" + (Number(d.done) || 0) + " / " + (Number(d.total) || 0) +
      " · 浏览器发现 " + c.browser + " · 解析桥出媒体 " + c.bridged + " · weak " + c.weak + " · fail " + c.fail;
    if(d.cancelled) return "已停止：" + scope + (Number(d.done) || 0) + " / " + (Number(d.total) || 0) + "，发现媒体 " + found;
    if(d.finished) return "上次完成：" + fmtStamp(d.finished) + "（" + scope + "共 " + Object.keys(d.results || {}).length + " 个结果，发现媒体 " + found + "）";
    return "尚未运行";
  }

  function parseTableHtml(){
    const d = parseData || {};
    const results = d.results || {};
    const keys = Object.keys(results);
    if(!keys.length) return empty("暂无检测结果", "点「自动检测待解析源」即可开始，无需填写地址。默认挑选状态为「可解析」的源和常见 JS 分享页候选；没有匹配时会检测全部非网盘源。");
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
    return card("浏览器嗅探服务", '<div id="browserStatus">' + statusHtml() + '</div>',
        '<button type="button" class="btn ghost sm" data-refresh-status>刷新状态</button>') +
      card("自动检测源",
        '<div class="hint" style="margin-bottom:8px">不用填写地址：点一下自动挑选候选源，按「首页 → 详情 → 播放 → 解析桥」逐个检测；解析桥没出媒体时，用无头浏览器加载播放页寻找 m3u8/mp4 等媒体并标记「浏览器发现」。只做检测，不改变转正/发布。</div>' +
        '<div class="hint">自动挑选规则：状态为「可解析」的源 + 名称含常见 JS 分享页的候选；没有匹配时检测全部非网盘源。每个源最长约 1–2 分钟，全部源可能较久，可随时停止。</div>' +
        '<div class="row" style="gap:8px;flex-wrap:wrap;margin-top:10px">' +
          '<button type="button" class="btn primary" id="btnParseScan" data-parse-auto>自动检测待解析源</button>' +
          '<button type="button" class="btn ghost" id="btnParseAll" data-parse-all>检测全部源</button>' +
          '<button type="button" class="btn ghost" id="btnParseStop" data-parse-stop>停止</button>' +
          '<button type="button" class="btn ghost sm" data-refresh-parse>刷新结果</button>' +
          '<span class="hint" id="parseProgress" style="align-self:center">' + parseProgress() + '</span>' +
        '</div>' +
        (dis ? '<div class="hint" style="margin-top:8px">浏览器嗅探服务未连接：自动检测仍可运行，但只有解析桥步骤、没有浏览器回退。</div>' : '') +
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
    const prog = box.querySelector("#parseProgress");
    if(prog) prog.textContent = parseProgress();
  }

  async function refreshParse(){
    await loadParsecheck();
    if(!box.isConnected) return;
    const panel = box.querySelector("#parsePanel");
    if(panel) panel.innerHTML = parseTableHtml();
    const prog = box.querySelector("#parseProgress");
    if(prog) prog.textContent = parseProgress();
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
      }, 1500);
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
  syncParseControls();
  schedulePoll();
}

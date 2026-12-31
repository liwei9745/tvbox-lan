/* ============ pages/import.js：导入中心 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const PRESET_LOG_LIMIT = 40;
// 同一工作台切换标签时只重建视图，不重发已提交的导入请求。
let presetBatch = null;

function lockPresets(running){
  const button = $("#presetImport");
  if(!button) return;
  button.disabled = $("#presetAll").disabled = running;
  button.textContent = running ? "正在导入…" : "导入选中接口";
  document.querySelectorAll("#presetList [data-preset]").forEach(box => { box.disabled = running; });
  $("#presetRun").classList.toggle("is-running", running);
}

function renderPresetBatch(batch, reset = false, line = null){
  const panel = $("#presetRun");
  if(!panel || batch !== presetBatch) return;
  const progress = $("#presetProgress", panel), log = $("#presetLog", panel);
  const list = $("ul", log);
  const total = batch.ids.size;
  const text = "已处理 " + batch.done + " / " + total + " 个接口";
  progress.max = total;
  progress.value = batch.done;
  progress.hidden = false;
  progress.setAttribute("aria-valuetext", text);
  $("#presetProgressText", panel).textContent = text;
  $("#presetMsg", panel).textContent = batch.message;
  log.setAttribute("tabindex", "0");
  if(reset){
    // HK1 WebView 83 不支持 Element.replaceChildren。
    list.textContent = "";
    lockPresets(batch.running);
  }
  const following = log.scrollHeight - log.scrollTop - log.clientHeight <= 4;
  const entries = reset ? batch.logs : (line ? [line] : []);
  for(const entry of entries){
    const item = document.createElement("li");
    item.textContent = entry;
    list.appendChild(item);
    if(list.childElementCount > PRESET_LOG_LIMIT) list.firstElementChild.remove();
  }
  $("#presetLogLimit", panel).hidden = batch.logCount <= PRESET_LOG_LIMIT;
  if(following || reset) log.scrollTop = log.scrollHeight;
}

function logPreset(batch, line){
  batch.logs.push(line);
  batch.logCount++;
  if(batch.logs.length > PRESET_LOG_LIMIT) batch.logs.shift();
  renderPresetBatch(batch, false, line);
}

function updatePresetTime(batch){
  if(!batch.running || !batch.started) return;
  const seconds = Math.floor((Date.now() - batch.started) / 1000);
  const msg = $("#presetElapsed");
  if(msg) msg.textContent = "已用 " + seconds + " 秒" + (seconds >= 15 ? " · 等待接口响应，请勿重复提交" : "");
}
const PRESET_TLS_DATE = /certificate is not yet valid|certificate has expired/i;
function presetLabel(row, index){
  // Catalog names are display labels, never substitute the request URL.
  const name = String(row.name || "").trim();
  return /^[\p{L}\p{N} _·()（）-]{1,80}$/u.test(name) ? name : "预设接口 " + (index + 1);
}
function presetFormat(row){
  return row.format === "index-js-md5" ? "index-js-md5" : row.format === "bundled-tvbox" ? "内置预设" : "TVBox JSON";
}
function presetFailure(reason){
  // Translate known failures; never echo server messages, paths or credentials.
  const text = String(reason || "");
  if(PRESET_TLS_DATE.test(text)) return "HTTPS 证书未生效或已过期，请检查设备日期和时间";
  if(/CERTIFICATE_VERIFY_FAILED|self.signed certificate|SSL|TLS/i.test(text)) return "HTTPS 证书校验或连接失败";
  if(/(?:HTTP(?: Error)?\s*)?(?:401|403)\b|Basic 认证/i.test(text)) return "接口要求认证或拒绝访问";
  if(/HTTP(?: Error)?\s*404\b/i.test(text)) return "接口地址不存在（404）";
  if(/timed?\s*out|超时/i.test(text)) return "连接接口超时，可检查网络后重试";
  if(/MD5/i.test(text) && /校验失败|没有找到/.test(text)) return "JS 文件校验失败";
  if(/JSON 解析失败|不是 TVBox/.test(text)) return "无法解析接口配置";
  if(/下载失败|下载 py 失败|多仓拉取失败|fetch|network/i.test(text)) return "无法获取接口内容，可检查网络后重试";
  return "未能导入此项，请稍后重试";
}
function presetResult(entry, name){
  const item = entry || {};
  const status = ["imported", "replaced", "duplicate", "skipped"].includes(item.status) ? item.status : "invalid";
  const reason = status === "imported" ? "已新增源" : status === "replaced" ? "已更新源" :
    status === "duplicate" ? "源已存在，未重复添加" : status === "skipped" ? "未找到可导入的内容或格式不受支持" :
    presetFailure(item.reason);
  return {file:name, status, reason, key:item.key};
}
function presetCounts(results){
  const counts = {ok:0, duplicate:0, skipped:0, failed:0};
  for(const r of results){
    if(r.status === "imported" || r.status === "replaced") counts.ok++;
    else if(r.status === "duplicate") counts.duplicate++;
    else if(r.status === "skipped") counts.skipped++;
    else counts.failed++;
  }
  return counts;
}
function presetCountText(c, includeZero){
  return [["新增/更新", c.ok], ["重复", c.duplicate], ["跳过", c.skipped], ["失败", c.failed]]
    .filter(([, n]) => includeZero || n).map(([label, n]) => label + " " + n + " 条").join("，");
}

export default async function importPage(root){
  let files = [];
  root.innerHTML =
    '<div class="row" style="gap:6px">' +
      '<span class="tag ok">导入源</span>' +
      '<a class="btn ghost sm" href="#/subscribe">订阅识别</a>' +
      '<a class="btn ghost sm" href="#/web">在线源</a>' +
    '</div>' +
    '<div class="row" style="gap:6px;margin-bottom:8px;align-items:center">' +
      '<button class="btn ghost sm" id="importPairBtn" type="button">📱 手机扫码填写源地址</button>' +
      '<span class="hint">TV 用手机扫码粘贴源地址；收到后自动填入下方输入区</span>' +
    '</div>' +
    '<div id="importPairBox" style="margin-bottom:8px"></div>' +
    card("上传导入",
      '<div id="drop" class="drop">' +
        '<div class="drop-ico">⇪</div>' +
        '<div><b>拖文件到这里</b>，或 <label class="link">点击选择<input type="file" id="fileInput" multiple accept=".py,.zip,.json,.m3u,.txt,.js" hidden></label></div>' +
        '<div class="hint">支持 .py / .zip / .json / .m3u / .txt（单文件 ≤ 20MB）</div>' +
        '<div class="hint">手机 / 平板 / TV 可多选；若系统选择器一次只选了一个，再点一次「点击选择」就能继续追加（最多 50 个）。</div>' +
      "</div>" +
      '<div class="row" style="margin-top:8px;align-items:center">' +
        '<button class="btn ghost sm" id="importPhoneUploadBtn" type="button">📱 手机扫码上传本地源</button>' +
        '<span class="hint">TV：手机扫码从文件管理器选文件上传；手机：直接打开文件管理器</span>' +
      '</div>' +
      '<div class="import-actions" style="margin-top:10px">' +
        '<button class="btn primary import-main-btn" id="impGo" type="button">开始导入</button>' +
        '<button class="btn ghost" id="impClear" type="button">清空</button>' +
        '<span class="import-actions-hint hint">选好文件后点左侧「开始导入」</span>' +
      '</div>' +
      '<div class="row import-options" style="margin-top:8px">' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="impReplace">同名替换</label>' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="impCand">进候选区</label>' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="impAuto" checked>导入后自动检测</label>' +
      '</div>' +
      '<div id="fileList" class="hint" style="margin-top:8px">还没有选择文件</div>') +
    card("统一地址导入（自动识别）",
      '<label class="field" for="sourceName">来源名称（可选）<input id="sourceName" maxlength="80" placeholder="例如 SikROo 4K；留空按网址生成名称"></label>' +
      '<div class="field"><span>地址（一行一个） <button class="btn ghost sm" type="button" data-scan-target="impUrl">扫码</button></span>' +
        '<textarea id="impUrl" rows="2" placeholder="任意地址：TVBox JSON / 猫影视 /open / index.js.md5 / spider.js / CMS API / m3u / py"></textarea></div>' +
      '<div class="row" style="margin-top:8px">' +
        '<button class="btn primary" id="impUrlGo">自动识别并导入</button>' +
        '<button class="btn ghost" id="impInbox">从收件箱导入</button>' +
        '<span class="hint" id="autoKindMsg"></span></div>' +
      '<div class="hint" style="margin-top:8px;line-height:1.6">粘贴地址即可，会自动识别 TVBox JSON、猫影视 /open、JS 爬虫（.js）、index.js.md5、CMS API、m3u / 直播文本、.py、.zip，并选择对应导入方式。</div>' +
      '<div class="hint" id="inboxHint" style="margin-top:6px;line-height:1.6">收件箱是服务器上的一个文件夹（不是邮箱），正在获取当前环境的目录…</div>') +
    '<details class="adv-import"><summary>高级：按类型手动导入（JS / 猫影视 / G-box）</summary>' +
      card("JS 爬虫源",
        '<div class="hint">支持 .js 爬虫和 CatVodOpen 的 <b>index.js.md5</b> 接口（会先校验 MD5，再下载 JS 存入 www/js/ 并登记）。远程地址直接登记；本地文件会存到 www/js/ 并生成源。</div>' +
        '<div class="field" style="margin-top:10px"><span>JS 地址（一行一个，支持 .js / .md5） <button class="btn ghost sm" type="button" data-scan-target="jsUrls">扫码</button></span>' +
          '<textarea id="jsUrls" rows="2" placeholder="https://…/spider.js 或 https://…/node/-/index.js.md5"></textarea></div>' +
        '<div class="row" style="margin-top:8px">' +
          '<label class="btn ghost sm">选择本地 .js<input type="file" id="jsFile" accept=".js" hidden></label>' +
          '<span class="hint" id="jsFileName"></span>' +
          '<button class="btn primary sm" id="jsGo" style="margin-left:auto">导入 JS 源</button></div>' +
        '<div class="hint" id="jsMsg" style="margin-top:8px"></div>') +
      card("猫影视 / G-box 接口",
        '<div class="hint" style="line-height:1.6">G-box 的两种接口都可以贴到这里：<b>猫影视配置接口</b>通常是 /open 多分区 JSON；<b>猫影视 node 配置接口</b>通常是 …/index.js.md5。' +
          '相对 api、ext 会自动补全为配置地址同源的绝对地址，并保留 type 与 ext；TVBox 配置的顶层 <code>spider</code> 也会写入全局输出配置（csp_ 类源依赖它）。</div>' +
        '<div class="field" style="margin-top:10px"><span>猫影视配置接口（/open，一行一个） <button class="btn ghost sm" type="button" data-scan-target="catUrls">扫码</button></span>' +
          '<textarea id="catUrls" rows="2" placeholder="http://…:4567/open"></textarea></div>' +
        '<div class="field" style="margin-top:8px"><span>猫影视 node 配置接口（index.js.md5，一行一个） <button class="btn ghost sm" type="button" data-scan-target="catNodeUrls">扫码</button></span>' +
          '<textarea id="catNodeUrls" rows="2" placeholder="http://…:4567/node/-/index.js.md5"></textarea></div>' +
        '<div class="row" style="margin-top:8px">' +
          '<button class="btn primary sm" id="catGo" type="button">导入猫影视接口</button>' +
          '<span class="hint" id="catMsg"></span></div>' +
        '<div class="hint" style="margin-top:8px">/open 会展开 video / read / comic / pan 全部站点；JS 源只是登记，电视端要能运行 JS 才有用，本机服务端不执行 JS；node 包兼容性取决于客户端（CatVodOpen / 猫影视 node）。</div>') +
    '</details>' +
    '<div class="card preset-card" id="presetCard">' +
      '<div class="preset-head">' +
        '<div class="preset-heading"><b>预设接口目录</b><span class="hint">可勾选后批量导入，名称只用于识别</span></div>' +
        '<span id="presetCount" class="preset-count" aria-live="polite">已选 0 / 0</span>' +
      '</div>' +
      '<div class="preset-actions">' +
        '<button class="btn ghost sm" id="presetAll" type="button" aria-pressed="false">全选</button>' +
        '<button class="btn primary sm" id="presetImport" type="button">导入选中接口</button>' +
        '<button class="btn ghost sm" id="presetExport" type="button">导出当前全部源包</button>' +
      '</div>' +
      '<section class="preset-run" id="presetRun" aria-labelledby="presetProgressLabel">' +
        '<div class="preset-run-head"><b id="presetProgressLabel">预设导入进度</b><span id="presetProgressText">等待开始</span></div>' +
        '<progress id="presetProgress" value="0" max="1" aria-labelledby="presetProgressLabel" hidden></progress>' +
        '<div id="presetMsg" role="status"></div>' +
      '<span id="presetElapsed" class="hint" aria-live="off"></span>' +
        '<div id="presetLog" role="log" aria-label="预设导入日志" aria-relevant="additions"><ul></ul></div>' +
        '<div id="presetLogLimit" class="hint" hidden>仅保留最近 40 条日志。</div>' +
      '</section>' +
      '<div id="presetPager" class="tv-only bk-pager" role="group" aria-label="预设接口翻页" hidden>' +
        '<span id="presetRange" role="status"></span>' +
        '<button class="btn ghost sm" type="button" data-page="first" data-tv-up="#presetImport" data-tv-down="#presetList .preset-item.preset-page-current input[data-preset]">首页</button>' +
        '<button class="btn ghost sm" type="button" data-page="-1" data-tv-up="#presetImport" data-tv-down="#presetList .preset-item.preset-page-current input[data-preset]">上一页</button>' +
        '<button class="btn ghost sm" type="button" data-page="1" data-tv-up="#presetImport" data-tv-down="#presetList .preset-item.preset-page-current input[data-preset]">下一页</button>' +
        '<button class="btn ghost sm" type="button" data-page="last" data-tv-up="#presetImport" data-tv-down="#presetList .preset-item.preset-page-current input[data-preset]">末页</button>' +
      '</div>' +
      '<div id="presetList" class="preset-grid">读取中…</div>' +
      '<div class="preset-foot">' +
        '<div class="hint">同一源从多个接口出现时会保留来源归属并按 API/type/ext 去重。</div>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:6px;margin-top:8px"><input type="file" id="sourcePackFile" accept=".zip"><button class="btn ghost sm" id="sourcePackPreview">检查源包</button><button class="btn primary sm" id="sourcePackApply" disabled>合并导入</button><span class="hint" id="sourcePackMsg"></span></div>' +
    '<div class="card" id="monitorCard"><div class="row" style="gap:8px;flex-wrap:wrap"><b>网盘域名监测替换</b><span class="hint">只修改已验证的源配置字段，确认后先备份</span><span style="margin-left:auto"></span><button class="btn ghost sm" id="monitorPreview">读取监测结果</button><button class="btn primary sm" id="monitorApply" disabled>应用已勾选替换</button><button class="btn ghost sm" id="monitorRollback" disabled>回滚上次替换</button></div><div id="monitorMsg" class="hint" style="margin-top:8px"></div><div class="scroll" id="monitorList" style="max-height:44vh;overflow:auto;margin-top:8px"></div></div><div id="impResult"></div>';

  let monitorCandidates=[]; let lastMonitorMigration=null;
  function ensureQrLib(){
    return new Promise((resolve,reject)=>{
      if(window.qrcode) return resolve();
      const s=document.createElement("script"); s.src="/qrcode.js";
      s.onload=()=> window.qrcode ? resolve() : reject(new Error("qrcode.js 加载失败"));
      s.onerror=()=> reject(new Error("qrcode.js 加载失败"));
      document.head.appendChild(s);
    });
  }
  let importPairTimer = null, importPairSeq = 0;
  const pairFieldLabels = {impUrl:"统一地址导入", jsUrls:"JS 地址", catUrls:"猫影视配置接口", catNodeUrls:"猫影视 node 配置接口"};
  function stopImportPair(){
    importPairSeq++;
    if(importPairTimer){ clearTimeout(importPairTimer); importPairTimer = null; }
  }
  function fillTargetField(targetId, text){
    const el = document.getElementById(targetId); if(!el) return false;
    const incoming = text.split(/\s+/).filter(Boolean).join("\n"); if(!incoming) return false;
    const cur = String(el.value || "").trim();
    el.value = cur ? cur + "\n" + incoming : incoming;
    try{ el.scrollIntoView({block:"center"}); }catch(_){}
    const go = {impUrl:"impUrlGo", jsUrls:"jsGo", catUrls:"catGo", catNodeUrls:"catGo"}[targetId];
    if(go){ const btn = document.getElementById(go); if(btn) setTimeout(() => btn.focus({preventScroll:true}), 100); }
    return true;
  }
  function handleTextPayload(text, targetId){
    const box = $("#importPairBox");
    if(targetId){
      const ok = fillTargetField(targetId, text);
      const label = pairFieldLabels[targetId] || targetId;
      const n = text.split(/\s+/).filter(Boolean).length;
      if(box) box.innerHTML = '<div class="hint">' + (ok ? ('已从手机收到 ' + n + ' 个地址，已填入“' + esc(label) + '”。请检查后点旁边“导入”按钮。') : '目标输入框不存在。') + '</div>';
      toast(ok ? ('已填入手机扫码地址：' + label) : '没有找到目标输入框', !ok);
      return;
    }
    const parts = text.split(/\s+/).filter(Boolean);
    const el = $("#impUrl");
    if(el && parts.length){
      const cur = String(el.value || "").trim();
      el.value = cur ? cur + "\n" + parts.join("\n") : parts.join("\n");
    }
    if(box) box.innerHTML = '<div class="hint">已从手机收到 ' + parts.length + ' 个地址，已填入「统一地址导入」输入框。请检查后点“自动识别并导入”。</div>';
    toast("已收到手机填写，已填入源地址");
    const targetBtn = $("#impUrlGo");
    if(targetBtn) setTimeout(() => targetBtn.focus({preventScroll:true}), 50);
  }
  async function pollImportPair(id, seq, targetId, kind){
    if(seq !== importPairSeq) return;
    try{
      const r = await api("/api/import-pair", {action:"status", id});
      if(seq !== importPairSeq) return;
      if(r.status === "done"){
        stopImportPair();
        if((r.kind || kind) === "file" || Array.isArray(r.files)){
          const files = r.files || [];
          if(!files.length){ $("#importPairBox").innerHTML = '<div class="hint">手机没有选择文件。</div>'; return; }
          try{
            const imp = await api("/api/import-inbox", {only:files.map(f => f.name), origin:"手机扫码上传"});
            const rs = imp.results || [];
            if(rs.length) show(rs);
            autoCheck(rs);
            await refreshSourceMeta();
            const ok = rs.filter(y => y.status === "imported" || y.status === "replaced").length;
            const names = files.map(f => f.original || f.name).join("、");
            $("#importPairBox").innerHTML = '<div class="hint">手机已上传 ' + files.length + ' 个文件（' + esc(names) + '），已导入：成功 ' + ok + ' 条，共 ' + rs.length + ' 条。</div>';
            toast("手机文件已导入：" + ok + " 条", ok === 0);
          }catch(e){
            $("#importPairBox").innerHTML = '<div class="hint">手机文件已上传，但导入失败：' + esc(e.message) + '</div>';
            toast("手机文件导入失败：" + e.message, true);
          }
          return;
        }
        handleTextPayload(String(r.text || "").trim(), targetId || null);
        return;
      }
      if(r.status === "pending"){ importPairTimer = setTimeout(() => pollImportPair(id, seq, targetId, kind), 1500); return; }
      $("#importPairBox").innerHTML = '<div class="hint">扫码已过期，请重新点扫码按钮。</div>';
      importPairSeq++; importPairTimer = null;
    }catch(e){
      if(seq === importPairSeq) importPairTimer = setTimeout(() => pollImportPair(id, seq, targetId, kind), 2000);
    }
  }
  async function startTextPair(targetId){
    stopImportPair();
    const seq = ++importPairSeq;
    const box = $("#importPairBox");
    box.innerHTML = '<div class="hint">正在生成二维码…</div>';
    try{ box.scrollIntoView({block:"start"}); }catch(_){}
    try{
      await ensureQrLib();
      const st = await api("/api/import-pair", {action:"start", kind:"text"});
      if(seq !== importPairSeq) return;
      const label = targetId ? pairFieldLabels[targetId] : "";
      const qr = window.qrcode(0, "M"); qr.addData(st.url); qr.make();
      box.innerHTML = '<div class="card"><div class="row" style="align-items:center"><b>' + (targetId ? '手机扫码填写：' + esc(label) : '手机扫码填写源地址') + '</b>' +
        '<button class="btn ghost sm" id="importPairClose" type="button" style="margin-left:auto">收起二维码</button></div>' +
        '<div class="hint">用手机扫下面的二维码 → ' + (targetId ? '粘贴源地址' : '粘贴源地址（每行一个）') + ' → 点“发送到设备”。' + (targetId ? '会填入“' + esc(label) + '”输入框。' : 'TV/电脑页面会自动填入。') + '</div>' +
        '<div style="margin:8px 0;background:white;display:inline-block;padding:6px;border-radius:8px">' + qr.createImgTag(5,8) + '</div>' +
        '<div class="hint" style="word-break:break-all">手机打不开相机时，可直接复制链接打开：<a href="' + esc(st.url) + '" target="_blank" rel="noopener">' + esc(st.url) + '</a></div>' +
        '<div id="importPairMsg" class="hint" style="margin-top:6px">等待手机填写…（二维码 15 分钟内有效）</div></div>';
      $("#importPairClose").addEventListener("click", () => { stopImportPair(); box.innerHTML = ""; });
      pollImportPair(st.id, seq, targetId || null, "text");
    }catch(e){ box.innerHTML = '<div class="hint">生成二维码失败：' + esc(e.message) + '</div>'; }
  }
  async function startUploadPair(){
    stopImportPair();
    const seq = ++importPairSeq;
    const box = $("#importPairBox");
    box.innerHTML = '<div class="hint">正在准备手机上传二维码…</div>';
    try{ box.scrollIntoView({block:"start"}); }catch(_){}
    try{
      await ensureQrLib();
      const st = await api("/api/import-pair", {action:"start", kind:"file"});
      if(seq !== importPairSeq) return;
      const qr = window.qrcode(0, "M"); qr.addData(st.url); qr.make();
      box.innerHTML = '<div class="card"><div class="row" style="align-items:center"><b>手机扫码上传本地源</b>' +
        '<button class="btn ghost sm" id="importPairClose" type="button" style="margin-left:auto">收起二维码</button></div>' +
        '<div class="hint">手机扫码 → 从手机文件管理器选择已下载的源文件 → 点“上传到设备”。上传完成后 TV 会自动导入这些文件。</div>' +
        '<div style="margin:8px 0;background:white;display:inline-block;padding:6px;border-radius:8px">' + qr.createImgTag(5,8) + '</div>' +
        '<div class="hint" style="word-break:break-all">手机打不开相机时，可直接复制链接打开：<a href="' + esc(st.url) + '" target="_blank" rel="noopener">' + esc(st.url) + '</a></div>' +
        '<div id="importPairMsg" class="hint" style="margin-top:6px">等待手机上传源文件…（二维码 15 分钟内有效）</div></div>';
      $("#importPairClose").addEventListener("click", () => { stopImportPair(); box.innerHTML = ""; });
      pollImportPair(st.id, seq, null, "file");
    }catch(e){ box.innerHTML = '<div class="hint">生成上传二维码失败：' + esc(e.message) + '</div>'; }
  }
  $("#importPairBtn").addEventListener("click", () => startTextPair(null));
  document.querySelectorAll("[data-scan-target]").forEach(b => b.addEventListener("click", () => startTextPair(b.dataset.scanTarget)));
  let pageRuntime = {};
  const runtimeReady = api("/api/runtime").then(rt => {
    pageRuntime = rt || {};
    const ub = $("#importPhoneUploadBtn");
    if(ub && pageRuntime.kind === "android" && !pageRuntime.tvMode) ub.textContent = "📂 打开手机文件管理器上传";
    return pageRuntime;
  }).catch(() => pageRuntime);
  $("#importPhoneUploadBtn").addEventListener("click", async () => {
    if(!pageRuntime.kind) await runtimeReady;
    if(pageRuntime.kind === "android" && !pageRuntime.tvMode){ $("#fileInput").click(); return; }
    startUploadPair();
  });

  function monitorTypeLabel(k){ return ({py:"Python",js:"JS",cms:"CMS",jar:"JAR / csp_",conflux:"Conflux",other:"其他"})[k] || k || "其他"; }
  function monitorShort(v, n){ v=String(v||""); return v.length>n ? v.slice(0,n)+"…" : v; }
  function monitorRender(r){
    monitorCandidates=r.candidates||[]; lastMonitorMigration=r.lastMigration||null;
    const c=r.counts||{};
    $("#monitorMsg").textContent="候选 "+monitorCandidates.length+" 个，可自动替换 "+(c.replaceable||0)+" 个，仅提示 "+(c.manual||0)+" 个"+(lastMonitorMigration?" · 尚可回滚上一次替换":"");
    $("#monitorApply").disabled=!(c.replaceable>0); $("#monitorRollback").disabled=!lastMonitorMigration;
    if(!monitorCandidates.length){ $("#monitorList").innerHTML="<div class=hint>没有匹配候选</div>"; return; }
    $("#monitorList").innerHTML='<table class="tbl"><thead><tr><th>选择</th><th>源 / 类型</th><th>字段</th><th>旧值</th><th>新值</th><th>判定</th></tr></thead><tbody>'+monitorCandidates.map((x,i)=>{
      const ok=x.canApply===true;
      return '<tr><td><input type="checkbox" data-mon="'+i+'"'+(ok?" checked":" disabled")+'></td>' +
        '<td><b>'+esc(x.name)+'</b><div class="hint mono">'+esc(x.key)+'</div><div class="hint">'+esc(monitorTypeLabel(x.sourceType))+'</div></td>' +
        '<td class="mono">'+esc(x.field==="script" ? ("Python脚本: "+(x.scriptFile||"")) : (x.field||"-"))+'</td>' +
        '<td class="hint mono" style="max-width:230px;word-break:break-all" title="'+esc(x.oldValue||"")+'">'+esc(monitorShort(x.oldValue||"-",60))+'</td>' +
        '<td class="hint mono" style="max-width:230px;word-break:break-all" title="'+esc(x.newValue||"")+'">'+esc(monitorShort(x.newValue||"-",60))+'</td>' +
        '<td>'+(ok?'<span class="tag ok">可自动替换</span>':'<span class="tag warn">仅提示</span>')+'<div class="hint">'+esc(x.reason||"")+'</div></td></tr>';
    }).join("")+'</tbody></table>';
  }
  $("#monitorPreview").addEventListener("click",async()=>{
    $("#monitorMsg").textContent="正在读取监测站点...";
    try{const r=await api("/api/source-monitor",{});monitorRender(r);}catch(e){$("#monitorMsg").textContent="读取失败："+e.message;}
  });
  $("#monitorApply").addEventListener("click",async()=>{
    const selected=Array.from(document.querySelectorAll("[data-mon]:checked")).map(x=>monitorCandidates[Number(x.dataset.mon)]).filter(x=>x&&x.canApply);
    if(!selected.length) return toast("至少选择一个可自动替换的候选",true);
    if(!confirm("应用选中的 "+selected.length+" 个字段替换？会先自动备份。"))return;
    try{const r=await api("/api/source-monitor",{action:"apply",confirm:true,keys:selected.map(x=>x.key)}); lastMonitorMigration=r.migration||null; $("#monitorMsg").textContent="已应用 "+(r.changed||0)+" 个字段替换，备份已创建，正在检测…"; document.querySelectorAll("[data-mon]").forEach(x=>x.disabled=true); $("#monitorRollback").disabled=!lastMonitorMigration; if(r.keys&&r.keys.length) await api("/api/stage",{action:"check",keys:r.keys});}catch(e){$("#monitorMsg").textContent="应用失败："+e.message;}
  });
  $("#monitorRollback").addEventListener("click",async()=>{
    if(!lastMonitorMigration) return;
    if(!confirm("回滚上次域名替换？会恢复替换前的字段值并保存回滚记录。"))return;
    try{const r=await api("/api/source-monitor/rollback",{id:lastMonitorMigration.id}); $("#monitorMsg").textContent="已回滚 "+(r.restored||0)+" 个字段"; $("#monitorRollback").disabled=true; lastMonitorMigration=null;}catch(e){$("#monitorMsg").textContent="回滚失败："+e.message;}
  });
  const drop = $("#drop"), input = $("#fileInput");
  let presetRows = [];
  const presetList = $("#presetList");
  const presetAll = $("#presetAll"), presetImport = $("#presetImport"), presetCount = $("#presetCount");
  const presetBoxes = () => Array.from(presetList.querySelectorAll("[data-preset]"));
  const PRESET_PAGE = 6;
  const isTv = () => document.documentElement.classList.contains("tv-mode");
  let presetPage = 0;
  function pageFor(action, page, pages){
    const last = pages - 1;
    if(action === "first") return 0;
    if(action === "last") return last;
    return Math.max(0, Math.min(last, page + Number(action)));
  }
  function applyPresetPage(){
    const items = Array.from(presetList.querySelectorAll(".preset-item"));
    const pages = Math.max(1, Math.ceil(items.length / PRESET_PAGE));
    presetPage = Math.min(presetPage, pages - 1);
    items.forEach((it, i) => it.classList.toggle("preset-page-current", Math.floor(i / PRESET_PAGE) === presetPage));
    const pager = $("#presetPager"), range = $("#presetRange");
    if(!pager || !range) return;
    pager.hidden = !isTv() || pages <= 1;
    if(!isTv() || pages <= 1){ range.textContent = ""; return; }
    const start = presetPage * PRESET_PAGE + 1, end = Math.min(items.length, (presetPage + 1) * PRESET_PAGE);
    range.textContent = "第 " + (presetPage + 1) + " / " + pages + " 页 · " + start + "–" + end + " / " + items.length + " 项";
    pager.querySelectorAll("[data-page]").forEach(b => b.setAttribute("aria-disabled", String(pageFor(b.dataset.page, presetPage, pages) === presetPage)));
  }
  const presetPager = $("#presetPager");
  if(presetPager) presetPager.addEventListener("click", e => {
    const b = e.target.closest("[data-page]");
    if(!b || presetPager.hidden) return;
    const pages = Math.max(1, Math.ceil(presetBoxes().length / PRESET_PAGE));
    const next = pageFor(b.dataset.page, presetPage, pages);
    if(next === presetPage) return;
    presetPage = next;
    applyPresetPage();
  });
  // TV 运行时可能晚于页面加载；类变化时重新应用分页显隐。
  const presetTvObserver = new MutationObserver(() => {
    if(!presetList.isConnected){ presetTvObserver.disconnect(); return; }
    if(isTv()) applyPresetPage();
  });
  presetTvObserver.observe(document.documentElement, {attributes:true, attributeFilter:["class"]});
  function syncPresetAll(){
    const boxes = presetBoxes(); const all = boxes.length > 0 && boxes.every(x => x.checked);
    presetAll.textContent = all ? "取消全选" : "全选";
    presetAll.setAttribute("aria-pressed", all ? "true" : "false");
    boxes.forEach(x => { const it = x.closest(".preset-item"); if(it) it.classList.toggle("on", x.checked); });
    presetCount.textContent = "已选 " + boxes.filter(x => x.checked).length + " / " + boxes.length;
  }
  async function refreshSourceMeta(){
    try{ if(typeof window.refreshSourceMeta === "function") return await window.refreshSourceMeta(); }catch(_){}
    return null;
  }
  presetList.addEventListener("change", e => { if(e.target && e.target.matches("[data-preset]")) syncPresetAll(); });
  presetAll.addEventListener("click", () => {
    const boxes = presetBoxes(); const all = boxes.length > 0 && boxes.every(x => x.checked);
    boxes.forEach(x => { x.checked = !all; }); syncPresetAll();
  });
  api("/api/source-catalog").then(d => {
    if(!presetList.isConnected) return;
    presetRows = d.presets || [];
    presetList.innerHTML = presetRows.length ? presetRows.map((x, i) => '<label class="preset-item">'
      + '<input type="checkbox" data-preset="' + esc(x.id) + '">'
      + '<span class="preset-check" aria-hidden="true"></span>'
      + '<span class="preset-text"><span class="preset-name">' + esc(presetLabel(x, i)) + '</span>'
      + '<span class="preset-fmt">' + presetFormat(x) + '</span></span></label>').join("") : '<div class="hint">预设接口目录为空</div>';
    if(presetBatch?.running){
      presetBoxes().forEach(box => { box.checked = presetBatch.ids.has(box.dataset.preset); box.disabled = true; });
    }
    syncPresetAll();
    applyPresetPage();
  }).catch(() => { presetList.textContent = "接口目录读取失败，请刷新页面后重试。"; });
  async function sourcePackRequest(body){
    const r=await fetch("/api/source-pack",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}); const j=await r.json(); if(!r.ok||!j.ok) throw Error(j.error||"源包操作失败"); return j;
  }
  $("#presetExport").addEventListener("click", async () => {
    try{ const r=await fetch("/api/source-pack",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"export",keys:[],includeFiles:true})}); const b=await r.blob(); const a=document.createElement("a"); a.href=URL.createObjectURL(b); a.download="tvbox-lan-source-pack.zip"; a.click(); URL.revokeObjectURL(a.href); }catch(e){toast(e.message,true)}
  });
  let sourcePackData="";
  $("#sourcePackPreview").addEventListener("click", async () => {
    const f=$("#sourcePackFile").files[0]; if(!f) return toast("先选择源包",true);
    const b64=await new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(String(r.result).split(",")[1]||"");r.onerror=no;r.readAsDataURL(f)}); sourcePackData=b64;
    try{const r=await sourcePackRequest({data:b64}); $("#sourcePackMsg").textContent="包含 "+(r.preview?.total||0)+" 个源；新增 "+(r.preview?.add?.length||0)+"，重复 "+(r.preview?.duplicate?.length||0)+"，冲突 "+(r.preview?.conflict?.length||0); $("#sourcePackApply").disabled=false;}catch(e){$("#sourcePackMsg").textContent="检查失败："+e.message; $("#sourcePackApply").disabled=true;}
  });
  $("#sourcePackApply").addEventListener("click",async()=>{if(!sourcePackData)return; if(!confirm("合并导入源包？新增源进入候选区，重复项跳过。"))return; try{const r=await sourcePackRequest({action:"apply",data:sourcePackData,confirm:true});$("#sourcePackMsg").textContent="已新增 "+r.added+" 个源"; }catch(e){toast(e.message,true)}});
  const progressText = $("#presetProgressText"), presetMsg = $("#presetMsg");
  const presetRun = $("#presetRun");
  if(presetBatch){
    renderPresetBatch(presetBatch, true);
    updatePresetTime(presetBatch);
  }
  async function importPreset(row, name){
    const isJs = row.format === "index-js-md5";
    const isBundled = row.format === "bundled-tvbox";
    const response = await api(isBundled ? "/api/import-preset" : isJs ? "/api/import-js" : "/api/import-url",
      isBundled ? {id:row.id, origin:"预设接口目录", sourceName:row.name}
        : {urls:[row.url], origin:"预设接口目录", sourceName:row.name});
    if(!response || response.error || response.ok === false ||
      (isJs ? !Array.isArray(response.added) || !Array.isArray(response.items) : !Array.isArray(response.results))){
      return [{file:name, status:"invalid", reason:"未收到有效的导入结果，请稍后重试"}];
    }
    const items = isJs ? jsImportResults(response, "") : response.results;
    return items.length ? items.map(item => presetResult(item, name)) :
      [{file:name, status:"skipped", reason:"接口没有返回可导入的内容"}];
  }
  presetImport.addEventListener("click", async () => {
    if(presetImport.disabled || presetBatch?.running) return;
    const boxes = presetBoxes();
    const ids = new Set(boxes.filter(x => x.checked).map(x => x.dataset.preset));
    const rows = presetRows.map((row, index) => ({row, name:presetLabel(row, index)})).filter(x => ids.has(x.row.id));
    if(!rows.length){
      presetMsg.textContent = "请先勾选要导入的接口。";
      progressText.textContent = "请先勾选要导入的接口";
      try{ presetRun.scrollIntoView({block:"nearest"}); }catch(_){}
      return;
    }
    const batch = {ids, done:0, running:true, started:0, message:"", logs:[], logCount:0};
    presetBatch = batch;
    const results = [];
    let timer;
    try{
      renderPresetBatch(batch, true);
      timer = setInterval(() => updatePresetTime(batch), 1000);
      for(let i=0; i<rows.length; i++){
        const {row, name} = rows[i];
        const prefix = (i+1) + "/" + rows.length + " " + name + "：";
        batch.started = Date.now();
        batch.message = "正在处理 " + (i+1) + " / " + rows.length + " · " + name;
        updatePresetTime(batch);
        logPreset(batch, prefix + "开始导入");
        if(i === 0){
          const tv = document.documentElement.classList.contains("tv-mode");
          if(tv) $("#presetLog").focus({preventScroll:true});
          try{ presetRun.scrollIntoView({block:tv ? "center" : "nearest"}); }catch(_){}
        }
        let items;
        try{ items = await importPreset(row, name); }
        catch(e){ items = [{file:name, status:"invalid", reason:presetFailure(e?.message)}]; }
        for(const item of items) results.push(item);
        const c = presetCounts(items);
        const outcome = c.ok ? (c.skipped || c.failed ? "部分成功" : "成功") : c.failed ? "失败" : "已跳过";
        const detail = items.find(item => item.status === "invalid") || items.find(item => item.status === "skipped");
        batch.done = i+1;
        logPreset(batch, prefix + outcome + "（" + presetCountText(c, false) + "）" + (detail ? "。" + detail.reason : ""));
      }
      batch.message = "预设接口处理完毕：" + presetCountText(presetCounts(results), true) + "。";
    }catch(_){
      batch.message = "导入中断，已处理 " + batch.done + " / " + rows.length + " 个接口。请先核对已导入的源再重试。";
    }finally{
      clearInterval(timer);
      batch.running = false;
      lockPresets(false);
      const elapsed = $("#presetElapsed");
      if(elapsed) elapsed.textContent = "";
      renderPresetBatch(batch);
    }
    const resultBox = $("#impResult");
    if(!resultBox){ refreshSourceMeta(); return; }
    if(results.length) show(results, resultBox);
    if(batch.done === rows.length) autoCheck(results, {resultBox, safeErrors:true});
  });
  function human(n){ return n > 1048576 ? (n/1048576).toFixed(1)+" MB" : Math.round(n/1024)+" KB"; }
  function fileKey(f){ return [f.name, f.size, f.lastModified].join("|"); }
  function renderPicked(){
    const box = $("#fileList");
    if(!files.length){ box.textContent = "还没有选择文件"; return; }
    box.innerHTML = files.map((f, i) =>
      '<span class="chip" style="margin:2px 4px 2px 0">' + esc(f.name) +
      ' <span class="hint">' + human(f.size) + '</span>' +
      '<button type="button" class="btn ghost sm" data-rm="' + i + '" title="移除">×</button></span>'
    ).join("");
  }
  function pick(list){
    const incoming = Array.from(list || []);
    let added = 0;
    for(const f of incoming){
      if(files.length >= 50) break;
      if(files.some(x => fileKey(x) === fileKey(f))) continue;
      files.push(f); added++;
    }
    input.value = "";
    renderPicked();
    if(incoming.length && !added) toast("这些文件已经在列表里（没有新增）");
    else if(files.length >= 50 && incoming.length) toast("最多选择 50 个文件");
  }
  function setInboxHint(){
    api("/api/runtime").then(rt => {
      const hint = $("#inboxHint"); if(!hint) return;
      const p = (rt && (rt.inboxRel || rt.inbox)) || "data/inbox";
      hint.innerHTML = '收件箱是<b>当前服务端上的一个文件夹</b>（不是邮箱）：<code>' + esc(p) + '</code>（相对数据根目录 ROOT，路径随系统自动解析，不依赖绝对目录）。把 .py / .zip / .json / .m3u / .txt 放进去后，点「从收件箱导入」即可；当前环境：' + esc(rt.label || "-") + '。<br>手机 / 平板 / TV 建议直接用上方「点击选择」，支持多选或多次追加。';
    }).catch(() => {
      const hint = $("#inboxHint"); if(hint) hint.textContent = "收件箱是当前服务端上的一个文件夹（不是邮箱）；目录显示需要连接服务器。";
    });
  }
  setInboxHint();
  $("#fileList").addEventListener("click", (e) => {
    const b = e.target.closest("[data-rm]");
    if(!b) return;
    files.splice(Number(b.dataset.rm), 1);
    renderPicked();
  });
  input.addEventListener("change", () => pick(input.files));
  ["dragenter","dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("on"); }));
  ["dragleave","drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("on"); }));
  drop.addEventListener("drop", e => pick(e.dataTransfer.files));
  drop.addEventListener("click", e => { if(e.target.tagName !== "INPUT" && e.target.tagName !== "LABEL") input.click(); });
  $("#impClear").addEventListener("click", () => { files = []; input.value = ""; pick([]); });
  $("#impGo").addEventListener("click", async () => {
    if(!files.length) return toast("先选文件", true);
    const list = [];
    for(const f of files){
      const b64 = await new Promise((res, rej) => {
        const fr = new FileReader();
        fr.onload = () => res(String(fr.result).split(",")[1] || "");
        fr.onerror = rej;
        fr.readAsDataURL(f);
      });
      list.push({ name: f.name, b64 });
    }
    try{
      const r = await api("/api/import", { files: list,
        replaceSameName: $("#impReplace").checked, candidate: $("#impCand").checked, origin: "上传文件" });
      const results = r.results || [];
      show(results);
      autoCheck(results);
      files = []; input.value = ""; pick([]);
    }catch(e){ toast(e.message, true); }
  });
  function jsImportResults(r, url){
    const out = [];
    for(const a of (r.added || [])) out.push({file:a.api||a.name||url, status:"imported", key:a.key, reason:"已新增 JS 源："+(a.name||"")});
    for(const it of (r.items || [])){
      if(it.status === "local" || it.status === "remote") continue;
      out.push({file:it.file||url, status:it.status||"skipped", key:it.key||"", reason:it.reason||(it.status==="duplicate"?"源已存在，已跳过":"")});
    }
    return out;
  }
  async function autoImportUrls(){
    const el=$("#impUrl"); const urls=(el?el.value:"").split(/\s+/).filter(Boolean);
    if(!urls.length) return toast("先填地址", true);
    if(urls.length > 30) return toast("一次最多 30 个地址", true);
    const srcEl=$("#sourceName"); const srcName=srcEl?srcEl.value.trim():"";
    const btn=$("#impUrlGo"); if(btn) btn.disabled=true;
    const results=[], counts={};
    try{
      for(let i=0;i<urls.length;i++){
        const url=urls[i];
        if($("#autoKindMsg")) $("#autoKindMsg").textContent="正在识别 "+(i+1)+"/"+urls.length+"…";
        try{
          const d=await api("/api/subscribe",{url});
          if(!d.ok) throw new Error(d.error||"无法识别");
          const fmt=d.format||"unknown"; counts[fmt]=(counts[fmt]||0)+1;
          if(fmt==="js_md5"||fmt==="js_spider"||fmt==="js_encrypted"||fmt==="js_other"){
            const r=await api("/api/import-js",{urls:[url],origin:"统一地址导入",sourceName:srcName});
            results.push(...jsImportResults(r,url));
          }else if(fmt==="cms_api"){
            const r=await api("/api/import-cms",{items:[{name:"",url,type:1}],scan:false,origin:"统一地址导入",sourceUrl:url,sourceName:srcName});
            for(const a of (r.added||[])) results.push({file:url,status:"imported",key:a.key,reason:"已新增 CMS 源："+(a.name||"")});
            for(const sk of (r.skipped||[])) results.push({file:url,status:"duplicate",reason:(sk.name||"")+"："+(sk.reason||"已存在")});
            if(!(r.added||[]).length && !(r.skipped||[]).length) results.push({file:url,status:"invalid",reason:"CMS 未新增"});
          }else if(fmt==="multi_repo"){
            const subs=(d.items||[]).map(x=>x.url).filter(Boolean).slice(0,10);
            for(const su of subs){
              try{ const r=await api("/api/import-url",{urls:[su],replaceSameName:$("#impReplace").checked,origin:"统一地址导入",sourceName:srcName}); results.push(...(r.results||[])); }
              catch(e){ results.push({file:su,status:"invalid",reason:e.message||String(e)}); }
            }
            if(!subs.length) results.push({file:url,status:"invalid",reason:"多仓配置没有可导入的地址"});
          }else if(fmt==="libretv"){
            const items=(d.items||[]).filter(x=>x.url).map(x=>({name:x.name||x.url,url:x.url,type:1}));
            if(!items.length) results.push({file:url,status:"invalid",reason:"列表为空"});
            else{
              const r=await api("/api/import-cms",{items,scan:false,origin:"统一地址导入",sourceUrl:url,sourceName:srcName});
              for(const a of (r.added||[])) results.push({file:url,status:"imported",key:a.key,reason:"已新增 CMS 源："+(a.name||"")});
              for(const sk of (r.skipped||[])) results.push({file:url,status:"duplicate",reason:(sk.name||"")+"："+(sk.reason||"已存在")});
            }
          }else if(fmt==="conflux"){
            results.push({file:url,status:"invalid",reason:"Conflux 格式请到「订阅识别」导入"});
          }else{
            const r=await api("/api/import-url",{urls:[url],replaceSameName:$("#impReplace").checked,origin:"统一地址导入",sourceName:srcName});
            results.push(...(r.results||[]));
            if(!(r.results||[]).length) results.push({file:url,status:"invalid",reason:"未识别出可导入内容"});
          }
        }catch(e){ results.push({file:url,status:"invalid",reason:(e&&e.message)||String(e)}); }
      }
      const ok=results.filter(y=>["imported","replaced"].includes(y.status)).length;
      const kinds=Object.keys(counts).map(k=>k+"×"+counts[k]).join(" · ");
      if($("#autoKindMsg")) $("#autoKindMsg").textContent="识别类型："+(kinds||"-")+"；成功 "+ok+" / "+results.length+" 条";
      if(results.length) show(results);
      autoCheck(results);
      toast("统一地址导入完成：成功 "+ok+" 条"+(results.length?("，共 "+results.length+" 条"):""), results.length>0 && ok===0);
    }catch(e){ toast(e.message||String(e), true); }
    finally{ if(btn) btn.disabled=false; }
  }
  $("#impUrlGo").addEventListener("click", autoImportUrls);
  $("#impInbox").addEventListener("click", async () => {
    try{ const r = await api("/api/import-inbox", { origin: "收件箱" }); show(r.results || []); autoCheck(r.results || []); }
    catch(e){ toast(e.message, true); }
  });

  async function autoCheck(results, {resultBox = $("#impResult"), safeErrors = false} = {}){
    if(!results || !results.length) return;
    if(!$("#impAuto") || !$("#impAuto").checked) return;
    const keys = [...new Set(results.filter(x => x.status === "imported" || x.status === "replaced").map(x => x.key).filter(Boolean))];
    if(!keys.length) return;
    try{
      const [h, rt] = await Promise.all([api("/api/health/summary"), api("/api/runtime")]);
      const info = {}; (h.items || []).forEach(x => { info[x.key] = x; });
      const caps = rt.capabilities || {};
      const cmsKeys = keys.filter(k => (info[k] || {}).sourceType === "cms" && caps.cmsDirect);
      const pyKeys = keys.filter(k => { const x = info[k] || {}; return x.sourceType === "py" && x.sourceLocation === "local" && caps.pythonRuntime; });
      const jsKeys = keys.filter(k => (info[k] || {}).sourceType === "js" && caps.nodeRunner);
      let started = 0;
      if(cmsKeys.length){ try{ const r = await api("/api/cms-scan", {keys:cmsKeys}); if(r.started) started += cmsKeys.length; }catch(e){} }
      if(jsKeys.length){ try{ const r = await api("/api/js/scan", {keys:jsKeys, promote:false, demote_bad:false}); if(r.ok) started += jsKeys.length; }catch(e){} }
      if(pyKeys.length){ try{ const r = await api("/api/stage", {action:"check", keys:pyKeys}); if(r.started) started += pyKeys.length; }catch(e){} }
      const other = keys.length - cmsKeys.length - pyKeys.length - jsKeys.length;
      if(started){
        const box = resultBox;
        if(box) box.insertAdjacentHTML("beforeend", '<div class="hint" style="margin-top:8px">已自动开始检测 ' + started + ' 个源：<a href="#/stage">去检测中心看结果</a>' + (other ? ('；另有 ' + other + ' 个客户端源不支持服务端自动检测，可用本机实播/客户端验证') : '') + '</div>');
        toast("已自动开始检测 " + started + " 个源");
      }else if(keys.length){
        toast("本次新增源暂不支持自动检测：" + (other || keys.length) + " 个，可用本机实播/客户端验证", false);
      }
    }catch(e){ toast(safeErrors ? "未能启动自动检测，请稍后到检测中心重试" : "自动检测失败：" + e.message, true); }
  }

  const jsFile = $("#jsFile");
  if(jsFile) jsFile.addEventListener("change", () => { $("#jsFileName").textContent = jsFile.files[0] ? jsFile.files[0].name : ""; });
  const jsGo = $("#jsGo");
  if(jsGo) jsGo.addEventListener("click", async () => {
    const urls = ($("#jsUrls").value || "").split(/\s+/).filter(Boolean);
    const files = [];
    if(jsFile && jsFile.files[0]){
      const f = jsFile.files[0];
      const b64 = await new Promise((res, rej) => {
        const fr = new FileReader();
        fr.onload = () => res(String(fr.result).split(",")[1] || "");
        fr.onerror = rej;
        fr.readAsDataURL(f);
      });
      files.push({ name: f.name, b64 });
    }
    if(!urls.length && !files.length) return toast("填 JS 地址或选择文件", true);
    try{
      const r = await api("/api/import-js", { urls, files, origin: "JS 爬虫源", sourceName:$("#sourceName").value.trim() });
      const added = (r.added || []);
      $("#jsMsg").textContent = "导入完成：" + added.length + " 个 JS 源" + (added.length ? "（" + added.map(x => x.name).slice(0,3).join("、") + "…）" : "");
      toast("已导入 " + added.length + " 个 JS 源");
      refreshSourceMeta();
    }catch(e){ $("#jsMsg").textContent = "失败：" + e.message; }
  });

  const catGo = $("#catGo");
  if(catGo) catGo.addEventListener("click", async () => {
    const cfgUrls = ($("#catUrls").value || "").split(/\s+/).filter(Boolean);
    const nodeUrls = ($("#catNodeUrls").value || "").split(/\s+/).filter(Boolean);
    if(!cfgUrls.length && !nodeUrls.length) return toast("填猫影视配置接口或 node 接口地址", true);
    let results = [];
    let catAdded = 0, nodeAdded = 0;
    try{
      if(cfgUrls.length){
        const r = await api("/api/import-url", { urls: cfgUrls, replaceSameName: $("#impReplace").checked, origin: "猫影视 / G-box /open", sourceName:$("#sourceName").value.trim() });
        results = results.concat(r.results || []);
        catAdded = (r.results || []).filter(x => x.status === "imported" || x.status === "replaced").length;
      }
      if(nodeUrls.length){
        const r = await api("/api/import-js", { urls: nodeUrls, origin: "猫影视 node 接口", sourceName:$("#sourceName").value.trim() });
        const added = r.added || [];
        nodeAdded = added.length;
        const map = {}; added.forEach(a => { map[a.api] = a; });
        (r.items || []).forEach(it => {
          const a = map[it.url];
          results.push({ file: it.file || "", status: a ? "imported" : (it.status || "skipped"),
                         key: a ? a.key : "", reason: a ? ("已登记为 JS 源：" + (a.name || "")) : (it.reason || "") });
        });
      }
      if(results.length) show(results);
      $("#catMsg").textContent = "完成：/open 新增 " + catAdded + " 条，index.js.md5 新增 " + nodeAdded + " 个 JS 源";
      autoCheck(results);
    }catch(e){ $("#catMsg").textContent = "导入失败：" + e.message; }
  });
  function show(results, resultBox = $("#impResult")){
    const count = (st) => results.filter(x => x.status === st).length;
    const ok = count("imported") + count("replaced");
    const dup = count("duplicate");
    const bad = results.length - ok - dup;
    const statusLabel = { imported:"已导入", replaced:"已替换", duplicate:"已存在", skipped:"已跳过", invalid:"失败", local:"已下载", remote:"已登记" };
    const statusClass = (st) => st === "imported" || st === "replaced" ? "ok" : st === "duplicate" || st === "skipped" ? "warn" : "bad";
    resultBox.innerHTML = card("导入结果",
      '<div class="row" style="gap:6px">' + tag("成功 " + ok, "ok") + (dup ? tag("已存在 " + dup, "warn") : "") +
      (bad ? tag("未导入 " + bad, "bad") : "") + tag("共 " + results.length + " 条") + "</div>" +
      '<div class="imp-result-list">' +
        (results.length ? results.map(x => {
          const st = x.status || "?";
          return '<div class="imp-result">' +
            '<div class="imp-result-head">' + tag(statusLabel[st] || st, statusClass(st)) + "</div>" +
            '<div class="imp-result-file mono">' + esc(x.file || "") + "</div>" +
            (x.reason || x.key ? '<div class="imp-result-reason">' + esc(x.reason || x.key) + "</div>" : "") +
            "</div>";
        }).join("") : empty("没有结果")) +
      "</div>" +
      (bad ? '<div class="hint imp-result-tip">有未导入的项目：请查看每项说明。若提示超时、连接失败或 TLS 错误，请确认手机联网，并在系统设置中允许 TVBox-LAN 使用 WLAN/移动数据（如 MIUI 联网控制）；也可换 Wi‑Fi / 网络后重试。</div>' : "") +
      (dup && !ok && !bad ? '<div class="hint imp-result-tip">全部项目都已存在，说明之前已成功导入；无需重复导入，可到「概览」查看源总数。</div>' : "")
    );
    refreshSourceMeta();
  }
}

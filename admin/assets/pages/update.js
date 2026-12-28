/* ============ pages/update.js：版本更新（平台自动匹配 / 线路手动 / 实时下载进度） ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const LS_LINE = "tvbox.updLine";
function isAndroidApk(a){
  return /^TVBox-LAN-.+-android(?:[.]apk|-(?:mobile|tv)-(?:arm64-v8a|armeabi-v7a|x86_64|universal)[.]apk)$/.test(String(a || ""));
}
function ft(ts){
  try{ return ts ? new Date(ts * 1000).toLocaleString() : "-"; }catch(e){ return "-"; }
}
function fmtBytes(n){
  n = Number(n)||0;
  if(n >= 1048576) return (n/1048576).toFixed(2)+" MB";
  if(n >= 1024) return (n/1024).toFixed(1)+" KB";
  return n+" B";
}

export default async function updatePage(root){
  root.innerHTML = '<div id="updateCenter">' +
    card("版本更新",
      '<div class="hint" style="line-height:1.6;margin-bottom:10px">' +
        '按运行端匹配安装包，下载前检测线路。' +
        '安装前请备份重要配置。' +
      '</div>' +
      '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        '<span class="tag" id="updRuntime">当前环境：…</span>' +
        '<span class="hint" id="updRuntimeHint"></span>' +
        '<span style="margin-left:auto"></span>' +
        '<span class="tag" id="updCurrent">当前 …</span>' +
      '</div>' +
      '<div id="updRuntimeBox" style="margin-top:10px"></div>' +
      '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px">' +
        '<span class="hint" id="updInfo"></span>' +
        '<span style="margin-left:auto"></span>' +
        '<select id="updAsset" aria-label="安装包" title="要下载的平台文件" style="max-width:420px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="">载入中…</option></select>' +
        '<button class="btn primary sm" id="updCheck">重新检测</button>' +
      '</div>' +
      '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px">' +
        '<label class="hint" for="updLine">下载线路：</label>' +
        '<select id="updLine" aria-label="下载线路" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);max-width:460px"><option value="auto">自动（推荐线路）</option></select>' +
        '<span class="hint" id="updLineHint">自动使用实测质量最好的可用线路</span>' +
      '</div>' +
      '<div id="updSummary" style="margin-top:12px"><div class="hint">检测中…（最长约十几秒）</div></div>' +
      '<div id="updBackup" class="hint" style="margin-top:8px"></div>' +
      '<div id="updProgress" aria-live="polite" style="margin-top:12px"></div>' +
      '<div id="updSources" style="margin-top:12px"></div>',
      '<span class="hint">检测不会安装更新</span>') + '</div>';

  let S = null, busy = false, dlBusy = false, abortCtl = null;

  const center = $("#updateCenter", root);
  const box = $("#updProgress", center);
  let last = null, activeNative = false, ackTimer, preferred;
  let backups = [], backupInfo = null, backupFor = "", backupBusy = false, backupError = "";
  let nativeQueue = [], nativeIndex = 0, nativeUserCancelled = false;
  function savedLine(){ try{ return preferred || localStorage.getItem(LS_LINE) || "auto"; }catch(e){ return "auto"; } }
  function chosenSource(){
    if(!S) return null;
    const id = $("#updLine").value || savedLine();
    if(id !== "auto"){
      const s = (S.sources || []).find(x => x.id === id);
      if(s) return s;
    }
    return S.best || null;
  }

  function orderedSources(firstId){
    const ok = (S?.sources || []).filter(s => s.ok);
    if(!ok.length) return [];
    let first = firstId ? ok.find(s => s.id === firstId) : (chosenSource() || ok[0]);
    if(!first) first = ok[0];
    return [first, ...ok.filter(s => s.id !== first.id)];
  }
  function renderBackup(){
    const el = $("#updBackup"); if(!el) return;
    const note = S?.hasUpdate ? "下载更新前会自动创建当前配置与源脚本的完整 ZIP 备份（不含密钥），保留最近 3 份。" : "可手动备份当前配置与源脚本（不含密钥），保留最近 3 份。";
    const items = backupInfo ? [backupInfo, ...backups.filter(b => b.name !== backupInfo.name)] : backups;
    let html = '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
      '<span class="hint"><b>更新前自动备份</b>：' + esc(note) + '</span>' +
      '<button class="btn ghost sm" id="updBackupNow" type="button">立即备份</button></div>';
    if(backupBusy) html += '<div class="hint" style="margin-top:4px">正在创建备份…</div>';
    if(backupError) html += '<div class="hint" style="margin-top:4px;color:var(--warn)">备份失败：' + esc(backupError) + '</div>';
    if(items.length){
      html += '<div class="hint" style="margin-top:4px">最近备份：' + items.slice(0,3).map(b =>
        esc(b.name) + ' · ' + fmtBytes(b.size) + ' · <a href="' + esc(b.download || "#") + '">下载备份</a>').join('　') + '</div>';
    }
    el.innerHTML = html;
  }
  async function loadBackups(){
    try{
      const r = await api("/api/update/backups");
      backups = r?.backups || [];
      renderBackup(); syncButtons();
    }catch(e){}
  }
  async function ensureUpdateBackup(){
    if(!S?.hasUpdate) return null;
    const key = S.latest || S.tag || "";
    if(backupInfo && backupFor === key) return backupInfo;
    if(backupBusy) return null;
    backupBusy = true; backupError = "";
    renderBackup(); syncButtons();
    try{
      const r = await api("/api/update/backup", {next: S.latest || ""});
      if(r?.ok && r.name){
        backupInfo = r; backupFor = key; backupError = "";
        backups = [r, ...backups.filter(b => b.name !== r.name)].slice(0,5);
        return r;
      }
      backupError = r?.error || "自动备份失败";
    }catch(e){ backupError = e.message || String(e); }
    finally{ backupBusy = false; renderBackup(); syncButtons(); }
    return null;
  }
  async function manualBackup(){
    if(backupBusy || dlBusy || busy) return;
    backupBusy = true; backupError = "";
    renderBackup(); syncButtons();
    try{
      const r = await api("/api/update/backup", {next: S?.latest || "", force: true});
      if(r?.ok && r.name){
        backupInfo = r; backupFor = S?.latest || "";
        backups = [r, ...backups.filter(b => b.name !== r.name)].slice(0,5);
        toast("已创建备份：" + r.name);
      } else backupError = r?.error || "备份失败";
    }catch(e){ backupError = e.message || String(e); }
    finally{ backupBusy = false; renderBackup(); syncButtons(); }
  }

  function render(){
    if(!S) return;
    const rt = S.runtime || {};
    $("#updRuntime").textContent = "当前环境：" + (rt.label || "未知");
    $("#updRuntimeHint").textContent = "已自动匹配 " + (S.asset || "-");
    $("#updCurrent").textContent = "当前版本 v" + S.current;
    $("#updInfo").textContent = "最新 v" + S.latest + " · 版本信息来源：" + (S.source || "-") + " · 检测于 " + ft(S.checkedAt);

    const sel = $("#updAsset");
    const native = typeof window.TVBoxAndroid?.startUpdate === "function";
    let assets = (S.assets || []);
    if(native){
      const android = assets.filter(isAndroidApk);
      if(android.length){
        const uni = rt.assetUniversal || "";
        // 原生安装只提供：自动匹配的当前 ABI 包、同版本 universal、旧命名兼容包。
        const pick = android.filter(a => a === S.asset || (uni && a.endsWith(uni)) || a.endsWith("-android.apk"));
        assets = pick.length ? pick : android;
      }
    }
    sel.innerHTML = assets.map(a => '<option value="' + esc(a) + '"' + (a === S.asset ? ' selected' : '') + '>' + esc(a) + '</option>').join("");

    const lines = S.sources || [];
    const cur = preferred || savedLine();
    const valid = cur === "auto" || lines.some(s => s.id === cur);
    const lineVal = valid ? cur : "auto";
    let lopt = '<option value="auto">自动（' + (S.best ? "推荐 " + esc(S.best.name) + " · " + esc(S.best.ms) + " ms" : "暂无可用线路") + '）</option>';
    lopt += lines.map(s => '<option value="' + esc(s.id) + '">' + esc(s.name) + (s.ok ? ' · ' + esc(s.ms) + ' ms' : ' · 失败') + '</option>').join("");
    $("#updLine").innerHTML = lopt;
    $("#updLine").value = lineVal;
    $("#updLineHint").textContent = lineVal === "auto" ? "自动使用实测质量最好的可用线路；下载失败会自动换下一条" : "手动指定线路（选择会记住）；下载失败会自动尝试其他可用线路";

    const chosen = chosenSource();
    const apk = rt.kind === "android" && isAndroidApk(S.asset);
    const nativeMissing = rt.kind === "android" && !native;
    let sum = "";
    if(S.hasUpdate){
      sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        tag("发现新版本 v" + S.latest, "warn") +
        '<span class="hint">当前 v' + esc(S.current) + ' → 最新 v' + esc(S.latest) + '</span></div>';
      if(nativeMissing){
        sum += '<div class="hint" style="margin-top:10px;color:var(--warn)">未检测到本机安装器桥接，无法在应用内下载安装。请前往 <a href="' + releases + '" target="_blank" rel="noopener">GitHub 发布页</a> 手动下载 APK 安装。</div>';
      } else if(chosen){
        if(chosen.ok){
          sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px">' +
            '<button class="btn primary" id="updGo" type="button">' + (apk && window.TVBoxAndroid?.startUpdate ? "下载并安装" : "下载安装包") + " v" + esc(S.latest) + '</button>' +
            '<span class="hint">' + (lineVal === "auto" ? "自动选中的最佳线路" : "手动指定线路") + '</span></div>';
        } else {
          sum += '<div class="hint" style="margin-top:10px">手动指定的线路当前不可用，请改选「自动」或其他线路。</div>';
        }
      } else {
        sum += '<div class="hint" style="margin-top:8px">所有线路均探测失败，请检查网络或稍后重新检测。</div>';
      }
    } else {
      sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' + tag("已是最新版本", "ok") + '<span class="hint">当前 v' + esc(S.current) + ' · 最新 v' + esc(S.latest) + '</span></div>';
      if(S.best && !native) sum += '<div class="hint" style="margin-top:8px">当前版本无需更新；也可以选择线路重新下载当前版本（例如手动重装）。</div>';
    }
    if(S.hasUpdate && !chosen?.ok) sum += '<a href="' + releases + '" target="_blank" rel="noopener">前往官方发布页</a>';
    $("#updSummary").innerHTML = sum;

    const rows = nativeMissing ? [] : (native && !S.hasUpdate ? [] : (S.sources || []));
    $("#updSources").innerHTML = rows.length
      ? '<div class="hint" style="margin-bottom:6px">线路质量（Range 前 2KB 实测，按可用/延迟排序；点下载显示实时进度）</div>' +
        '<table class="tbl"><thead><tr><th>更新线路</th><th>探测</th><th>耗时</th><th>下载</th></tr></thead><tbody>' +
        rows.map(s => '<tr>' +
          '<td>' + esc(s.name) + (S.best && S.best.id === s.id ? ' ' + tag("推荐", "ok") : '') + '</td>' +
          '<td>' + (s.ok ? tag("可用", "ok") : tag("失败 " + (s.code || ""), "bad")) + '</td>' +
          '<td>' + esc(s.ms) + ' ms</td>' +
          '<td>' + (s.ok ? '<button class="btn ghost sm" type="button" data-src="' + esc(s.id) + '">下载</button>' : '<span class="hint">' + esc(s.error || "") + '</span>') + '</td>' +
          '</tr>').join("") +
        '</tbody></table>'
      : nativeMissing || (native && !S.hasUpdate) ? "" : empty("没有线路探测结果", "稍后重试");

    renderBackup();
    syncButtons();
    // Docker 容器更新说明：显示容器内 cwd/root/data 与宿主机建议命令
    const dbox = $("#updRuntimeBox");
    if(rt.kind === "docker"){
      const d = rt.dockerUpdate || {};
      dbox.innerHTML = '<div class="card flat" style="border-color:var(--warn-line)">' +
        '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' + tag("Docker 容器更新方式", "warn") + '</div>' +
        '<div class="hint" style="margin-top:8px;line-height:1.6">' +
          '容器内工作目录：<code>' + esc(rt.cwd || d.cwd || "-") + '</code><br>' +
          '数据目录（相对 ROOT）：<code>' + esc(rt.dataRel || "data") + '</code> · 收件箱（相对 ROOT）：<code>' + esc(rt.inboxRel || "data/inbox") + '</code><br>' +
          'ROOT 实际路径：<code>' + esc(rt.root || "-") + '</code> · 程序按 ROOT 自动解析，可用普通用户运行（只要 data 可写）<br>' +
          esc(d.composeHint || "") +
        '</div>' +
        '<div class="hint" style="margin-top:8px">① 在宿主机进入 docker-compose.yml 所在目录；源码挂载部署需先 git pull（镜像部署可跳过）：</div>' +
        '<pre style="margin:6px 0 0;padding:8px 10px;overflow:auto;border-radius:8px;background:var(--surface-2);font-size:12px;white-space:pre-wrap">' +
          esc((d.enterCommands || []).join("\n")) +
        '</pre>' +
        '<div class="hint" style="margin-top:8px">② 三条命令完成更新（docker compose down 默认保留数据卷，不要加 -v）：</div>' +
        '<pre style="margin:6px 0 0;padding:8px 10px;overflow:auto;border-radius:8px;background:var(--surface-2);font-size:12px;white-space:pre-wrap">' +
          esc((d.commands || []).join("\n")) +
        '</pre>' +
        '<div class="hint" style="margin-top:6px">镜像方式：<code>' + esc((d.imageCommands || []).join(" && ")) + '</code></div>' +
        '<div class="hint" style="margin-top:6px">' + esc(d.note || "") + '</div>' +
      '</div>';
    } else {
      dbox.innerHTML = '';
    }
  }

  function syncButtons(){
    center.querySelectorAll("#updCheck,#updGo,#updLine,#updAsset,[data-src],#updRetry,#updInstall,#updBackupNow").forEach(b => {
      b.disabled = busy || dlBusy;
    });
  }

  const releases = "https://github.com/liwei9745/tvbox-lan/releases/latest";
  async function check(force, asset){
    if(!center.isConnected || busy || dlBusy) return;
    busy = true;
    syncButtons();
    const summary = $("#updSummary", center);
    summary.textContent = "正在检查最新版本和可用线路…";
    try{
      const qs = new URLSearchParams();
      if(asset) qs.set("asset", asset);
      if(force) qs.set("force", "1");
      const r = await api("/api/update/check" + (qs.toString() ? "?" + qs : ""));
      if(!center.isConnected) return;
      if(!r?.ok || !r.asset) throw new Error(r?.error || "没有找到适用的安装包");
      if(!dlBusy && last && last.asset !== r.asset){ box.replaceChildren(); last = null; activeNative = false; }
      S = r; render();
      if(typeof window.__setUpdateNotice === "function") window.__setUpdateNotice({hasUpdate: r.hasUpdate, latest: r.latest});
      try{ if(r.hasUpdate) localStorage.setItem("tvbox.updateToast", r.latest || ""); }catch(e){}
    }catch(e){
      if(!center.isConnected) return;
      S = null;
      summary.innerHTML = '<div role="alert">检测失败：' + esc(e.message) + '。请重新检测，或查看 <a href="' + releases + '" target="_blank" rel="noopener">GitHub 发布页</a>。</div>';
      $("#updSources").replaceChildren();
      $("#updInfo").textContent = "未能确认最新版本";
      $("#updAsset").innerHTML = '<option value="">暂无安装包</option>';
    }finally{ busy = false; syncButtons(); }
  }

  function showProgress(asset, source){
    box.innerHTML = '<div class="card flat"><b id="updFile"></b>' +
      '<progress id="updBar" aria-label="更新下载进度" max="100"></progress>' +
      '<div id="updDlText">正在连接下载线路…</div><div class="row">' +
      '<button class="btn ghost" id="updCancel" type="button">取消下载</button>' +
      '<button class="btn ghost" id="updRetry" type="button" hidden>重试下载</button>' +
      '<button class="btn primary" id="updInstall" type="button" hidden>继续安装</button>' +
      '</div></div>';
    $("#updFile", box).textContent = asset + (source ? " · " + source : "");
    box.scrollIntoView({block:"center", behavior:"auto"});
  }

  function paint(status, message, got = 0, total = 0, install = false){
    const bar = $("#updBar", box);
    const pct = total > 0 ? Math.min(100, Math.floor(100 * got / total)) : null;
    if(status === "saved") bar.value = 100;
    else if(pct !== null) bar.value = pct;
    else bar.removeAttribute("value");
    const preparing = status === "preparing";
    const downloading = status === "downloading";
    bar.hidden = !downloading && status !== "saved" && status !== "verifying";
    const size = got > 0 || total > 0 ? fmtBytes(got) + (pct === null ? "" : " / " + fmtBytes(total) + " · " + pct + "%") : "";
    $("#updDlText", box).textContent = [message, size].filter(Boolean).join(" · ");
    $("#updCancel", box).hidden = !downloading;
    $("#updRetry", box).hidden = install || !["error", "cancelled"].includes(status);
    $("#updInstall", box).hidden = !install;
    dlBusy = preparing || downloading || ["verifying", "permission", "installing"].includes(status);
    syncButtons();
  }

  function nativeState(state){
    if(!center.isConnected || !state?.status) return;
    if(state.status === "idle"){
      if(S && !dlBusy && !busy) render();
      return;
    }
    clearTimeout(ackTimer);
    if(!activeNative || !$("#updBar", box) || state.asset !== last?.asset) showProgress(state.asset, state.source);
    activeNative = true;
    if(state.status === "error" && !nativeUserCancelled && nativeQueue.length && nativeIndex < nativeQueue.length - 1){
      const failed = nativeQueue[nativeIndex] || {name: state.source || "当前线路"};
      nativeIndex++;
      const next = nativeQueue[nativeIndex];
      last = { asset:state.asset, id:next.id };
      if($("#updFile", box)) $("#updFile", box).textContent = state.asset + " · " + next.name;
      paint("downloading", "线路 " + (failed.name || failed.id || "当前") + " 失败，已自动切换到 " + next.name + "…");
      sendNative(() => window.TVBoxAndroid.startUpdate(state.asset, next.id));
      return;
    }
    last = { asset:state.asset, id:state.source };
    paint(state.status, state.message || "正在下载…", state.received, state.total, state.canRetryInstall);
  }
  window.onTVBoxUpdate = nativeState;

  function sendNative(command){
    clearTimeout(ackTimer);
    ackTimer = setTimeout(() => {
      if(!center.isConnected) return;
      try{
        const state = JSON.parse(window.TVBoxAndroid.updateStatus());
        if(state.status && state.status !== "idle"){ nativeState(state); return; }
      }catch(e){}
      paint("error", "未收到系统响应，请返回本机更新页重试");
    }, 5000);
    try{ command(); }catch(e){ clearTimeout(ackTimer); paint("error", "调用系统更新失败，请重试"); }
  }

  async function startDownload(sourceId){
    if(dlBusy || busy || !S?.asset) return;
    const first = sourceId ? (S.sources || []).find(x => x.id === sourceId) : chosenSource();
    if(!first?.ok) return toast("请重新检测或选择可用线路", true);
    const asset = S.asset;
    const queue = orderedSources(first.id);
    if(!queue.length) return toast("当前没有可用下载线路", true);
    const bridge = window.TVBoxAndroid;
    const nativeMode = bridge && typeof bridge.startUpdate === "function";
    if(S.runtime?.kind === "android" && !nativeMode && typeof bridge?.openDownload !== "function"){
      return toast("当前应用无法调用本机安装器，请到 GitHub 发布页手动下载 APK", true);
    }
    if(nativeMode && (!isAndroidApk(asset) || S.runtime?.kind !== "android" || !S.hasUpdate)){
      return toast("本机只能安装更高版本的 Android APK，请检查版本和安装包。", true);
    }
    activeNative = false;
    nativeQueue = []; nativeIndex = 0; nativeUserCancelled = false;
    last = { asset, id:first.id };
    showProgress(asset, first.name);
    if(S.hasUpdate){
      paint("preparing", "正在自动备份当前配置与源脚本（不含密钥）…");
      const backup = await ensureUpdateBackup();
      if(!center.isConnected) return;
      if(backup) paint("preparing", "已自动备份，正在准备下载…");
      else if(backupError) paint("preparing", "自动备份失败，继续更新：" + backupError);
    }
    if(nativeMode){
      nativeQueue = queue;
      nativeIndex = 0; nativeUserCancelled = false; activeNative = true;
      const src = queue[0];
      last = { asset, id:src.id };
      if($("#updFile", box)) $("#updFile", box).textContent = asset + " · " + src.name;
      paint("downloading", "正在下载安装包…");
      sendNative(() => bridge.startUpdate(asset, src.id));
      return;
    }
    if(typeof bridge?.openDownload === "function"){
      try{
        const qs = new URLSearchParams({asset, source:first.id});
        bridge.openDownload(new URL("/api/update/download?" + qs, location.origin).href);
        paint("external", "已请求系统浏览器下载，请在浏览器查看进度并打开安装包。");
      }catch(e){ paint("error", "打开浏览器失败，请重试"); }
      return;
    }
    let retryNote = "";
    for(let i = 0; i < queue.length; i++){
      const src = queue[i];
      if(!center.isConnected) return;
      last = { asset, id:src.id };
      if($("#updFile", box)) $("#updFile", box).textContent = asset + " · " + src.name;
      paint("downloading", i === 0 ? "正在连接下载线路…" : (retryNote || ("正在重试线路 " + src.name + "…")));
      retryNote = "";
      const ctl = new AbortController();
      abortCtl = ctl;
      let timeout, timedOut = false;
      function resetTimeout(){
        clearTimeout(timeout);
        timeout = setTimeout(() => { timedOut = true; ctl.abort(); }, 90000);
      }
      try{
        resetTimeout();
        const qs = new URLSearchParams({asset, source:src.id});
        const url = new URL("/api/update/download?" + qs, location.origin).href;
        const res = await fetch(url, {signal:ctl.signal, cache:"no-store"});
        if(res.status !== 200){
          const error = await res.json().catch(() => ({}));
          throw new Error(error.error || "HTTP " + res.status);
        }
        if(!res.body || !res.body.getReader) throw new Error("浏览器不支持流式下载，请使用最新版浏览器");
        if(/text\/|json/i.test(res.headers.get("Content-Type") || "")) throw new Error("线路未返回安装包");
        const total = Number(res.headers.get("X-TVBox-Update-Size") || res.headers.get("Content-Length") || 0);
        const reader = res.body.getReader(), chunks = [];
        let got = 0, lastPaint = -Infinity;
        while(true){
          const step = await reader.read();
          if(ctl.signal.aborted) throw new DOMException("已取消", "AbortError");
          if(step.done) break;
          resetTimeout();
          chunks.push(step.value); got += step.value.byteLength;
          if(total && got > total) throw new Error("下载大小超出预期");
          if(performance.now() - lastPaint >= 100){
            paint("downloading", "正在下载", got, total);
            lastPaint = performance.now();
          }
        }
        if(!got || (total && got !== total)) throw new Error("文件不完整，请更换线路");
        const file = URL.createObjectURL(new Blob(chunks, {type:"application/octet-stream"}));
        const a = document.createElement("a");
        a.href = file; a.download = asset; a.textContent = "再次保存安装包";
        box.firstElementChild.appendChild(a); a.click();
        setTimeout(() => { URL.revokeObjectURL(file); a.remove(); }, 120000);
        const hint = S.runtime?.kind === "docker" ? "请按上方 Docker 指引更新容器" : "请打开下载的文件完成安装或解压";
        paint("saved", "下载完成，已请求保存。" + hint, got, got);
        return;
      }catch(e){
        const cancelled = ctl.signal.aborted && !timedOut;
        ctl.abort();
        abortCtl = null;
        clearTimeout(timeout);
        if(cancelled){ paint("cancelled", "已取消下载"); return; }
        const reason = timedOut ? "连接超时" : (e.message || "下载失败");
        if(i === queue.length - 1){
          paint("error", "下载失败：" + reason + "（已尝试 " + queue.length + " 条线路）");
          return;
        }
        retryNote = "线路 " + src.name + " 失败（" + reason + "），已自动切换下一条";
      }finally{
        clearTimeout(timeout);
        if(abortCtl === ctl) abortCtl = null;
      }
    }
  }

  $("#updCheck").addEventListener("click", () => check(true, S?.asset || ""));
  $("#updAsset").addEventListener("change", e => { if(e.target.value) check(false, e.target.value); });
  $("#updLine").addEventListener("change", e => {
    preferred = e.target.value || "auto";
    try{ localStorage.setItem(LS_LINE, preferred); }catch(e){}
    if(!dlBusy && (!activeNative || !$("#updInstall",box) || $("#updInstall",box).hidden)) box.replaceChildren();
    render();
  });
  center.addEventListener("click", e => {
    const b = e.target.closest("button");
    if(!b || b.disabled) return;
    if(b.id === "updGo" || b.dataset.src) startDownload(b.dataset.src);
    if(b.id === "updBackupNow") manualBackup();
    if(b.id === "updRetry"){
      if(!S || S.asset !== last?.asset) return toast("请重新检测版本后下载", true);
      const line = savedLine();
      startDownload(line !== "auto" ? line : undefined);
    }
    if(b.id === "updCancel"){
      if(activeNative){ nativeUserCancelled = true; sendNative(() => window.TVBoxAndroid.cancelUpdate()); }
      else abortCtl?.abort();
    }
    if(b.id === "updInstall"){
      paint("verifying", "正在重新校验安装包…");
      sendNative(() => window.TVBoxAndroid.retryInstall());
    }
  });
  window.__updCheck = () => check(true, S?.asset || "");
  loadBackups();
  const checking = check(false, "");
  try{ if(window.TVBoxAndroid?.updateStatus) nativeState(JSON.parse(window.TVBoxAndroid.updateStatus())); }catch(e){}
  await checking;
}

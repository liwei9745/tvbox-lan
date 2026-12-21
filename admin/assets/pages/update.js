/* ============ pages/update.js：版本更新（平台自动匹配 / 线路手动 / 实时下载进度） ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const LS_LINE = "tvbox.updLine";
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
  root.innerHTML =
    card("版本更新",
      '<div class="hint" style="line-height:1.6;margin-bottom:10px">' +
        '自动检查 GitHub 最新 Release，并会按当前运行环境（Android / Windows / macOS / Linux / Docker）自动选择对应安装包。' +
        '更新前会对 <b>GitHub 直连</b> 与多个 <b>GitHub 代理线路</b> 做 Range 下载探测（取前 2KB），按可用性和延迟排序；下载时显示实时进度。' +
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
        '<select id="updAsset" title="要下载的平台文件" style="max-width:420px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="">载入中…</option></select>' +
        '<button class="btn primary sm" id="updCheck">重新检测</button>' +
      '</div>' +
      '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px">' +
        '<label class="hint" for="updLine">下载线路：</label>' +
        '<select id="updLine" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);max-width:460px"><option value="auto">自动（推荐线路）</option></select>' +
        '<span class="hint" id="updLineHint">自动使用实测质量最好的可用线路</span>' +
      '</div>' +
      '<div id="updSummary" style="margin-top:12px"><div class="hint">检测中…（最长约十几秒）</div></div>' +
      '<div id="updProgress" style="margin-top:12px"></div>' +
      '<div id="updSources" style="margin-top:12px"></div>',
      '<span class="hint">检测为只读操作，不会改动当前版本</span>');

  let S = null, busy = false, dlBusy = false, abortCtl = null;

  function savedLine(){ try{ return localStorage.getItem(LS_LINE) || "auto"; }catch(e){ return "auto"; } }
  function chosenSource(){
    if(!S) return null;
    const id = savedLine();
    if(id !== "auto"){
      const s = (S.sources || []).find(x => x.id === id);
      if(s) return s;
    }
    return S.best || null;
  }

  function render(){
    if(!S) return;
    const rt = S.runtime || {};
    $("#updRuntime").textContent = "当前环境：" + (rt.label || "未知");
    $("#updRuntimeHint").textContent = "已自动匹配 " + (S.asset || "-");
    $("#updCurrent").textContent = "当前版本 v" + S.current;
    $("#updInfo").textContent = "最新 v" + S.latest + " · 版本信息来源：" + (S.source || "-") + " · 检测于 " + ft(S.checkedAt);

    const sel = $("#updAsset");
    sel.innerHTML = (S.assets || []).map(a => '<option value="' + esc(a) + '"' + (a === S.asset ? ' selected' : '') + '>' + esc(a) + '</option>').join("");

    const lines = S.sources || [];
    const cur = savedLine();
    const valid = cur === "auto" || lines.some(s => s.id === cur);
    const lineVal = valid ? cur : "auto";
    let lopt = '<option value="auto">自动（' + (S.best ? "推荐 " + esc(S.best.name) + " · " + esc(S.best.ms) + " ms" : "暂无可用线路") + '）</option>';
    lopt += lines.map(s => '<option value="' + esc(s.id) + '">' + esc(s.name) + (s.ok ? ' · ' + esc(s.ms) + ' ms' : ' · 失败') + '</option>').join("");
    $("#updLine").innerHTML = lopt;
    $("#updLine").value = lineVal;
    $("#updLineHint").textContent = lineVal === "auto" ? "自动使用实测质量最好的可用线路" : "手动指定线路（选择会记住）";

    const chosen = chosenSource();
    let sum = "";
    if(S.hasUpdate){
      sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        tag("发现新版本 v" + S.latest, "warn") +
        '<span class="hint">当前 v' + esc(S.current) + ' → 最新 v' + esc(S.latest) + '</span></div>';
      if(chosen){
        if(chosen.ok){
          sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px">' +
            '<button class="btn primary" id="updGo" type="button">下载 ' + esc(S.asset) + '（' + esc(chosen.name) + ' · ' + esc(chosen.ms) + ' ms）</button>' +
            '<span class="hint">' + (lineVal === "auto" ? "自动选中的最佳线路" : "手动指定线路") + '</span></div>';
        } else {
          sum += '<div class="hint" style="margin-top:10px">手动指定的线路当前不可用，请改选「自动」或其他线路。</div>';
        }
      } else {
        sum += '<div class="hint" style="margin-top:8px">所有线路均探测失败，请检查网络或稍后重新检测。</div>';
      }
    } else {
      sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' + tag("已是最新版本", "ok") + '<span class="hint">当前 v' + esc(S.current) + ' · 最新 v' + esc(S.latest) + '</span></div>';
      if(S.best) sum += '<div class="hint" style="margin-top:8px">当前版本无需更新；也可以选择线路重新下载当前版本（例如手动重装）。</div>';
    }
    $("#updSummary").innerHTML = sum;

    const rows = S.sources || [];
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
      : empty("没有线路探测结果", "稍后重试");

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

  async function check(force, asset){
    if(busy) return;
    busy = true;
    $("#updSummary").innerHTML = '<div class="hint"><span class="spin"></span> 正在获取最新版本并检测直连 / 代理线路质量…</div>';
    try{
      const qs = [];
      if(asset) qs.push("asset=" + encodeURIComponent(asset));
      if(force) qs.push("force=1");
      const r = await api("/api/update/check" + (qs.length ? "?" + qs.join("&") : ""));
      if(!r || !r.ok) throw new Error((r && r.error) || "检测失败");
      S = r; render();
    }catch(e){
      $("#updSummary").innerHTML = '<div class="hint">检测失败：' + esc(e.message || String(e)) + '</div>';
      if(!S){ $("#updSources").innerHTML = ""; }
    }finally{ busy = false; }
  }

  async function startDownload(sourceId){
    if(dlBusy) return toast("正在下载中，请稍候", true);
    if(!S || !S.asset) return;
    let src = sourceId ? (S.sources || []).find(x => x.id === sourceId) : chosenSource();
    if(!src || !src.ok){ toast("该下载线路不可用，请重新检测", true); return; }
    dlBusy = true;
    abortCtl = new AbortController();
    const url = "/api/update/download?asset=" + encodeURIComponent(S.asset) + "&source=" + encodeURIComponent(src.id);
    const box = $("#updProgress");
    box.innerHTML =
      '<div class="card flat">' +
        '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
          '<b>正在下载 ' + esc(S.asset) + '</b>' +
          '<span class="hint">线路：' + esc(src.name) + '</span>' +
          '<span style="margin-left:auto"></span>' +
          '<button class="btn ghost sm" id="updCancel" type="button">取消</button>' +
        '</div>' +
        '<progress id="updBar" max="100" value="0" style="width:100%;height:10px;margin-top:10px"></progress>' +
        '<div class="hint" id="updDlText" style="margin-top:6px">正在连接…</div>' +
      '</div>';
    const bar = $("#updBar"), txt = $("#updDlText");
    try{
      const res = await fetch(url, { signal: abortCtl.signal });
      if(!res.ok){
        let msg = "HTTP " + res.status;
        try{ const j = await res.json(); msg = j.error || msg; }catch(e){}
        throw new Error(msg);
      }
      if(!res.body) throw new Error("此浏览器不支持流式进度");
      const total = Number(res.headers.get("Content-Length") || 0);
      const reader = res.body.getReader();
      const chunks = [];
      let got = 0, last = 0;
      const t0 = performance.now();
      while(true){
        const step = await reader.read();
        if(step.done) break;
        chunks.push(step.value); got += step.value.length;
        if(total > 0){
          const pct = Math.min(100, Math.floor(got * 100 / total));
          bar.value = pct;
          txt.textContent = "已下载 " + fmtBytes(got) + " / " + fmtBytes(total) + " · " + pct + "%";
        } else {
          txt.textContent = "已下载 " + fmtBytes(got);
        }
      }
      bar.value = 100;
      txt.textContent = "下载完成 · " + fmtBytes(got);
      // Android WebView：blob 下载不可靠，交给宿主用系统浏览器/下载器保存。
      if(window.TVBoxAndroid && typeof window.TVBoxAndroid.openDownload === "function"){
        try{ window.TVBoxAndroid.openDownload(url); }catch(e){}
        box.insertAdjacentHTML("beforeend", '<div class="hint" style="margin-top:6px">已交给系统浏览器保存（会再次进行系统下载）；如果没有弹出，请点 <a href="' + esc(url) + '" target="_blank" rel="noopener">在浏览器下载</a>。</div>');
      } else {
        const blob = new Blob(chunks, { type: "application/octet-stream" });
        const burl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = burl; a.download = S.asset; document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(burl), 60000);
        box.insertAdjacentHTML("beforeend", '<div class="hint" style="margin-top:6px">已触发浏览器保存，请查看下载列表；若没有开始，请点 <a href="' + esc(url) + '" target="_blank" rel="noopener">重试下载</a>。</div>');
        toast("下载完成");
      }
    }catch(e){
      if(e.name === "AbortError"){
        txt.textContent = "已取消下载";
        box.insertAdjacentHTML("beforeend", '<div class="hint" style="margin-top:6px">已取消。可以再次点击下载。</div>');
      } else {
        bar.value = 0;
        txt.textContent = "下载失败：" + (e.message || String(e));
      }
    }finally{ dlBusy = false; abortCtl = null; }
  }

  $("#updCheck").addEventListener("click", () => check(true, S ? S.asset : ""));
  $("#updAsset").addEventListener("change", (e) => { if(e.target.value) check(false, e.target.value); });
  $("#updLine").addEventListener("change", (e) => { try{ localStorage.setItem(LS_LINE, e.target.value || "auto"); }catch(err){} render(); });
  $("#updSummary").addEventListener("click", (e) => { if(e.target.closest("#updGo")) startDownload(null); });
  $("#updSources").addEventListener("click", (e) => { const b=e.target.closest("[data-src]"); if(b) startDownload(b.dataset.src); });
  $("#updProgress").addEventListener("click", (e) => { if(e.target.closest("#updCancel") && abortCtl) abortCtl.abort(); });
  window.__updCheck = () => check(true, S ? S.asset : "");
  await check(false, "");
}

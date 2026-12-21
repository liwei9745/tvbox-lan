/* ============ pages/import.js：导入中心 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

export default async function importPage(root){
  let files = [];
  root.innerHTML =
    '<div class="row" style="gap:6px">' +
      '<span class="tag ok">导入源</span>' +
      '<a class="btn ghost sm" href="#/subscribe">订阅识别</a>' +
      '<a class="btn ghost sm" href="#/web">在线源</a>' +
    '</div>' +
    card("上传导入",
      '<div id="drop" class="drop">' +
        '<div class="drop-ico">⇪</div>' +
        '<div><b>拖文件到这里</b>，或 <label class="link">点击选择<input type="file" id="fileInput" multiple accept=".py,.zip,.json,.m3u,.txt,.js" hidden></label></div>' +
        '<div class="hint">支持 .py / .zip / .json / .m3u / .txt（单文件 ≤ 20MB）</div>' +
        '<div class="hint">手机 / 平板 / TV 可多选；若系统选择器一次只选了一个，再点一次「点击选择」就能继续追加（最多 50 个）。</div>' +
      "</div>" +
      '<div class="row" style="margin-top:10px">' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="impReplace">同名替换</label>' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="impCand">进候选区</label>' +
        '<label class="row hint" style="gap:6px"><input type="checkbox" id="impAuto" checked>导入后自动检测</label>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost" id="impClear">清空</button>' +
        '<button class="btn primary" id="impGo">开始导入</button>' +
      "</div>" +
      '<div id="fileList" class="hint" style="margin-top:8px">还没有选择文件</div>') +
    card("从地址导入",
      '<div class="row" style="gap:8px">' +
        '<input id="impUrl" placeholder="一行一个地址（TVBox JSON / CMS / m3u / py）" style="flex:1;min-width:240px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn primary" id="impUrlGo">导入</button>' +
        '<button class="btn ghost" id="impInbox">从收件箱导入</button></div>' +
      '<div class="hint" id="inboxHint" style="margin-top:8px;line-height:1.6">收件箱是服务器上的一个文件夹（不是邮箱），正在获取当前环境的目录…</div>') +
    card("JS 爬虫源",
      '<div class="hint">支持 CatVod/FongMi JS 爬虫（spider.js）。远程地址直接登记；本地文件会存到 www/js/ 并生成源。</div>' +
      '<div class="field" style="margin-top:10px"><span>JS 地址（一行一个）</span>' +
        '<textarea id="jsUrls" rows="2" placeholder="https://…/spider.js"></textarea></div>' +
      '<div class="row" style="margin-top:8px">' +
        '<label class="btn ghost sm">选择本地 .js<input type="file" id="jsFile" accept=".js" hidden></label>' +
        '<span class="hint" id="jsFileName"></span>' +
        '<button class="btn primary sm" id="jsGo" style="margin-left:auto">导入 JS 源</button></div>' +
      '<div class="hint" id="jsMsg" style="margin-top:8px"></div>') +
    '<div id="impResult"></div>';

  const drop = $("#drop"), input = $("#fileInput");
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
      const p = (rt && (rt.inboxRel || rt.inbox)) || "data/inbox";
      $("#inboxHint").innerHTML = '收件箱是<b>当前服务端上的一个文件夹</b>（不是邮箱）：<code>' + esc(p) + '</code>（相对数据根目录 ROOT，路径随系统自动解析，不依赖绝对目录）。把 .py / .zip / .json / .m3u / .txt 放进去后，点「从收件箱导入」即可；当前环境：' + esc(rt.label || "-") + '。<br>手机 / 平板 / TV 建议直接用上方「点击选择」，支持多选或多次追加。';
    }).catch(() => {
      $("#inboxHint").textContent = "收件箱是当前服务端上的一个文件夹（不是邮箱）；目录显示需要连接服务器。";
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
        replaceSameName: $("#impReplace").checked, candidate: $("#impCand").checked });
      const results = r.results || [];
      show(results);
      autoCheck(results);
      files = []; input.value = ""; pick([]);
    }catch(e){ toast(e.message, true); }
  });
  $("#impUrlGo").addEventListener("click", async () => {
    const urls = ($("#impUrl").value || "").split(/\s+/).filter(Boolean);
    if(!urls.length) return toast("先填地址", true);
    try{
      const r = await api("/api/import-url", { urls, replaceSameName: $("#impReplace").checked });
      show(r.results || []);
      autoCheck(r.results || []);
    }catch(e){ toast(e.message, true); }
  });
  $("#impInbox").addEventListener("click", async () => {
    try{ const r = await api("/api/import-inbox", {}); show(r.results || []); autoCheck(r.results || []); }
    catch(e){ toast(e.message, true); }
  });

  async function autoCheck(results){
    if(!results || !results.length) return;
    if(!$("#impAuto") || !$("#impAuto").checked) return;
    const keys = results.filter(x => x.status === "imported" || x.status === "replaced").map(x => x.key).filter(Boolean);
    if(!keys.length) return;
    try{
      const r = await api("/api/stage", { action:"check", keys });
      toast(r.started ? ("已自动检测本次新增 " + keys.length + " 个，去检测中心查看") : "检测未启动", !r.started);
      const box = $("#impResult");
      if(box && r.started){
        box.insertAdjacentHTML("beforeend",
          '<div class="hint" style="margin-top:8px">检测已在后台开始：<a href="#/stage">去检测中心看结果</a></div>');
      }
    }catch(e){ toast("自动检测失败：" + e.message, true); }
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
      const r = await api("/api/import-js", { urls, files });
      const added = (r.added || []);
      $("#jsMsg").textContent = "导入完成：" + added.length + " 个 JS 源" + (added.length ? "（" + added.map(x => x.name).slice(0,3).join("、") + "…）" : "");
      toast("已导入 " + added.length + " 个 JS 源");
    }catch(e){ $("#jsMsg").textContent = "失败：" + e.message; }
  });

  function show(results){
    const ok = results.filter(x => x.status === "imported" || x.status === "replaced").length;
    $("#impResult").innerHTML = card("导入结果",
      '<div class="row" style="gap:6px">' + tag("成功 " + ok, "ok") + tag("共 " + results.length + " 条") + "</div>" +
      '<div class="scroll" style="overflow:auto;max-height:46vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th>文件/地址</th><th>结果</th><th>说明</th></tr></thead><tbody>' +
        (results.length ? results.map(x =>
          "<tr><td class='mono hint' style='word-break:break-all'>" + esc(x.file || "") + "</td>" +
          "<td>" + tag(x.status || "?", x.status === "imported" ? "ok" : x.status === "replaced" ? "warn" : "bad") + "</td>" +
          "<td class='hint'>" + esc(x.reason || x.key || "") + "</td></tr>").join("")
          : '<tr><td colspan="3">' + empty("没有结果") + "</td></tr>") +
        "</tbody></table></div>");
  }
}

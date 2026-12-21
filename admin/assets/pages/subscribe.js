/* ============ pages/subscribe.js：订阅导入器 ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const FMT = {
  tvbox_json:"TVBox 配置", multi_repo:"多仓", libretv:"LibreTV 源列表",
  conflux:"Conflux 扩展", m3u:"直播 m3u", txt_live:"直播 txt",
  cms_api:"CMS 接口", json_other:"其他 JSON", unknown:"未知"
};
let DETECTED = null;

export default async function subscribePage(root){
  root.innerHTML =
    card("订阅地址",
      '<div class="row" style="gap:8px">' +
        '<input id="subUrl" placeholder="粘贴订阅地址（TVBox JSON / 多仓 / libretv / conflux / m3u）" style="flex:1;min-width:260px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn primary" id="subDetect">识别格式</button>' +
        '<button class="btn primary" id="subTest" title="逐站验证 CMS 接口（jar/JS 源标记需客户端）">检测源可用性</button>' +
        '<button class="btn ghost" id="subBaseline" title="用 libretv-sources 的 39 个已验证源当基准，测检测器准确率">libretv 基线</button>' +
        '<button class="btn ghost" id="subQuick">识别并导入</button>' +
        '<button class="btn primary" id="subCrawl" title="递归爬取多仓/配置/libretv/CMS 行">爬取并导入</button></div>' +
      '<div class="hint" style="margin-top:8px">支持：libretv-sources / tvbox-source（TVBox JSON）/ 多仓 / conflux-subscribe / CMS 接口 / 直播 m3u,txt</div>') +
    '<div id="subResult"></div>' +
    card("Conflux 扩展测试",
      '<div class="hint">在服务器上跑 Conflux 扩展（definePackage），验证扩展能否拉到列表/搜索结果。</div>' +
      '<div class="row" style="gap:8px;margin-top:10px;flex-wrap:wrap">' +
        '<input id="cfUrl" placeholder="扩展 .js 地址" style="flex:1;min-width:260px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<select id="cfType" style="padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="list">list</option><option value="search">search</option><option value="detail">detail</option></select>' +
        '<input id="cfId" placeholder="入口 id（可空）" style="width:150px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn primary" id="cfRun">测试扩展</button></div>' +
      '<div class="row" style="gap:8px;margin-top:8px;flex-wrap:wrap">' +
        '<input id="cfCatalog" value="https://maxbo718.github.io/conflux-subscribe/catalog-mirror.json" placeholder="catalog.json 地址" style="flex:1;min-width:260px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);font-size:12px">' +
        '<button class="btn ghost" id="cfImport">从目录导入扩展</button>' +
        '<button class="btn ghost" id="cfScan">检测扩展源</button>' +
        '<button class="btn ghost" id="cfDeep">深检可用扩展</button>' +
        '<button class="btn primary" id="cfPromote">转正可用扩展</button></div>' +
      '<div id="cfCatalogs" class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap"></div>' +
      '<div id="cfSrcResult" style="margin-top:8px"></div>' +
      '<textarea id="cfInput" rows="2" style="width:100%;margin-top:8px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);font-family:var(--mono,monospace);font-size:12px">{"params":{"category":"home"},"page":1}</textarea>' +
      '<div id="cfResult" style="margin-top:10px"></div>') +
    card("定时爬取任务",
      '<div class="hint">保存订阅地址后，可随「定时任务 → 订阅爬取」按间隔自动增量爬取。</div>' +
      '<div class="row" style="gap:8px;margin-top:10px">' +
        '<input id="cwName" placeholder="任务名（可空）" style="width:150px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<input id="cwUrl" placeholder="订阅地址（TVBox / 多仓 / libretv / config）" style="flex:1;min-width:220px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<select id="cwFilter" style="padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          '<option value="all">全部类型</option><option value="cms">仅 CMS</option>' +
          '<option value="js">仅 JS 爬虫</option><option value="py">仅 py</option>' +
          '<option value="other">仅其他站点</option>' +
        "</select>" +
        '<span class="hint">时段</span>' +
        '<input id="cwWinS" type="time" style="padding:7px 8px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<span class="hint">—</span>' +
        '<input id="cwWinE" type="time" style="padding:7px 8px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn primary sm" id="cwAdd">添加任务</button>' +
        '<button class="btn ghost sm" id="cwRun">立即全部爬取</button></div>' +
      '<div id="cwList" style="margin-top:12px"><div class="hint">读取中…</div></div>' +
      '<div id="cwHist" class="card flat" style="display:none;margin-top:10px;max-height:260px;overflow:auto"></div>') +
    card("已保存的扩展包",
      '<div class="row"><span class="hint">来自 conflux 等扩展订阅</span><span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="extReload">刷新</button></div>' +
      '<div class="scroll" style="overflow:auto;max-height:40vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th>名称</th><th>ID</th><th>版本</th><th>来源</th><th>保存时间</th><th>操作</th></tr></thead><tbody id="extBody"></tbody></table></div>');

  $("#subDetect").addEventListener("click", detect);
  $("#subTest").addEventListener("click", () => runSubTest());
  async function renderBaseline(){
    try{
      const r = await api("/api/sub/baseline");
      if(!r || !r.total) return;
      const rows = (r.items || []).slice().sort((a,b) => (a.ok ? 1 : 0) - (b.ok ? 1 : 0)).slice(0, 60);
      $("#subResult").innerHTML = card("libretv 基线测试",
        '<div class="row" style="gap:8px;flex-wrap:wrap"><span class="tag ok">通过率 ' + (r.rate || 0) + '%</span>' +
        '<span class="tag">接口可用 ' + (r.ok || 0) + " / " + (r.total || 0) + "</span>" +
        '<span class="tag">可播 ' + (r.media_ok || 0) + "</span>" +
        '<span class="hint">基准：libretv-sources（人工验证过 ac=list）</span></div>' +
        '<div class="scroll" style="overflow:auto;max-height:52vh;margin-top:10px"><table class="tbl"><thead><tr><th>源</th><th>接口</th><th>可播</th><th>集数</th><th>说明</th></tr></thead><tbody>' +
        rows.map(x => "<tr><td>" + esc(x.name || "") + "</td><td>" + (x.ok ? tag("OK","ok") : tag("失败","bad")) +
          "</td><td>" + (x.media_ok ? tag("可播","ok") : tag("-","")) + '</td><td class="hint">' + (x.plays || 0) +
          '</td><td class="hint">' + esc(x.error || "") + "</td></tr>").join("") +
        "</tbody></table></div>");
    }catch(e){}
  }

  async function runBaseline(){
    $("#subResult").innerHTML = '<div class="card"><div class="row"><b>libretv 基线测试</b><span class="hint" id="subMsg">导入基准源并逐站检测中（约 1-3 分钟）…</span></div></div>';
    try{
      const r = await api("/api/sub/baseline", {});
      if(!r.ok){ $("#subMsg").textContent = "失败：" + (r.error || "未知错误"); return; }
      await renderBaseline();
      toast("基线完成：通过率 " + (r.rate || 0) + "%");
    }catch(e){
      const m = $("#subMsg"); if(m) m.textContent = "失败：" + e.message;
    }
  }

  $("#subBaseline").addEventListener("click", runBaseline);

  loadLastSub();
  renderBaseline();

  function renderSub(r){
    const c = r.counts || {};
    const rows = (r.results || []).slice().sort((a,b) => (b.engine_ok ? 1 : 0) - (a.engine_ok ? 1 : 0));
    const kindLabel = k => k === "cms" ? "CMS" : k === "jar" ? "jar/JS" : "其他";
    const stTag = x => x.engine_ok ? tag("可检测", "ok") : (x.kind === "cms" ? tag("失败", "bad") : tag("需客户端", "warn"));
    $("#subResult").innerHTML = card("订阅源检测",
      '<div class="row" style="gap:8px;flex-wrap:wrap"><span class="tag ok">可检测 ' + (c.cms_ok || 0) + "</span>" +
      '<span class="tag warn">需客户端 ' + ((c.jar || 0) + (c.other || 0)) + "</span>" +
      '<span class="tag bad">CMS失败 ' + ((c.cms || 0) - (c.cms_ok || 0)) + "</span>" +
      '<span class="hint">共 ' + (c.total || 0) + " · CMS " + (c.cms || 0) + " · 媒体可播 " + (c.media_ok || 0) + "</span></div>" +
      '<div class="scroll" style="overflow:auto;max-height:52vh;margin-top:10px"><table class="tbl"><thead><tr><th>源</th><th>类型</th><th>状态</th><th>集数</th><th>说明</th></tr></thead><tbody>' +
      rows.map(x => "<tr><td>" + esc(x.name || "") + '</td><td class="hint">' + kindLabel(x.kind) + "</td><td>" + stTag(x) +
        '</td><td class="hint">' + (x.plays || 0) + '</td><td class="hint">' + esc(x.error || (x.media_ok ? "媒体响应正常" : "已返回列表")) + "</td></tr>").join("") +
      "</tbody></table></div>");
  }

  async function runSubTest(urlArg){
    const url = String(urlArg || ($("#subUrl").value || "")).trim();
    if(!url){ toast("先粘贴订阅地址", true); return; }
    $("#subUrl").value = url;
    $("#subResult").innerHTML = '<div class="card"><div class="row"><b>订阅源检测</b><span class="hint" id="subMsg">检测中…（CMS 接口逐站验证，jar/JS 源标记需客户端）</span></div></div>';
    try{
      const r = await api("/api/sub/test", { url });
      if(!r.ok){ $("#subMsg").textContent = "失败：" + (r.error || "未知错误"); return; }
      renderSub(r);
      toast("订阅检测完成：CMS 可检测 " + ((r.counts||{}).cms_ok || 0) + " / " + ((r.counts||{}).cms || 0));
    }catch(e){
      const m = $("#subMsg"); if(m) m.textContent = "失败：" + e.message;
    }
  }

  async function loadLastSub(){
    try{
      const r = await api("/api/sub/test");
      if((r.counts || {}).total) renderSub(r);
    }catch(e){}
  }

  $("#subQuick").addEventListener("click", async () => { if(await detect()) doImport(); });
  $("#subCrawl").addEventListener("click", async () => {
    const url = ($("#subUrl").value || "").trim();
    if(!url) return toast("先填订阅地址", true);
    $("#subResult").innerHTML = card("爬取结果", '<div class="hint">爬取中…（多仓/嵌套配置可能需要 30–90 秒）</div>');
    try{
      const r = await api("/api/crawl", { url, depth: 2, max: 40, scan: true });
      const s2 = r.stats || {};
      const errs = (s2.errors || []).slice(0, 5);
      $("#subResult").innerHTML = card("爬取结果",
        '<div class="row" style="gap:6px;flex-wrap:wrap">' +
          tag("访问地址 " + (s2.urls || 0)) + tag("CMS " + (s2.cms || 0), "ok") +
          tag("JS 爬虫 " + (s2.js || 0), "ok") + tag("py " + (s2.py || 0)) +
          tag("其他站点 " + (s2.sites || 0)) + tag("多仓 " + (s2.multi || 0)) +
          tag("扩展 " + (s2.extensions || 0)) + tag("直播 " + (s2.lives || 0)) +
          tag("跳过 " + (s2.skipped || 0)) + "</div>" +
        (s2.scan ? '<div class="hint" style="margin-top:8px">新增 CMS 已开始自动检测：<a href="#/stage">去检测中心</a></div>' : "") +
        (errs.length ? '<div class="hint" style="margin-top:8px;color:var(--warn)">部分失败：<br>' + errs.map(esc).join("<br>") + "</div>" : ""));
      toast("爬取完成：新增 " + (s2.added_keys || 0) + " 个源");
    }catch(e){ $("#subResult").innerHTML = card("爬取结果", empty("爬取失败", e.message)); }
  });
  $("#extReload").addEventListener("click", loadExt);
  $("#cwAdd").addEventListener("click", async () => {
    const url = ($("#cwUrl").value || "").trim();
    if(!url) return toast("先填订阅地址", true);
    try{
      await api("/api/crawls", { action:"add", url, name: ($("#cwName").value || "").trim(),
        filter: $("#cwFilter").value,
        win_start: ($("#cwWinS") || {}).value || "", win_end: ($("#cwWinE") || {}).value || "" });
      toast("已添加爬取任务"); $("#cwUrl").value = ""; $("#cwName").value = ""; loadCrawls();
    }catch(e){ toast(e.message, true); }
  });
  $("#cwRun").addEventListener("click", async () => {
    try{ const r = await api("/api/crawls", { action:"run" }); toast(r.started ? ("开始爬取 " + r.total + " 个任务") : (r.error || "未启动"), !r.started); setTimeout(loadCrawls, 1500); }
    catch(e){ toast(e.message, true); }
  });
  await Promise.all([loadExt(), loadCrawls()]);

  async function detect(){
    const url = ($("#subUrl").value || "").trim();
    if(!url) { toast("先填地址", true); return false; }
    $("#subResult").innerHTML = card("识别结果", '<div class="hint">识别中…（大文件可能十几秒）</div>');
    try{
      const d = await api("/api/subscribe", { url });
      if(!d.ok){ $("#subResult").innerHTML = card("识别结果", empty("识别失败", d.error || "")); return false; }
      DETECTED = d;
      const meta = Object.entries(d.meta || {}).map(([k,v]) => tag(k + " " + v)).join(" ");
      $("#subResult").innerHTML = card("识别结果",
        '<div class="row" style="gap:6px">' + tag(FMT[d.format] || d.format, "ok") + meta +
          '<span style="margin-left:auto"></span>' +
          '<button class="btn primary sm" id="subDo">导入</button></div>' +
        ((d.items || []).length ? '<div class="hint" style="margin-top:10px">前 ' + Math.min(d.items.length, 20) + ' 项：' +
          d.items.slice(0, 20).map(x => esc(x.name || x.id || "")).join(" · ") + "</div>" : ""));
      $("#subDo").addEventListener("click", doImport);
      return true;
    }catch(e){ $("#subResult").innerHTML = card("识别结果", empty("识别失败", e.message)); return false; }
  }

  async function doImport(){
    const d = DETECTED;
    if(!d){ toast("先识别", true); return; }
    const url = ($("#subUrl").value || "").trim();
    try{
      if(d.format === "tvbox_json"){
        const r = await api("/api/import-url", { urls:[url], replaceSameName:false, origin:"订阅识别" });
        toast("导入完成：" + countOk(r) + " 项");
        autoCheck(r.results || []);
      }else if(d.format === "multi_repo"){
        let ok = 0;
        for(const it of (d.items || []).slice(0, 8)){
          try{
            const r = await api("/api/import-url", { urls:[it.name], replaceSameName:false, origin:"订阅识别" });
            ok += countOk(r);
          }catch(e){}
        }
        toast("多仓导入完成：" + ok + " 项");
      }else if(d.format === "libretv"){
        const items = (d.items || []).filter(x => x.url).map(x => ({ name:x.name || x.url, url:x.url, type:1 }));
        const r = await api("/api/import-cms", { items, scan:true, origin:"订阅识别", sourceUrl:url });
        toast("CMS 导入 " + ((r.added || []).length) + " 个" + (r.scan ? "，检测中" : ""));
      }else if(d.format === "conflux"){
        const packages = (d.items || []).map(x => ({ id:x.id, title:x.name, version:x.version, url:x.url, md5:x.md5 }));
        const r = await api("/api/extensions", { action:"save", packages, source:url });
        toast("已保存 " + packages.length + " 个扩展包");
        loadExt();
      }else if(d.format === "m3u" || d.format === "txt_live"){
        const st = await api("/api/state");
        const lives = (st.lives || []).slice();
        lives.push({ name: url.split("/").pop() || "订阅直播", type: d.format === "m3u" ? 1 : 0, url, playerType:1 });
        await api("/api/lives", { lives });
        toast("已添加直播源");
      }else{
        toast("这个格式暂不支持直接导入", true);
      }
    }catch(e){ toast(e.message, true); }
  }

  async function autoCheck(results){
    const keys = (results || []).filter(x => x.status === "imported" || x.status === "replaced").map(x => x.key).filter(Boolean);
    if(!keys.length) return;
    try{
      const r = await api("/api/stage", { action:"check", keys });
      if(r.started){
        toast("已自动检测本次新增 " + keys.length + " 个");
        const box = $("#subResult");
        if(box) box.insertAdjacentHTML("beforeend",
          '<div class="hint" style="margin-top:8px">检测已开始：<a href="#/stage">去检测中心看结果</a></div>');
      }
    }catch(e){}
  }

  function countOk(r){ return (r.results || []).filter(x => x.status === "imported" || x.status === "replaced").length; }

  async function loadCrawls(){
    try{
      const d = await api("/api/crawls");
      const items = d.items || [], job = d.job || {};
      window.__cwItems = items;
      $("#cwList").innerHTML =
        (job.running ? '<div class="hint" style="margin-bottom:8px">爬取中：' + esc(job.current || "") + "（" + (job.done||0) + "/" + (job.total||0) + "）</div>" : "") +
        (items.length ? items.map(x => {
          const st = x.last_stats || {};
          return '<div class="row" data-cwrow="' + esc(x.id) + '" style="justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--line);gap:8px">' +
            '<div style="min-width:0"><b>' + esc(x.name) + '</b><div class="hint mono" style="word-break:break-all">' + esc(x.url) + "</div>" +
            '<div class="hint">上次新增 ' + (st.added_keys || 0) + " · 累计 " + (x.added_total || 0) + " · " +
            (x.last_run ? fmtTime(x.last_run) : "未运行") +
            ((x.last_errors || []).length ? " · 错误 " + (x.last_errors || []).length : "") +
            (x.fails ? " · 连续失败 " + x.fails + " 次" + (x.next_run ? "，下次 " + fmtTime(x.next_run) : "") : "") +
            " · 时段 " + (x.win_start && x.win_end ? (x.win_start + "–" + x.win_end) : "全天") +
            (x.paused_reason ? " · " + x.paused_reason : "") + "</div>" +
            '<div class="row" style="gap:4px;margin-top:4px"><span class="hint">运行时段</span>' +
              '<input type="time" class="wstart" data-cwwin="' + esc(x.id) + '" value="' + esc(x.win_start || "") + '" title="开始（留空=全天）" style="padding:3px 6px;border-radius:6px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);font-size:11.5px">' +
              '<span class="hint">—</span>' +
              '<input type="time" class="wend" data-cwwin="' + esc(x.id) + '" value="' + esc(x.win_end || "") + '" title="结束（留空=全天）" style="padding:3px 6px;border-radius:6px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);font-size:11.5px">' +
            "</div></div>" +
            '<div class="row" style="gap:4px">' +
            '<select class="cwFilterSel" data-cwfilter="' + esc(x.id) + '" style="padding:5px 6px;border-radius:6px;border:1px solid var(--line);background:var(--surface-2);color:var(--text);font-size:11.5px">' +
              ["all","cms","js","py","other"].map(f => '<option value="' + f + '"' + ((x.filter || "all") === f ? " selected" : "") + ">" + ({all:"全部",cms:"CMS",js:"JS",py:"py",other:"其他"})[f] + "</option>").join("") +
            "</select>" +
            '<label class="switch" title="启用"><input type="checkbox" data-cwtoggle="' + esc(x.id) + '"' + (x.enabled ? " checked" : "") + "><i></i></label>" +
            '<button class="btn ghost sm" data-cwrun="' + esc(x.id) + '">爬取</button>' +
            '<button class="btn ghost sm" data-cwhist="' + esc(x.id) + '">记录(' + ((x.history || []).length) + ')</button>' +
            '<button class="btn ghost sm" data-cwclone="' + esc(x.id) + '">克隆</button>' +
            '<button class="btn danger sm" data-cwdel="' + esc(x.id) + '">删除</button></div></div>';
        }).join("") : '<div class="hint">还没有爬取任务</div>');
      $("#cwList").querySelectorAll("[data-cwwin]").forEach(inp => inp.addEventListener("change", async () => {
        const id = inp.dataset.cwwin;
        const row = inp.closest("[data-cwrow]");
        const s2 = row ? row.querySelector('[data-cwwin="' + id + '"].wstart') : null;
        const e2 = row ? row.querySelector('[data-cwwin="' + id + '"].wend') : null;
        if(!s2 || !e2) return;
        if((s2.value && !e2.value) || (!s2.value && e2.value)) return toast("开始和结束时间要一起填（都留空=全天）", true);
        await api("/api/crawls", { action:"set_window", id, win_start: s2.value, win_end: e2.value });
        toast("时段已更新"); loadCrawls();
      }));
      $("#cwList").querySelectorAll("[data-cwfilter]").forEach(sel => sel.addEventListener("change", async () => {
        await api("/api/crawls", { action:"set_filter", id: sel.dataset.cwfilter, filter: sel.value });
        toast("过滤已更新"); loadCrawls();
      }));
      const wantHist = new URLSearchParams((location.hash.split("?")[1] || "")).get("hist");
      if(wantHist){
        const b = $("#cwList").querySelector('[data-cwhist="' + wantHist + '"]');
        if(b) setTimeout(() => b.click(), 200);
      }
      $("#cwList").querySelectorAll("[data-cwhist]").forEach(b => b.addEventListener("click", () => {
        const x = (window.__cwItems || []).find(t => t.id === b.dataset.cwhist);
        if(!x) return;
        const box = $("#cwHist");
        const hist = x.history || [];
        box.innerHTML = hist.length ? hist.map(h =>
          '<div style="padding:8px 0;border-bottom:1px solid var(--line)">' +
            '<div class="hint">' + fmtTime(h.ts) + " · 访问 " + (h.urls || 0) + " · 新增 " + (h.added_keys || 0) +
            (h.gone_keys ? " · 已移除 " + h.gone_keys : "") + "</div>" +
            ((h.gone || []).length ? '<div class="hint" style="margin-top:4px;color:var(--warn)">已移除：' + esc((h.gone || []).map(a => a.name || a.key).join("、")) + "</div>" : "") +
            ((h.added || []).length ? '<div style="margin-top:4px">' + h.added.map(a =>
              '<a class="chip" href="#/library?q=' + encodeURIComponent(a.name || a.key) + '" style="margin:2px 4px 2px 0;font-size:11.5px">' +
              esc(a.name || a.key) + "</a>").join("") + "</div>" : "") +
            ((h.errors || []).length ? '<div class="hint" style="color:var(--warn);margin-top:4px">' + esc((h.errors || [])[0]) + "</div>" : "") +
          "</div>").join("") : '<div class="hint">这个任务还没有运行记录</div>';
        box.style.display = "block";
        box.scrollIntoView({ behavior:"smooth", block:"nearest" });
      }));
      $("#cwList").querySelectorAll("[data-cwtoggle]").forEach(cb => cb.addEventListener("change", async () => {
        await api("/api/crawls", { action:"toggle", id: cb.dataset.cwtoggle, enabled: cb.checked }); loadCrawls();
      }));
      $("#cwList").querySelectorAll("[data-cwrun]").forEach(b => b.addEventListener("click", async () => {
        try{ const r = await api("/api/crawls", { action:"run", ids:[b.dataset.cwrun] }); toast(r.started ? "开始爬取" : (r.error || "未启动"), !r.started); setTimeout(loadCrawls, 1500); }
        catch(e){ toast(e.message, true); }
      }));
      $("#cwList").querySelectorAll("[data-cwclone]").forEach(b => b.addEventListener("click", async () => {
        const src = (window.__cwItems || []).find(t => t.id === b.dataset.cwclone);
        const name = prompt("副本任务名", (src ? src.name : "任务") + " 副本");
        if(name === null) return;
        await api("/api/crawls", { action:"clone", id:b.dataset.cwclone, name });
        toast("已克隆任务"); loadCrawls();
      }));
      $("#cwList").querySelectorAll("[data-cwdel]").forEach(b => b.addEventListener("click", async () => {
        if(!confirm("删除这个爬取任务？")) return;
        await api("/api/crawls", { action:"delete", id: b.dataset.cwdel }); loadCrawls();
      }));
    }catch(e){ $("#cwList").innerHTML = '<div class="hint">读取失败：' + esc(e.message) + "</div>"; }
  }

  async function loadExt(){
    try{
      const d = await api("/api/extensions");
      const items = d.items || [];
      $("#extBody").innerHTML = items.length ? items.map(x =>
        "<tr><td><b>" + esc(x.name) + "</b></td><td class='mono hint'>" + esc(x.id) + "</td>" +
        "<td>" + tag(esc(x.version || "-")) + "</td>" +
        "<td class='mono hint' style='word-break:break-all'>" + esc(x.source || "-") + "</td>" +
        "<td class='mono'>" + fmtTime(x.ts) + "</td>" +
        '<td><button class="btn ghost sm" data-del="' + esc(x.id) + '">删除</button></td></tr>').join("")
        : '<tr><td colspan="6">' + empty("还没有保存扩展包", "粘贴 conflux catalog 地址识别后保存") + "</td></tr>";
      $("#extBody").querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
        await api("/api/extensions", { action:"delete", id:b.dataset.del }); loadExt();
      }));
    }catch(e){}
  }
}

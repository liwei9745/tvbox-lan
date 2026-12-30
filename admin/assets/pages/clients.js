/* ============ pages/clients.js：空壳与 WebHome 首页包 ============ */
import { api, esc, fmtTime, toast, $ , lanOrigin } from "../core.js";
import { card, tag, empty, drawer } from "../ui.js";

let PACK_MODE = "published";
const PACK_HINT = {
  published: "精选：已转正、未判失效（推荐）",
  deep: "深度：多线路/多集扫描通过（更严格，站更少）",
  lab: "全量：库里所有站点（含未验证，可能卡顿）"
};
function packUrl(client){
  const base = lanOrigin() + "/api/cfg/pack?client=" + client;
  return PACK_MODE === "published" ? base : base + "&mode=" + PACK_MODE;
}

async function previewUrl(url){
  const d = drawer({ title: "接口预览", body: '<div class="hint">读取中…</div>' });
  try{
    let fetchUrl = url;
    try{
      const u = new URL(url, location.href);
      if(u.origin === lanOrigin() && u.origin !== location.origin) fetchUrl = u.pathname + u.search;
    }catch(_){}
    const r = await fetch(fetchUrl);
    const text = await r.text();
    let html = "";
    if(/json/i.test(r.headers.get("content-type") || "") || text.trim().startsWith("{")){
      const j = JSON.parse(text);
      const sites = j.sites || [];
      html = '<div class="row" style="gap:6px;margin-bottom:10px">' + tag(sites.length + " 个站点", "ok") +
        tag((j.parses || []).length + " 个解析") + tag((j.lives || []).length + " 个直播") + "</div>" +
        sites.slice(0, 40).map(s =>
          '<div class="row" style="padding:6px 0;border-bottom:1px solid var(--line)">' +
            "<b>" + esc(s.name || s.key) + "</b>" +
            '<span class="hint mono" style="margin-left:auto">' + esc(s.type === 1 ? "CMS" : s.type === 3 ? "py/JS" : ("type " + s.type)) + "</span></div>").join("") +
        (sites.length > 40 ? '<div class="hint" style="margin-top:8px">…仅显示前 40 个</div>' : "");
    }else{
      const lines = text.split("\n").filter(Boolean);
      html = '<div class="hint">文本内容 ' + lines.length + " 行</div>" +
        '<pre class="mono" style="white-space:pre-wrap;font-size:12px;max-height:52vh;overflow:auto">' +
        esc(lines.slice(0, 40).join("\n")) + "</pre>";
    }
    d.body.innerHTML = html;
  }catch(e){ d.body.innerHTML = empty("预览失败", e.message); }
}

export default async function clientsPage(root){
  root.innerHTML =
    card("订阅地址",
      '<div id="lanShare" class="hint" style="margin-bottom:8px"></div>' +
      '<div class="hint" style="line-height:1.8;margin-bottom:6px">· 站点数已按发布策略过滤，未验证/失效源不会出现在正式接口里；<br>· 🌿 绿色只保留非成人源；🔞 全面包含成人源。<br>· 「深度扫描版」比正式版宽，适合网络较好的设备；<br>· 猫影视/CatVod 为 CMS 桥 + py 混合结构，站点数多但包含未验证源。</div>' +
      '<div id="adultMasterBox" style="display:none;border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:10px 0;background:var(--surface-2)">' +
        '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
          '<b>🔞 成人订阅总闸</b>' +
          '<span class="hint" id="adultMasterInfo"></span>' +
          '<label class="row hint" style="margin-left:auto;gap:6px;white-space:nowrap"><span>启用成人链接</span><span class="switch"><input type="checkbox" id="adultMasterChk"><i></i></span></label>' +
        '</div>' +
        '<div class="hint" style="margin-top:4px">总闸控制含成人源的「全面」链接：关闭时全部暂停（即使单链开着也会返回 403）；总闸开启后按单链开关生效。绿色链接始终不受影响。</div>' +
      '</div>' +
      '<div class="tv-list-tools tv-only"><span class="hint" id="tvClientsHint"></span><button class="btn ghost" type="button" id="tvShowAllClients" aria-expanded="false" style="display:none">显示全部客户端</button></div>' +
      '<div id="cliRows"><div class="hint">读取中…</div></div>',
      '<span class="hint">复制到客户端，或预览站点列表</span>') +
    card("客户端兼容矩阵",
      '<div class="row" style="margin-bottom:10px;gap:10px">' +
        '<div class="seg" id="packSeg">' +
          '<button class="seg-btn on" data-pm="published">精选</button>' +
          '<button class="seg-btn" data-pm="deep">深度</button>' +
          '<button class="seg-btn" data-pm="lab">全量</button>' +
        '</div>' +
        '<span class="hint" id="packHint">精选：服务端实测能播（最稳）</span>' +
        '<span style="margin-left:auto"></span><button class="btn ghost sm" id="compatReload">检查</button></div>' +
      '<div id="compatRows"><div class="hint">读取中…</div></div>' +
      '<div class="row" style="margin-top:8px"><span class="hint">多仓地址：</span>' +
        '<span class="mono hint" id="multiUrl"></span>' +
        '<button class="btn ghost sm" id="copyMulti">复制</button></div>',
      '<span class="hint">/api/cfg/check</span>') +
    card("WebHome 首页包",
      '<div class="row" style="gap:8px">' +
        '<input id="bUrl" placeholder="粘贴 index.js.md5 或 index.js 地址" style="flex:1;min-width:220px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn primary" id="bAdd">添加并解析</button>' +
        '<button class="btn ghost" id="bRefreshAll">刷新列表</button>' +
      "</div>" +
      '<div class="row" style="margin-top:8px"><span class="hint">订阅清单：</span>' +
        '<span class="mono hint" id="bListUrl"></span>' +
        '<button class="btn ghost sm" id="bCopyList">复制清单地址</button></div>' +
      '<div id="bList" style="margin-top:12px"><div class="hint">读取中…</div></div>') +
    card("猫源订阅（index.js.md5）",
      '<div id="catpawBox"><div class="hint">读取中…</div></div>' +
      '<div class="hint" style="margin-top:10px">给 ArcaneTV Windows / 猫源客户端用：站源列表 → 添加订阅 → 填订阅地址（index.js.md5）。包内含已发布 CMS 源，页面可直接点播并调用客户端原生播放器。</div>' +
      '<div class="row" style="gap:8px;margin-top:10px;flex-wrap:wrap"><button class="btn ghost sm" id="catpawCopy">复制订阅地址</button><button class="btn ghost sm" id="catpawBuild">重新生成</button></div>',
      '<span class="hint">/api/catpaw/status</span>') +
    card("发布配置自检",
      '<div class="row" style="gap:8px"><span class="hint">检查各客户端发布文件：JSON 可解析、字段完整、本地文件存在、是否混入扩展/jar、是否缺 parses</span>' +
        '<span style="margin-left:auto"></span><button class="btn primary sm" id="valRun">运行自检</button></div>' +
      '<div id="valRows" style="margin-top:10px"><div class="hint">还没运行</div></div>');

  async function runValidate(){
    const box = $("#valRows");
    box.innerHTML = '<div class="hint"><span class="spin"></span> 自检中…</div>';
    try{
      const r = await api("/api/config/validate");
      const files = r.files || [];
      box.innerHTML = '<div class="row" style="gap:6px;margin-bottom:8px"><span class="tag ' + (r.ok ? "ok" : "bad") + '">' + (r.ok ? "全部通过" : "存在问题") + '</span><span class="hint">共 ' + files.length + " 个发布文件</span></div>" +
        '<table class="tbl"><thead><tr><th>客户端</th><th>文件</th><th>站点数</th><th>类型分布</th><th>结果</th><th>说明</th></tr></thead><tbody>' +
        files.map(f => "<tr><td>" + esc(f.label) + '</td><td class="mono hint">' + esc(f.file) + "</td><td>" + (f.sites || 0) +
          '</td><td class="hint">' + esc(Object.entries(f.kinds || {}).map(([k, v]) => k + ":" + v).join(" ")) + "</td><td>" +
          (f.ok ? tag("通过", "ok") : tag("失败", "bad")) + '</td><td class="hint">' + esc([].concat(f.issues || [], f.warnings || []).join("；")) + "</td></tr>").join("") +
        "</tbody></table>";
    }catch(e){ box.innerHTML = '<div class="hint">失败：' + esc(e.message) + "</div>"; }
  }
  const valBtn = $("#valRun"); if(valBtn) valBtn.addEventListener("click", runValidate);
  let CATPAW = null;
  async function loadCatpaw(){
    const box = $("#catpawBox");
    if(!box) return;
    try{
      const r = await api("/api/catpaw/status");
      CATPAW = r;
      const when = r.built_at ? new Date(r.built_at * 1000).toLocaleString() : "-";
      box.innerHTML = '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        '<span class="mono" style="word-break:break-all">' + esc(r.url || "") + "</span>" +
        tag("\u53ef\u7528", "ok") +
        '<span class="hint">' + (r.sources || 0) + " \u4e2a CMS \u6e90 \u00b7 " + Math.round((r.bytes || 0) / 1024) + " KB \u00b7 md5 " + esc((r.md5 || "").slice(0, 8)) + "\u2026</span>" +
        "</div>" +
        '<div class="hint" style="margin-top:6px">\u751f\u6210\u65f6\u95f4\uff1a' + esc(when) + "\uff1b\u5ba2\u6237\u7aef\u6bcf\u6b21\u6253\u5f00\u4f1a\u6821\u9a8c index.js \u7684 md5\u3002</div>" +
        (r.zip ? '<div class="row" style="gap:8px;margin-top:8px;align-items:center"><a class="btn ghost sm" id="catpawZip" href="' + esc(r.zip) + '" target="_blank" rel="noopener">\u4e0b\u8f7d ZIP\uff08\u672c\u5730\u5b89\u88c5\u7528\uff09</a><span class="hint">' + esc(r.zip) + "</span></div>" : "");
    }catch(e){
      box.innerHTML = '<div class="hint" style="color:var(--bad)">\u8bfb\u53d6\u5931\u8d25\uff1a' + esc(e.message) + "</div>";
    }
  }
  const cpCopy = $("#catpawCopy");
  if(cpCopy) cpCopy.addEventListener("click", () => { if(CATPAW && CATPAW.url){ copyText(CATPAW.url); toast("\u5df2\u590d\u5236\u732b\u6e90\u8ba2\u9605\u5730\u5740"); } });
  const cpBuild = $("#catpawBuild");
  if(cpBuild) cpBuild.addEventListener("click", async () => {
    cpBuild.disabled = true; cpBuild.textContent = "\u751f\u6210\u4e2d\u2026";
    try{ const r = await api("/api/catpaw/build", {}); toast("\u5df2\u751f\u6210\uff1a" + (r.sources || 0) + " \u4e2a\u6e90\uff0cmd5 " + (r.md5 || "").slice(0, 8)); await loadCatpaw(); }
    catch(e){ toast(e.message, true); }
    cpBuild.disabled = false; cpBuild.textContent = "\u91cd\u65b0\u751f\u6210";
  });
  await loadCatpaw();
  $("#bListUrl").textContent = lanOrigin() + "/api/bundles/list.json";
  $("#multiUrl").textContent = lanOrigin() + "/api/cfg/pack?client=multi";
  $("#copyMulti").addEventListener("click", () => { copyText(lanOrigin() + "/api/cfg/pack?client=multi"); toast("已复制多仓地址"); });
  $("#compatReload").addEventListener("click", () => loadCompat());
  $("#packSeg").querySelectorAll("[data-pm]").forEach(b => b.addEventListener("click", () => {
    PACK_MODE = b.dataset.pm;
    $("#packSeg").querySelectorAll("[data-pm]").forEach(x => x.classList.toggle("on", x === b));
    $("#packHint").textContent = PACK_HINT[PACK_MODE];
    loadCompat();
  }));
  $("#bCopyList").addEventListener("click", () => { copyText(lanOrigin() + "/api/bundles/list.json"); toast("已复制清单地址"); });
  $("#bRefreshAll").addEventListener("click", () => loadAll());
  $("#bAdd").addEventListener("click", async () => {
    const url = ($("#bUrl").value || "").trim();
    if(!url) return toast("先填地址", true);
    try{
      const r = await api("/api/bundles", { action:"add", url });
      toast("解析完成：" + ((r.item && r.item.urls) || 0) + " 个链接");
      $("#bUrl").value = ""; loadAll();
    }catch(e){ toast(e.message, true); }
  });

  /* TV 精简视图：默认显示前 2 个客户端，可展开全部；非 TV 下控件被 CSS 隐藏。 */
  function syncTvClientsTools(n){
    const rows = $("#cliRows"), btn = $("#tvShowAllClients"), hint = $("#tvClientsHint");
    if(rows) rows.classList.remove("tv-show-all");
    if(!btn) return;
    btn.dataset.count = String(n);
    btn.setAttribute("aria-expanded", "false");
    btn.textContent = "显示全部客户端（" + n + "）";
    btn.style.display = n > 2 ? "" : "none";
    if(hint) hint.textContent = n > 2 ? "TV 精简视图：默认显示前 2 个客户端，共 " + n + " 个" : "";
  }
  const tvAllClients = $("#tvShowAllClients"), tvClientsRows = $("#cliRows");
  if(tvAllClients && tvClientsRows) tvAllClients.addEventListener("click", () => {
    const open = tvClientsRows.classList.toggle("tv-show-all");
    const n = tvAllClients.dataset.count || "";
    tvAllClients.setAttribute("aria-expanded", open ? "true" : "false");
    tvAllClients.textContent = open ? "收起列表" : "显示全部客户端（" + n + "）";
    const hint = $("#tvClientsHint");
    if(hint) hint.textContent = open ? "已显示全部 " + n + " 个客户端" : "TV 精简视图：默认显示前 2 个客户端，共 " + n + " 个";
  });
  loadAll();

  async function loadAll(){
    await Promise.all([loadGuide(), loadBundles(), loadCompat()]);
  }

  async function loadCompat(){
    const box = $("#compatRows");
    try{
      const d = await api("/api/cfg/check");
      const rows = d.clients || [];
      box.innerHTML = rows.map(r => {
        const tone = r.ok ? (r.warnings.length ? "warn" : "ok") : "bad";
        const state = r.ok ? (r.warnings.length ? "可用（有提示）" : "可用") : "有问题";
        const u = packUrl(r.id);
        return '<div class="row" style="padding:9px 0;border-bottom:1px solid var(--line);gap:10px">' +
          '<b style="min-width:150px">' + esc(r.label) + "</b>" +
          '<span class="mono hint" style="flex:1;word-break:break-all">' + esc(u) + "</span>" +
          tag("站 " + (((r.modes || {})[PACK_MODE]) !== undefined ? r.modes[PACK_MODE] : (r.sites || 0))) +
          tag("py " + (r.py || 0)) + tag("CMS " + (r.cms || 0)) + tag("解析 " + (r.parses || 0)) +
          '<span class="tag ' + tone + '">' + state + "</span>" +
          '<button class="btn ghost sm" data-copy="' + esc(u) + '">复制</button>' +
          "</div>" +
          ((r.errors || []).length ? '<div class="hint" style="color:var(--bad)">' + (r.errors || []).map(esc).join("；") + "</div>" : "") +
          ((r.warnings || []).length ? '<div class="hint" style="color:var(--warn)">' + (r.warnings || []).map(esc).join("；") + "</div>" : "");
      }).join("");
      box.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", () => { copyText(b.dataset.copy); toast("已复制"); }));
      const arc = rows.find(x => x.id === "arcane");
      if(arc && arc.modes){
        const m = arc.modes;
        $("#packHint").textContent = PACK_HINT[PACK_MODE] + "（当前 " + (m[PACK_MODE] || 0) + " 站：精选 " + (m.published || 0) + " / 深度 " + (m.deep || 0) + " / 全量 " + (m.lab || 0) + "）";
      }
    }catch(e){ box.innerHTML = empty("检查失败", e.message); }
  }

  async function loadGuide(){
    paintLanShare();
    const box = $("#cliRows");
    try{
      const g = await api("/api/guide");
      const rows = (g.rows || []);
      const adultRows = rows.filter(r => r.adult);
      const masterBox = $("#adultMasterBox"), mchk = $("#adultMasterChk");
      if(masterBox && mchk){
        masterBox.style.display = adultRows.length ? "" : "none";
        mchk.disabled = false;
        mchk.checked = !!g.adult_master_enabled;
        $("#adultMasterInfo").textContent = adultRows.length
          ? ("含成人源 " + adultRows.length + " 条 · " + adultRows.filter(x => x.enabled).length + " 条单链开启 · " + (g.adult_master_enabled ? "总闸已开启" : "总闸已暂停"))
          : "";
        mchk.onchange = async () => {
          const want = mchk.checked;
          if(!want && !confirm("暂停 " + adultRows.length + " 条含成人源的「全面」订阅链接？绿色链接不受影响。")){
            mchk.checked = !want; return;
          }
          mchk.disabled = true;
          try{
            await api("/api/subscription-policy", { action: "adult_master", enabled: want });
            toast(want ? "成人订阅总闸已开启" : "成人订阅总闸已暂停");
            await loadGuide();
          }catch(e){ mchk.checked = !want; mchk.disabled = false; toast(e.message, true); }
        };
      }
      const rowLink = (label, tone, count, url, extra) =>
        '<div class="row" style="gap:8px;padding:4px 0;flex-wrap:wrap;align-items:center">' +
          '<span class="tag ' + tone + '">' + label + '</span>' +
          '<span class="tag">' + count + '</span>' +
          '<a class="mono hint" href="' + esc(url) + '" target="_blank" rel="noopener" style="flex:1;min-width:200px;word-break:break-all">' + esc(url) + '</a>' +
          '<button class="btn ghost sm" type="button" data-copy="' + esc(url) + '">复制</button>' +
          '<button class="btn sm" type="button" data-prev="' + esc(url) + '">预览</button>' +
          (extra || "") + '</div>';
      const renderRow = r => {
        const head = '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;padding-top:10px">' +
          '<b style="min-width:150px">' + esc(r.app) + '</b>' +
          (r.note ? '<span class="hint" style="flex:1">' + esc(r.note) + '</span>' : '<span style="flex:1"></span>') +
          (r.primary ? '<span class="tag ok">推荐</span>' : '') + '</div>';
        if(!r.green_url){
          return '<div style="padding:10px 0;border-bottom:1px solid var(--line)">' + head +
            rowLink("直播", "", (r.sites || 0) + " 条", r.url, '<span class="hint">未分级</span>') + '</div>';
        }
        const gs = Number(r.green_sites != null ? r.green_sites : r.sites || 0);
        const fsN = Number(r.sites || 0);
        const adN = Number(r.adult_sites || 0);
        const unN = Number(r.unknown_sites || 0);
        const masterOff = !g.adult_master_enabled && !!r.adult;
        const state = !r.enabled ? '<span class="tag bad">单链停用</span>' : (masterOff ? '<span class="tag bad">总闸暂停</span>' : '');
        const toggle = '<label class="row hint" style="gap:5px;white-space:nowrap" title="单独启用或停用该全面链接">' +
          '<span>单链</span><span class="switch"><input type="checkbox" data-link-toggle="' + esc(r.id) + '"' + (r.enabled ? ' checked' : '') + '><i></i></span></label>' + state;
        const fullInfo = fsN + " 站" + (adN ? " · 含 " + adN + " 成人" : "") + (unN ? " · 未分级 " + unN : "");
        return '<div style="padding:10px 0;border-bottom:1px solid var(--line)">' + head +
          rowLink("🌿 绿色", "ok", gs + " 站", r.green_url, "") +
          rowLink(r.adult ? "🔞 全面" : "全面", r.adult ? "warn" : "", fullInfo, r.full_url, toggle) +
          '</div>';
      };
      box.innerHTML = rows.length ? rows.map(renderRow).join("") : empty("没有订阅地址");
      syncTvClientsTools(rows.length);
      // TV 主任务：复制第一条订阅地址；加载完成后默认聚焦第一个“复制”（FOCUS-06）。
      const firstCopy = box.querySelector("[data-copy]");
      if(firstCopy) firstCopy.setAttribute("data-tv-autofocus", "");
      box.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", () => {
        copyText(b.dataset.copy); toast("已复制");
      }));
      box.querySelectorAll("[data-prev]").forEach(b => b.addEventListener("click", () => previewUrl(b.dataset.prev)));
      box.querySelectorAll("[data-link-toggle]").forEach(chk => chk.addEventListener("change", async () => {
        const id = chk.dataset.linkToggle, want = chk.checked;
        chk.disabled = true;
        try{
          await api("/api/subscription-policy", { action: "link", id: id, enabled: want });
          toast(want ? "已启用该全面链接" : "已停用该全面链接");
          await loadGuide();
        }catch(e){ chk.checked = !want; chk.disabled = false; toast(e.message, true); }
      }));
    }catch(e){ box.innerHTML = empty("读取失败", e.message); syncTvClientsTools(0); }
  }

  function paintLanShare(){
    const box = $("#lanShare"); if(!box) return;
    let items = [];
    try{ if(window.TVBoxHost && typeof window.TVBoxHost.lanAddresses === "function") items = JSON.parse(window.TVBoxHost.lanAddresses()) || []; }catch(_){ items = []; }
    if(!items.length){ box.innerHTML = ""; return; }
    const seen = new Set(); const rows = [];
    for(const it of items){
      const ifn = String((it && it.iface) || "").toLowerCase();
      if(/^(rmnet|ccmni|tun|ppp|dummy|sit|ip6tnl|wg|tailscale|zt|veth|docker|br-|virbr|utun|awdl|llw)/.test(ifn)) continue;
      const a = String((it && it.address) || ""); if(!a) continue;
      const v6 = it.family === "ipv6" || a.includes(":");
      const u = "http://" + (v6 ? "[" + a + "]" : a) + ":18090/app#/clients";
      if(seen.has(u)) continue; seen.add(u); rows.push({u, v6});
    }
    rows.sort((a, b) => (a.v6 ? 1 : 0) - (b.v6 ? 1 : 0));
    if(!rows.length){ box.innerHTML = ""; return; }
    const rowHtml = r => '<div class="row" style="gap:6px;padding:2px 0"><span class="tag">' + (r.v6 ? "IPv6" : "IPv4") + '</span><a class="mono hint" href="' + esc(r.u) + '" target="_blank" rel="noopener" style="flex:1;word-break:break-all">' + esc(r.u) + '</a><button class="btn ghost sm" type="button" data-lan-copy="' + esc(r.u) + '">复制</button></div>';
    const v4s = rows.filter(r => !r.v6), v6s = rows.filter(r => r.v6);
    const shown6 = v6s.slice(0, 1), more6 = v6s.slice(1);
    box.innerHTML = '<div style="margin-bottom:4px">其他设备在同一局域网可打开下面的地址（打开后本页配置地址会自动用局域网地址）：</div>' +
      v4s.map(rowHtml).join("") + shown6.map(rowHtml).join("") +
      (more6.length ? '<details style="margin:4px 0"><summary class="hint" style="cursor:pointer">更多 IPv6 地址（' + more6.length + ' 个，点击展开）</summary>' + more6.map(rowHtml).join("") + '</details>' : "") +
      '<div style="margin-top:4px">管理台没有登录鉴权，只在可信局域网开放。</div>';
    box.querySelectorAll("[data-lan-copy]").forEach(b => b.addEventListener("click", () => { copyText(b.dataset.lanCopy); toast("已复制局域网地址"); }));
  }

  async function loadBundles(){
    const box = $("#bList");
    try{
      const d = await api("/api/bundles");
      const items = d.items || [];
      if(!items.length){ box.innerHTML = empty("还没有添加首页包", "把 index.js.md5 地址粘到上面"); return; }
      box.innerHTML = items.map(b => {
        const st = b.stats || {};
        const md5 = b.md5_ok === true ? tag("MD5 校验通过", "ok") : b.md5_ok === false ? tag("MD5 不匹配", "bad") : tag("无 MD5");
        const wh = b.webhome ? tag("WebHome 插件首页", "warn") : tag("配置包", "");
        return '<div class="card flat" data-tv-actions style="margin-bottom:10px">' +
          '<div class="row"><b>' + esc(b.name) + "</b>" + md5 + wh +
            '<span class="hint">' + (b.size ? (Math.round(b.size / 1048576 * 10) / 10) + " MB" : "") + " · " + (b.urls || 0) + " 个链接</span>" +
            '<span style="margin-left:auto"></span>' +
            '<button class="btn ghost sm" data-imp="' + esc(b.id) + '">导入包内 CMS</button>' +
            '<button class="btn ghost sm tv-secondary" data-impjs="' + esc(b.id) + '">导入 JS 源</button>' +
            '<button class="btn ghost sm tv-secondary" data-ref="' + esc(b.id) + '">刷新</button>' +
            '<button class="btn ghost sm tv-secondary" data-del="' + esc(b.id) + '">删除</button>' +
            '<button class="btn ghost sm tv-action-more" type="button" data-tv-more aria-expanded="false">更多</button></div>' +
          '<div class="row" style="margin-top:6px">' +
            '<button class="btn ghost sm tv-secondary" data-copy="' + esc(b.url) + '">复制 md5 地址</button>' +
            '<button class="btn ghost sm tv-secondary" data-copy="' + esc(b.js_url) + '">复制 JS 地址</button>' +
            '<span class="hint mono">' + esc((b.md5 || "").slice(0, 20)) + "</span></div>" +
          '<div class="row" style="margin-top:8px;gap:6px">' +
            tag("网盘 " + (st.pan || 0)) + tag("CMS " + (st.cms || 0)) + tag("API " + (st.api || 0)) +
            tag("视频站 " + (st.video || 0)) + tag("JS 源 " + (st.js || 0)) + tag("其他 " + (st.other || 0)) + "</div>" +
          ((b.cms || []).length ? '<div class="hint mono" style="margin-top:8px;word-break:break-all">' +
            esc((b.cms || []).slice(0, 3).join("\n")) + "</div>" : "") +
        "</div>";
      }).join("");
      box.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", () => { copyText(b.dataset.copy); toast("已复制"); }));
      box.querySelectorAll("[data-ref]").forEach(b => b.addEventListener("click", async () => {
        try{ await api("/api/bundles", { action:"refresh", id:b.dataset.ref }); toast("已刷新"); loadBundles(); }
        catch(e){ toast(e.message, true); }
      }));
      box.querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
        if(!confirm("删除这个首页包记录？")) return;
        await api("/api/bundles", { action:"delete", id:b.dataset.del }); toast("已删除"); loadBundles();
      }));
      box.querySelectorAll("[data-impjs]").forEach(b => b.addEventListener("click", async () => {
        try{
          const r = await api("/api/bundles", { action:"import_js", id:b.dataset.impjs });
          toast("已导入 " + ((r.added || []).length) + " 个 JS 源");
          loadBundles();
        }catch(e){ toast(e.message, true); }
      }));
      box.querySelectorAll("[data-imp]").forEach(b => b.addEventListener("click", async () => {
        try{
          const r = await api("/api/bundles", { action:"import_cms", id:b.dataset.imp });
          toast("已导入 " + ((r.added || []).length) + " 个 CMS" + (r.scan ? "，检测中" : ""));
          loadBundles();
        }catch(e){ toast(e.message, true); }
      }));
    }catch(e){ box.innerHTML = empty("读取失败", e.message); }
  }
}

function copyText(text){
  if(navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
  else { const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove(); }
}

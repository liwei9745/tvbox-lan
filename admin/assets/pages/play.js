/* ============ pages/play.js：试播 ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, empty, drawer } from "../ui.js";

function playerBase(){
  return location.protocol + "//" + (location.hostname || "127.0.0.1") + ":18091";
}

export default async function playPage(root){
  if(!root) return;
  root.innerHTML = '<div id="playBox"><div class="hint">读取中…</div></div>' +
    card("说明", '<div class="hint" style="line-height:1.9">' +
      "· 这里做「站点可达性 + 单源接口」诊断；浏览器内完整播放请用旧版试播页（/play）。<br>" +
      "· 诊断会检查 DNS 解析、HTTP 状态码与耗时，能快速判断源站是否已失效。<br>" +
      "· 单源接口可直接粘到任意 TVBox/ArcaneTV 客户端里单测。" +
    "</div>");

  let sites = [];
  try{
    const st = await api("/api/state");
    sites = st.sites || [];
  }catch(e){
    $("#playBox").innerHTML = empty("读取失败", e.message);
    return;
  }
  const eng = await api("/api/engine").catch(() => ({ items:{} }));

  $("#playBox").innerHTML = card("单源诊断",
    '<div class="row" style="gap:8px">' +
      '<select id="pSel" style="flex:1;min-width:240px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        sites.map(s => '<option value="' + esc(s.key) + '">' + esc(s.name) + "（" + esc(s.key) + "）</option>").join("") +
      "</select>" +
      '<button class="btn primary" id="pDiag">诊断站点</button>' +
      '<button class="btn ghost" id="pCfg">复制单源接口</button>' +
      '<a class="btn ghost" id="pLegacy" href="/play">旧版播放器</a>' +
    "</div>" +
    '<div id="pOut" style="margin-top:14px"><div class="hint">选一个源开始诊断。</div></div>');

  $("#pLegacy").addEventListener("click", () => { location.href = "/play"; });
  $("#pCfg").addEventListener("click", () => {
    const k = $("#pSel").value;
    copyText(location.origin + "/api/cfg/one?key=" + k);
    toast("已复制单源接口");
  });
  $("#pSel").addEventListener("change", () => showEngine($("#pSel").value));
  $("#pDiag").addEventListener("click", async () => {
    const k = $("#pSel").value;
    const out = $("#pOut");
    out.innerHTML = '<div class="hint">诊断中…</div>';
    try{
      const r = await fetch(playerBase() + "/api/diag?key=" + encodeURIComponent(k));
      const d = await r.json();
      if(!d.ok){ out.innerHTML = empty("诊断失败", d.error || "未知错误"); return; }
      const ok = !!d.status;
      out.innerHTML = '<div class="row" style="gap:6px">' +
        tag(ok ? "站点可达" : "不可达", ok ? "ok" : "bad") + tag("HTTP " + (d.status || 0)) +
        tag((d.ms || 0) + " ms") + tag(d.name || "") + "</div>" +
        '<div class="field" style="margin-top:10px"><span>域名</span><div class="mono">' + esc(d.host || "-") + "</div></div>" +
        '<div class="field"><span>解析 IP</span><div class="mono">' + esc(d.ip || "-") + "</div></div>" +
        (d.hint ? '<div class="hint" style="margin-top:6px">' + esc(d.hint) + "</div>" : "") +
        engineBlock(k, eng.items || {});
    }catch(e){
      out.innerHTML = empty("诊断失败", "试播服务连不上：" + e.message);
    }
  });

  showEngine(sites[0] && sites[0].key);

  function showEngine(k){
    const out = $("#pOut");
    if(!k || !out) return;
    out.innerHTML = engineBlock(k, eng.items || {});
  }
}

function engineBlock(k, items){
  const e = items[k] || {};
  if(!e || !Object.keys(e).length) return '<div class="hint" style="margin-top:8px">这个源还没有引擎探测记录。</div>';
  return '<div class="card flat" style="margin-top:12px"><h3 class="card-title">最近一次引擎探测</h3>' +
    '<div class="row" style="gap:6px">' +
      tag(e.media_ok ? "可播" : e.engine_ok ? "需客户端" : "失败", e.media_ok ? "ok" : e.engine_ok ? "warn" : "bad") +
      tag(e.pan ? "网盘源" : "直链") + tag(e.media_ct || "媒体类型未知") + "</div>" +
    (e.direct ? '<div class="field" style="margin-top:8px"><span>播放地址</span><div class="mono" style="word-break:break-all">' + esc(e.direct) + "</div></div>" : "") +
    (e.error ? '<div class="hint" style="margin-top:6px;color:var(--warn)">' + esc(e.error) + "</div>" : "") +
    "</div>";
}

function copyText(text){
  if(navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
}

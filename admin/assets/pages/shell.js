/* ============ pages/shell.js：接口地址 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty, drawer } from "../ui.js";

export default async function shellPage(root){
  root.innerHTML =
    card("发布接口", '<div id="shRows"><div class="hint">读取中…</div></div>',
      '<span class="hint">复制到客户端，或预览站点列表</span>') +
    '<div class="card"><h3 class="card-title">说明</h3>' +
      '<div class="hint" style="line-height:1.9">' +
        "· 站点数已按发布策略过滤，未验证/失效源不会出现在正式接口里；<br>" +
        "· 「深度扫描版」比正式版宽，适合网络较好的设备；<br>" +
        "· 猫影视/CatVod 为 CMS 桥 + py 混合结构，站点数多但包含未验证源。" +
      "</div></div>";

  try{
    const g = await api("/api/guide");
    const rows = g.rows || [];
    $("#shRows").innerHTML = rows.length ? rows.map(r =>
      '<div class="row" style="padding:10px 0;border-bottom:1px solid var(--line);gap:10px">' +
        '<b style="min-width:170px">' + esc(r.app) + "</b>" +
        '<a class="mono hint" href="' + esc(r.url) + '" target="_blank" rel="noopener" style="flex:1;word-break:break-all">' + esc(r.url) + "</a>" +
        '<span class="tag">' + (r.sites || 0) + " 站</span>" +
        '<button class="btn ghost sm" data-copy="' + esc(r.url) + '">复制</button>' +
        '<button class="btn sm" data-prev="' + esc(r.url) + '">预览</button>' +
      "</div>").join("") : empty("没有接口");
    $("#shRows").querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", () => { copyText(b.dataset.copy); toast("已复制"); }));
    $("#shRows").querySelectorAll("[data-prev]").forEach(b => b.addEventListener("click", () => preview(b.dataset.prev)));
  }catch(e){
    $("#shRows").innerHTML = empty("读取失败", e.message);
  }
}

async function preview(url){
  const d = drawer({ title: "接口预览", body: '<div class="hint">读取中…</div>' });
  try{
    const r = await fetch(url);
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

function copyText(text){
  if(navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
  else { const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove(); }
}

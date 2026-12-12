/* ============ pages/web.js：在线源 ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const TYPE = {
  tvbox_json:"TVBox 配置", multi_repo:"多仓", cms_api:"苹果CMS", json_other:"JSON",
  m3u:"直播 m3u", txt_live:"直播 txt", py:"Python 源", web_app:"网页应用",
  idj_sub:"iDj 插件订阅", unknown:"未知"
};
let ITEMS = [];

export default async function webPage(root){
  root.innerHTML =
    card("在线源",
      '<div class="row" style="gap:8px">' +
        '<input id="wUrl" placeholder="粘贴一个地址（TVBox JSON / 多仓 / CMS / m3u / py…）" style="flex:1;min-width:260px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn primary" id="wAdd">导入并检查</button>' +
        '<button class="btn ghost" id="wAll">全部检查</button></div>' +
      '<div class="scroll" style="overflow:auto;max-height:58vh;margin-top:12px">' +
        '<table class="tbl"><thead><tr><th>名称 / 地址</th><th>类型</th><th>状态</th><th>HTTP</th><th>大小</th><th>耗时</th><th>站点</th><th>检查时间</th><th>操作</th></tr></thead>' +
        '<tbody id="wBody"></tbody></table></div>');
  await load();
  $("#wAdd").addEventListener("click", add);
  $("#wAll").addEventListener("click", async () => {
    try{ const r = await api("/api/websrc", { action:"all" }); toast("已检查 " + (r.checked || 0) + " 个"); load(); }
    catch(e){ toast(e.message, true); }
  });

  async function load(){
    try{
      const st = await api("/api/state");
      ITEMS = st.webSources || [];
      render();
    }catch(e){ $("#wBody").innerHTML = '<tr><td colspan="9">' + empty("读取失败", e.message) + "</td></tr>"; }
  }
  function statusTag(s){
    return s === "ok" ? tag("正常", "ok") : s === "warn" ? tag("警告", "warn") : s === "dead" ? tag("打不开", "bad") : tag("未知");
  }
  function render(){
    $("#wBody").innerHTML = ITEMS.length ? ITEMS.map(it =>
      "<tr>" +
        "<td><div><b>" + esc(it.name || it.title || "-") + "</b></div>" +
          '<div class="mono hint" style="word-break:break-all">' + esc(it.url) + "</div>" +
          ((it.issues || []).length ? '<div class="hint" style="color:var(--warn)">' + (it.issues || []).map(esc).join("；") + "</div>" : "") + "</td>" +
        "<td>" + tag(TYPE[it.type] || it.type || "-") + "</td>" +
        "<td>" + statusTag(it.status) + (it.error ? '<div class="hint" style="color:var(--bad)">' + esc(it.error) + "</div>" : "") + "</td>" +
        '<td class="mono">' + (it.http || "-") + "</td>" +
        '<td class="mono">' + (it.size ? Math.round(it.size / 1024) + " KB" : "-") + "</td>" +
        '<td class="mono">' + (it.ms ? it.ms + "ms" : "-") + "</td>" +
        '<td class="mono">' + (it.sites || "-") + "</td>" +
        '<td class="mono" style="white-space:nowrap">' + fmtTime(it.checked) + "</td>" +
        '<td><div class="row" style="gap:4px">' +
          '<button class="btn ghost sm" data-chk="' + esc(it.url) + '">检查</button>' +
          ((it.type === "tvbox_json" || it.type === "multi_repo")
            ? '<button class="btn ghost sm" data-imp="' + esc(it.url) + '">导站点</button>' : "") +
          '<button class="btn ghost sm" data-del="' + esc(it.url) + '">删除</button>' +
        "</div></td></tr>").join("")
      : '<tr><td colspan="9">' + empty("还没有在线源", "粘贴一个配置/接口地址导入并检查") + "</td></tr>";

    $("#wBody").querySelectorAll("[data-chk]").forEach(b => b.addEventListener("click", async () => {
      try{ await api("/api/websrc", { action:"check", url: b.dataset.chk }); toast("已检查"); load(); }
      catch(e){ toast(e.message, true); }
    }));
    $("#wBody").querySelectorAll("[data-imp]").forEach(b => b.addEventListener("click", async () => {
      try{
        const r = await api("/api/import-url", { urls:[b.dataset.imp], replaceSameName:false });
        const ok = (r.results || []).filter(x => x.status === "imported" || x.status === "replaced").length;
        toast("导入完成：" + ok + " 项");
        load();
      }catch(e){ toast(e.message, true); }
    }));
    $("#wBody").querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
      if(!confirm("删除这条在线源记录？")) return;
      try{ await api("/api/websrc", { action:"delete", url: b.dataset.del }); toast("已删除"); load(); }
      catch(e){ toast(e.message, true); }
    }));
  }
  async function add(){
    const url = ($("#wUrl").value || "").trim();
    if(!url) return toast("先填地址", true);
    try{
      const r = await api("/api/websrc", { url });
      toast((r.exists ? "已存在，已重新检查：" : "导入完成：") + (TYPE[(r.item || {}).type] || ""));
      $("#wUrl").value = "";
      load();
    }catch(e){ toast(e.message, true); }
  }
}

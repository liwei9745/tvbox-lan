/* ============ pages/dedupe.js：去重处理 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

export default async function dedupePage(root){
  root.innerHTML =
    card("去重",
      '<div class="row" style="flex-wrap:wrap;gap:8px"><span class="hint">检查接口地址相同的重复源（忽略 http/https、www.、末尾 /、查询参数顺序）、内容相同、名称相同</span>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost" id="ddCheck">重新检查</button>' +
        '<button class="btn danger" id="ddApply">清理全部重复</button></div>' +
      '<div id="ddOut" style="margin-top:12px"><div class="hint">读取中…</div></div>');
  await check();
  $("#ddCheck").addEventListener("click", () => check());
  $("#ddApply").addEventListener("click", async () => {
    if(!confirm("合并/清理所有重复源（接口相同会保留一条，其余停用可恢复；内容/名称相同会删除，有备份）？")) return;
    try{
      const r = await api("/api/dedupe", { apply: true });
      const parts = [];
      if(r.apiDisabled) parts.push("停用重复接口 " + r.apiDisabled + " 个");
      if(r.removed) parts.push("删除 " + r.removed + " 条");
      toast("已去重：" + (parts.join("，") || "无变化"));
      await check();
    }catch(e){ toast(e.message, true); }
  });

  async function check(){
    try{
      const d = await api("/api/dedupe", {});
      const content = d.content || [], names = d.name || [], api = d.api || [];
      const drops = content.reduce((n,g) => n + (g.drop || []).length, 0) +
                    names.reduce((n,g) => n + (g.drop || []).length, 0) +
                    api.reduce((n,g) => n + (g.drop || []).length, 0);
      $("#ddOut").innerHTML =
        '<div class="row" style="gap:6px;flex-wrap:wrap">' +
          tag("接口相同 " + api.length + " 组", api.length ? "warn" : "ok") +
          tag("内容重复 " + content.length + " 组", content.length ? "warn" : "ok") +
          tag("名称重复 " + names.length + " 组", names.length ? "warn" : "ok") +
          tag("可处理 " + drops + " 条", drops ? "bad" : "ok") + "</div>" +
        ((api.length || content.length || names.length) ? '<div style="margin-top:12px">' +
          api.map(g => groupHtml("接口相同", g, "停用")).join("") +
          content.map(g => groupHtml("内容相同", g, "删除")).join("") +
          names.map(g => groupHtml("名称相同", g, "删除")).join("") + "</div>"
          : empty("没有发现重复", "源库很干净"));
    }catch(e){ $("#ddOut").innerHTML = empty("检查失败", e.message); }
  }

  function groupHtml(kind, g, act){
    const keep = g.keep || {}, drop = g.drop || [];
    const stTxt = v => ({promoted:"已转正", candidate:"候选", rejected:"已拒绝", plain:"普通"}[v] || v || "普通");
    return '<div class="card flat" style="margin-bottom:10px">' +
      '<div class="row" style="flex-wrap:wrap"><span class="tag warn">' + kind + "</span>" +
        '<b style="margin-left:6px">保留：' + esc(keep.name) + '</b><span class="hint mono">' + esc(keep.key) + "</span>" +
        (keep.stage ? ' <span class="tag">' + esc(stTxt(keep.stage)) + "</span>" : "") +
        '<span style="margin-left:auto"></span><span class="hint">' + act + " " + drop.length + " 条</span></div>" +
      (g.api ? '<div class="hint mono" style="margin-top:6px;word-break:break-all">' + esc(g.api) + "</div>" : "") +
      '<div class="hint" style="margin-top:6px">' +
        drop.map(x => esc(x.name) + "（" + esc(x.key) + (x.stage ? " · " + stTxt(x.stage) : "") + "）").join("、") + "</div></div>";
  }
}

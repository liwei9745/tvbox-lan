/* ============ pages/dedupe.js：去重处理 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

export default async function dedupePage(root){
  root.innerHTML =
    card("去重",
      '<div class="row"><span class="hint">检查内容相同 / 名称相同的重复源；清理时会保留一条，其余删除（有备份）</span>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost" id="ddCheck">重新检查</button>' +
        '<button class="btn danger" id="ddApply">清理全部重复</button></div>' +
      '<div id="ddOut" style="margin-top:12px"><div class="hint">读取中…</div></div>');
  await check();
  $("#ddCheck").addEventListener("click", () => check());
  $("#ddApply").addEventListener("click", async () => {
    if(!confirm("删除所有重复源（每组保留一条）？操作前会自动备份。")) return;
    try{
      loadStartGuard(true);
      const r = await api("/api/dedupe", { apply: true });
      toast("已清理 " + (r.removed || 0) + " 条" + (r.freed ? "，释放 " + Math.round(r.freed/1024) + " KB" : ""));
      await check();
    }catch(e){ toast(e.message, true); }
    finally{ loadStartGuard(false); }
  });
  function loadStartGuard(){}

  async function check(){
    try{
      const d = await api("/api/dedupe", {});
      const content = d.content || [], names = d.name || [];
      const drops = content.reduce((n,g) => n + (g.drop || []).length, 0) +
                    names.reduce((n,g) => n + (g.drop || []).length, 0);
      $("#ddOut").innerHTML =
        '<div class="row" style="gap:6px">' + tag("内容重复 " + content.length + " 组", content.length ? "warn" : "ok") +
          tag("名称重复 " + names.length + " 组", names.length ? "warn" : "ok") +
          tag("可删除 " + drops + " 条", drops ? "bad" : "ok") + "</div>" +
        ((content.length || names.length) ? '<div style="margin-top:12px">' +
          content.map(g => groupHtml("内容相同", g)).join("") +
          names.map(g => groupHtml("名称相同", g)).join("") + "</div>"
          : empty("没有发现重复", "源库很干净"));
    }catch(e){ $("#ddOut").innerHTML = empty("检查失败", e.message); }
  }

  function groupHtml(kind, g){
    const keep = g.keep || {}, drop = g.drop || [];
    return '<div class="card flat" style="margin-bottom:10px">' +
      '<div class="row"><span class="tag warn">' + kind + "</span>" +
        '<b style="margin-left:6px">保留：' + esc(keep.name) + '</b><span class="hint mono">' + esc(keep.key) + "</span>" +
        '<span style="margin-left:auto"></span><span class="hint">删除 ' + drop.length + " 条</span></div>" +
      '<div class="hint" style="margin-top:6px">' +
        drop.map(x => esc(x.name) + "（" + esc(x.key) + "）").join("、") + "</div></div>";
  }
}

/* ============ pages/dedupe.js：去重处理 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const STTXT = v => ({promoted:"已转正", candidate:"候选", rejected:"已拒绝", plain:"普通"}[v] || v || "普通");

export default async function dedupePage(root){
  root.innerHTML =
    card("去重",
      '<div class="row" style="flex-wrap:wrap;gap:8px"><span class="hint">① 接口地址规范化后相同 → 自动合并（停用可恢复）；② 同主机/相近名称 → 人工确认合并；③ 内容/名称相同 → 删除（有备份）</span>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost" id="ddCheck">重新检查</button>' +
        '<button class="btn danger" id="ddApply">清理全部自动重复</button></div>' +
      '<div id="ddOut" style="margin-top:12px"><div class="hint">读取中…</div></div>');
  await check();
  $("#ddCheck").addEventListener("click", () => check());
  $("#ddApply").addEventListener("click", async () => {
    if(!confirm("合并接口重复（停用可恢复）+ 删除内容/名称重复（有备份）？")) return;
    try{
      const r = await api("/api/dedupe", { apply: true });
      const parts = [];
      if(r.apiDisabled) parts.push("停用重复接口 " + r.apiDisabled + " 个");
      if(r.removed) parts.push("删除 " + r.removed + " 条");
      toast("已去重：" + (parts.join("，") || "无变化"));
      await check();
    }catch(e){ toast(e.message, true); }
  });

  async function merge(keep, drops){
    if(!confirm("合并 " + drops.length + " 个到「" + keep + "」？被合并的会停用（可恢复）")) return;
    try{
      const r = await api("/api/dedupe/merge", { keep, drop: drops });
      toast("已合并，停用 " + (r.moved || 0) + " 个");
      await check();
    }catch(e){ toast(e.message, true); }
  }

  async function check(){
    try{
      const d = await api("/api/dedupe", {});
      const content = d.content || [], names = d.name || [], apiG = d.api || [], sim = d.similar || [];
      const drops = content.reduce((n,g) => n + (g.drop || []).length, 0) +
                    names.reduce((n,g) => n + (g.drop || []).length, 0) +
                    apiG.reduce((n,g) => n + (g.drop || []).length, 0);
      $("#ddOut").innerHTML =
        '<div class="row" style="gap:6px;flex-wrap:wrap">' +
          tag("接口相同 " + apiG.length + " 组", apiG.length ? "warn" : "ok") +
          tag("同主机/同名候选 " + sim.length + " 组", sim.length ? "warn" : "ok") +
          tag("内容重复 " + content.length + " 组", content.length ? "warn" : "ok") +
          tag("名称重复 " + names.length + " 组", names.length ? "warn" : "ok") +
          tag("自动可处理 " + drops + " 条", drops ? "bad" : "ok") + "</div>" +
        (apiG.length ? '<div style="margin-top:14px"><b>接口相同（自动）</b>' +
          apiG.map((g, i) => groupHtml("接口相同", Object.assign({ _i: i }, g), "停用", true)).join("") + "</div>" : "") +
        (sim.length ? '<div style="margin-top:14px"><b>同主机 / 同名候选（人工确认）</b>' +
          sim.map((g, i) => simHtml(g, i)).join("") + "</div>" : "") +
        ((content.length || names.length) ? '<div style="margin-top:14px"><b>内容 / 名称相同（删除，有备份）</b>' +
          content.map(g => groupHtml("内容相同", g, "删除", false)).join("") +
          names.map(g => groupHtml("名称相同", g, "删除", false)).join("") + "</div>" : "") +
        (!apiG.length && !sim.length && !content.length && !names.length ? empty("没有发现重复", "源库很干净") : "");
      // 绑定自动组的合并按钮
      $("#ddOut").querySelectorAll("[data-auto-merge]").forEach(b => b.addEventListener("click", () => {
        const g = apiG[+b.dataset.autoMerge];
        merge(g.keep.key, (g.drop || []).map(x => x.key));
      }));
      // 绑定手动组（同主机/同名）的合并按钮
      $("#ddOut").querySelectorAll("[data-man-merge]").forEach(b => b.addEventListener("click", () => {
        const g = sim[+b.dataset.manMerge];
        const keep = g.items[0];
        const drops = g.items.slice(1).map(x => x.key);
        if(!drops.length) return;
        const sel = b.closest(".sim-card").querySelector("select");
        if(sel && sel.value){
          const k = sel.value;
          const rest = g.items.map(x => x.key).filter(x => x !== k);
          return merge(k, rest);
        }
        merge(keep.key, drops);
      }));
    }catch(e){ $("#ddOut").innerHTML = empty("检查失败", e.message); }
  }

  function groupHtml(kind, g, act, withBtn){
    const keep = g.keep || {}, drop = g.drop || [];
    return '<div class="card flat" style="margin-bottom:10px">' +
      '<div class="row" style="flex-wrap:wrap"><span class="tag warn">' + kind + "</span>" +
        '<b style="margin-left:6px">保留：' + esc(keep.name) + '</b><span class="hint mono">' + esc(keep.key) + "</span>" +
        (keep.stage ? ' <span class="tag">' + esc(STTXT(keep.stage)) + "</span>" : "") +
        '<span style="margin-left:auto"></span><span class="hint">' + act + " " + drop.length + " 条</span>" +
        (withBtn ? ' <button class="btn ghost sm" data-auto-merge="' + g._i + '">仅合并这组</button>' : "") + "</div>" +
      (g.api ? '<div class="hint mono" style="margin-top:6px;word-break:break-all">' + esc(g.api) + "</div>" : "") +
      '<div class="hint" style="margin-top:6px">' +
        drop.map(x => esc(x.name) + "（" + esc(x.key) + (x.stage ? " · " + STTXT(x.stage) : "") + "）").join("、") + "</div></div>";
  }

  function simHtml(g, i){
    const items = g.items || [];
    if(!items.length) return "";
    return '<div class="card flat sim-card" style="margin-bottom:10px">' +
      '<div class="row" style="flex-wrap:wrap"><span class="tag">' + (g.kind === "host" ? "同主机" : "同名") + "</span>" +
        '<span class="hint mono" style="margin-left:6px;word-break:break-all">' + esc(g.kind === "host" ? g.host : g.name) + "</span>" +
        '<span style="margin-left:auto"></span>' +
        '<select class="sim-keep" data-sim="' + i + '" style="padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          items.map(x => '<option value="' + esc(x.key) + '">保留：' + esc(x.name) + "（" + esc(STTXT(x.stage)) + "）</option>").join("") +
        "</select>" +
        '<button class="btn ghost sm" data-man-merge="' + i + '">合并其余</button></div>' +
      '<div class="hint" style="margin-top:6px">' +
        items.map(x => esc(x.name) + ' <span class="mono">' + esc(x.key) + "</span> · " + esc((x.api || "").slice(0, 70))).join("<br>") + "</div></div>";
  }
}

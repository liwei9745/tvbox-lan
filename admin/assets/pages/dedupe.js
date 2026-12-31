/* ============ pages/dedupe.js：去重处理 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const STTXT = v => ({promoted:"已转正", candidate:"候选", rejected:"已拒绝", plain:"普通"}[v] || v || "普通");

export default async function dedupePage(root, tvReady){
  const isTv = () => document.documentElement.classList.contains("tv-mode");
  const DD_PAGE = 3;
  let ddPage = 0;
  root.innerHTML =
    card("去重",
      '<div class="row" style="flex-wrap:wrap;gap:8px"><span class="hint">① 接口地址规范化后相同 → 自动合并（停用可恢复）；② 同主机/相近名称 → 人工确认合并；③ 内容/名称相同 → 删除（有备份）</span>' +
        '<span style="margin-left:auto"></span>' +
        '<button class="btn ghost" id="ddCheck">重新检查</button>' +
        '<button class="btn danger" id="ddApply">清理全部自动重复</button></div>' +
      '<div id="ddOut" style="margin-top:12px"><div class="hint">读取中…</div></div>');
  const out = $("#ddOut"), refresh = $("#ddCheck"), apply = $("#ddApply");
  let busy = false;
  async function update(button, message, action){
    if(busy || !out.isConnected) return;
    busy = true;
    const label = button.textContent;
    button.textContent = message;
    button.setAttribute("aria-busy", "true");
    button.setAttribute("aria-disabled", "true");
    try{
      if(action) await action();
      if(out.isConnected) await check();
    }catch(_){ if(out.isConnected) toast("操作失败，请重新检查后再试。", true); }
    finally{
      button.textContent = label;
      button.removeAttribute("aria-busy");
      button.removeAttribute("aria-disabled");
      busy = false;
    }
  }
  refresh.addEventListener("click", () => update(refresh, "检查中…"));
  apply.addEventListener("click", () => {
    if(busy || !confirm("合并接口重复（停用可恢复）+ 删除内容/名称重复（有备份）？")) return;
    update(apply, "清理中…", async () => {
      const r = await api("/api/dedupe", { apply:true });
      const parts = [];
      if(r.apiDisabled) parts.push("停用重复接口 " + r.apiDisabled + " 个");
      if(r.removed) parts.push("删除 " + r.removed + " 条");
      if(out.isConnected) toast("已去重：" + (parts.join("，") || "无变化"));
    });
  });

  function merge(button, keep, drops){
    if(busy || !confirm("合并 " + drops.length + " 个到「" + keep + "」？被合并的会停用（可恢复）")) return;
    update(button, "合并中…", async () => {
      const r = await api("/api/dedupe/merge", { keep, drop:drops });
      if(out.isConnected) toast("已合并，停用 " + (r.moved || 0) + " 个");
    });
  }

  function pageFor(action, page, pages){
    const last = pages - 1;
    if(action === "first") return 0;
    if(action === "last") return last;
    return Math.max(0, Math.min(last, page + Number(action)));
  }
  function applyDdPage(){
    const pager = $("#ddPager");
    if(!pager) return;
    const groups = Array.from(document.querySelectorAll("#ddOut .dd-group"));
    const pages = Math.max(1, Math.ceil(groups.length / DD_PAGE));
    ddPage = Math.min(ddPage, pages - 1);
    groups.forEach((g, i) => g.classList.toggle("dd-page-current", Math.floor(i / DD_PAGE) === ddPage));
    pager.hidden = pages <= 1;
    const range = $("#ddRange");
    if(pages <= 1){ if(range) range.textContent = ""; return; }
    if(range){
      const start = ddPage * DD_PAGE + 1, end = Math.min(groups.length, (ddPage + 1) * DD_PAGE);
      range.textContent = "第 " + (ddPage + 1) + " / " + pages + " 页 · " + start + "–" + end + " / " + groups.length + " 组";
    }
    pager.querySelectorAll("[data-page]").forEach(b => b.setAttribute("aria-disabled", String(pageFor(b.dataset.page, ddPage, pages) === ddPage)));
  }

  async function check(){
    try{
      const d = await api("/api/dedupe", {});
      if(!out.isConnected) return;
      const focused = out.contains(document.activeElement) ? document.activeElement : null;
      const index = Array.from(out.querySelectorAll(".dd-group")).indexOf(focused?.closest(".dd-group"));
      const choices = new Set(Array.from(out.querySelectorAll("select"), sel => sel.value));
      const content = d.content || [], names = d.name || [], apiG = d.api || [], sim = d.similar || [];
      const drops = content.reduce((n,g) => n + (g.drop || []).length, 0) +
                    names.reduce((n,g) => n + (g.drop || []).length, 0) +
                    apiG.reduce((n,g) => n + (g.drop || []).length, 0);
      const topTags =
        '<div class="row" style="gap:6px;flex-wrap:wrap">' +
          tag("接口相同 " + apiG.length + " 组", apiG.length ? "warn" : "ok") +
          tag("同主机/同名候选 " + sim.length + " 组", sim.length ? "warn" : "ok") +
          tag("内容重复 " + content.length + " 组", content.length ? "warn" : "ok") +
          tag("名称重复 " + names.length + " 组", names.length ? "warn" : "ok") +
          tag("自动可处理 " + drops + " 条", drops ? "bad" : "ok") + "</div>";
      const infoHtml = (content.length || names.length) ? '<div style="margin-top:14px"><b>内容 / 名称相同（删除，有备份）</b>' +
        content.map(g => groupHtml("内容相同", g, "删除", false)).join("") +
        names.map(g => groupHtml("名称相同", g, "删除", false)).join("") + "</div>" : "";
      let html;
      if(isTv()){
        const pending = [
          ...apiG.map((g, i) => ({ type:"api", g, i })),
          ...sim.map((g, i) => ({ type:"sim", g, i }))
        ];
        const groups = pending.map((p, idx) => '<div class="dd-group' + (Math.floor(idx / DD_PAGE) === ddPage ? ' dd-page-current' : '') + '">' +
          (p.type === "api" ? groupHtml("接口相同", Object.assign({ _i: p.i }, p.g), "停用", true) : simHtml(p.g, p.i)) + '</div>').join("");
        const pager = '<div id="ddPager" class="tv-only bk-pager" role="group" aria-label="待处理组翻页" ' + (pending.length > DD_PAGE ? '' : 'hidden') + '>' +
          '<span id="ddRange" role="status"></span>' +
          '<button class="btn ghost sm" type="button" data-page="first" data-tv-up="#ddCheck" data-tv-down="#ddOut .dd-group.dd-page-current button, #ddOut .dd-group.dd-page-current select">首页</button>' +
          '<button class="btn ghost sm" type="button" data-page="-1" data-tv-up="#ddCheck" data-tv-down="#ddOut .dd-group.dd-page-current button, #ddOut .dd-group.dd-page-current select">上一页</button>' +
          '<button class="btn ghost sm" type="button" data-page="1" data-tv-up="#ddCheck" data-tv-down="#ddOut .dd-group.dd-page-current button, #ddOut .dd-group.dd-page-current select">下一页</button>' +
          '<button class="btn ghost sm" type="button" data-page="last" data-tv-up="#ddCheck" data-tv-down="#ddOut .dd-group.dd-page-current button, #ddOut .dd-group.dd-page-current select">末页</button>' +
          '</div>';
        html = topTags +
          (pending.length ? '<div style="margin-top:14px"><b>待处理组（接口相同 / 同主机或同名）</b>' + pager + groups + '</div>' : '') +
          infoHtml +
          (!pending.length && !content.length && !names.length ? empty("没有发现重复", "源库很干净") : "");
      }else{
        html = topTags +
          (apiG.length ? '<div style="margin-top:14px"><b>接口相同（自动）</b>' +
            apiG.map((g, i) => groupHtml("接口相同", Object.assign({ _i: i }, g), "停用", true)).join("") + "</div>" : "") +
          (sim.length ? '<div style="margin-top:14px"><b>同主机 / 同名候选（人工确认）</b>' +
            sim.map((g, i) => simHtml(g, i)).join("") + "</div>" : "") +
          infoHtml +
          (!apiG.length && !sim.length && !content.length && !names.length ? empty("没有发现重复", "源库很干净") : "");
      }
      out.innerHTML = html;
      out.querySelectorAll("select").forEach(sel => {
        const saved = Array.from(sel.options).find(opt => choices.has(opt.value));
        if(saved) sel.value = saved.value;
      });
      // 绑定自动组的合并按钮
      $("#ddOut").querySelectorAll("[data-auto-merge]").forEach(b => b.addEventListener("click", () => {
        const g = apiG[+b.dataset.autoMerge];
        merge(b, g.keep.key, (g.drop || []).map(x => x.key));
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
          return merge(b, k, rest);
        }
        merge(b, keep.key, drops);
      }));
      const ddPager = $("#ddPager");
      if(ddPager) ddPager.addEventListener("click", e => {
        const b = e.target.closest("[data-page]");
        if(!b || ddPager.hidden) return;
        const pages = Math.max(1, Math.ceil(document.querySelectorAll("#ddOut .dd-group").length / DD_PAGE));
        const next = pageFor(b.dataset.page, ddPage, pages);
        if(next === ddPage) return;
        ddPage = next;
        applyDdPage();
      });
      applyDdPage();
      if(focused){
        const groups = out.querySelectorAll(".dd-group");
        const neighbor = groups[Math.min(index, groups.length - 1)];
        const pagerButton = ddPager && !ddPager.hidden && focused.dataset.page &&
          Array.from(ddPager.querySelectorAll("[data-page]")).find(b => b.dataset.page === focused.dataset.page);
        const next = pagerButton || neighbor?.querySelector("select,button") || refresh;
        next.focus({preventScroll:true});
        next.scrollIntoView({block:"center"});
      }
    }catch(_){
      if(!out.isConnected) return;
      const restore = out.contains(document.activeElement);
      out.innerHTML = empty("检查失败", "请重新检查");
      if(restore) refresh.focus();
    }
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
        '<select class="sim-keep" id="ddSelect' + i + '" data-tv-right="#ddMerge' + i + '" data-sim="' + i + '" style="padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          items.map(x => '<option value="' + esc(x.key) + '">保留：' + esc(x.name) + "（" + esc(STTXT(x.stage)) + "）</option>").join("") +
        "</select>" +
        '<button class="btn ghost sm" id="ddMerge' + i + '" data-tv-left="#ddSelect' + i + '" data-man-merge="' + i + '">合并其余</button></div>' +
      '<div class="hint" style="margin-top:6px">' +
        items.map(x => esc(x.name) + ' <span class="mono">' + esc(x.key) + "</span> · " + esc((x.api || "").slice(0, 70))).join("<br>") + "</div></div>";
  }
  await update(refresh, "检查中…");
  if(!isTv()) tvReady?.then(() => { if(isTv()) update(refresh, "检查中…"); });
}

/* ============ host.js：页面合并宿主（Tab） ============ */
import { esc, $ } from "../core.js";

export function makeHost({ tabs, defaultTab }){
  return async function hostPage(root, forcedTab){
    const raw = (location.hash || "").replace(/^#\/?/, "");
    const baseRoute = raw.split("?")[0] || "dashboard";
    const q = new URLSearchParams(raw.split("?")[1] || "");
    let tab = forcedTab || q.get("tab") || defaultTab;
    if(!tabs.some(t => t.id === tab)) tab = defaultTab;

    root.innerHTML =
      '<div class="subtabs" role="tablist" aria-label="视图切换">' +
        tabs.map(t => '<button class="subtab' + (t.id === tab ? " on" : "") + '" role="tab"' +
          ' aria-selected="' + (t.id === tab ? "true" : "false") + '" data-tab="' + t.id + '">' + esc(t.label) + "</button>").join("") +
      "</div>" +
      '<div id="hostBody"></div>';

    root.querySelectorAll(".subtab").forEach(b => b.addEventListener("click", async () => {
      tab = b.dataset.tab;
      const p = new URLSearchParams(location.hash.split("?")[1] || "");
      p.set("tab", tab);
      history.replaceState({}, "", "#/" + baseRoute + "?" + p.toString());
      markTabs();
      await renderBody();
    }));

    function markTabs(){
      root.querySelectorAll(".subtab").forEach(x => {
        const on = x.dataset.tab === tab;
        x.classList.toggle("on", on);
        x.setAttribute("aria-selected", on ? "true" : "false");
      });
    }

    async function renderBody(){
      const body = $("#hostBody");
      if(!body) return;
      const t = tabs.find(x => x.id === tab);
      body.innerHTML = '<div class="hint" style="padding:20px">加载中…</div>';
      try{
        const mod = await t.load();
        body.innerHTML = "";
        await mod.default(body);
      }catch(e){
        body.innerHTML = '<div class="hint" style="padding:20px">加载失败：' + esc(e.message || e) + "</div>";
      }
    }

    await renderBody();
  };
}

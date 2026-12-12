/* ============ pages/settings.js：设置（卡片化） ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty, drawer } from "../ui.js";

export default async function settingsPage(root){
  root.innerHTML = '<div class="settings-grid">' +
    '<div id="cardNet"></div><div id="cardScan"></div><div id="cardPublish"></div><div id="cardMaint"></div>' +
  "</div>";
  await load();

  async function load(){
    let st = {}, state = {};
    try{ st = await api("/api/settings"); }catch(e){ toast(e.message, true); }
    try{ state = await api("/api/state"); }catch(e){}

    const net = st.net || {}, scan = st.scan || {}, maint = st.maintenance || {};

    $("#cardNet").innerHTML = card("网络",
      '<div class="field"><span>代理地址（留空＝使用分流配置）</span>' +
        '<input id="setProxy" value="' + esc(net.proxy_url || "") + '" placeholder="http://user:pass@192.168.100.2:7890"></div>' +
      '<div class="row" style="margin-top:8px">' + tag(net.mode === "override" ? "当前：自定义覆盖" : "当前：默认配置") +
        '<span class="hint" id="netEgress"></span></div>' +
      '<div class="row" style="margin-top:12px"><button class="btn ghost sm" id="btnTestNet">测试出网</button>' +
        '<button class="btn primary sm" id="btnSaveNet" style="margin-left:auto">保存</button></div>');

    $("#cardScan").innerHTML = card("扫描",
      '<div class="field"><span>引擎自动扫描间隔（小时）</span>' +
        '<input id="setHours" type="number" min="0.5" max="168" step="0.5" value="' + esc(String(scan.auto_hours || 6)) + '"></div>' +
      '<div class="row" style="margin-top:8px">' + tag("默认 " + (scan.default_hours || 6) + " 小时") +
        tag("引擎超时 " + (scan.engine_timeout || 120) + "s") + tag("深度并发 " + (scan.deep_workers || 4)) + "</div>" +
      '<div class="hint" style="margin-top:8px">保存后下一轮定时扫描生效（不影响正在跑的任务）。</div>' +
      '<div class="row" style="margin-top:12px"><a class="btn ghost sm" href="#/tasks">定时任务</a>' +
        '<button class="btn primary sm" id="btnSaveScan" style="margin-left:auto">保存</button></div>');

    const guideUrl = location.origin + "/api/guide";
    $("#cardPublish").innerHTML = card("发布",
      '<div class="row" style="gap:6px">' + tag("站点 " + ((state.stats || {}).sites || 0)) +
        tag("已转正 " + ((state.stage || {}).promoted || 0)) + tag("停用 " + ((state.stats || {}).disabled || 0)) + "</div>" +
      '<div class="hint" style="margin-top:8px">接口地址统一在「接口」页查看与复制。</div>' +
      '<div class="row" style="margin-top:12px"><a class="btn ghost sm" href="#/shell">去接口页</a>' +
        '<a class="btn ghost sm" href="' + esc(guideUrl) + '" target="_blank" rel="noopener">接口清单 JSON</a></div>');

    $("#cardMaint").innerHTML = card("维护",
      '<div class="row" style="gap:6px">' + tag("停用源 " + (maint.disabled || 0)) + tag("记录 " + (maint.records || 0)) + "</div>" +
      '<div class="hint" style="margin-top:8px">最近备份：<br>' +
        ((maint.backups || []).length ? (maint.backups || []).slice(0, 4).map(esc).join("<br>") : "暂无") + "</div>" +
      '<div class="row" style="margin-top:12px"><button class="btn danger sm" id="btnPrune">清理失效源</button>' +
        '<a class="btn ghost sm" href="/backup" style="margin-left:auto">旧版备份页</a></div>');

    $("#btnSaveNet").addEventListener("click", async () => {
      try{
        await api("/api/settings", { section:"net", values:{ proxy_url: $("#setProxy").value.trim() } });
        toast("网络设置已保存"); load();
      }catch(e){ toast(e.message, true); }
    });
    $("#btnSaveScan").addEventListener("click", async () => {
      try{
        await api("/api/settings", { section:"scan", values:{ auto_hours: $("#setHours").value } });
        toast("扫描设置已保存"); load();
      }catch(e){ toast(e.message, true); }
    });
    $("#btnTestNet").addEventListener("click", async () => {
      const el = $("#netEgress");
      el.textContent = "测试中…";
      try{
        const r = await api("/api/netprobe", {});
        const last = (r.config && r.config.last) || {};
        el.textContent = "直连 " + (last.direct || "?") + " · 代理 " + (last.proxy || "?") + (last.same ? "（相同）" : "");
      }catch(e){ el.textContent = "测试失败：" + e.message; }
    });
    $("#btnPrune").addEventListener("click", async () => {
      try{
        const p = await api("/api/prune", {});
        const n = (p.candidates || []).length;
        if(!n) return toast("没有可清理的失效源");
        if(!confirm("将清理 " + n + " 个连续失败的失效源，确认？")) return;
        const r = await api("/api/prune", { confirm:true });
        toast("已清理 " + (r.deleted || n) + " 个");
        load();
      }catch(e){ toast(e.message, true); }
    });
  }
}

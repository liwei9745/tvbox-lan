/* ============ pages/tools.js：工具（导入/去重/直播/备份/试播诊断） ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

function playerBase(){
  return location.protocol + "//" + (location.hostname || "127.0.0.1") + ":18091";
}

export default async function toolsPage(root){
  root.innerHTML = '<div class="settings-grid">' +
    '<div id="cImport"></div><div id="cLive"></div><div id="cBackup"></div><div id="cDedupe"></div>' +
    "</div>" +
    '<div id="cPlay" style="margin-top:16px"></div>';
  await load();

  async function load(){
    let st = {}, stt = {};
    try{ st = await api("/api/settings"); }catch(e){}
    try{ stt = await api("/api/state"); }catch(e){}

    const lives = stt.lives || [];
    const sites = stt.sites || [];
    const backups = (st.maintenance || {}).backups || [];

    $("#cImport").innerHTML = card("导入",
      '<label class="field"><span>配置 / 单源地址</span>' +
        '<input id="impUrl" placeholder="https://…/tvbox.json 或 单源地址"></label>' +
      '<div class="row" style="margin-top:12px">' +
        '<a class="btn ghost sm" href="/import">旧版批量导入</a>' +
        '<button class="btn primary sm" id="btnImport" style="margin-left:auto">导入</button></div>' +
      '<div class="hint" id="impMsg" style="margin-top:8px"></div>');

    $("#cLive").innerHTML = card("直播",
      '<div class="row" style="gap:6px">' + tag("直播源 " + lives.length) +
        tag("m3u + txt 双格式") + "</div>" +
      '<div class="hint" style="margin-top:8px">已配置的直播源会合并成一份 m3u/txt 输出。</div>' +
      '<div class="row" style="margin-top:12px">' +
        '<button class="btn ghost sm" data-copy="' + esc(playerBase() + "/live.m3u") + '">复制 m3u</button>' +
        '<button class="btn ghost sm" data-copy="' + esc(playerBase() + "/live.txt") + '">复制 txt</button>' +
        '<a class="btn ghost sm" href="/live" style="margin-left:auto">管理直播源</a></div>');

    $("#cBackup").innerHTML = card("备份",
      '<div class="row" style="gap:6px">' + tag("最近备份 " + backups.length) + "</div>" +
      '<div class="hint" style="margin-top:8px;word-break:break-all">' +
        (backups.length ? backups.slice(0, 3).map(esc).join("<br>") : "暂无备份") + "</div>" +
      '<div class="row" style="margin-top:12px">' +
        '<button class="btn primary sm" id="btnBackup">立即备份</button>' +
        '<a class="btn ghost sm" href="/backup" style="margin-left:auto">旧版备份页</a></div>');

    $("#cDedupe").innerHTML = card("去重",
      '<div class="hint">检查内容相同 / 名称相同的重复源。</div>' +
      '<div class="row" style="margin-top:12px"><button class="btn ghost sm" id="btnDedupe">检查重复</button>' +
        '<a class="btn ghost sm" href="/dedupe" style="margin-left:auto">旧版去重页</a></div>' +
      '<div class="hint" id="dedupeMsg" style="margin-top:8px"></div>');

    $("#cPlay").innerHTML = card("试播诊断",
      '<div class="row" style="gap:8px">' +
        '<select id="diagSel" style="flex:1;min-width:220px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          sites.map(s => '<option value="' + esc(s.key) + '">' + esc(s.name) + "（" + esc(s.key) + "）</option>").join("") +
        "</select>" +
        '<button class="btn primary sm" id="btnDiag">诊断站点</button>' +
        '<button class="btn ghost sm" id="btnCopyCfg">复制单源接口</button></div>' +
      '<div id="diagOut" style="margin-top:12px"><div class="hint">选一个源，点「诊断站点」检查 DNS / HTTP 可达性。</div></div>');

    $("#btnImport").addEventListener("click", async () => {
      const url = ($("#impUrl").value || "").trim();
      if(!url) return toast("先填地址", true);
      $("#impMsg").textContent = "导入中…";
      try{
        const r = await api("/api/import-url", { url });
        const res = r.results || [];
        const ok = res.filter(x => x.status === "imported" || x.status === "replaced").length;
        $("#impMsg").textContent = "导入完成：" + ok + " 个成功 / " + res.length + " 条结果";
        toast("导入完成");
      }catch(e){ $("#impMsg").textContent = "失败：" + e.message; }
    });
    $("#btnBackup").addEventListener("click", async () => {
      try{ const r = await api("/api/backup", {}); toast("已备份：" + (r.name || "ok")); load(); }
      catch(e){ toast(e.message, true); }
    });
    $("#btnDedupe").addEventListener("click", async () => {
      try{
        const d = await api("/api/dedupe", {});
        const c = (d.content || []).length, n = (d.name || []).length;
        $("#dedupeMsg").textContent = c || n ? ("内容重复 " + c + " 组 · 名称重复 " + n + " 组，去旧版处理") : "没有发现重复";
      }catch(e){ $("#dedupeMsg").textContent = "检查失败：" + e.message; }
    });
    $("#btnCopyCfg").addEventListener("click", () => {
      const k = $("#diagSel").value;
      if(navigator.clipboard) navigator.clipboard.writeText(location.origin + "/api/cfg/one?key=" + k);
      toast("已复制单源接口");
    });
    $("#btnDiag").addEventListener("click", async () => {
      const k = $("#diagSel").value;
      const out = $("#diagOut");
      out.innerHTML = '<div class="hint">诊断中…（最多 20 秒）</div>';
      try{
        const r = await fetch(playerBase() + "/api/diag?key=" + encodeURIComponent(k));
        const d = await r.json();
        if(!d.ok){ out.innerHTML = empty("诊断失败", d.error || "未知错误"); return; }
        const ok = !!d.status;
        out.innerHTML = '<div class="row" style="gap:6px">' +
          tag(ok ? "站点可达" : "不可达", ok ? "ok" : "bad") +
          tag("HTTP " + (d.status || 0)) + tag(esc(d.ms || 0) + " ms") + "</div>" +
          '<div class="field" style="margin-top:8px"><span>域名</span><div class="mono">' + esc(d.host || "-") + "</div></div>" +
          '<div class="field"><span>解析 IP</span><div class="mono">' + esc(d.ip || "-") + "</div></div>" +
          (d.hint ? '<div class="hint" style="margin-top:6px">' + esc(d.hint) + "</div>" : "");
      }catch(e){ out.innerHTML = empty("诊断失败", "试播服务连不上：" + e.message); }
    });

    $("[data-copy]") && root.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", () => {
      if(navigator.clipboard) navigator.clipboard.writeText(b.dataset.copy);
      toast("已复制");
    }));
  }
}

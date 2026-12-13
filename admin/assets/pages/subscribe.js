/* ============ pages/subscribe.js：订阅导入器 ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const FMT = {
  tvbox_json:"TVBox 配置", multi_repo:"多仓", libretv:"LibreTV 源列表",
  conflux:"Conflux 扩展", m3u:"直播 m3u", txt_live:"直播 txt",
  cms_api:"CMS 接口", json_other:"其他 JSON", unknown:"未知"
};
let DETECTED = null;

export default async function subscribePage(root){
  root.innerHTML =
    card("订阅地址",
      '<div class="row" style="gap:8px">' +
        '<input id="subUrl" placeholder="粘贴订阅地址（TVBox JSON / 多仓 / libretv / conflux / m3u）" style="flex:1;min-width:260px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
        '<button class="btn primary" id="subDetect">识别格式</button>' +
        '<button class="btn ghost" id="subQuick">识别并导入</button></div>' +
      '<div class="hint" style="margin-top:8px">支持：libretv-sources / tvbox-source（TVBox JSON）/ 多仓 / conflux-subscribe / CMS 接口 / 直播 m3u,txt</div>') +
    '<div id="subResult"></div>' +
    card("已保存的扩展包",
      '<div class="row"><span class="hint">来自 conflux 等扩展订阅</span><span style="margin-left:auto"></span>' +
        '<button class="btn ghost sm" id="extReload">刷新</button></div>' +
      '<div class="scroll" style="overflow:auto;max-height:40vh;margin-top:10px">' +
        '<table class="tbl"><thead><tr><th>名称</th><th>ID</th><th>版本</th><th>来源</th><th>保存时间</th><th>操作</th></tr></thead><tbody id="extBody"></tbody></table></div>');

  $("#subDetect").addEventListener("click", detect);
  $("#subQuick").addEventListener("click", async () => { if(await detect()) doImport(); });
  $("#extReload").addEventListener("click", loadExt);
  await loadExt();

  async function detect(){
    const url = ($("#subUrl").value || "").trim();
    if(!url) { toast("先填地址", true); return false; }
    $("#subResult").innerHTML = card("识别结果", '<div class="hint">识别中…（大文件可能十几秒）</div>');
    try{
      const d = await api("/api/subscribe", { url });
      if(!d.ok){ $("#subResult").innerHTML = card("识别结果", empty("识别失败", d.error || "")); return false; }
      DETECTED = d;
      const meta = Object.entries(d.meta || {}).map(([k,v]) => tag(k + " " + v)).join(" ");
      $("#subResult").innerHTML = card("识别结果",
        '<div class="row" style="gap:6px">' + tag(FMT[d.format] || d.format, "ok") + meta +
          '<span style="margin-left:auto"></span>' +
          '<button class="btn primary sm" id="subDo">导入</button></div>' +
        ((d.items || []).length ? '<div class="hint" style="margin-top:10px">前 ' + Math.min(d.items.length, 20) + ' 项：' +
          d.items.slice(0, 20).map(x => esc(x.name || x.id || "")).join(" · ") + "</div>" : ""));
      $("#subDo").addEventListener("click", doImport);
      return true;
    }catch(e){ $("#subResult").innerHTML = card("识别结果", empty("识别失败", e.message)); return false; }
  }

  async function doImport(){
    const d = DETECTED;
    if(!d){ toast("先识别", true); return; }
    const url = ($("#subUrl").value || "").trim();
    try{
      if(d.format === "tvbox_json"){
        const r = await api("/api/import-url", { urls:[url], replaceSameName:false });
        toast("导入完成：" + countOk(r) + " 项");
        autoCheck(r.results || []);
      }else if(d.format === "multi_repo"){
        let ok = 0;
        for(const it of (d.items || []).slice(0, 8)){
          try{
            const r = await api("/api/import-url", { urls:[it.name], replaceSameName:false });
            ok += countOk(r);
          }catch(e){}
        }
        toast("多仓导入完成：" + ok + " 项");
      }else if(d.format === "libretv"){
        const items = (d.items || []).filter(x => x.url).map(x => ({ name:x.name || x.url, url:x.url, type:1 }));
        const r = await api("/api/import-cms", { items, scan:true });
        toast("CMS 导入 " + ((r.added || []).length) + " 个" + (r.scan ? "，检测中" : ""));
      }else if(d.format === "conflux"){
        const packages = (d.items || []).map(x => ({ id:x.id, title:x.name, version:x.version, url:x.url, md5:x.md5 }));
        const r = await api("/api/extensions", { action:"save", packages, source:url });
        toast("已保存 " + packages.length + " 个扩展包");
        loadExt();
      }else if(d.format === "m3u" || d.format === "txt_live"){
        const st = await api("/api/state");
        const lives = (st.lives || []).slice();
        lives.push({ name: url.split("/").pop() || "订阅直播", type: d.format === "m3u" ? 1 : 0, url, playerType:1 });
        await api("/api/lives", { lives });
        toast("已添加直播源");
      }else{
        toast("这个格式暂不支持直接导入", true);
      }
    }catch(e){ toast(e.message, true); }
  }

  async function autoCheck(results){
    const keys = (results || []).filter(x => x.status === "imported" || x.status === "replaced").map(x => x.key).filter(Boolean);
    if(!keys.length) return;
    try{
      const r = await api("/api/stage", { action:"check", keys });
      if(r.started){
        toast("已自动检测本次新增 " + keys.length + " 个");
        const box = $("#subResult");
        if(box) box.insertAdjacentHTML("beforeend",
          '<div class="hint" style="margin-top:8px">检测已开始：<a href="#/stage">去检测中心看结果</a></div>');
      }
    }catch(e){}
  }

  function countOk(r){ return (r.results || []).filter(x => x.status === "imported" || x.status === "replaced").length; }

  async function loadExt(){
    try{
      const d = await api("/api/extensions");
      const items = d.items || [];
      $("#extBody").innerHTML = items.length ? items.map(x =>
        "<tr><td><b>" + esc(x.name) + "</b></td><td class='mono hint'>" + esc(x.id) + "</td>" +
        "<td>" + tag(esc(x.version || "-")) + "</td>" +
        "<td class='mono hint' style='word-break:break-all'>" + esc(x.source || "-") + "</td>" +
        "<td class='mono'>" + fmtTime(x.ts) + "</td>" +
        '<td><button class="btn ghost sm" data-del="' + esc(x.id) + '">删除</button></td></tr>').join("")
        : '<tr><td colspan="6">' + empty("还没有保存扩展包", "粘贴 conflux catalog 地址识别后保存") + "</td></tr>";
      $("#extBody").querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
        await api("/api/extensions", { action:"delete", id:b.dataset.del }); loadExt();
      }));
    }catch(e){}
  }
}

/* ============ pages/update.js：版本更新（直连 / GitHub 镜像质量检测） ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

function ft(ts){
  try{ return ts ? new Date(ts * 1000).toLocaleString() : "-"; }catch(e){ return "-"; }
}

export default async function updatePage(root){
  window.__updCheck = () => check(true, S ? S.asset : "");
  root.innerHTML =
    card("版本更新",
      '<div class="hint" style="line-height:1.6;margin-bottom:10px">' +
        '自动检查 GitHub 最新 Release。更新前会分别对 <b>GitHub 直连</b> 和多个 <b>GitHub 代理线路</b> ' +
        '做一次 Range 下载探测（只取文件前 2KB），按可用性和延迟排序；只展示真实可用线路，优先使用最快的下载地址。' +
      '</div>' +
      '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        '<span class="tag" id="updCurrent">当前 …</span>' +
        '<span class="hint" id="updInfo"></span>' +
        '<span style="margin-left:auto"></span>' +
        '<select id="updAsset" title="选择要检测的平台文件" style="max-width:420px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)"><option value="">载入中…</option></select>' +
        '<button class="btn primary sm" id="updCheck">重新检测</button>' +
      '</div>' +
      '<div id="updSummary" style="margin-top:12px"><div class="hint">检测中…（最长约十几秒）</div></div>' +
      '<div id="updSources" style="margin-top:12px"></div>',
      '<span class="hint">检测为只读操作，不会改动当前版本</span>');

  let S = null, busy = false;

  function render(){
    if(!S) return;
    $("#updCurrent").textContent = "当前 v" + S.current;
    $("#updInfo").textContent = "最新 v" + S.latest + " · 版本信息来源：" + (S.source || "-") + " · 检测于 " + ft(S.checkedAt);
    const sel = $("#updAsset");
    sel.innerHTML = (S.assets || []).map(a => '<option value="' + esc(a) + '"' + (a === S.asset ? ' selected' : '') + '>' + esc(a) + '</option>').join("");

    let sum = "";
    if(S.hasUpdate){
      sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' +
        tag("发现新版本 v" + S.latest, "warn") +
        '<span class="hint">当前 v' + esc(S.current) + ' → 最新 v' + esc(S.latest) + '</span></div>';
      if(S.best){
        sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px">' +
          '<a class="btn primary" href="' + esc(S.best.url) + '" target="_blank" rel="noopener">下载 ' + esc(S.asset) + '（' + esc(S.best.name) + ' · ' + esc(S.best.ms) + ' ms）</a>' +
          '<span class="hint">已按实测质量选中最佳线路</span></div>';
      } else {
        sum += '<div class="hint" style="margin-top:8px">所有线路均探测失败，请检查网络或稍后重新检测。</div>';
      }
    } else {
      sum += '<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">' + tag("已是最新版本", "ok") + '<span class="hint">当前 v' + esc(S.current) + ' · 最新 v' + esc(S.latest) + '</span></div>';
      if(S.best){
        sum += '<div class="hint" style="margin-top:8px">当前版本无需更新；也可用最佳线路预下载（' + esc(S.best.name) + ' · ' + esc(S.best.ms) + ' ms）。</div>';
      }
    }
    $("#updSummary").innerHTML = sum;

    const rows = S.sources || [];
    $("#updSources").innerHTML = rows.length
      ? '<div class="hint" style="margin-bottom:6px">线路质量（Range 前 2KB 实测，按可用/延迟排序）</div>' +
        '<table class="tbl"><thead><tr><th>更新线路</th><th>探测</th><th>耗时</th><th>下载</th></tr></thead><tbody>' +
        rows.map(s => '<tr>' +
          '<td>' + esc(s.name) + (S.best && S.best.id === s.id ? ' ' + tag("推荐", "ok") : '') + '</td>' +
          '<td>' + (s.ok ? tag("可用", "ok") : tag("失败 " + (s.code || ""), "bad")) + '</td>' +
          '<td>' + esc(s.ms) + ' ms</td>' +
          '<td>' + (s.ok ? '<a class="btn ghost sm" href="' + esc(s.url) + '" target="_blank" rel="noopener">下载</a>' : '<span class="hint">' + esc(s.error || "") + '</span>') + '</td>' +
          '</tr>').join("") +
        '</tbody></table>'
      : empty("没有线路探测结果", "稍后重试");

    // 重新渲染后 select 的 change 事件还要可用（元素保留在 DOM 中）
  }

  async function check(force, asset){
    if(busy) return;
    busy = true;
    $("#updSummary").innerHTML = '<div class="hint"><span class="spin"></span> 正在获取最新版本并检测直连 / 代理线路质量…</div>';
    try{
      const qs = [];
      if(asset) qs.push("asset=" + encodeURIComponent(asset));
      if(force) qs.push("force=1");
      const r = await api("/api/update/check" + (qs.length ? "?" + qs.join("&") : ""));
      if(!r || !r.ok) throw new Error((r && r.error) || "检测失败");
      S = r; render();
    }catch(e){
      $("#updSummary").innerHTML = '<div class="hint">检测失败：' + esc(e.message || String(e)) + '</div>';
      if(!S){ $("#updSources").innerHTML = ""; }
    }finally{ busy = false; }
  }

  $("#updCheck").addEventListener("click", () => check(true, S ? S.asset : ""));
  $("#updAsset").addEventListener("change", (e) => { if(e.target.value) check(false, e.target.value); });
  await check(false, "");
}
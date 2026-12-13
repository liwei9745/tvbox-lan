/* ============ pages/tasks.js：定时任务 ============ */
import { api, esc, fmtTime, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

function ago(ts){
  if(!ts) return "从未";
  const d = Math.floor(Date.now() / 1000 - ts);
  if(d < 60) return d + " 秒前";
  if(d < 3600) return Math.floor(d / 60) + " 分钟前";
  if(d < 86400) return Math.floor(d / 3600) + " 小时前";
  return Math.floor(d / 86400) + " 天前";
}
function until(ts){
  if(!ts) return "-";
  const d = ts - Math.floor(Date.now() / 1000);
  if(d <= 0) return "即将执行";
  if(d < 60) return d + " 秒后";
  if(d < 3600) return Math.floor(d / 60) + " 分钟后";
  if(d < 86400) return Math.floor(d / 3600) + " 小时后";
  return Math.floor(d / 86400) + " 天后";
}

export default async function tasksPage(root){
  root.innerHTML = '<div id="taskList"><div class="hint">读取中…</div></div>' +
    '<div class="card"><h3 class="card-title">说明</h3><div class="hint" style="line-height:1.9">' +
      "· 关闭开关只会停止「自动执行」，手动点「立即执行」仍可用；<br>" +
      "· 引擎扫描每次都会写一条采集记录，可在「采集记录」查看历史；<br>" +
      "· 间隔由环境变量 / 配置决定（引擎默认 6 小时，分流默认 30 分钟，可用环境变量调整）。" +
    "</div></div>";
  await load();

  async function load(){
    const box = $("#taskList");
    try{
      const d = await api("/api/tasks");
      const items = d.items || [];
      if(!items.length){ box.innerHTML = empty("没有任务"); return; }
      box.innerHTML = '<div class="task-grid">' + items.map(t =>
        '<section class="card task-card">' +
          '<div class="row"><b style="font-size:14px">' + esc(t.name) + "</b>" +
            (t.running ? tag("运行中", "warn") : (t.enabled ? tag("已开启", "ok") : tag("已暂停", "bad"))) +
            '<span style="margin-left:auto"></span>' +
            '<label class="switch"><input type="checkbox" data-toggle="' + esc(t.id) + '"' + (t.enabled ? " checked" : "") + "><i></i></label>" +
          "</div>" +
          '<div class="hint" style="margin-top:6px;min-height:34px">' + esc(t.desc) + "</div>" +
          '<div class="row" style="gap:6px;margin-top:10px">' +
            tag("每 " + t.interval_text) + tag("上次 " + ago(t.last_run)) + tag("下次 " + until(t.next_run)) +
          "</div>" +
          '<div class="row" style="margin-top:12px">' +
            '<a class="btn ghost sm" href="#/records">看记录</a>' +
            (t.id === "crawl" ? '<a class="btn ghost sm" href="#/import?tab=subscribe">管理订阅</a>' : "") +
            '<button class="btn primary sm" data-run="' + esc(t.id) + '" style="margin-left:auto"' + (t.running ? " disabled" : "") + ">立即执行</button>" +
          "</div>" +
        "</section>").join("") + "</div>";
      box.querySelectorAll("[data-toggle]").forEach(cb => cb.addEventListener("change", async () => {
        try{
          await api("/api/tasks", { action:"toggle", id: cb.dataset.toggle, enabled: cb.checked });
          toast(cb.checked ? "已开启自动执行" : "已暂停自动执行");
          load();
        }catch(e){ toast(e.message, true); }
      }));
      box.querySelectorAll("[data-run]").forEach(b => b.addEventListener("click", async () => {
        try{
          const r = await api("/api/tasks", { action:"run", id: b.dataset.run });
          toast(r.started ? "已开始执行" : "已触发");
          setTimeout(load, 1500);
        }catch(e){ toast(e.message, true); }
      }));
    }catch(e){ box.innerHTML = empty("读取失败", e.message); }
  }
}

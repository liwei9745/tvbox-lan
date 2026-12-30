/* ============ pages/trends.js：健康趋势（P1-1） ============ */
import { api, esc, fmtTime, toast } from "../core.js";
import { card, kpi, tag, empty, drawer } from "../ui.js";
import { sparkline } from "../sparkline.js";

const P = { days: 30 };
const RANGES = [7, 30, 90];
const OK_COLOR = "#22C55E";
const WARN_COLOR = "#F59E0B";
const BAD_COLOR = "#EF4444";
const ACCENT = "#5AA2FF";
const STATUS = [
  { id: "good", label: "良好", color: OK_COLOR },
  { id: "warn", label: "警告", color: WARN_COLOR },
  { id: "bad", label: "较差", color: BAD_COLOR },
  { id: "unknown", label: "未知", color: "#93A2BC" }
];

function statusTag(st){
  const cls = st === "good" ? "ok" : st === "warn" ? "warn" : st === "bad" ? "bad" : "";
  const label = st === "good" ? "良好" : st === "warn" ? "警告" : st === "bad" ? "较差" : "未知";
  return tag(label, cls);
}

function fmtRate(ok, fail){
  const a = Number(ok || 0), b = Number(fail || 0);
  if(!a && !b) return "—";
  return Math.round(a * 100 / (a + b)) + "%";
}

/* 健康分可为负，按实际范围扩展零线上下刻度，避免负分被截成 0。 */
function hasAverage(d){ return Number(d.scored) > 0 && Number.isFinite(d.avg) && Math.abs(d.avg) <= 200; }

function avgChart(days){
  if(!days.length) return "";
  const narrow = window.matchMedia && window.matchMedia("(max-width: 640px)").matches;
  const W = narrow ? 380 : 720, H = 190, L = narrow ? 26 : 34, R = 14, T = 16, B = 26;
  const fs = narrow ? 9 : 11;
  const scores = days.filter(hasAverage).map(d => d.avg);
  const low = Math.floor(Math.min(0, ...scores) / 25) * 25;
  const high = Math.ceil(Math.max(100, ...scores) / 25) * 25;
  const ys = v => T + (high - v) * (H - T - B) / (high - low);
  const xs = i => days.length === 1 ? L + (W - L - R) / 2 : L + i * (W - L - R) / (days.length - 1);
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" height="' + H + '" role="img" aria-label="每日平均健康分趋势" style="display:block;max-width:100%;height:auto">';
  for(let g = low; g <= high; g += 25){
    const y = ys(g).toFixed(1);
    s += '<line x1="' + L + '" y1="' + y + '" x2="' + (W - R) + '" y2="' + y + '" stroke="currentColor" stroke-width="1" stroke-dasharray="' + (g === 0 ? "0" : "3 5") + '" opacity="0.14"/>';
    s += '<text x="' + (L - 6) + '" y="' + (ys(g) + 4).toFixed(1) + '" text-anchor="end" font-size="' + fs + '" fill="currentColor" opacity="0.55">' + g + '</text>';
  }
  // Never draw a continuous decline across missing dates or unscored snapshots.
  let previous = null;
  days.forEach((d, i) => {
    if(!hasAverage(d)){ previous = null; return; }
    const x = xs(i).toFixed(1), y = ys(Number(d.avg)).toFixed(1);
    const date = Date.parse(d.date + "T00:00:00Z");
    if(previous && date - previous.date === 86400000){
      s += `<path d="M${previous.x},${previous.y} L${x},${y}" fill="none" stroke="${ACCENT}" stroke-width="2"/>`;
    }
    s += `<circle cx="${x}" cy="${y}" r="${scores.length > 30 ? 1.9 : 2.8}" fill="${ACCENT}">` +
      `<title>${esc(d.date)} 平均分 ${Number(d.avg).toFixed(1)}</title></circle>`;
    previous = {date, x, y};
  });
  if(!scores.length){
    s += '<text x="' + (W / 2) + '" y="' + (H / 2) + '" text-anchor="middle" font-size="12" fill="currentColor" opacity="0.55">暂无评分数据</text>';
  }
  let ticks = [0];
  if(days.length > 1) ticks = [0, days.length - 1];
  if(days.length > 2) ticks.splice(1, 0, Math.floor((days.length - 1) / 2));
  if(!narrow && days.length > 6){
    const q = Math.floor((days.length - 1) / 4);
    ticks = [0, q, q * 2, q * 3, days.length - 1].filter((v, idx, arr) => arr.indexOf(v) === idx);
  }
  ticks.forEach(i => {
    s += '<text x="' + xs(i).toFixed(1) + '" y="' + (H - 6) + '" text-anchor="middle" font-size="' + fs + '" fill="currentColor" opacity="0.55">' + esc(String(days[i].date || "").slice(5)) + '</text>';
  });
  s += '</svg>';
  return s;
}

/* 每日状态构成堆叠条 */
function stackChart(days){
  if(!days.length) return "";
  const W = 720, H = 64, L = 34, R = 14, T = 14, BH = 20;
  const n = days.length;
  const bw = (W - L - R) / n;
  const gap = n > 45 ? 0.3 : 1.5;
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" height="' + H + '" role="img" aria-label="每日健康状态构成" style="display:block;max-width:100%;height:auto">';
  let any = false;
  days.forEach((d, i) => {
    const c = d.counts || {};
    const total = STATUS.reduce((a, st) => a + Number(c[st.id] || 0), 0);
    const x0 = L + i * bw;
    if(total > 0){
      any = true;
      let x = x0;
      STATUS.forEach(st => {
        const cnt = Number(c[st.id] || 0);
        if(!cnt) return;
        const sw = (bw - gap) * cnt / total;
        s += '<rect x="' + x.toFixed(1) + '" y="' + T + '" width="' + Math.max(0.6, sw).toFixed(1) + '" height="' + BH + '" fill="' + st.color + '" opacity="' + (st.id === "unknown" ? "0.45" : "0.95") + '"><title>' + esc(d.date) + ' ' + st.label + ' ' + cnt + ' / ' + total + '</title></rect>';
        x += sw;
      });
    } else {
      s += '<rect x="' + x0.toFixed(1) + '" y="' + T + '" width="' + Math.max(1, bw - gap).toFixed(1) + '" height="' + BH + '" fill="currentColor" opacity="0.12"><title>' + esc(d.date) + ' 无状态数据</title></rect>';
    }
  });
  if(!any) s += '<text x="' + (W / 2) + '" y="' + (H - 12) + '" text-anchor="middle" font-size="12" fill="currentColor" opacity="0.55">暂无状态数据</text>';
  s += '</svg>';
  return s;
}

function legend(){
  return '<div class="row" style="gap:12px;flex-wrap:wrap;margin-top:6px">' + STATUS.map(st =>
    '<span class="hint" style="display:inline-flex;align-items:center;gap:5px"><span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:' + st.color + '"></span>' + st.label + '</span>'
  ).join("") + '</div>';
}

function reviewCard(review){
  if(!review?.counts) return "";
  const c = review.counts;
  const items = Array.isArray(review.items) ? review.items : [];
  const flagged = c.repeated_play_failure + c.declining;
  const summary = '<div class="row" style="flex-wrap:wrap;gap:8px" role="status">' +
    tag("建议复核 " + flagged, flagged ? "warn" : "") + tag("继续观察 " + c.watch) +
    tag("未见新增异常 " + c.stable) + tag("证据不足 " + c.insufficient) + "</div>";
  const hint = '<p class="hint" style="margin:8px 0">截至 ' + esc(review.asOf) +
    "，只比较最近 3 个自然日的新增记录，不随图表范围改变。快照不全或没有新样本时不判退步。不会自动停用或发布。</p>";
  const rows = items.map(item => {
    const play = item.reason === "repeated_play_failure";
    const description = play ? `连续两个区间仅有播放失败，新增 ${item.newPlayFailures} 次`
      : `健康分连续下降，新增失败 ${item.newFailures} 次`;
    const score = `健康分 ${Number(item.from).toFixed(1)} → ${Number(item.to).toFixed(1)}`;
    return `<button type="button" class="btn ghost" data-open-key="${esc(item.key)}" data-open-name="${esc(item.name)}"
      style="width:100%;margin-top:8px;display:flex;flex-wrap:wrap;justify-content:space-between;text-align:left;white-space:normal;gap:8px">
      <span style="min-width:0;overflow-wrap:anywhere"><b>${esc(item.name)}</b><br><span class="hint">${esc(description)}</span></span>
      <span class="hint">${esc(score)} · 查看趋势 ›</span></button>`;
  }).join("");
  const emptyText = c.insufficient === review.total ? "暂时没有可比较的连续记录。" : "当前没有达到复核条件的源。";
  const more = flagged > items.length ? `<p class="hint">仅列出优先级最高的 ${items.length} 个源。</p>` : "";
  return card("近期质量复核", '<div id="trendReview">' + summary + hint + (rows || emptyText) + more +
    '<details><summary style="cursor:pointer;line-height:2.8">查看复核规则</summary>' +
    '<p class="hint">两个区间都新增播放失败且都没有新增播放成功时优先复核。其次是两个区间都新增失败、健康分逐次下降且累计下降至少 15 分。其余最新区间有失败的源只作观察。播放维度含引擎检查，不代表真机实播。</p></details></div>');
}

function moversHtml(list){
  if(!Array.isArray(list) || !list.length){
    return '<div class="hint">暂无变化（需要至少 2 天都有评分的源）</div>';
  }
  return list.map(m => {
    const d = Number(m.delta || 0);
    const color = d > 0 ? OK_COLOR : d < 0 ? BAD_COLOR : "#93A2BC";
    return '<button type="button" class="btn ghost sm" data-open-key="' + esc(m.key) + '" data-open-name="' + esc(m.name || m.key) + '" ' +
      'style="display:flex;width:100%;justify-content:space-between;gap:10px;margin-bottom:6px;text-align:left">' +
      '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(m.name || m.key) + '</span>' +
      '<span class="mono" style="color:' + color + ';flex:0 0 auto">' + (d > 0 ? "+" : "") + d.toFixed(1) + ' · ' + Number(m.from).toFixed(1) + ' → ' + Number(m.to).toFixed(1) + '</span></button>';
  }).join("");
}

async function openSource(key, name){
  const d = drawer({ title: "逐源趋势 · " + (name || key), body: '<div class="hint">读取中…</div>' });
  try{
    const tr = await api("/api/health/trend?key=" + encodeURIComponent(key) + "&days=" + P.days);
    const pts = Array.isArray(tr.points) ? tr.points : [];
    if(!pts.length){
      d.body.innerHTML = empty("暂无历史快照", "该源在所选时间范围内没有快照记录。完成一次扫描后会开始积累。");
      return;
    }
    const cur = tr.current || pts[pts.length - 1];
    const delta = Number(tr.delta || 0);
    const color = delta > 0 ? OK_COLOR : delta < 0 ? BAD_COLOR : ACCENT;
    const spark = sparkline(pts, { width: 300, height: 72, color: color, label: "健康分趋势" });
    const rows = pts.slice().reverse().map(p =>
      '<tr><td>' + esc(p.date) + '</td><td>' + Number(p.s).toFixed(1) + '</td><td>' + statusTag(p.st) + '</td>' +
      '<td>' + Number(p.so || 0) + ' / ' + Number(p.sf || 0) + '</td><td>' + Number(p.po || 0) + ' / ' + Number(p.pf || 0) + '</td></tr>'
    ).join("");
    d.body.innerHTML =
      '<div class="row" style="gap:8px;align-items:center;flex-wrap:wrap">' + statusTag(cur.st) +
        '<span class="tag">当前 ' + Number(cur.s).toFixed(1) + '</span>' +
        '<span class="tag">' + (delta > 0 ? "↑ +" : delta < 0 ? "↓ " : "") + delta.toFixed(1) + '（' + pts.length + ' 天）</span></div>' +
      '<div style="margin:12px 0">' + (spark || '<div class="hint">暂无有效评分点</div>') + '</div>' +
      '<div class="hint" style="margin-bottom:8px">' + esc(tr.name || name || key) + ' · <span class="mono">' + esc(key) + '</span></div>' +
      '<div class="scroll" style="overflow:auto;max-height:46vh"><table class="tbl"><thead><tr><th>日期</th><th>健康分</th><th>状态</th><th>搜索 成/败</th><th>播放 成/败</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<div class="hint" style="margin-top:8px">健康分为影子模式，仅用于观测与排序，不自动改变转正/发布。</div>';
  }catch(e){
    d.body.innerHTML = empty("读取失败", e.message);
  }
}

export default async function trendsPage(root){
  const box = document.createElement("div");
  root.textContent = "";
  root.appendChild(box);
  let data = null;

  box.addEventListener("click", async (ev) => {
    const r = ev.target.closest("[data-range]");
    if(r){
      const n = parseInt(r.getAttribute("data-range"), 10);
      if(n && n !== P.days){ P.days = n; await load(); }
      return;
    }
    if(ev.target.closest("[data-snap]")){ await snap(); return; }
    const mover = ev.target.closest("[data-open-key]");
    if(mover){ await openSource(mover.getAttribute("data-open-key"), mover.getAttribute("data-open-name")); return; }
    if(ev.target.closest("[data-open-form]")){
      const inp = box.querySelector("#trendKey");
      const k = ((inp && inp.value) || "").trim();
      if(!k){ toast("请输入源 key", true); return; }
      await openSource(k, k);
    }
  });
  box.addEventListener("keydown", (ev) => {
    if(ev.key === "Enter" && ev.target && ev.target.id === "trendKey"){
      ev.preventDefault();
      const k = (ev.target.value || "").trim();
      if(k) openSource(k, k);
    }
  });

  let saving = false;
  async function snap(){
    if(saving) return;
    saving = true;
    const button = box.querySelector("[data-snap]");
    button.setAttribute("aria-disabled", "true");
    button.textContent = "生成中…";
    try{
      const r = await api("/api/health/trend/snapshot", {});
      if(!box.isConnected) return;
      if(!r?.ok) throw Error(r?.error || "未生成今日快照");
      toast("已生成今日快照（" + (r.total || 0) + " 个源）");
      await load();
    }catch(e){
      if(box.isConnected) toast("生成快照失败：" + e.message, true);
    }finally{
      saving = false;
      button.removeAttribute("aria-disabled");
      button.textContent = "生成今日快照";
    }
  }

  function paint(){
    const d = data || {};
    const days = Array.isArray(d.days) ? d.days : [];
    const meta = d.meta || {};
    const last = days.slice().reverse().find(hasAverage) || null;
    const scored = last ? Number(last.scored) : 0;
    const total = last ? Number(last.total) : Number(days[days.length - 1]?.total) || 0;
    const toolbar = '<div class="row" style="justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:12px">' +
      '<div class="chips" role="tablist" aria-label="时间范围">' + RANGES.map(n =>
        '<button type="button" role="tab" aria-selected="' + (n === P.days ? "true" : "false") + '" class="chip' + (n === P.days ? " on" : "") + '" data-range="' + n + '">' + n + ' 天</button>'
      ).join("") + '</div>' +
      '<div class="row" style="gap:8px;flex-wrap:wrap"><span class="hint" style="align-self:center">' +
        (meta.updated ? "更新于 " + esc(fmtTime(meta.updated)) : "尚无更新记录") + ' · <span title="健康分只用于观测与排序，不参与转正/发布">影子模式</span></span>' +
        '<button type="button" class="btn" data-snap>生成今日快照</button></div></div>';
    if(!days.length){
      box.innerHTML = toolbar + card("健康趋势", empty("还没有健康趋势数据", "完成一次 CMS/引擎扫描，或点击「生成今日快照」即可开始积累。"));
      return;
    }
    const kpis = '<div class="kpi-strip" style="margin-bottom:12px">' +
      kpi("最新平均分", last ? Number(last.avg).toFixed(1) : "—", "", last ? last.date + " · 有评分 " + scored + " 源" : "尚无评分") +
      kpi("有评分源", String(scored), "", "共 " + total + " 个源") +
      kpi("搜索成功率", last ? fmtRate(last.search_ok, last.search_fail) : "—", "", last ? (Number(last.search_ok) || 0) + " 成功 / " + (Number(last.search_fail) || 0) + " 失败" : "") +
      kpi("播放成功率", last ? fmtRate(last.play_ok, last.play_fail) : "—", "", last ? (Number(last.play_ok) || 0) + " 成功 / " + (Number(last.play_fail) || 0) + " 失败" : "") +
      '</div>';
    const latestStatus = last ? '<div class="row" style="gap:6px;flex-wrap:wrap;margin-top:10px">' +
      STATUS.map(st => tag(st.label + " " + (Number((last.counts || {})[st.id]) || 0), st.id === "good" ? "ok" : st.id === "warn" ? "warn" : st.id === "bad" ? "bad" : "")).join("") +
      '</div>' : "";
    const single = days.length === 1 ? '<div class="hint" style="margin-top:8px">目前只有 1 天快照；后续每天扫描会持续积累，届时可看到趋势变化与涨跌榜。</div>' : "";
    const movers = d.movers || {};
    box.innerHTML = toolbar + kpis + reviewCard(d.review) +
      card("平均健康分趋势", avgChart(days) + latestStatus + single) +
      card("状态构成（每日）", stackChart(days) + legend() + '<div class="hint" style="margin-top:8px">堆叠条按当日良好 / 警告 / 较差 / 未知的源数占比显示；未知多为尚未检测或不可达。</div>') +
      card("涨跌榜（窗口内首末有效分变化）",
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px">' +
          '<div><div class="hint" style="margin-bottom:6px;color:var(--ok)">↑ 进步 Top 5</div>' + moversHtml(movers.up) + '</div>' +
          '<div><div class="hint" style="margin-bottom:6px;color:var(--bad)">↓ 退步 Top 5</div>' + moversHtml(movers.down) + '</div>' +
        '</div>' +
        '<div class="hint" style="margin-top:6px">点击任意源查看逐日健康分；名称与 key 仅来自当前配置，不会写入历史文件。</div>') +
      card("逐源趋势",
        '<div class="row" style="gap:10px;align-items:flex-end;flex-wrap:wrap">' +
          '<label class="field" style="min-width:240px;flex:1;max-width:360px"><span>源 key（可在资源库详情中复制）</span><input id="trendKey" placeholder="输入 key 查看逐日趋势" autocomplete="off"></label>' +
          '<button type="button" class="btn" data-open-form>查看趋势</button>' +
        '</div>' +
        '<div class="hint" style="margin-top:8px">资源库详情抽屉也会显示该源最近 30 天的 sparkline。健康分保持影子模式：只展示/排序，不自动改变转正、降级或发布。</div>');
  }

  let requestId = 0;
  async function load(){
    const current = ++requestId;
    const focused = box.contains(document.activeElement) ? document.activeElement : null;
    const range = focused?.closest("[data-range]");
    if(!data) box.innerHTML = '<div class="hint">加载健康趋势…</div>';
    box.setAttribute("aria-busy", "true");
    try{
      const next = await api("/api/health/trend?days=" + P.days);
      if(!box.isConnected || current !== requestId) return;
      const restore = focused && document.activeElement === focused;
      data = next;
      paint();
      if(restore && range) box.querySelector("[data-range].on")?.focus({preventScroll:true});
      else if(restore && focused?.matches("[data-snap]")) box.querySelector("[data-snap]")?.focus({preventScroll:true});
    }catch(e){
      if(box.isConnected && current === requestId) box.innerHTML = empty("健康趋势读取失败", e.message);
    }finally{
      if(current === requestId) box.removeAttribute("aria-busy");
    }
  }

  await load();
}

/* ============ pages/dashboard.js：看板 ============ */
import { api, esc, fmtTime, toast, state, $ , lanOrigin } from "../core.js";
import { kpi, card, tag, led, skeletonRows, empty } from "../ui.js";

export default async function dashboard(root){
  root.innerHTML =
    '<div class="kpi-strip" id="kpis">' +
      Array.from({ length: 7 }).map(() => '<div class="kpi"><div class="k">…</div><div class="v">-</div></div>').join("") +
    "</div>" +
    card("快速开始",
      '<div class="quick-links">' +
        [["① 加源","导入源","粘贴订阅或上传文件","#/import"],
         ["② 检测","检测中心","单源检测 / 引擎扫描","#/stage"],
         ["③ 发布","客户端订阅","复制给电视 / 手机客户端","#/clients"]].map(function(s){
          return '<a class="card flat card-hover quick-link" href="' + s[3] + '">' +
            '<div class="hint">' + s[0] + "</div>" +
            '<div class="quick-link-title">' + s[1] + "</div>" +
            '<div class="hint quick-link-desc">' + s[2] + "</div></a>";
        }).join("") +
      "</div>" +
      '<div class="hint" style="margin-top:12px">导入后会自动检测本次新增源，结果在检测中心查看。</div>') +
    '<div class="dash-grid">' +
      '<div class="dash-col dash-recent">' + card("最近扫描", '<div id="jobBox"><div class="hint">读取中…</div></div>') + "</div>" +
      '<div class="dash-col dash-system">' + card("系统状态", '<div id="healthBox"><div class="hint">读取中…</div></div>') + "</div>" +
      '<div class="dash-col dash-todo">' + card("待处理", '<div id="todoBox"><div class="hint">读取中…</div></div>') + "</div>" +
    "</div>";

  let gov = null, st = null, job = null;
  try{
    const [g, s, j, hc] = await Promise.all([api("/api/governance"), api("/api/state"), api("/api/engine/scan"), api("/api/health/summary")]);
    gov = g; st = s; job = j; state.hc = hc;
    state.gov = g; state.job = j;
  }catch(e){
    $("#jobBox").innerHTML = empty("读取失败", e.message);
  }

  const sites = (st && st.sites) || [];
  const counts = (st && st.stage) || {};
  const hc = (state.hc && state.hc.counts) || {};
  const kpis = [
    kpi("源总数", sites.length, "info", "含 py / CMS / JS"),
    kpi("可用", hc.ok || 0, "ok", "已转正 " + (counts.promoted || 0)),
    kpi("可解析", hc.client || 0, "warn", "需客户端播放"),
    kpi("网盘", hc.pan || 0, "info", "客户端网盘解析"),
    kpi("失效", hc.dead || 0, (hc.dead || 0) > 0 ? "bad" : "", "未检测 " + (hc.untested || 0))
  ];
  if(hc.searchbad) kpis.push(kpi("搜索异常", hc.searchbad || 0, "bad", "搜索污染或不可用"));
  if(hc.unknown) kpis.push(kpi("待确认", hc.unknown || 0, "warn", "超时/限流不判死"));
  $("#kpis").innerHTML = kpis.join("");
  const meta = document.getElementById("metaSites");
  if(meta) meta.textContent = sites.length + " 源 · 可用 " + (hc.ok || 0);

  /* 最近扫描：状态 + 进度 + 三项摘要 + 底部操作，等高卡片内均衡分布 */
  const jb = $("#jobBox");
  let scanBody = "";
  if(job && job.job){
    const j2 = job.job, sum = job.summary || {};
    scanBody =
      '<div class="row" style="margin-bottom:10px">' + led(j2.running ? "busy" : "") +
        '<b>' + (j2.running ? "扫描中" : "空闲") + "</b>" +
        '<span class="hint">' + (j2.done || 0) + "/" + (j2.total || 0) + (j2.current ? " · " + esc(j2.current) : "") + "</span></div>" +
      '<div class="pbar"><i style="width:' + (j2.total ? Math.min(100, Math.round((j2.done || 0) * 100 / j2.total)) : 0) + '%"></i></div>' +
      '<div class="scan-metrics">' +
        '<div class="scan-metric"><span>引擎通过</span><b class="ok">' + (sum.engine_ok || 0) + "</b></div>" +
        '<div class="scan-metric"><span>可播</span><b class="ok">' + (sum.media_ok || 0) + "</b></div>" +
        '<div class="scan-metric"><span>总数</span><b>' + (sum.total || 0) + "</b></div>" +
      "</div>";
  } else {
    scanBody = '<div class="scan-empty"><b>还没有扫描记录</b><span>先到检测中心运行一次扫描，结果会显示在这里。</span></div>';
  }
  const scanUpdated = job && job.updated ? fmtTime(job.updated) : "";
  jb.innerHTML = scanBody +
    '<div class="scan-foot"><span class="hint">' + (scanUpdated ? "最近更新 " + scanUpdated : "尚未扫描") + "</span>" +
    '<a class="btn ghost sm" href="#/stage">去检测中心</a></div>';

  /* 系统状态 */
  const hb = $("#healthBox");
  const tests = [
    ["管理服务", true, lanOrigin().replace(/^https?:\/\//, "")],
    ["引擎配置", (st && st.stats && st.stats.sites) ? true : false, (st && st.stats && st.stats.sites) + " 个站"],
    ["发布视图", !!(st && st.publish), (st && st.publish && st.publish.published) + " 个已发布"],
    ["分流数据", !!(st && st.split && st.split.ts), st && st.split && st.split.ts ? fmtTime(st.split.ts) : "未同步"]
  ];
  hb.innerHTML = tests.map(([name, ok, desc]) =>
    '<div class="row" style="justify-content:space-between;padding:7px 0;border-bottom:1px solid var(--line)">' +
      '<span class="row" style="gap:8px">' + led(ok ? "on" : "bad") + esc(name) + "</span>" +
      '<span class="hint">' + esc(desc || "") + "</span></div>").join("");

  /* 浏览器嗅探（可选 sidecar）：状态行 + 入口，失败不影响看板 */
  const probeRow = document.createElement("div");
  probeRow.className = "row";
  probeRow.style.cssText = "justify-content:space-between;padding:7px 0;border-bottom:1px solid var(--line)";
  probeRow.innerHTML =
    '<span class="row" style="gap:8px"><span class="led idle"></span>浏览器嗅探（可选）</span>' +
    '<span class="row" style="gap:8px"><span class="hint">检测中…</span>' +
    '<a class="btn ghost sm" href="#/browser" title="查看探针状态 / 自动检测源">打开</a></span>';
  hb.appendChild(probeRow);
  api("/api/browser/status").then(s => {
    if(!probeRow.isConnected) return;
    const ledEl = probeRow.querySelector(".led");
    const stateEl = probeRow.querySelector(".hint");
    if(!ledEl || !stateEl) return;
    if(s.available){
      ledEl.className = "led on";
      stateEl.textContent = "探针已连接 · Playwright " + (s.playwright ? "就绪" : "未就绪");
    }else if(s.platform === "android"){
      ledEl.className = "led idle";
      const probe = s.configured ? "外部探针未连接" : "在线探针未启用";
      stateEl.textContent = probe + (s.parseBridgeConfigured ? " · 已配置解析桥" : " · 只检查能否取得播放地址，不验证实播");
    }else if(s.configured){
      ledEl.className = "led idle";
      stateEl.textContent = "已配置但未连接";
    }else{
      ledEl.className = "led idle";
      stateEl.textContent = "未启用（可选组件）";
    }
  }).catch(() => {
    if(!probeRow.isConnected) return;
    const ledEl = probeRow.querySelector(".led");
    const stateEl = probeRow.querySelector(".hint");
    if(ledEl) ledEl.className = "led idle";
    if(stateEl) stateEl.textContent = "状态未知（可选组件）";
  });

  /* 待处理 */
  const tb = $("#todoBox");
  const items = [];
  if(gov){
    if(gov.untested) items.push({ t:"未检测源 " + gov.untested + " 个", d:"去检测中心批量检测", href:"#/stage" });
    if(gov.dead) items.push({ t:"失效源 " + gov.dead + " 个", d:"占比 " + gov.dead_pct + "%", href:"#/library" });
    if(gov.searchbad) items.push({ t:"搜索异常源 " + gov.searchbad + " 个", d:"搜索污染/搜不到/搜索接口不可用，已隔离可恢复", href:"#/stage?f=searchbad" });
    if(gov.unknown) items.push({ t:"待确认源 " + gov.unknown + " 个", d:"超时/限流，不自动判死，稍后复测", href:"#/stage?f=unknown" });
    if(gov.engine_ok < 60) items.push({ t:"引擎可播不足 60", d:"当前 " + gov.engine_ok + " 个", href:"#/stage" });
  }
  tb.innerHTML = items.length ? items.map(it =>
    '<div class="row" style="justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--line)">' +
      '<div><b>' + esc(it.t) + '</b><div class="hint">' + esc(it.d) + "</div></div>" +
      '<a class="btn ghost sm" href="' + it.href + '">去处理</a></div>').join("")
    : empty("没有待处理项", "当前状态良好");
}

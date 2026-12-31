/* TVBox LAN · Apple HIG 备用方案预览（只读设计提案，不写入配置/不触发任务） */
const state = {
  screen: 'overview', appearance: 'light',
  q: '', filter: 'all', page: 1, size: 12,
  lib: null, libLoading: false, libError: '', libKey: '', libSeq: 0,
  data: null, dataLoading: false, dataError: '',
  stageMode: 'source', stageToggles: { deep: false, auto: true, real: false, js: false },
  settingsTab: 'net',
};
const LIB_FILTERS = [ ['all','全部'], ['ok','可用'], ['client','可解析'], ['pan','网盘'], ['dead','失效'], ['untested','未检测'] ];
const SET_TABS = [ ['net','网络与分流'], ['scan','扫描与实机'], ['publish','发布与通知'], ['source','源登录'], ['maint','维护'] ];
const SCREENS = {
  overview: ['概览', '源质量、任务与系统状态'],
  library: ['资源库', '浏览、筛选与查看源详情'],
  stage: ['检测中心', '源检测与真机实测'],
  settings: ['设置', '网络、扫描、发布与维护'],
};
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icon = (name, extra = '') => `<svg class="ico" aria-hidden="true" focusable="false" ${extra}><use href="#i-${name}"/></svg>`;
const chev = () => '<span class="chev" aria-hidden="true">›</span>';
function fmtTime(ts){
  const n = Number(ts); if(!n) return '—';
  const d = new Date(n > 1e12 ? n : n * 1000); if(isNaN(d.getTime())) return '—';
  try { return new Intl.DateTimeFormat('zh-CN', { month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false }).format(d); }
  catch(_) { return d.toLocaleString(); }
}
function statusClass(st){ return ({ ok:'ok', client:'warn', pan:'info', dead:'bad', untested:'idle' })[st] || 'idle'; }
function statusLabel(st){ return ({ ok:'可用', client:'可解析', pan:'网盘', dead:'失效', untested:'未检测' })[st] || st || '未检测'; }
function stageLabel(st){ return ({ promoted:'已转正', candidate:'候选', rejected:'已拒绝', plain:'普通' })[st] || '普通'; }
function initialOf(name){
  const s = String(name || '').trim();
  for (const ch of s) { if ((ch >= '0' && ch <= '9') || (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || (ch >= '\u4e00' && ch <= '\u9fff')) return ch.toUpperCase(); }
  return '源';
}
function toast(text){
  const box = $('#toasts'); if(!box) return;
  const el = document.createElement('div'); el.className = 'preview-toast'; el.textContent = text; box.appendChild(el);
  setTimeout(() => { try { el.remove(); } catch(_) {} }, 2800);
}
const previewToast = (what) => toast(`设计预览：不会${what || '执行该操作'}。`);

/* ---------- Sheet ---------- */
let activeSheet = null;
function closeSheet(){
  if(!activeSheet) return;
  const { wrap, opener } = activeSheet; activeSheet = null;
  document.removeEventListener('keydown', onSheetKey);
  wrap.remove();
  try { if(opener && opener.isConnected) opener.focus({ preventScroll:true }); } catch(_) {}
}
function onSheetKey(ev){ if(ev.key === 'Escape'){ ev.preventDefault(); closeSheet(); } }
function openSheet({ title, body, onOpen }){
  closeSheet();
  const opener = document.activeElement;
  const wrap = document.createElement('div'); wrap.className = 'pv-sheet-backdrop';
  wrap.innerHTML = `<section class="sheet pv-sheet" role="dialog" aria-modal="true" aria-label="${esc(title)}">` +
    '<div class="sheet-grabber" aria-hidden="true"></div>' +
    '<div class="pv-sheet-head"><h2>' + esc(title) + '</h2><button class="icon-button" type="button" data-sheet-close aria-label="关闭">' + icon('close') + '</button></div>' +
    '<div class="pv-sheet-body">' + body + '</div></section>';
  document.body.appendChild(wrap); activeSheet = { wrap, opener };
  document.addEventListener('keydown', onSheetKey);
  wrap.addEventListener('click', (ev) => { if(ev.target === wrap || ev.target.closest('[data-sheet-close]')) closeSheet(); });
  requestAnimationFrame(() => { try { const b = wrap.querySelector('[data-sheet-close]'); if(b) b.focus({ preventScroll:true }); } catch(_) {} });
  if(typeof onOpen === 'function') onOpen(wrap);
  return wrap;
}
function openInfoSheet(){
  const swatch = (name, color, note) => `<span class="pv-swatch"><i style="background:${color}"></i>${name}${note ? ' · ' + note : ''}</span>`;
  openSheet({ title: '关于这套 Apple 风格提案', body:
    '<p>这是基于 <b>Apple Human Interface Guidelines</b> 的独立设计提案，不替换当前深色控制台；页面为只读预览，数据来自本机服务，不会写入配置或启动任务。</p>' +
    '<div class="pv-sheet-list">' +
      '<div class="pv-detail-row"><span class="k">布局</span><span class="v">macOS 宽屏：260px 玻璃侧栏 + 52/60px 玻璃工具栏；窄屏切换为居中悬浮 Tab Bar</span></div>' +
      '<div class="pv-detail-row"><span class="k">层级</span><span class="v">内容层使用标准分组卡片；只有导航与工具栏使用 Liquid Glass 近似材质</span></div>' +
      '<div class="pv-detail-row"><span class="k">字体</span><span class="v">系统字体栈 · Body 17 / Headline 17 Semibold / Footnote 13 / Caption 12</span></div>' +
      '<div class="pv-detail-row"><span class="k">点击区域</span><span class="v">按钮、输入框、侧栏与 Tab 均 ≥44px；分段控件与开关扩展了命中区域</span></div>' +
      '<div class="pv-detail-row"><span class="k">无障碍</span><span class="v">焦点环 3px、支持减少动态效果 / 降低透明度 / 增强对比度；状态同时有文字和颜色</span></div>' +
      '<div class="pv-detail-row"><span class="k">外观</span><span class="v">正式接入后跟随系统外观；工具栏的浅色/深色切换仅用于本次预览评审</span></div>' +
    '</div>' +
    '<div class="pv-swatch-row">' + swatch('Accent', 'var(--accent)', '系统蓝') + swatch('Label', 'var(--label)') + swatch('Label 2', 'var(--label-2)') + swatch('Separator', 'var(--separator)') + swatch('Green', 'var(--green)') + swatch('Orange', 'var(--orange)') + swatch('Red', 'var(--red)') + '</div>' +
    '<p class="t-footnote">令牌与组件基线来自 apple-design 技能（apple-style.css），状态颜色只用于圆点/色带，文字始终使用语义 Label。</p>'
  });
}

/* ---------- 数据 ---------- */
async function getJSON(path){
  const res = await fetch(path, { cache: 'no-store', headers: { Accept: 'application/json' } });
  if(!res.ok) throw new Error('HTTP ' + res.status);
  return res.json();
}
async function loadData(force = false){
  if(state.dataLoading) return;
  if(state.data && !force) return;
  state.dataLoading = true; state.dataError = '';
  const safe = (p) => getJSON(p).catch(() => null);
  // 核心数据先到先渲染；浏览器探针与运行时检测较慢，稍后补上并静默刷新。
  const [gov, st, scan, settings, svc, dataloc, publish] = await Promise.all([
    safe('/api/governance'), safe('/api/state'), safe('/api/engine/scan'),
    safe('/api/settings'), safe('/api/service/status'), safe('/api/data-location'), safe('/api/publish'),
  ]);
  state.dataLoading = false;
  if(gov || st || settings){
    state.data = { gov, st, scan, settings, svc, dataloc, publish, browser: null, runtime: null, ts: Date.now() };
    if(['overview','stage','settings'].includes(state.screen)) renderScreen();
    Promise.all([safe('/api/browser/status'), safe('/api/runtime')]).then(([browser, runtime]) => {
      if(!state.data) return;
      state.data.browser = browser; state.data.runtime = runtime;
      const ae = document.activeElement;
      const editing = ae && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName);
      if(['overview','stage'].includes(state.screen) && !editing) renderScreen();
    });
  } else {
    state.dataError = '无法连接本机服务，请确认后台正在运行。';
    if(['overview','stage','settings'].includes(state.screen)) renderScreen();
  }
}
function currentLibKey(){ return [state.q || '', state.filter || 'all', state.page, state.size].join('|'); }
async function loadLibrary(){
  const seq = ++state.libSeq;
  const key = currentLibKey();
  state.libLoading = true; state.libError = ''; state.libKey = key;
  if(state.screen === 'library') paintLibrary();
  try {
    const qs = new URLSearchParams({ q: state.q || '', f: state.filter || 'all', sort: 'name', page: String(state.page), size: String(state.size) });
    const d = await getJSON('/api/library?' + qs.toString());
    if(seq !== state.libSeq) return;
    state.lib = d;
  } catch(e) {
    if(seq !== state.libSeq) return;
    state.libError = e.message || '读取失败';
  }
  state.libLoading = false;
  if(state.screen === 'library') paintLibrary();
  syncSearchInputs();
}
let searchTimer = null;
function scheduleLibrarySearch(){ clearTimeout(searchTimer); searchTimer = setTimeout(() => loadLibrary(), 180); }
function syncSearchInputs(){
  const t = $('#toolSearch'); if(t && document.activeElement !== t) t.value = state.q || '';
  const l = $('#libSearch'); if(l && document.activeElement !== l) l.value = state.q || '';
}
function loadingBlock(text){ return `<div class="card"><div class="pv-loading"><span class="spinner" aria-hidden="true"></span>${esc(text || '正在读取本机数据…')}</div></div>`; }
function errorBlock(text, retry, retryKind){ return `<div class="card"><div class="pv-empty"><b>读取失败</b><span>${esc(text || '请确认后台服务正在运行')}</span><button class="btn btn--tinted" type="button" data-retry="${retryKind || 'data'}">${esc(retry || '重试')}</button></div></div>`; }

/* ---------- 概览 ---------- */
function renderOverview(el){
  if(!state.data){
    el.innerHTML = state.dataError ? errorBlock(state.dataError, '重新读取', 'data') : loadingBlock('正在读取本机数据…');
    if(!state.dataError && !state.dataLoading) loadData();
    return;
  }
  const d = state.data, gov = d.gov || {}, st = d.st || {}, scan = d.scan || {}, browser = d.browser || {};
  const total = Number(gov.total ?? (st.stats && st.stats.sites) ?? 0) || 0;
  const counts = { ok:Number(gov.ok||0), client:Number(gov.client||0), pan:Number(gov.pan||0), dead:Number(gov.dead||0), searchbad:Number(gov.searchbad||0), unknown:Number(gov.unknown||0), untested:Number(gov.untested||0) };
  const tested = Number(gov.tested ?? 0) || 0;
  const statuses = [
    { key:'ok', label:'可用', color:'var(--green)' },
    { key:'client', label:'可解析', color:'var(--accent)' },
    { key:'pan', label:'网盘', color:'var(--indigo)' },
    { key:'dead', label:'失效', color:'var(--red)' },
    { key:'searchbad', label:'搜索异常', color:'var(--orange)' },
    { key:'unknown', label:'待确认', color:'var(--yellow)' },
    { key:'untested', label:'未检测', color:'var(--gray)' },
  ];
  const segs = statuses.filter(s => counts[s.key] > 0).map(s => `<span style='width:${total ? (counts[s.key] / total * 100).toFixed(2) : 0}%;background:${s.color}' title='${esc(s.label)} ${counts[s.key]}'></span>`).join('');
  const legend = statuses.map(s => `<div class='legend-item'><i class='legend-dot' style='background:${s.color}'></i><span class='legend-label'>${esc(s.label)}</span><span class='legend-count'>${counts[s.key]}</span></div>`).join('');
  const aria = '源状态分布：' + statuses.map(s => `${s.label} ${counts[s.key]}`).join('，');
  const healthHtml =
    `<section class='card health-card' aria-labelledby='healthTitle'>` +
      `<div class='card-head'><div><div class='card-eyebrow'>健康概览</div><h2 class='card-title' id='healthTitle'>资料库状态</h2></div>` +
      `<div class='health-meta'><span class='tag-soft'><i class='status-dot ok'></i>已检测 ${tested}</span><span class='tag-soft'><i class='status-dot idle'></i>未检测 ${counts.untested}</span></div></div>` +
      `<div class='health-hero'><div class='health-total'><span class='num'>${total}</span><span class='unit'>个源</span><span class='t-subhead t-secondary'>含 py / CMS / JS</span></div>` +
      `<div class='health-ribbon-wrap'><div class='health-ribbon' role='img' aria-label='${esc(aria)}'>${segs || '<span style="width:100%;background:var(--fill)"></span>'}</div>` +
      `<div class='health-ribbon-label'><span>${counts.ok} 可用</span><span>${counts.untested} 尚未检测</span></div></div></div>` +
      `<div class='health-legend'>${legend}</div>` +
    `</section>`;
  const quickDefs = [
    { title:'检测中心', desc:'运行一键检测，查看引擎与真机结果', icon:'scan', color:'var(--accent)', screen:'stage' },
    { title:'资源库', desc:`浏览 ${total} 个源，按状态筛选与搜索`, icon:'library', color:'var(--indigo)', screen:'library' },
    { title:'导入源', desc:'添加蜘蛛源、订阅链接或上传压缩包', icon:'download', color:'var(--green)', preview:'导入源页面在此预览中未展开' },
    { title:'客户端订阅', desc:'复制给电视、手机与空壳客户端的接口', icon:'client', color:'var(--orange)', preview:'客户端订阅页面在此预览中未展开' },
  ];
  const quickHtml = quickDefs.map(q => {
    const attrs = q.screen ? `data-screen='${q.screen}'` : `data-preview-toast='设计预览：${esc(q.preview)}。'`;
    return `<button class='list-row preview-row' type='button' ${attrs}><span class='row-icon' style='color:${q.color}'>${icon(q.icon)}</span><span class='row-text'><span class='row-title'>${esc(q.title)}</span><span class='row-sub'>${esc(q.desc)}</span></span><span class='row-trailing'>${chev()}</span></button>`;
  }).join('');
  const job = scan.job || {}, sum = scan.summary || {};
  const running = !!job.running, done = Number(job.done || 0), jobTotal = Number(job.total || 0);
  const pct = jobTotal ? Math.min(100, Math.round(done / jobTotal * 100)) : 0;
  const scanHtml =
    `<section class='card scan-card' aria-labelledby='scanTitle'>` +
      `<div class='scan-status'><i class='status-dot ${running ? 'warn' : 'ok'}'></i><b id='scanTitle'>${running ? '扫描中' : '空闲'}</b><span class='t-footnote'>${done}/${jobTotal}${job.current ? ' · ' + esc(job.current) : ''}</span></div>` +
      `<div class='pv-progress' role='progressbar' aria-label='最近扫描进度' aria-valuemin='0' aria-valuemax='100' aria-valuenow='${pct}'><i style='width:${pct}%'></i></div>` +
      `<div class='scan-metrics'>` +
        `<div class='scan-metric'><span class='label'>引擎通过</span><b>${Number(sum.engine_ok || 0)}</b></div>` +
        `<div class='scan-metric'><span class='label'>可播</span><b>${Number(sum.media_ok || 0)}</b></div>` +
        `<div class='scan-metric'><span class='label'>总数</span><b>${Number(sum.total || 0)}</b></div>` +
      `</div>` +
      `<div class='scan-foot'><span class='t-footnote'>${scan.updated ? '最近更新 ' + fmtTime(scan.updated) : '尚未扫描'}</span><button class='link-action' type='button' data-screen='stage'>去检测中心${chev()}</button></div>` +
    `</section>`;
  const splitTs = st.stats && st.stats.splitTs;
  const published = Number((st.publish && st.publish.published) ?? (d.publish && d.publish.published) ?? 0) || 0;
  const browserOn = !!browser.available;
  const browserNote = browser.platform === 'android' && !browserOn
    ? (browser.parseBridgeConfigured ? '已配置解析桥' : '只检查能否取得播放地址，不验证实播') + ' · WebView 仅离线自检'
    : '可选组件 · 媒体候选不代表实播成功';
  const sysBase = [
    { label:'管理服务', value: location.host, dot:'ok' },
    { label:'引擎配置', value: `${Number((st.stats && st.stats.sites) ?? total) || 0} 个站`, dot:'ok' },
    { label:'发布视图', value: `${published} 个已发布`, dot:'ok' },
    { label:'分流数据', value: splitTs ? fmtTime(splitTs) : '未同步', dot: splitTs ? 'ok' : 'warn' },
  ];
  let sysHtml = sysBase.map(r => `<div class='list-row preview-row static'><span class='row-text'><span class='row-title' style='display:flex;align-items:center;gap:9px'><i class='status-dot ${r.dot}'></i>${esc(r.label)}</span></span><span class='row-trailing'>${esc(r.value)}</span></div>`).join('');
  sysHtml += `<div class='list-row preview-row static'><span class='row-text'><span class='row-title'>浏览器嗅探</span><span class='row-sub'>${browserNote}</span></span><span class='row-trailing'><span class='status-pill'><i class='status-dot ${browserOn ? 'ok' : 'idle'}'></i>${browserOn ? '可用' : (browser.configured ? '未连接' : '未启用')}</span><button class='link-action' type='button' data-preview-toast='设计预览：浏览器嗅探页面未展开。'>打开${chev()}</button></span></div>`;
  const pending = [];
  if(gov.untested) pending.push({ title:`未检测源 ${gov.untested} 个`, sub:'去检测中心批量检测', screen:'stage' });
  if(gov.searchbad) pending.push({ title:`搜索异常源 ${gov.searchbad} 个`, sub:'搜索污染 / 搜不到，已隔离可恢复', screen:'stage' });
  if(gov.unknown) pending.push({ title:`待确认源 ${gov.unknown} 个`, sub:'超时 / 限流，不判死，稍后复测', screen:'stage' });
  if(Number(gov.engine_ok || 0) < 60) pending.push({ title:'引擎可播不足 60', sub:`当前 ${Number(gov.engine_ok || 0)} 个`, screen:'stage' });
  if(gov.dead) pending.push({ title:`失效源 ${gov.dead} 个`, sub:'建议清理或保留观察', screen:'library' });
  const pendingHtml = pending.length ? pending.map(it => `<button class='list-row preview-row' type='button' data-screen='${it.screen}'><span class='row-text'><span class='row-title'>${esc(it.title)}</span><span class='row-sub'>${esc(it.sub)}</span></span><span class='row-trailing'>去处理${chev()}</span></button>`).join('') : `<div class='pv-empty'><b>没有待处理项</b><span>当前状态良好。</span></div>`;
  el.innerHTML = healthHtml +
    `<div class='preview-grid cols-2'>` +
      `<div class='preview-col'><h2 class='section-title'>快速开始</h2><div class='list'>${quickHtml}</div></div>` +
      `<div class='preview-col'><h2 class='section-title'>最近扫描</h2>${scanHtml}</div>` +
      `<div class='preview-col'><h2 class='section-title'>系统状态</h2><div class='list'>${sysHtml}</div></div>` +
      `<div class='preview-col'><h2 class='section-title'>待处理</h2><div class='list'>${pendingHtml}</div></div>` +
    `</div>`;
}

/* ---------- 资源库 ---------- */
function renderLibrary(el){
  el.innerHTML =
    `<div class='section-head'><div><h2 class='section-title' style='margin:0 0 2px'>源列表</h2><div class='section-sub'>按状态筛选，点击一行查看详情</div></div></div>` +
    `<div class='lib-controls'><label class='lib-search-wrap'>${icon('search')}<input id='libSearch' type='search' placeholder='搜索名称或 key…' value='${esc(state.q)}' autocomplete='off' aria-label='搜索资源库'></label></div>` +
    `<div class='lib-filters'><div class='segmented' role='group' aria-label='按状态筛选'>${LIB_FILTERS.map(([id,label]) => `<button type='button' data-lib-filter='${id}' aria-pressed='${id === state.filter}'>${label}</button>`).join('')}</div><span class='lib-count' id='libCount'>…</span></div>` +
    `<div id='libResults'></div><div id='libPager'></div>`;
  const libSearch = $('#libSearch');
  if(libSearch){
    libSearch.addEventListener('input', () => { state.q = libSearch.value; syncSearchInputs(); state.page = 1; scheduleLibrarySearch(); });
    libSearch.addEventListener('keydown', ev => { if(ev.key === 'Enter'){ ev.preventDefault(); state.q = libSearch.value; state.page = 1; loadLibrary(); } });
  }
  paintLibrary();
  if(!state.libLoading && state.libKey !== currentLibKey()) loadLibrary();
}
function siteRowHtml(it){
  const st = it.status || 'untested', dot = statusClass(st);
  const health = (typeof it.healthScore === 'number' && it.healthScore > 0) ? ' · 健康度 ' + Math.round(it.healthScore * 100) + '%' : '';
  return `<button class='list-row preview-row' type='button' data-site-key='${esc(it.key || '')}'>` +
    `<span class='row-icon status-${dot}' aria-hidden='true'>${esc(initialOf(it.name || it.key))}</span>` +
    `<span class='row-text'><span class='row-title'>${esc(it.name || it.key || '未命名源')}</span><span class='row-sub'>${esc(it.key || '')} · ${esc(stageLabel(it.stage))}${health}</span></span>` +
    `<span class='row-trailing'><span class='status-pill'><i class='status-dot ${dot}'></i>${esc(statusLabel(st))}</span>${chev()}</span>` +
  `</button>`;
}
function paintLibrary(){
  if(state.screen !== 'library') return;
  $$('[data-lib-filter]').forEach(b => b.setAttribute('aria-pressed', b.dataset.libFilter === state.filter ? 'true' : 'false'));
  const countEl = $('#libCount'), res = $('#libResults'), pager = $('#libPager');
  const lib = state.lib;
  if(countEl) countEl.textContent = state.libLoading ? '正在更新…' : (lib ? `共 ${Number(lib.total || 0)} 个源 · 第 ${Number(lib.page || 1)} / ${Number(lib.pageCount || 1)} 页` : '');
  if(!res) return;
  if(state.libError){
    res.innerHTML = `<div class='list'><div class='pv-empty'><b>读取资源库失败</b><span>${esc(state.libError)}</span><button class='btn btn--tinted' type='button' data-retry='library'>重试</button></div></div>`;
    if(pager) pager.innerHTML = ''; return;
  }
  if(!lib){
    res.innerHTML = `<div class='list'><div class='pv-loading'><span class='spinner' aria-hidden='true'></span>正在读取资源库…</div></div>`;
    if(pager) pager.innerHTML = ''; return;
  }
  const items = lib.items || [];
  if(!items.length){
    res.innerHTML = `<div class='list'><div class='pv-empty'><b>没有匹配的源</b><span>试试换一个关键词或状态筛选。</span></div></div>`;
    if(pager) pager.innerHTML = ''; return;
  }
  res.innerHTML = `<div class='list library-list'>${items.map(siteRowHtml).join('')}</div>`;
  if(pager){
    const page = Number(lib.page || 1), pages = Number(lib.pageCount || 1);
    pager.innerHTML = pages > 1 ? `<div class='library-pager'><button class='btn btn--tinted' type='button' data-lib-page='${page - 1}' ${page <= 1 ? 'disabled' : ''}>上一页</button><span class='t-footnote'>第 ${page} / ${pages} 页</span><button class='btn btn--tinted' type='button' data-lib-page='${page + 1}' ${page >= pages ? 'disabled' : ''}>下一页</button></div>` : '';
  }
}
function setLibraryFilter(id){ state.filter = id; state.page = 1; loadLibrary(); }
function goLibraryPage(n){ if(!n || n < 1) return; state.page = n; loadLibrary(); }
function showSite(key){
  const it = ((state.lib && state.lib.items) || []).find(x => String(x.key) === String(key));
  if(!it) return;
  const rows = [
    ['名称', it.name || '—'], ['标识', it.key || '—'], ['可用状态', statusLabel(it.status)], ['阶段', stageLabel(it.stage)],
  ];
  if(it.healthScore != null) rows.push(['健康分', Math.round((Number(it.healthScore) || 0) * 100) + '%']);
  if(it.healthStatus) rows.push(['健康状态', String(it.healthStatus)]);
  if(it.tag) rows.push(['来源', String(it.tag)]);
  if(it.importedAt) rows.push(['导入时间', fmtTime(it.importedAt)]);
  const body = `<div class='pv-sheet-list'>${rows.map(([k, v]) => `<div class='pv-detail-row'><span class='k'>${esc(k)}</span><span class='v'>${esc(v)}</span></div>`).join('')}</div>` +
    `<div class='option-actions'><a class='btn btn--prominent' href='/app#/library?q=${encodeURIComponent(it.key || '')}' target='_blank' rel='noopener'>在现方案中查看</a><button class='btn btn--tinted' type='button' data-sheet-close>关闭</button></div>`;
  openSheet({ title: it.name || it.key || '源详情', body });
}

/* ---------- 检测中心 ---------- */
function renderStage(el){
  if(!state.data){
    el.innerHTML = state.dataError ? errorBlock(state.dataError, '重新读取', 'data') : loadingBlock('正在读取检测状态…');
    if(!state.dataError && !state.dataLoading) loadData();
    return;
  }
  const d = state.data, scan = d.scan || {}, gov = d.gov || {}, st = d.st || {}, settings = d.settings || {}, tv = settings.tv || {}, l5 = st.l5 || {}, browser = d.browser || {};
  const job = scan.job || {}, sum = scan.summary || {};
  const running = !!job.running;
  const seg = `<div class='stage-top'><div class='segmented' role='group' aria-label='检测模式'><button type='button' data-stage-mode='source' aria-pressed='${state.stageMode === 'source'}'>源检测</button><button type='button' data-stage-mode='device' aria-pressed='${state.stageMode === 'device'}'>真机测试</button></div><span class='preview-note'>设计预览 · 不会启动检测</span></div>`;
  const health = `<section class='card'><div class='card-head'><div><div class='card-eyebrow'>最近一次扫描</div><h2 class='card-title'>扫描概况</h2></div><span class='status-pill'><i class='status-dot ${running ? 'warn' : 'ok'}'></i>${running ? '扫描中' : '空闲'}</span></div>` +
    `<div class='stage-health'>` +
      `<div class='scan-metric'><span class='label'>引擎通过</span><b class='value'>${Number(sum.engine_ok || 0)}</b></div>` +
      `<div class='scan-metric'><span class='label'>可播</span><b class='value'>${Number(sum.media_ok || 0)}</b></div>` +
      `<div class='scan-metric'><span class='label'>扫描总数</span><b class='value'>${Number(sum.total || 0)}</b></div>` +
      `<div class='scan-metric'><span class='label'>已检测源</span><b class='value'>${Number(gov.tested || 0)}</b></div>` +
    `</div>` +
    `<div class='scan-foot'><span class='t-footnote'>${scan.updated ? '最近更新 ' + fmtTime(scan.updated) : '尚未扫描'}</span><span class='preview-note'>浏览器嗅探${browser.available ? '可用' : (browser.configured ? '未连接' : '未启用')}</span></div>` +
  `</section>`;
  let body = '';
  if(state.stageMode === 'source'){
    const opts = [
      ['deep', '深度复核', '对未通过的源补查分类 / 详情 / 播放'],
      ['auto', '自动转正', '检测通过的候选源自动发布'],
      ['real', '真机实测', '逐源推送真实播放，较慢'],
      ['js', 'JS 预检', '运行 JS / Conflux 源首页测试'],
    ];
    const rows = opts.map(([k, t, desc]) => `<div class='option-row'><div class='option-text'><div class='option-title'>${esc(t)}</div><div class='option-desc'>${esc(desc)}</div></div><button class='switch' type='button' role='switch' aria-checked='${state.stageToggles[k] ? 'true' : 'false'}' aria-label='${esc(t)}' data-option='${k}'></button></div>`).join('');
    body = `<section class='card'><div class='card-head'><div><div class='card-eyebrow'>一键检测</div><h2 class='card-title'>检测选项</h2><p class='card-sub'>基础 CMS 直连始终执行；下面按需附加，互不影响。</p></div></div>${rows}<div class='option-actions'><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会启动检测任务。'>开始一键检测</button><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：高级工具在此未展开。'>高级工具</button></div></section>`;
  } else {
    const autoTv = !!tv.auto_tv;
    body = `<section class='card'><div class='card-head'><div><div class='card-eyebrow'>真机实测</div><h2 class='card-title'>电视 / 模拟器连接</h2></div></div>` +
      `${fieldWrap('电视或模拟器 ADB 地址', `<input value='${esc(tv.host || '')}' placeholder='192.168.100.158 或 127.0.0.1:5556'>`)}` +
      `${fieldWrap('实测客户端', `<select><option value='fongmi' ${(tv.client || 'fongmi') === 'fongmi' ? 'selected' : ''}>TVBox / FongMi</option><option value='arcane' ${tv.client === 'arcane' ? 'selected' : ''}>ArcaneTV</option></select>`)}` +
      `<div class='option-row'><div class='option-text'><div class='option-title'>一键检测时自动做真机实测</div><div class='option-desc'>每次最多 ${Number(tv.max_tv || 6)} 个，逐源推送真实播放。</div></div><button class='switch' type='button' role='switch' aria-checked='${autoTv ? 'true' : 'false'}' aria-label='一键检测时自动做真机实测' data-toggle-switch></button></div>` +
      `<pre class='mono-block'>docker run -d --name tvbox-android --device /dev/kvm --privileged -p 5556:5555 -p 6081:6080 -e EMULATOR_DEVICE=&quot;Samsung Galaxy S10&quot; -e WEB_VNC=true budtmo/docker-android:emulator_11.0</pre>` +
      `<div class='option-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会测试真机连接。'>测试连接</button><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存真机配置。'>保存</button></div></section>`;
  }
  const l5ok = Number(l5.ok || 0), l5total = Number(l5.total || 0);
  const l5strip = `<section class='card strip-card'><div class='strip-main'><span class='strip-title'>L5 实机</span><span class='tag-soft'><i class='status-dot ok'></i>可播 ${l5ok}</span><span class='tag-soft'><i class='status-dot idle'></i>已记录 ${l5total}</span><span class='t-footnote'>真机实测记录会进入「实机版」接口。</span></div><div class='strip-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：真机记录页面在此预览中未展开。'>去真机记录</button></div></section>`;
  el.innerHTML = seg + health + body + l5strip;
}

/* ---------- 设置 ---------- */
function settingsHead(eyebrow, title, sub = ''){
  return `<div class='card-head'><div><div class='card-eyebrow'>${esc(eyebrow)}</div><h2 class='card-title'>${esc(title)}</h2>${sub ? `<p class='card-sub'>${esc(sub)}</p>` : ''}</div></div>`;
}
function fieldWrap(label, control, hint = ''){
  return `<label class='form-field'><span>${esc(label)}</span>${control}${hint ? `<div class='form-hint'>${hint}</div>` : ''}</label>`;
}
function tagSoft(text, dot = 'idle'){ return `<span class='tag-soft'><i class='status-dot ${dot}'></i>${esc(text)}</span>`; }
function switchHtml(label, on, attr = 'data-toggle-switch'){ return `<button class='switch' type='button' role='switch' aria-checked='${on ? 'true' : 'false'}' aria-label='${esc(label)}' ${attr}></button>`; }
function inlineCheck(label, on){ return `<label class='inline-check'><input type='checkbox' ${on ? 'checked' : ''}>${esc(label)}</label>`; }
function stripCard(title, mainHtml, actionsHtml){
  return `<section class='card strip-card wide'><div class='strip-main'><span class='strip-title'>${esc(title)}</span>${mainHtml}</div><div class='strip-actions'>${actionsHtml}</div></section>`;
}
async function postJSON(path, body){
  const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  let data = {}; try { data = await res.json(); } catch(_) {}
  if(!res.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + res.status));
  return data;
}
function openDirSheet(){
  const inp = $('#appleDataDir');
  const currentRoot = (state.data && state.data.dataloc && state.data.dataloc.current) || '';
  const start = (inp && inp.value.trim()) || currentRoot || '';
  openSheet({ title: '选择宿主机文件夹', body:
    `<div class='dir-sheet'><div class='data-dir-row'><button class='btn btn--tinted' type='button' id='appleDirUp' disabled>↑ 上一级</button><input id='appleDirPath' class='apple-dir-path' aria-label='当前文件夹路径' value='${esc(start)}'><button class='btn btn--tinted' type='button' id='appleDirGo'>前往</button></div><div class='quick-fill-row' id='appleDirQuick'></div><div id='appleDirList'><div class='pv-loading'><span class='spinner' aria-hidden='true'></span>正在读取…</div></div><div class='option-actions'><button class='btn btn--prominent' type='button' id='appleDirPick'>选择此文件夹</button><button class='btn btn--tinted' type='button' data-sheet-close>取消</button></div></div>`,
    onOpen: (wrap) => {
      const root = wrap.querySelector('.pv-sheet-body');
      const pathEl = root.querySelector('#appleDirPath'), upBtn = root.querySelector('#appleDirUp'), listEl = root.querySelector('#appleDirList'), quickEl = root.querySelector('#appleDirQuick');
      let cur = '', lastParent = '', loading = false;
      async function go(path, fallbackTo){
        if(loading) return; loading = true;
        try {
          const r = await postJSON('/api/data-location/browse', { path: path || '' });
          cur = r.path || ''; lastParent = r.parent || '';
          pathEl.value = cur; upBtn.disabled = !lastParent;
          quickEl.innerHTML = (r.quick || []).slice(0, 10).map(q => `<button class='chip' type='button' data-dir-go='${esc(q.path)}'>${esc(q.label)}</button>`).join('');
          quickEl.querySelectorAll('[data-dir-go]').forEach(b => b.addEventListener('click', () => go(b.getAttribute('data-dir-go'))));
          const dirs = r.dirs || [];
          listEl.innerHTML = `<div class='list dir-list'>` + (dirs.length ? dirs.map(d => `<button class='list-row preview-row' type='button' data-dir-enter='${esc(d.path)}'><span class='row-icon' style='color:var(--accent)'>${icon('folder')}</span><span class='row-text'><span class='row-title'>${esc(d.name)}</span></span><span class='row-trailing'>${chev()}</span></button>`).join('') : `<div class='pv-empty'><b>此文件夹下没有子文件夹</b><span>可以直接点击「选择此文件夹」。</span></div>`) + `</div>`;
          listEl.querySelectorAll('[data-dir-enter]').forEach(b => b.addEventListener('click', () => go(b.getAttribute('data-dir-enter'))));
          if(r.truncated) toast('子文件夹较多，仅显示前 300 个。');
        } catch(e) {
          if(fallbackTo && path !== fallbackTo){ loading = false; await go(fallbackTo, ''); return; }
          toast(e.message || '读取文件夹失败'); pathEl.value = cur;
          if(!cur) listEl.innerHTML = `<div class='pv-empty'><b>无法打开此文件夹</b><span>${esc(e.message || '')}</span></div>`;
        } finally { loading = false; }
      }
      upBtn.addEventListener('click', () => { if(lastParent) go(lastParent); });
      const goPath = () => go(pathEl.value.trim());
      root.querySelector('#appleDirGo').addEventListener('click', goPath);
      pathEl.addEventListener('keydown', ev => { if(ev.key === 'Enter'){ ev.preventDefault(); goPath(); } });
      root.querySelector('#appleDirPick').addEventListener('click', () => { if(!cur){ toast('请先打开一个文件夹'); return; } if(inp) inp.value = cur; closeSheet(); toast('已填入目录：' + cur); });
      go(start, currentRoot);
    }
  });
}
function settingsNetHtml(d){
  const st = d.settings || {}, net = st.net || {}, js = st.js || {};
  const netCard = `<section class='card'>${settingsHead('出网', '网络')}${fieldWrap('代理地址（留空＝用分流配置）', `<input value='${esc(net.proxy_url || '')}' placeholder='http://user:pass@192.168.100.2:7890'>`)}<p class='form-hint'>当前模式：${net.mode === 'override' ? '自定义覆盖' : '默认配置'}。代理用于引擎请求与出网测试。</p><div class='settings-card-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会测试出网。'>测试出网</button><span class='spacer'></span><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存网络设置。'>保存</button></div></section>`;
  const jsCard = `<section class='card'>${settingsHead('执行器', 'JS 执行器（可选）')}${fieldWrap('远程 JS 执行器地址', `<input value='${esc(js.dev_url || '')}' placeholder='例如 http://192.168.100.5:18097'>`)}${fieldWrap('JS 执行器令牌（对应 JSDEV_TOKEN）', `<input type='password' value='${esc(js.token || '')}' placeholder='未设置令牌可留空'>`)}<p class='form-hint'>默认使用 JS_DEV 配置的本机执行器；需要覆盖时再填局域网 tvbox-jsdev 地址，留空并保存即恢复本机执行器。</p><div class='settings-card-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会复制诊断信息。'>复制诊断</button><span class='spacer'></span><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存 JS 执行器配置。'>保存并测试</button></div></section>`;
  const splits = (d.st && d.st.stats && d.st.stats.splits) || {}, splitTs = d.st && d.st.stats && d.st.stats.splitTs;
  const split = stripCard('分流', tagSoft('直连 ' + Number(splits.direct || 0)) + tagSoft('代理 ' + Number(splits.proxy || 0)) + tagSoft('未知 ' + Number(splits.unknown || 0)) + `<span class='t-footnote'>最近刷新：${splitTs ? fmtTime(splitTs) : '未同步'}</span>`, `<button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会刷新分流数据。'>立即刷新</button><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：定时任务页面未展开。'>定时任务</button>`);
  return netCard + jsCard + split;
}
function settingsScanHtml(d){
  const st = d.settings || {}, scan = st.scan || {}, crawl = st.crawl || {}, tv = st.tv || {};
  const scanCard = `<section class='card'>${settingsHead('计划任务', '扫描与恢复')}${fieldWrap('引擎自动扫描间隔（小时）', `<input type='number' value='${esc(scan.auto_hours ?? 6)}'>`, `默认 ${esc(scan.default_hours || 6)} 小时 · 引擎超时 ${esc(scan.engine_timeout || 120)}s · 深度并发 ${esc(scan.deep_workers || 4)}`)}${fieldWrap('订阅爬取间隔（小时）', `<input type='number' value='${esc(crawl.interval_hours ?? 12)}'>`)}${fieldWrap('暂停后自动探活恢复（小时，0＝不恢复）', `<input type='number' value='${esc(crawl.auto_resume_hours ?? 24)}'>`)}${fieldWrap('连续失败多少次自动暂停（0＝不暂停）', `<input type='number' value='${esc(crawl.max_fails ?? 5)}'>`)}${fieldWrap('每 N 次爬取清理失效源（0＝关闭）', `<input type='number' value='${esc(crawl.prune_every ?? 0)}'>`)}<div class='settings-card-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：定时任务页面未展开。'>定时任务</button><span class='spacer'></span><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存扫描设置。'>保存</button></div></section>`;
  const tvCard = `<section class='card'>${settingsHead('真机实测', '电视 / 模拟器')}${fieldWrap('电视或模拟器 ADB 地址', `<input value='${esc(tv.host || '')}' placeholder='192.168.100.158 或 127.0.0.1:5556'>`)}${fieldWrap('实测客户端', `<select><option value='fongmi' ${(tv.client || 'fongmi') === 'fongmi' ? 'selected' : ''}>TVBox / FongMi</option><option value='arcane' ${tv.client === 'arcane' ? 'selected' : ''}>ArcaneTV</option></select>`)}<div class='option-row'><div class='option-text'><div class='option-title'>一键检测时自动做真机实测</div><div class='option-desc'>每次最多 ${Number(tv.max_tv || 6)} 个，逐源推送真实播放。</div></div>${switchHtml('一键检测时自动做真机实测', !!tv.auto_tv)}</div><pre class='mono-block'>docker run -d --name tvbox-android --device /dev/kvm --privileged -p 5556:5555 -p 6081:6080 -e EMULATOR_DEVICE=&quot;Samsung Galaxy S10&quot; -e WEB_VNC=true budtmo/docker-android:emulator_11.0</pre><div class='settings-card-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会测试真机连接。'>测试连接</button><span class='spacer'></span><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存真机配置。'>保存</button></div></section>`;
  const l5 = (d.st && d.st.l5) || {};
  const l5strip = stripCard('L5 实机', tagSoft('可播 ' + Number(l5.ok || 0), 'ok') + tagSoft('已记录 ' + Number(l5.total || 0)) + `<span class='t-footnote'>真机实测记录会进入「实机版」接口。</span>`, `<button class='btn btn--tinted' type='button' data-preview-toast='设计预览：真机记录页面未展开。'>去真机记录</button>`);
  return scanCard + tvCard + l5strip;
}
function settingsPublishHtml(d){
  const st = d.settings || {}, tg = st.tg || {};
  const publish = (d.publish && (d.publish.publish || d.publish)) || {};
  const modes = [['playable', '可播（最严，实测媒体通过）'], ['healthy', '健康（存活检测通过）'], ['all', '全部（不过滤）']];
  const pubCard = `<section class='card'>${settingsHead('发布', '发布策略')}${fieldWrap('过滤模式', `<select>${modes.map(([v, l]) => `<option value='${v}' ${(publish.mode || 'playable') === v ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`)}<div class='option-row'><div class='option-text'><div class='option-title'>丢弃规则</div><div class='option-desc'>按状态过滤进入发布视图的源</div></div></div><div style='display:flex;flex-wrap:wrap;gap:0 18px'>${inlineCheck('丢弃失效', !!publish.dropDead)}${inlineCheck('丢弃不可播', !!publish.dropUnplayable)}${inlineCheck('丢弃弱源', !!publish.dropWeak)}${inlineCheck('丢弃高风险', !!publish.dropRisky)}</div><div class='option-row'><div class='option-text'><div class='option-title'>自动转正</div><div class='option-desc'>连续 7 天 × 3 次稳定后自动转正</div></div>${switchHtml('自动转正', false)}</div><div class='settings-card-actions'><span class='spacer'></span><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存或发布。'>保存并发布</button></div></section>`;
  const tgCard = `<section class='card'>${settingsHead('通知', 'Telegram')}<div class='option-row'><div class='option-text'><div class='option-title'>启用扫描结果通知</div><div class='option-desc'>扫描完成后推送一条汇总</div></div>${switchHtml('启用扫描结果通知', !!tg.enabled)}</div>${fieldWrap('Bot Token', `<input value='${esc(tg.bot_token || '')}' placeholder='123456:ABC-DEF…'>`)}${fieldWrap('Chat ID', `<input value='${esc(tg.chat_id || '')}' placeholder='-1001234567890 或 私聊 id'>`)}<p class='form-hint'>保存后，引擎 / CMS / 深度扫描完成时会推送汇总。</p><div class='settings-card-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会发送测试通知。'>发送测试</button><span class='spacer'></span><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存通知配置。'>保存</button></div></section>`;
  return pubCard + tgCard;
}
function settingsSourceHtml(d){
  const sites = (d.st && d.st.sites) || [];
  const credCard = `<section class='card'>${settingsHead('登录凭据', '源 Cookie')}${fieldWrap('源', `<select>${sites.slice(0, 80).map(s => `<option>${esc(s.name || s.key)}</option>`).join('')}</select>`)}${fieldWrap('Cookie（整段粘贴）', `<textarea rows='3' placeholder='a=1; b=2'></textarea>`)}<p class='form-hint'>凭据仅保存在本机，页面不回显已保存内容。</p><div class='settings-card-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会测试凭据。'>测试</button><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会清除凭据。'>清除</button><span class='spacer'></span><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存凭据。'>保存</button></div></section>`;
  const qrCard = `<section class='card'>${settingsHead('扫码登录', 'B站 / 网盘')}<p class='form-hint' style='margin-top:0'>B站 / 网盘类源需要在手机上扫码登录。</p><div class='qr-stage'><span>选择「凭据」中的源后，点击下方按钮生成登录二维码。</span></div><div class='settings-card-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会生成二维码。'>生成 B站二维码</button></div></section>`;
  return credCard + qrCard;
}
function settingsMaintHtml(d){
  const st = d.settings || {}, svc = d.svc || {}, dl = d.dataloc || {}, maint = st.maintenance || {}, rt = d.runtime || {};
  const svcCard = `<section class='card'>${settingsHead('运行状态', '服务与后台')}<div class='setting-row'><span class='label'>运行环境</span><span class='value'>${esc((svc.runtime && svc.runtime.label) || rt.label || '本机服务')}</span></div><div class='setting-row'><span class='label'>服务状态</span><span class='row-trailing'><span class='status-pill'><i class='status-dot ${svc.ok === false ? 'bad' : 'ok'}'></i>${svc.ok === false ? '不可读' : '运行中'}</span></span></div><div class='setting-row'><span class='label'>运行时长</span><span class='value'>${Math.floor(Number(svc.uptime_ms || 0) / 60000)} 分钟 · 重启 ${Number(svc.restarts || 0)} 次</span></div><div class='setting-row'><span class='label'>异常退出有限自动恢复</span>${switchHtml('异常退出有限自动恢复', svc.auto_recover !== false)}</div>${fieldWrap('最多连续尝试', `<input type='number' min='0' max='5' value='${esc(svc.max_retries ?? 3)}'>`)}<p class='form-hint'>服务启停需使用对应平台入口；迁移数据目录时会自动重启。</p><div class='settings-card-actions'><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：不会刷新服务状态。'>刷新状态</button><span class='spacer'></span><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会保存服务设置。'>保存</button></div></section>`;
  const curDir = dl.current || (d.st && d.st.data) || '—';
  let dirInner;
  if(dl.editable === false){
    dirInner = `<div class='form-hint' style='margin-top:0'>${esc(dl.reason || '当前环境不支持在 Web 中修改数据目录。')}</div>`;
  } else {
    const sugg = dl.suggestions || [];
    dirInner = `<div class='form-field'><span>新的数据保存目录（绝对路径）</span><div class='data-dir-row'><input id='appleDataDir' value='' placeholder='例如 D:\\TVBox-LAN-Data 或 /vol1/1000/tvbox-lan-data'><button class='btn btn--tinted' type='button' data-open-dir='1'>${icon('folder')} 浏览文件夹</button></div><span class='form-hint'>可直接输入绝对路径，或打开宿主机文件夹逐级选择。</span></div>` +
      (sugg.length ? `<div class='quick-fill-row'><span class='t-footnote'>快速填入</span>${sugg.slice(0, 4).map(s => `<button class='chip' type='button' data-dir-fill='${esc(s)}'>${esc(s)}</button>`).join('')}</div>` : '') +
      `<div class='option-row'><div class='option-text'><div class='option-title'>迁移现有数据到新目录</div><div class='option-desc'>整目录复制并校验，旧目录保留可回退；不勾选则直接使用目标目录已有数据。</div></div>${switchHtml('迁移现有数据到新目录', true)}</div><div class='settings-card-actions'><button class='btn btn--prominent' type='button' data-preview-toast='设计预览：不会切换目录或重启服务。'>应用并重启</button></div>`;
  }
  const dirCard = `<section class='card'>${settingsHead('数据保存', '目录与迁移')}<div class='setting-row'><span class='label'>当前目录</span><span class='value' style='font-family:var(--font-mono);font-size:.8125rem'>${esc(curDir)}</span></div>${dirInner}</section>`;
  const maintCard = stripCard('维护', tagSoft('停用源 ' + Number(maint.disabled || 0)) + tagSoft('记录 ' + Number(maint.records || 0)) + `<span class='t-footnote'>最近备份：${esc(((maint.backups || []).slice(0, 3).join('、')) || '暂无')}</span>`, `<button class='btn btn--destructive' type='button' data-preview-toast='设计预览：不会清理失效源。'>清理失效源</button><button class='btn btn--tinted' type='button' data-preview-toast='设计预览：备份中心页面未展开。'>备份中心</button>`);
  return svcCard + dirCard + maintCard;
}
function renderSettings(el){
  if(!state.data){
    el.innerHTML = state.dataError ? errorBlock(state.dataError, '重新读取', 'data') : loadingBlock('正在读取设置…');
    if(!state.dataError && !state.dataLoading) loadData();
    return;
  }
  const d = state.data;
  const builders = { net: settingsNetHtml, scan: settingsScanHtml, publish: settingsPublishHtml, source: settingsSourceHtml, maint: settingsMaintHtml };
  const body = (builders[state.settingsTab] || builders.net)(d);
  el.innerHTML = `<div class='settings-seg-wrap'><div class='segmented' role='group' aria-label='设置分类'>${SET_TABS.map(([id, label]) => `<button type='button' data-set-tab='${id}' aria-pressed='${id === state.settingsTab}'>${label}</button>`).join('')}</div></div><div class='settings-grid'>${body}</div>`;
}

/* ---------- 导航 / 事件 / 启动 ---------- */
function renderScreen(){
  const el = $('#screen'); if(!el) return;
  if(state.screen === 'overview') renderOverview(el);
  else if(state.screen === 'library') renderLibrary(el);
  else if(state.screen === 'stage') renderStage(el);
  else renderSettings(el);
  syncSearchInputs();
}
function setScreen(name){
  if(!SCREENS[name]) name = 'overview';
  state.screen = name;
  $$('.preview-sidebar [data-screen], .preview-tabbar [data-screen]').forEach(el => { if(el.dataset.screen === name) el.setAttribute('aria-current', 'page'); else el.removeAttribute('aria-current'); });
  const title = SCREENS[name][0];
  $('#toolTitle').textContent = title; $('#toolSub').textContent = SCREENS[name][1];
  document.title = title + ' · TVBox LAN · Apple 风格备用方案';
  const want = '#/' + name; if(location.hash !== want){ try { history.replaceState(null, '', want); } catch(_) { location.hash = want; } }
  renderScreen();
  try { window.scrollTo(0, 0); } catch(_) {}
}
function setAppearance(name){
  state.appearance = name === 'dark' ? 'dark' : 'light';
  document.documentElement.dataset.theme = state.appearance;
  $$('[data-appearance]').forEach(b => b.setAttribute('aria-pressed', b.dataset.appearance === state.appearance ? 'true' : 'false'));
}
function loadLibraryIfNeeded(){ if(state.libKey !== currentLibKey() && !state.libLoading) loadLibrary(); }
function init(){
  const initial = (location.hash || '').replace(/^#\/?/, '') || 'overview';
  setAppearance('light');
  const toolSearch = $('#toolSearch');
  if(toolSearch){
    toolSearch.addEventListener('input', () => { state.q = toolSearch.value; const l = $('#libSearch'); if(l && document.activeElement !== l) l.value = state.q; if(state.screen === 'library'){ state.page = 1; scheduleLibrarySearch(); } });
    toolSearch.addEventListener('keydown', ev => { if(ev.key === 'Enter'){ ev.preventDefault(); state.q = toolSearch.value; state.page = 1; if(state.screen !== 'library') setScreen('library'); else loadLibrary(); } });
  }
  $('#btnInfo')?.addEventListener('click', openInfoSheet);
  const btnSidebar = $('#btnSidebar');
  btnSidebar?.addEventListener('click', () => {
    const split = $('#split'); if(!split) return;
    const hidden = split.classList.toggle('sidebar-hidden');
    btnSidebar.setAttribute('aria-expanded', hidden ? 'false' : 'true');
    btnSidebar.setAttribute('aria-label', hidden ? '显示侧栏' : '隐藏侧栏');
    btnSidebar.title = hidden ? '显示侧栏' : '隐藏侧栏';
  });
  document.addEventListener('click', (ev) => {
    const t = ev.target; if(!(t instanceof Element)) return;
    const closeBtn = t.closest('[data-sheet-close]'); if(closeBtn){ /* handled by sheet backdrop listener */ }
    const screenEl = t.closest('[data-screen]'); if(screenEl){ ev.preventDefault(); setScreen(screenEl.dataset.screen); return; }
    const appear = t.closest('[data-appearance]'); if(appear){ setAppearance(appear.dataset.appearance); return; }
    const stageMode = t.closest('[data-stage-mode]'); if(stageMode){ state.stageMode = stageMode.dataset.stageMode === 'device' ? 'device' : 'source'; renderScreen(); return; }
    const opt = t.closest('[data-option]'); if(opt){ const k = opt.dataset.option; state.stageToggles[k] = !state.stageToggles[k]; opt.setAttribute('aria-checked', state.stageToggles[k] ? 'true' : 'false'); toast('设计预览：开关已切换，不会执行检测。'); return; }
    const sw = t.closest('[data-toggle-switch]'); if(sw){ const on = sw.getAttribute('aria-checked') !== 'true'; sw.setAttribute('aria-checked', on ? 'true' : 'false'); toast('设计预览：开关已切换，不会保存配置。'); return; }
    const tab = t.closest('[data-set-tab]'); if(tab){ state.settingsTab = tab.dataset.setTab; renderSettings($('#screen')); return; }
    const filt = t.closest('[data-lib-filter]'); if(filt){ setLibraryFilter(filt.dataset.libFilter); return; }
    const pageBtn = t.closest('[data-lib-page]'); if(pageBtn){ goLibraryPage(Number(pageBtn.dataset.libPage)); return; }
    const site = t.closest('[data-site-key]'); if(site){ showSite(site.dataset.siteKey); return; }
    const retry = t.closest('[data-retry]'); if(retry){ if(retry.dataset.retry === 'library'){ state.lib = null; state.libError = ''; loadLibrary(); } else { state.data = null; state.dataError = ''; loadData(true); } return; }
    const dirOpen = t.closest('[data-open-dir]'); if(dirOpen){ openDirSheet(); return; }
    const dirFill = t.closest('[data-dir-fill]'); if(dirFill){ const inp = $('#appleDataDir'); if(inp){ inp.value = dirFill.getAttribute('data-dir-fill') || ''; inp.focus(); } return; }
    const prev = t.closest('[data-preview-toast]'); if(prev){ ev.preventDefault(); toast(prev.dataset.previewToast || '这是设计预览，不会执行该操作。'); return; }
  });
  window.addEventListener('hashchange', () => { const name = (location.hash || '').replace(/^#\/?/, '') || 'overview'; if(SCREENS[name] && name !== state.screen) setScreen(name); });
  setScreen(SCREENS[initial] ? initial : 'overview');
  if(state.screen !== 'library' && !state.data && !state.dataLoading) loadData();
}
init();

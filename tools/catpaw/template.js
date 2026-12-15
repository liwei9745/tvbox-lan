'use strict';
/* TVBox-LAN 猫源（CatPaw / WebHome）gateway —— 由工作台生成，勿手改。
 * 契约：module.exports = { start(config), stop() }；启动后向 stdout 输出
 * "Server listening at http://127.0.0.1:<port>"，并实现 /check 返回 {run:true}。
 * 页面通过 App 注入的 window.fm.playUrl(url,title) 调用原生播放器。
 */
const http = require('http');
const SOURCES = /*__SOURCES__*/[];
const WORKBENCH = /*__WORKBENCH__*/{ host: '192.168.100.5' };
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36';
let server = null;
let currentPort = 0;

function findSource(key) {
  return SOURCES.find(function (s) { return s.key === key; }) || null;
}
function withQuery(api, params) {
  const q = Object.keys(params).filter(function (k) { return params[k] !== '' && params[k] !== undefined && params[k] !== null; })
    .map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(params[k]); }).join('&');
  if (!q) return api;
  return api + (api.indexOf('?') >= 0 ? '&' : '?') + q;
}
async function fetchJson(url, timeoutMs) {
  const opts = { headers: { 'User-Agent': UA, 'Accept': 'application/json,text/plain,*/*' }, redirect: 'follow' };
  if (typeof AbortSignal !== 'undefined' && AbortSignal.timeout) opts.signal = AbortSignal.timeout(timeoutMs || 12000);
  const res = await fetch(url, opts);
  const text = await res.text();
  try { return JSON.parse(text); } catch (e) {
    const m = text.match(/\{[\s\S]*\}/);
    if (m) { try { return JSON.parse(m[0]); } catch (e2) {} }
    throw new Error('返回不是 JSON');
  }
}
function normList(data, key) {
  const list = (data && (data.list || data.data || data.videos)) || [];
  return list.map(function (it) {
    return { key: key, id: String(it.vod_id !== undefined ? it.vod_id : (it.id || '')),
      name: String(it.vod_name || it.name || ''), pic: String(it.vod_pic || it.pic || ''),
      remarks: String(it.vod_remarks || it.remarks || ''), year: String(it.vod_year || it.year || ''),
      type: String(it.type_name || it.type || ''), desc: String(it.vod_content || it.vod_blurb || it.desc || it.des || '') };
  }).filter(function (x) { return x.id && x.name; });
}
function parsePlay(from, urls) {
  const froms = String(from || '').split('$$$');
  const groups = String(urls || '').split('$$$');
  const out = [];
  for (let i = 0; i < groups.length; i++) {
    const eps = [];
    groups[i].split('#').forEach(function (seg) {
      const p = seg.split('$');
      if (p.length >= 2 && p[1]) eps.push({ name: p[0] || ('第' + (eps.length + 1) + '集'), url: p.slice(1).join('$') });
      else if (seg.indexOf('http') === 0) eps.push({ name: '第' + (eps.length + 1) + '集', url: seg });
    });
    if (eps.length) out.push({ name: froms[i] || ('线路' + (i + 1)), episodes: eps });
  }
  return out;
}

const PAGE_HTML = [
  '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
  '<meta name="viewport" content="width=device-width,initial-scale=1">',
  '<title>TVBox-LAN · 影视</title>',
  '<style>',
  ':root{--bg:#0f1216;--panel:#171c23;--panel2:#1e252f;--line:#2a3340;--text:#e8edf3;--muted:#8f9bab;--accent:#3b82f6;--ok:#22c55e;--warn:#f59e0b;--bad:#ef4444}',
  '@media (prefers-color-scheme:light){:root{--bg:#f5f7fb;--panel:#ffffff;--panel2:#eef2f8;--line:#dbe2ec;--text:#141a22;--muted:#5c6b7f}}',
  '*{box-sizing:border-box}html,body{margin:0;height:100%}body{background:var(--bg);color:var(--text);font:15px/1.5 "Microsoft YaHei","PingFang SC",system-ui,sans-serif}',
  '.app{max-width:1400px;margin:0 auto;padding:14px 18px 40px}',
  'header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;position:sticky;top:0;z-index:20;background:linear-gradient(var(--bg) 78%,transparent);padding:8px 0 12px}',
  '.brand{font-size:20px;font-weight:700;letter-spacing:.5px}.brand small{font-weight:400;color:var(--muted);font-size:12px;margin-left:6px}',
  '.search{display:flex;gap:8px;flex:1;min-width:240px;max-width:620px;margin-left:auto}',
  'input,select,button{font:inherit;color:var(--text)}',
  '.search input{flex:1;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 14px;outline:none}',
  '.search input:focus{border-color:var(--accent)}',
  '.btn{background:var(--accent);color:#fff;border:0;border-radius:10px;padding:10px 16px;cursor:pointer;font-weight:600}',
  '.btn:hover{filter:brightness(1.08)}.btn.ghost{background:var(--panel);color:var(--text);border:1px solid var(--line)}',
  '.btn.sm{padding:6px 10px;font-size:13px;border-radius:8px}',
  '.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:6px 0 14px}',
  '.toolbar select{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:9px 12px;max-width:320px}',
  '.hint{color:var(--muted);font-size:13px}',
  '.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:14px}',
  '.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;overflow:hidden;cursor:pointer;transition:transform .15s,border-color .15s;display:flex;flex-direction:column}',
  '.card:hover{transform:translateY(-3px);border-color:var(--accent)}',
  '.poster{aspect-ratio:2/3;background:var(--panel2);width:100%;object-fit:cover;display:block}',
  '.card .meta{padding:8px 10px 10px}.card b{display:block;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
  '.card .sub{color:var(--muted);font-size:12px;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
  '.badge{display:inline-block;background:var(--panel2);border:1px solid var(--line);border-radius:999px;padding:2px 8px;font-size:12px;color:var(--muted);margin-right:6px}',
  '.state{padding:36px 10px;text-align:center;color:var(--muted)}.state.err{color:var(--bad)}',
  '.pager{display:flex;gap:8px;justify-content:center;align-items:center;margin-top:18px;flex-wrap:wrap}',
  '.mask{position:fixed;inset:0;background:rgba(0,0,0,.62);display:none;align-items:center;justify-content:center;z-index:40;padding:18px}',
  '.mask.on{display:flex}.dialog{background:var(--panel);border:1px solid var(--line);border-radius:16px;max-width:900px;width:100%;max-height:88vh;overflow:auto;padding:18px;position:relative}',
  '.dialog .x{position:sticky;top:0;float:right;background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:4px 10px;cursor:pointer}',
  '.dhead{display:flex;gap:16px;flex-wrap:wrap}.dhead img{width:150px;aspect-ratio:2/3;object-fit:cover;border-radius:10px;background:var(--panel2)}',
  '.dinfo{flex:1;min-width:220px}.dinfo h2{margin:0 0 8px;font-size:22px}.dinfo p{margin:6px 0;color:var(--muted);font-size:13px;max-height:96px;overflow:auto}',
  '.tabs{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 10px}.tab{background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:6px 12px;cursor:pointer;font-size:13px}',
  '.tab.on{background:var(--accent);border-color:var(--accent);color:#fff}',
  '.eps{display:grid;grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:8px}',
  '.ep{background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:8px 6px;text-align:center;cursor:pointer;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
  '.ep:hover{border-color:var(--accent);color:var(--accent)}',
  '.toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%);background:#111827;color:#fff;padding:10px 18px;border-radius:999px;font-size:14px;opacity:0;pointer-events:none;transition:opacity .2s;z-index:60;max-width:90vw}',
  '.toast.on{opacity:.95}',
  '.player{width:100%;max-height:70vh;background:#000;border-radius:10px;margin-top:12px}',
  '</style></head><body><div class="app">',
  '<header><div class="brand">TVBox-LAN<small>猫源 · 影视</small></div>',
  '<form class="search" id="searchForm"><input id="q" placeholder="搜索片名（聚合全部源）" autocomplete="off"><button class="btn" type="submit">搜索</button><button class="btn ghost" type="button" id="backBtn" style="display:none">返回</button></form></header>',
  '<div class="toolbar"><span class="hint">片源</span><select id="srcSel"></select><span class="hint" id="srcHint"></span><span style="margin-left:auto"></span><button class="btn ghost sm" id="reloadBtn">刷新</button></div>',
  '<div id="view"><div class="state">加载中…</div></div>',
  '<div class="pager" id="pager"></div></div>',
  '<div class="mask" id="mask"><div class="dialog" id="dialog"><button class="x" id="closeBtn">关闭</button><div id="dbody"></div></div></div>',
  '<div class="toast" id="toast"></div>',
  '<script>',
  '(function(){',
  'var S=[];var cur={key:null,pg:1,pagecount:1,mode:"list",q:""};var detail=null;var tab=0;',
  'function $(id){return document.getElementById(id)}',
  'function esc(s){return String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;")}',
  'function toast(m){var t=$("toast");t.textContent=m;t.classList.add("on");clearTimeout(toast._t);toast._t=setTimeout(function(){t.classList.remove("on")},2200)}',
  'function api(p){return fetch(p).then(function(r){return r.json()})}',
  'function pic(p){return p?("<img class=\"poster\" loading=\"lazy\" referrerpolicy=\"no-referrer\" src=\""+esc(p)+"\" onerror=\"this.style.visibility=\"hidden\"\">"):"<div class=\"poster\"></div>"}',
  'function card(it,idx){return "<div class=\"card\" data-i=\""+idx+"\">"+pic(it.pic)+"<div class=\"meta\"><b title=\""+esc(it.name)+"\">"+esc(it.name)+"</b><div class=\"sub\">"+esc([it.remarks,it.year,it.type].filter(Boolean).join(" · "))+"</div></div></div>"}',
  'function renderList(items,append){var v=$("view");if(!append){v.innerHTML=""}if(!items.length){if(!append)v.innerHTML="<div class=\"state\">这个源没有返回内容</div>";return}var start=v.querySelectorAll(".card").length;var g=document.createElement("div");g.className="grid";g.innerHTML=items.map(function(it,i){return card(it,start+i)}).join("");v.appendChild(g);v.querySelectorAll(".card").forEach(function(el){if(!el._b){el._b=1;el.addEventListener("click",function(){openDetail(items[+el.dataset.i])})}})}',
  'function renderPager(){var p=$("pager");p.innerHTML="";if(cur.mode!=="list"||!cur.key)return;var t=cur.pagecount||1;if(t<=1&&cur.pg<=1)return;p.innerHTML="<button class=\"btn ghost sm\" id=\"prevBtn\" "+(cur.pg<=1?"disabled":"")+">上一页</button><span class=\"hint\">第 "+cur.pg+" / "+t+" 页</span><button class=\"btn ghost sm\" id=\"nextBtn\" "+(cur.pg>=t?"disabled":"")+">下一页</button>";var pb=$("prevBtn"),nb=$("nextBtn");if(pb&&cur.pg>1)pb.addEventListener("click",function(){loadSource(cur.key,cur.pg-1)});if(nb&&cur.pg<t)nb.addEventListener("click",function(){loadSource(cur.key,cur.pg+1)})}',
  'function loadSource(key,pg){cur.mode="list";cur.key=key;cur.pg=pg||1;cur.q="";$("backBtn").style.display="none";$("view").innerHTML="<div class=\"state\">加载中…</div>";$("pager").innerHTML="";var s=S.filter(function(x){return x.key===key})[0];$("srcHint").textContent=s?(s.name+" · "+(s.api||"")):"";api("/api/list?key="+encodeURIComponent(key)+"&pg="+cur.pg).then(function(d){if(d.error){$("view").innerHTML="<div class=\"state err\">"+esc(d.error)+"</div>";$("pager").innerHTML="";return}cur.pagecount=d.pagecount||1;renderList(d.items||[]);renderPager()}).catch(function(e){$("view").innerHTML="<div class=\"state err\">加载失败："+esc(e.message)+"</div>"})}',
  'function openDetail(it){if(!it)return;detail=it;tab=0;$("mask").classList.add("on");$("dbody").innerHTML="<div class=\"state\">加载详情中…</div>";api("/api/detail?key="+encodeURIComponent(it.key)+"&id="+encodeURIComponent(it.id)).then(function(d){if(d.error){$("dbody").innerHTML="<div class=\"state err\">"+esc(d.error)+"</div>";return}detail=d.item;tab=0;paintDetail()}).catch(function(e){$("dbody").innerHTML="<div class=\"state err\">加载失败："+esc(e.message)+"</div>"})}',
  'function paintDetail(){var it=detail;var fs=it.from||[];var hs="<div class=\"dhead\">"+pic(it.pic)+"<div class=\"dinfo\"><h2>"+esc(it.name)+"</h2><div>"+(it.remarks?"<span class=\"badge\">"+esc(it.remarks)+"</span>":"")+(it.year?"<span class=\"badge\">"+esc(it.year)+"</span>":"")+(it.type?"<span class=\"badge\">"+esc(it.type)+"</span>":"")+"</div><p>"+esc(it.desc||"")+"</p></div></div>";if(!fs.length){hs+="<div class=\"state\">没有解析到播放地址</div>";$("dbody").innerHTML=hs;return}hs+="<div class=\"tabs\">"+fs.map(function(f,i){return "<span class=\"tab"+(i===tab?" on":"")+"\" data-t=\""+i+"\">"+esc(f.name)+"</span>"}).join("")+"</div><div class=\"eps\">"+fs[tab].episodes.map(function(ep,i){return "<div class=\"ep\" data-e=\""+i+"\" title=\""+esc(ep.name)+"\">"+esc(ep.name)+"</div>"}).join("")+"</div>";$("dbody").innerHTML=hs;$("dbody").querySelectorAll(".tab").forEach(function(el){el.addEventListener("click",function(){tab=+el.dataset.t;paintDetail()})});$("dbody").querySelectorAll(".ep").forEach(function(el){el.addEventListener("click",function(){var ep=fs[tab].episodes[+el.dataset.e];play(ep.url,it.name+" - "+ep.name)})})}',
  'function play(url,title){toast("正在解析播放地址…");var q=encodeURIComponent(url);api("/api/resolve?url="+q).then(function(r){var u=(r&&r.url)||url;var fm=window.fm||window.fongmi;if(fm&&typeof fm.playUrl==="function"){try{var p=fm.playUrl(u,title||"");if(p&&p.catch)p.catch(function(){});toast("已发送到播放器")}catch(e){toast("调用播放器失败："+e.message)}return}var c=window.fongmiNative||window.CatVodBridge;if(c&&typeof c.play==="function"){try{c.play(u,title||"");toast("已发送到播放器");return}catch(e){}}var d=$("dbody");var v=document.createElement("video");v.className="player";v.controls=true;v.autoplay=true;v.src=u;d.insertBefore(v,d.firstChild);toast("无原生播放器，已用内嵌播放")}).catch(function(e){toast("解析失败："+e.message)})}',
  'function doSearch(wd){wd=(wd||"").trim();if(!wd){toast("输入片名");return}cur.mode="search";cur.q=wd;cur.key=null;$("backBtn").style.display="";$("view").innerHTML="<div class=\"state\">正在搜索全部片源…</div>";$("pager").innerHTML="";$("srcHint").textContent="聚合搜索"', 
  'api("/api/search?wd="+encodeURIComponent(wd)).then(function(d){var items=d.items||[];if(!items.length){$("view").innerHTML="<div class=\"state\">没有搜到结果</div>";return}$("view").innerHTML="<div class=\"state\" style=\"text-align:left;padding:0 0 10px\">共 "+items.length+" 条结果</div>";renderList(items)})', 
  ' .catch(function(e){$("view").innerHTML="<div class=\"state err\">搜索失败："+esc(e.message)+"</div>"})}',
  'function boot(){api("/api/sources").then(function(d){S=d.items||[];var sel=$("srcSel");sel.innerHTML=S.map(function(s){return "<option value=\""+esc(s.key)+"\">"+esc(s.group?("["+s.group+"] "):"")+esc(s.name)+"</option>"}).join("");if(S.length){sel.value=S[0].key;loadSource(S[0].key,1)}else{$("view").innerHTML="<div class=\"state\">没有可用片源</div>"}}).catch(function(e){$("view").innerHTML="<div class=\"state err\">读取片源失败："+esc(e.message)+"</div>"})}',
  '$("srcSel").addEventListener("change",function(){if(!this.value)return;$("q").value="";loadSource(this.value,1)});',
  '$("reloadBtn").addEventListener("click",function(){if(cur.mode==="search")doSearch(cur.q);else if(cur.key)loadSource(cur.key,cur.pg);else boot()});',
  '$("searchForm").addEventListener("submit",function(e){e.preventDefault();doSearch($("q").value)});',
  '$("backBtn").addEventListener("click",function(){$("q").value="";if(cur.key)loadSource(cur.key,1);else if(S.length){$("srcSel").value=S[0].key;loadSource(S[0].key,1)}});',
  '$("closeBtn").addEventListener("click",function(){$("mask").classList.remove("on")});',
  '$("mask").addEventListener("click",function(e){if(e.target===this)this.classList.remove("on")});',
  'document.addEventListener("keydown",function(e){if(e.key==="Escape")$("mask").classList.remove("on")});',
  'boot();',
  '})();',
  '</script></body></html>'
].join('');

function sendJson(res, obj, code) {
  const body = JSON.stringify(obj);
  res.writeHead(code || 200, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(body), 'Cache-Control': 'no-store', 'Access-Control-Allow-Origin': '*' });
  res.end(body);
}
function sendHtml(res) {
  res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(PAGE_HTML);
}
async function handleList(res, q) {
  const src = findSource(q.get('key') || '');
  if (!src) return sendJson(res, { error: '片源不存在' }, 404);
  const pg = Math.max(1, parseInt(q.get('pg') || '1', 10) || 1);
  const params = { ac: 'videolist', pg: pg };
  if (q.get('t')) params.t = q.get('t');
  if (q.get('wd')) params.wd = q.get('wd');
  const data = await fetchJson(withQuery(src.api, params), 12000);
  const items = normList(data, src.key);
  const pc = parseInt(data.pagecount || data.page_count || '0', 10) || (items.length >= 20 ? pg + 1 : pg);
  return sendJson(res, { items: items, page: pg, pagecount: pc, total: Number(data.total || items.length) });
}
async function handleDetail(res, q) {
  const src = findSource(q.get('key') || '');
  if (!src) return sendJson(res, { error: '片源不存在' }, 404);
  const id = q.get('id') || '';
  const data = await fetchJson(withQuery(src.api, { ac: 'detail', ids: id }), 12000);
  const list = (data && (data.list || data.data)) || [];
  const it = list[0];
  if (!it) return sendJson(res, { error: '详情为空' }, 404);
  const from = parsePlay(it.vod_play_from || it.play_from || '', it.vod_play_url || it.play_url || '');
  return sendJson(res, { item: { key: src.key, id: String(it.vod_id || id), name: String(it.vod_name || ''), pic: String(it.vod_pic || ''),
    remarks: String(it.vod_remarks || ''), year: String(it.vod_year || ''), type: String(it.type_name || ''),
    desc: String(it.vod_content || it.vod_blurb || it.des || '').replace(/<[^>]+>/g, '').trim(), from: from } });
}
async function searchOne(src, wd) {
  try {
    const data = await fetchJson(withQuery(src.api, { ac: 'videolist', wd: wd, pg: 1 }), 7000);
    return normList(data, src.key).slice(0, 12).map(function (it) { it.srcName = src.name; return it; });
  } catch (e) { return []; }
}
async function handleSearch(res, q) {
  const wd = String(q.get('wd') || '').trim();
  if (!wd) return sendJson(res, { items: [] });
  const items = [];
  const queue = SOURCES.slice();
  const deadline = Date.now() + 14000;
  async function worker() {
    while (queue.length && Date.now() < deadline) {
      const src = queue.shift();
      const arr = await searchOne(src, wd);
      for (const it of arr) items.push(it);
    }
  }
  const workers = [];
  for (let i = 0; i < 10; i++) workers.push(worker());
  await Promise.all(workers);
  return sendJson(res, { items: items });
}
function isDirectUrl(u) {
  return /\.(m3u8|mp4|flv|mkv|ts|mpd|avi|mov|webm)(\?|$)/i.test(String(u || ''));
}
async function handleResolve(res, q) {
  const url = String(q.get('url') || '').trim();
  if (!/^https?:\/\//i.test(url)) return sendJson(res, { error: '无效地址' }, 400);
  if (isDirectUrl(url)) return sendJson(res, { url: url, direct: true });
  try {
    const host = (WORKBENCH && WORKBENCH.host) || '192.168.100.5';
    const j = await fetchJson('http://' + host + ':18092/parse?url=' + encodeURIComponent(url), 8000);
    if (j && j.url) return sendJson(res, { url: j.url, direct: true, parsed: true });
  } catch (e) {}
  return sendJson(res, { url: url, direct: false });
}

async function onRequest(req, res) {
  try {
    const u = new URL(req.url, 'http://127.0.0.1');
    const p = u.pathname;
    const q = u.searchParams;
    if (p === '/check' || p === '/health') return sendJson(res, { ok: true, run: true, name: 'TVBox-LAN', sources: SOURCES.length });
    if (p === '/api/sources') return sendJson(res, { items: SOURCES });
    if (p === '/api/list') return await handleList(res, q);
    if (p === '/api/detail') return await handleDetail(res, q);
    if (p === '/api/search') return await handleSearch(res, q);
    if (p === '/api/resolve') return await handleResolve(res, q);
    if (p === '/favicon.ico') { res.writeHead(204); return res.end(); }
    if (p.startsWith('/api/')) return sendJson(res, { error: 'not found' }, 404);
    return sendHtml(res);
  } catch (e) {
    try { return sendJson(res, { error: String((e && e.message) || e).slice(0, 200) }, 500); } catch (e2) {}
  }
}

function start(config) {
  return new Promise(function (resolve, reject) {
    if (server) { resolve({ port: currentPort }); return; }
    const want = Number((config && config.port) || process.env.PORT || 0) || 0;
    server = http.createServer(function (req, res) { onRequest(req, res); });
    server.on('error', function (err) { reject(err); });
    server.listen(want, '127.0.0.1', function () {
      currentPort = server.address().port;
      try { process.stdout.write('Server listening at http://127.0.0.1:' + currentPort + '\n'); } catch (e) {}
      try { console.log('TVBox-LAN catpaw source ready on port ' + currentPort + ' (' + SOURCES.length + ' sources)'); } catch (e) {}
      resolve({ port: currentPort });
    });
  });
}
function stop() {
  return new Promise(function (resolve) {
    if (!server) return resolve();
    const s = server; server = null; currentPort = 0;
    s.close(function () { resolve(); });
    try { if (s.closeAllConnections) s.closeAllConnections(); } catch (e) {}
  });
}
if (require.main === module) { start({}).catch(function (e) { console.error(e); process.exit(1); }); }
module.exports = { start: start, stop: stop, sources: SOURCES, page: PAGE_HTML };

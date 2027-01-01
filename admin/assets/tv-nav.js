/* ============ tv-nav.js：Android TV 遥控方向键空间导航 ============ */
/* Zone-aware D-pad navigation for Android TV WebView: sidebar / topbar / page / bottom deck / modal.
   Stays inside the sidebar, guarantees the bottom "更多" deck is reachable, and activates links/buttons explicitly on OK. */
const TEXT_INPUTS = 'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="range"]):not([type="file"]):not([type="button"]):not([type="submit"]),textarea';
const FOCUSABLE = 'a[href],button,input,select,textarea,details > summary,[tabindex],label.btn,label.link,[role="button"]';

function inViewport(el){
  const r = el.getBoundingClientRect();
  return r.width > 1 && r.height > 1 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
}

export async function initTvNav(){
  let rt = {};
  try{ rt = await (await fetch('/api/runtime', {cache:'no-store'})).json(); }catch(_){}
  const ua = navigator.userAgent || '';
  const isTv = !!(rt.tvMode || /Android\s*TV|Google\s*TV|GoogleTV|BRAVIA|AFT[A-Z0-9]|SMART-TV|HbbTV/i.test(ua));
  if(!isTv) return;
  document.documentElement.classList.add('tv-mode');
  window.__tvNav = { active:true };

  function focusables(root){
    const list = Array.from((root || document).querySelectorAll(FOCUSABLE));
    return list.filter(el => {
      if(el.disabled) return false;
      if(el.tabIndex < 0 && !el.matches('label.btn,label.link')) return false;
      if(el.closest('[hidden],[inert]')) return false;
      const det = el.closest('details');
      if(det && !det.open && el.closest('summary')?.parentElement !== det) return false;
      const st = getComputedStyle(el);
      if(st.display === 'none' || st.visibility === 'hidden') return false;
      const r = el.getBoundingClientRect();
      if(r.width <= 1 || r.height <= 1) return false;
      // 预设源把透明 checkbox 铺满整张卡片作为点击热区；不要因 opacity:0 把它排除出电视方向键焦点。
      const transparentChoice = el.matches && el.matches('input[type="checkbox"],input[type="radio"]');
      return Number(st.opacity) !== 0 || transparentChoice;
    });
  }

  function zoneOf(el){
    if(!el || !el.closest) return 'other';
    if(el.closest('[data-tv-modal]')) return 'modal';
    if(el.closest('#sideNav')) return 'sidebar';
    if(el.closest('.bottomnav')) return 'bottomnav';
    if(el.closest('.topbar')) return 'topbar';
    if(el.closest('#page') || el.closest('.content')) return 'page';
    return 'other';
  }

  const lastByZone = {};
  let userMoved = false;
  function remember(el){
    const z = zoneOf(el);
    if(z && z !== 'modal' && z !== 'other') lastByZone[z] = el;
  }

  function listZone(zone){
    const mods = document.querySelectorAll("[data-tv-modal]");
    const root = mods.length ? mods[mods.length - 1] : document;
    const all = focusables(root);
    return all.filter(el => zoneOf(el) === zone);
  }

  function centerOf(el){
    const r = el.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }

  function targetZone(zone){
    const list = listZone(zone);
    if(!list.length) return null;
    const mem = lastByZone[zone];
    if(mem && list.includes(mem)) return mem;
    const ae = document.activeElement;
    if(!ae || !ae.getBoundingClientRect || !inViewport(ae)) return list.find(inViewport) || list[0];
    const ac = centerOf(ae);
    let best = null, bestD = Infinity;
    for(const el of list){
      const c = centerOf(el);
      const d = Math.abs(c.x - ac.x);
      // 侧栏是纵向列表：优先最接近顶部的可见项；底部栏按水平距离选最接近的按钮
      const score = d + (zone === 'sidebar' ? Math.abs(c.y - ac.y) : 0);
      if(score < bestD){ bestD = score; best = el; }
    }
    return best || list[0];
  }

  function pickIn(list, dir){
    if(!list || !list.length) return null;
    const ae = document.activeElement;
    if(!ae || ae === document.body || ae === document.documentElement || !list.includes(ae)){
      return list.find(inViewport) || list[0];
    }
    const ar = ae.getBoundingClientRect();
    const acx = ar.left + ar.width / 2, acy = ar.top + ar.height / 2;
    const vertical = dir === 'ArrowUp' || dir === 'ArrowDown';
    const forward = dir === 'ArrowDown' || dir === 'ArrowRight';
    let best = null, bestScore = Infinity;
    for(const el of list){
      if(el === ae) continue;
      const r = el.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      if(vertical){
        if((cy - acy) * (forward ? 1 : -1) <= 4) continue;
      } else {
        if((cx - acx) * (forward ? 1 : -1) <= 4) continue;
      }
      const primary = vertical ? Math.abs(cy - acy) : Math.abs(cx - acx);
      const perp = vertical ? Math.abs(cx - acx) : Math.abs(cy - acy);
      const overlap = vertical
        ? Math.max(0, Math.min(ar.right, r.right) - Math.max(ar.left, r.left))
        : Math.max(0, Math.min(ar.bottom, r.bottom) - Math.max(ar.top, r.top));
      // P2 焦点可预测性：没有轴向重叠的候选若偏离方向轴过大则跳过，
      // 避免“按左键跳到另一行/另一个面板”这类反向或斜向跳跃（tvOS FOCUS-02）。
      if(overlap <= 0 && perp > Math.max(100, primary * 1.35)) continue;
      const score = primary + perp * (overlap > 0 ? 0.6 : 1.6) - Math.min(overlap, 80) * 0.15;
      if(score < bestScore){ bestScore = score; best = el; }
    }
    return best;
  }

  // 显式焦点引导（data-tv-up/down/left/right）：用于消除不对称布局里的几何歧义，
  // 让 TV 遥控焦点按任务顺序移动（如 标签 → 一键检测 → 高级工具 / 可选检测项）。
  function focusGuide(ae, dir){
    if(document.querySelector("[data-tv-modal]")) return null;
    if(!ae || !ae.dataset) return null;
    const key = ({ArrowUp:'tvUp',ArrowDown:'tvDown',ArrowLeft:'tvLeft',ArrowRight:'tvRight'})[dir];
    if(!key) return null;
    const sel = ae.dataset[key];
    if(!sel) return null;
    let target = null;
    try{ target = document.querySelector(sel); }catch(_){ return null; }
    if(!target) return null;
    return focusables().includes(target) ? target : null;
  }

  function pick(dir){
    const mods = document.querySelectorAll("[data-tv-modal]");
    if(mods.length){
      return pickIn(focusables(mods[mods.length - 1]), dir);
    }
    const all = focusables();
    if(!all.length) return null;
    const ae = document.activeElement;
    if(!ae || ae === document.body || ae === document.documentElement || !all.includes(ae)){
      return all.find(inViewport) || all[0];
    }
    const zone = zoneOf(ae);
    if(zone === 'sidebar'){
      if(dir === 'ArrowLeft') return null;
      if(dir === 'ArrowRight') return targetZone('page') || targetZone('topbar') || targetZone('bottomnav');
      const list = listZone('sidebar');
      const idx = list.indexOf(ae);
      return list[idx + (dir === 'ArrowDown' ? 1 : -1)] || null;
    }
    if(zone === 'topbar'){
      if(dir === 'ArrowUp') return null;
      if(dir === 'ArrowDown') return targetZone('page') || targetZone('bottomnav');
      const list = listZone('topbar');
      const idx = list.indexOf(ae);
      return list[idx + (dir === 'ArrowRight' ? 1 : -1)] || null;
    }
    if(zone === 'bottomnav'){
      const list = listZone('bottomnav');
      if(dir === 'ArrowUp') return targetZone('page') || targetZone('topbar');
      const idx = list.indexOf(ae);
      let next = idx;
      if(dir === 'ArrowRight' || dir === 'ArrowDown') next = Math.min(list.length - 1, idx + 1);
      else if(dir === 'ArrowLeft') next = Math.max(0, idx - 1);
      return list[next] || null;
    }
    if(zone === 'page'){
      // 内容区只在页面内容内做几何导航：不会误跳进侧栏/顶栏；
      // 边界处向下进底栏、向上进顶栏、向左回侧栏。
      const geom = pickIn(listZone('page'), dir);
      if(geom) return geom;
      if(dir === 'ArrowDown') return targetZone('bottomnav');
      if(dir === 'ArrowUp') return targetZone('topbar');
      if(dir === 'ArrowLeft'){
        // C 方案无侧栏：页面左边界按 ← 回到唯一主导航（底部 deck），保留“向左回导航”的手感，
        // 也避免长页面必须按几十次 ↓ 才能到达 deck。
        const sb = document.querySelector('#sideNav');
        const sbVisible = sb && getComputedStyle(sb).display !== 'none';
        return sbVisible ? targetZone('sidebar') : targetZone('bottomnav');
      }
      return null;
    }
    return pickIn(all, dir);
  }

  function scrollToFocus(el){
    const zone = zoneOf(el);
    try{
      if(zone === 'sidebar'){
        const sb = el.closest('#sideNav');
        if(!sb) return;
        const sr = sb.getBoundingClientRect(), er = el.getBoundingClientRect();
        const topPad = 12, bottomPad = 124;
        if(er.top < sr.top + topPad) sb.scrollTop -= (sr.top + topPad - er.top);
        else if(er.bottom > sr.bottom - bottomPad) sb.scrollTop += (er.bottom - (sr.bottom - bottomPad));
        return;
      }
      if(zone === 'bottomnav') return;
      // P2 10-foot：元素已在顶栏下方安全区内时不滚动，避免进入页面就把首屏 KPI/标题卷走。
      if(zone === 'page'){
        const r = el.getBoundingClientRect();
        const tb = document.querySelector('.topbar');
        const deck = document.querySelector('.bottomnav');
        const safeTop = (tb ? tb.getBoundingClientRect().bottom : 0) + 16;
        // TV 底部 deck 常驻时，安全区下沿需让出 deck（含 16px 呼吸空间）；无 deck 时保持 24px。
        const deckTop = deck && getComputedStyle(deck).display !== 'none' ? deck.getBoundingClientRect().top : innerHeight;
        const safeBottom = Math.max(24, innerHeight - deckTop + 16);
        if(r.top >= safeTop && r.bottom <= innerHeight - safeBottom) return;
        el.scrollIntoView({block:'center', inline:'nearest', behavior:'auto'});
        return;
      }
      el.scrollIntoView({block: zone === 'topbar' ? 'nearest' : 'center', inline:'nearest', behavior:'auto'});
    }catch(_){}
  }
  function focusEl(el){
    if(!el) return false;
    try{ el.focus({preventScroll:true}); }catch(_){ try{ el.focus(); }catch(__){ return false; } }
    scrollToFocus(el);
    return true;
  }

  function enhance(){
    document.querySelectorAll('label.btn, label.link').forEach(el => {
      if(!el.hasAttribute('tabindex')) el.tabIndex = 0;
      el.setAttribute('role','button');
    });
    document.querySelectorAll(TEXT_INPUTS).forEach(el => {
      if(el.dataset.tvEditing) return;
      if(!el.dataset.tvInit){
        el.dataset.tvInit = '1';
        if(!el.readOnly){ el.dataset.tvLocked = '1'; el.readOnly = true; }
      }
    });
  }

  function unlockInput(el){
    if(!el || el.dataset.tvEditing) return;
    el.dataset.tvEditing = '1';
    if(el.dataset.tvLocked) el.readOnly = false;
    setTimeout(() => {
      if(!el.isConnected || document.activeElement !== el || !el.dataset.tvEditing) return;
      try{ el.focus({preventScroll:true}); }catch(_){}
      try{ if(window.TVBoxHost && window.TVBoxHost.showKeyboard) window.TVBoxHost.showKeyboard(); }catch(_){}
    }, 30);
  }

  document.addEventListener('focusin', e => {
    // 显式焦点状态类：老旧 WebView 的 :focus-visible 不可用，样式可同时依赖 .tv-focus。
    if(e.target && e.target.classList) e.target.classList.add('tv-focus');
    if(e.target) remember(e.target);
  }, true);

  let pressed = null;
  function releasePress(){
    if(pressed) pressed.classList.remove("tv-pressed");
    pressed = null;
  }
  document.addEventListener("keyup", releasePress, true);
  document.addEventListener("focusout", releasePress, true);
  window.addEventListener("blur", releasePress);

  document.addEventListener('keydown', e => {
    if(e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const ae = document.activeElement;
    // 原生下拉由确定键打开选项；展开时交给系统，多选和列表保留其方向键。
    if(ae?.matches("select") && (ae.multiple || ae.size > 1 || !e.key.startsWith("Arrow"))) return;
    const editing = !!(ae && ae.matches && ae.matches(TEXT_INPUTS) && !ae.readOnly);
    if((editing || (ae && ae.isContentEditable)) && e.key !== 'Escape') return;
    if(e.key === 'Enter' || e.keyCode === 13 || e.keyCode === 23 || e.key === 'Select' || ['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)) userMoved = true;
    if(e.key === 'Enter' || e.keyCode === 13 || e.keyCode === 23 || e.key === 'Select'){
      if(e.repeat){ e.preventDefault(); return; }
      if(ae && ae.matches && ae.matches(TEXT_INPUTS) && ae.readOnly){
        e.preventDefault(); e.stopPropagation(); unlockInput(ae);
        return;
      }
      if(!ae || ae === document.body || ae === document.documentElement) return;
      // Android TV WebView 对 <a href> 的默认 Enter 行为不稳定：统一显式激活，避免「打开」点了没反应。
      const act = ae.matches && ae.matches('a[href], button, summary, [role="button"], label.btn, label.link, input[type="checkbox"], input[type="radio"], .preset-item');
      if(act){
        releasePress();
        pressed = ae;
        pressed.classList.add("tv-pressed");
      }
      if(ae.matches && ae.matches('input[type="checkbox"], input[type="radio"], label.btn, label.link')){
        e.preventDefault(); e.stopPropagation(); ae.click();
        return;
      }
      if(act){
        e.preventDefault(); e.stopPropagation();
        try{ ae.click(); }catch(_){}
      }
      return;
    }
    if(!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)) return;
    // The search dialog controls its own list order, including the read-only input.
    if(ae?.closest('[data-tv-modal=search]')) return;
    const guided = focusGuide(ae, e.key);
    if(guided){ e.preventDefault(); e.stopPropagation(); focusEl(guided); return; }
    const next = pick(e.key);
    if(next){ e.preventDefault(); e.stopPropagation(); focusEl(next); return; }
    // 页面内容区已到尽头：上下键滚动整页，避免长导入页停在某个卡片后无法继续看。
    if((e.key === 'ArrowDown' || e.key === 'ArrowUp') && (!ae || zoneOf(ae) === 'page')){
      e.preventDefault(); e.stopPropagation();
      window.scrollBy(0, (e.key === 'ArrowDown' ? 1 : -1) * Math.max(160, Math.round(innerHeight * 0.65)));
    }
  }, true);

  document.addEventListener('focusout', e => {
    const t = e.target;
    if(t && t.classList) t.classList.remove('tv-focus');
    if(t && t.matches && t.matches(TEXT_INPUTS) && t.dataset.tvEditing){
      delete t.dataset.tvEditing;
      if(t.dataset.tvLocked) t.readOnly = true;
    }
    // 异步刷新/禁用可能把当前焦点控件移除，焦点掉到 body；用户尚未操作时自动恢复默认焦点。
    if(!userMoved && !document.querySelector("[data-tv-modal]")){
      setTimeout(() => {
        if(userMoved || document.querySelector("[data-tv-modal]")) return;
        const ae = document.activeElement;
        if(ae && ae !== document.body && ae !== document.documentElement) return;
        clearTimeout(routeTimer);
        focusPageStart(0);
      }, 300);
    }
  }, true);

  let scanQueued = false;
  function queueScan(){
    if(scanQueued) return; scanQueued = true;
    requestAnimationFrame(() => { scanQueued = false; enhance(); });
  }
  new MutationObserver(queueScan).observe(document.body, {childList:true, subtree:true});
  enhance();

  let routeTimer = 0;
  function focusPageStart(tries){
    tries = tries || 0;
    if(document.querySelector("[data-tv-modal]")) return;
    if(userMoved) return;
    const page = document.querySelector('#page');
    if(!page) return;
    if(document.activeElement && page.contains(document.activeElement)) return;
    const auto = page.querySelector("[data-tv-autofocus]");
    const list = focusables(page).filter(inViewport);
    // 异步页面（更新/浏览器嗅探/能力探测）内容与主操作可能稍后才出现或启用：
    // 短重试等待；用户已经操作过（userMoved）则不抢焦点。
    const waiting = !list.length || (auto && !list.includes(auto) && auto.disabled);
    if(waiting && tries < 14){
      clearTimeout(routeTimer);
      routeTimer = setTimeout(() => focusPageStart(tries + 1), 350);
      return;
    }
    // 页面暂时没有可用控件时，回退到第一个可见焦点（通常是底部 deck），保证屏幕始终有焦点。
    const target = auto && list.includes(auto) ? auto : (list[0] || focusables(document).filter(inViewport)[0]);
    if(target) focusEl(target);
  }
  window.addEventListener('hashchange', () => { userMoved = false; clearTimeout(routeTimer); routeTimer = setTimeout(() => focusPageStart(0), 650); });
  setTimeout(() => focusPageStart(0), 1000);

  window.__tvNav.focusInfo = () => {
    const a = document.activeElement;
    if(!a) return null;
    const r = a.getBoundingClientRect();
    return {tag:a.tagName, zone:zoneOf(a), text:(a.innerText || a.getAttribute('aria-label') || a.value || '').slice(0,80), x:Math.round(r.left), y:Math.round(r.top), w:Math.round(r.width), h:Math.round(r.height)};
  };
}

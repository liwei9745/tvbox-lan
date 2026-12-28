/* ============ tv-nav.js：Android TV 遥控方向键空间导航 ============ */
/* Geometry-based nearest-neighbor navigation for WebView (inspired by Norigin Spatial Navigation and @standarx/nav), plus explicit-OK keyboard gating. */
const TEXT_INPUTS = 'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="range"]):not([type="file"]):not([type="button"]):not([type="submit"]),textarea';
const FOCUSABLE = 'a[href],button,input,select,textarea,[tabindex],label.btn,label.link,[role="button"]';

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

  function scrollToFocus(el){
    try{ el.scrollIntoView({block:'center', inline:'nearest', behavior:'auto'}); }catch(_){}
  }
  function focusEl(el){
    if(!el) return false;
    try{ el.focus({preventScroll:true}); }catch(_){ try{ el.focus(); }catch(__){ return false; } }
    scrollToFocus(el);
    return true;
  }

  function pick(dir){
    const mods = document.querySelectorAll("[data-tv-modal]");
    const root = mods.length ? mods[mods.length - 1] : undefined;
    const all = focusables(root);
    if(!all.length) return null;
    const ae = document.activeElement;
    if(!ae || ae === document.body || ae === document.documentElement || !all.includes(ae)){
      return all.find(inViewport) || all[0];
    }
    const ar = ae.getBoundingClientRect();
    const acx = ar.left + ar.width/2, acy = ar.top + ar.height/2;
    const vertical = dir === 'ArrowUp' || dir === 'ArrowDown';
    const forward = dir === 'ArrowDown' || dir === 'ArrowRight';
    let best = null, bestScore = Infinity;
    for(const el of all){
      if(el === ae) continue;
      const r = el.getBoundingClientRect();
      const cx = r.left + r.width/2, cy = r.top + r.height/2;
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
      const score = primary + perp * (overlap > 0 ? 0.6 : 1.6) - Math.min(overlap, 80) * 0.15;
      if(score < bestScore){ bestScore = score; best = el; }
    }
    return best;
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
      try{ el.focus({preventScroll:true}); }catch(_){}
      try{ if(window.TVBoxHost && window.TVBoxHost.showKeyboard) window.TVBoxHost.showKeyboard(); }catch(_){}
    }, 30);
  }

  document.addEventListener('keydown', e => {
    if(e.defaultPrevented) return;
    const ae = document.activeElement;
    const editing = !!(ae && ae.matches && ae.matches(TEXT_INPUTS) && !ae.readOnly);
    if((editing || (ae && ae.isContentEditable)) && e.key !== 'Escape') return;
    if(e.key === 'Enter' || e.keyCode === 13 || e.keyCode === 23 || e.key === 'Select'){
      if(ae && ae.matches && ae.matches(TEXT_INPUTS) && ae.readOnly){
        e.preventDefault(); e.stopPropagation(); unlockInput(ae);
      } else if(ae && ae.matches && ae.matches('label.btn,label.link, input[type="checkbox"], input[type="radio"]')){
        e.preventDefault(); e.stopPropagation(); ae.click();
      }
      return;
    }
    if(!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)) return;
    const next = pick(e.key);
    if(next){ e.preventDefault(); e.stopPropagation(); focusEl(next); return; }
    // 到达可见焦点列表末端时继续按上下键滚动整页，避免长导入页停在“检查源包”后无法向下看。
    if(e.key === 'ArrowDown' || e.key === 'ArrowUp'){
      e.preventDefault(); e.stopPropagation();
      window.scrollBy(0, (e.key === 'ArrowDown' ? 1 : -1) * Math.max(160, Math.round(innerHeight * 0.65)));
    }
  }, true);

  document.addEventListener('focusout', e => {
    const t = e.target;
    if(t && t.matches && t.matches(TEXT_INPUTS) && t.dataset.tvEditing){
      delete t.dataset.tvEditing;
      if(t.dataset.tvLocked) t.readOnly = true;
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
  function focusPageStart(){
    if(document.querySelector("[data-tv-modal]")) return;
    const page = document.querySelector('#page');
    if(!page) return;
    if(document.activeElement && page.contains(document.activeElement)) return;
    const list = focusables(page).filter(inViewport);
    if(list.length) focusEl(list[0]);
  }
  window.addEventListener('hashchange', () => { clearTimeout(routeTimer); routeTimer = setTimeout(focusPageStart, 650); });
  setTimeout(focusPageStart, 1000);

  window.__tvNav.focusInfo = () => {
    const a = document.activeElement;
    if(!a) return null;
    const r = a.getBoundingClientRect();
    return {tag:a.tagName, text:(a.innerText || a.getAttribute('aria-label') || a.value || '').slice(0,80), x:Math.round(r.left), y:Math.round(r.top), w:Math.round(r.width), h:Math.round(r.height)};
  };
}

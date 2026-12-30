/* ============ focus-trap.js：弹层焦点陷阱 + 背景 inert ============ */
/* 轻量、无依赖；抽屉（ui.js）与全局搜索（global-search.js）共用。 */
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
const stack = [];

function isVisible(el){
  if(el.hidden || el.closest("[hidden]")) return false;
  const cs = getComputedStyle(el);
  if(cs.display === "none" || cs.visibility === "hidden") return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0;
}

export function focusables(root){
  if(!root) return [];
  return [...root.querySelectorAll(FOCUSABLE)].filter(el => isVisible(el) && !el.closest("[inert]"));
}

function focusEl(el){
  if(!el || typeof el.focus !== "function") return;
  try{ el.focus({ preventScroll: true }); }catch(_){ try{ el.focus(); }catch(__){} }
}

/**
 * 将键盘焦点限制在 container 内，并把其余 body 子节点设为 inert + aria-hidden。
 * 返回 { release(options) }；release 默认把焦点还给 opener（或打开前的 activeElement）。
 * 支持嵌套：内层只记录/还原自己改过的节点，已 inert 的背景节点由外层负责还原。
 */
export function trapFocus(container, { mask = null, opener = null, initial = null } = {}){
  if(!container){
    return { release(){} };
  }
  const previous = opener || document.activeElement;
  const trap = { container, mask };
  let released = false;
  const isTop = () => stack[stack.length - 1] === trap;
  const inerted = [];
  const exempt = new Set([container, mask].filter(Boolean));
  // The phone sidebar lives inside .app. Include its siblings without disabling
  // the ancestor that contains the dialog or the clickable mask.
  const background = [];
  for(let parent = container.parentElement; parent; parent = parent.parentElement){
    background.push(...parent.children);
    if(parent === document.body) break;
  }
  for(const el of background){
    if(exempt.has(el) || el.contains(container) || (mask && el.contains(mask))) continue;
    if(el.hasAttribute("inert") || el.getAttribute("aria-hidden") === "true") continue;
    if(/^(SCRIPT|STYLE|LINK|META|TEMPLATE)$/.test(el.tagName)) continue;
    inerted.push({ el, ariaHidden: el.getAttribute("aria-hidden") });
    el.setAttribute("inert", "");
  }
  const onKeydown = (e) => {
    if(e.key !== "Tab" || !isTop()) return;
    const list = focusables(container);
    if(!list.length){ e.preventDefault(); focusEl(container); return; }
    const first = list[0], last = list[list.length - 1], active = document.activeElement;
    if(e.shiftKey){
      if(active === first || !container.contains(active)){ e.preventDefault(); last.focus(); }
    }else if(active === last || !container.contains(active)){
      e.preventDefault(); first.focus();
    }
  };
  const onFocusIn = (e) => {
    if(!isTop() || container.contains(e.target) || (mask && mask.contains(e.target))) return;
    focusEl(focusables(container)[0] || container);
  };
  stack.push(trap);
  document.addEventListener("keydown", onKeydown, true);
  document.addEventListener("focusin", onFocusIn, true);
  // 先把焦点移入弹层，再隐藏背景的 aria，避免 aria-hidden 与焦点冲突。
  const start = initial || focusables(container)[0] || container;
  focusEl(start);
  for(const item of inerted) item.el.setAttribute("aria-hidden", "true");
  return {
    release({ restore = true } = {}){
      if(released) return;
      released = true;
      document.removeEventListener("keydown", onKeydown, true);
      document.removeEventListener("focusin", onFocusIn, true);
      const i = stack.indexOf(trap);
      if(i >= 0) stack.splice(i, 1);
      for(const item of inerted.reverse()){
        item.el.removeAttribute("inert");
        if(item.ariaHidden === null) item.el.removeAttribute("aria-hidden");
        else item.el.setAttribute("aria-hidden", item.ariaHidden);
      }
      if(restore && previous && previous.isConnected && typeof previous.focus === "function") focusEl(previous);
    }
  };
}

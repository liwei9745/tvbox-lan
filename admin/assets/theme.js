/* 界面主题切换：classic（经典深色控制台）/ apple（Apple 浅色界面）· 持久化 localStorage。 */
const STORAGE_KEY = "tvbox.uiTheme";
const root = document.documentElement;

function normalize(theme){ return theme === "apple" ? "apple" : "classic"; }

/* 浏览器/PWA 的 theme-color 与 Android 宿主的系统栏同步（Apple 浅色 / 经典深色）。 */
function syncHostTheme(theme){
  const apple = theme === "apple";
  try {
    const meta = document.querySelector('meta[name="theme-color"]');
    if(meta) meta.setAttribute("content", apple ? "#F2F2F7" : "#0F172A");
  } catch(_) {}
  try {
    if(window.TVBoxHost && typeof window.TVBoxHost.setUiTheme === "function") window.TVBoxHost.setUiTheme(theme);
  } catch(_) {}
}

function syncButtons(theme){
  document.querySelectorAll("[data-ui-theme-set]").forEach((btn) => {
    const on = btn.getAttribute("data-ui-theme-set") === theme;
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    if(btn.getAttribute("role") === "menuitemradio") btn.setAttribute("aria-checked", on ? "true" : "false");
  });
}

export function applyUiTheme(theme, persist = true){
  theme = normalize(theme);
  root.setAttribute("data-ui-theme", theme);
  root.setAttribute("data-theme", theme === "apple" ? "light" : "dark");
  if(persist){ try { localStorage.setItem(STORAGE_KEY, theme); } catch(_) {} }
  syncButtons(theme);
  syncHostTheme(theme);
  try { document.dispatchEvent(new CustomEvent("ui-theme-change", { detail: { theme } })); } catch(_) {}
  return theme;
}

export function currentUiTheme(){
  return normalize(root.getAttribute("data-ui-theme") || "classic");
}

function init(){
  let initial = currentUiTheme();
  try {
    const url = new URL(location.href);
    const q = url.searchParams.get("ui");
    if(q === "apple" || q === "classic"){
      initial = q;
      try { localStorage.setItem(STORAGE_KEY, q); } catch(_) {}
      // 只在首次打开时用 ?ui= 覆盖并写入偏好；从地址栏移除，避免之后切换主题被刷新还原。
      url.searchParams.delete("ui");
      try { history.replaceState(null, "", url.pathname + (url.search || "") + url.hash); } catch(_) {}
    }
  } catch(_) {}
  applyUiTheme(initial, false);
  document.addEventListener("click", (ev) => {
    const btn = ev.target && ev.target.closest ? ev.target.closest("[data-ui-theme-set]") : null;
    if(!btn) return;
    const next = applyUiTheme(btn.getAttribute("data-ui-theme-set") || "classic");
    try { if(window.__themeToast) window.__themeToast(next); } catch(_) {}
  });
  window.addEventListener("storage", (ev) => {
    if(ev.key === STORAGE_KEY && ev.newValue){ applyUiTheme(ev.newValue, false); }
  });
}

if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
else init();

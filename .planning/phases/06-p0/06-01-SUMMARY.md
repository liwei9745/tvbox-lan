---
phase: 06-p0
plan: 01
status: complete
completed: 2026-12-30
requirements: [RSP-01, RSP-02, RSP-03, RSP-04]
---

# Phase 6 Summary: P0 多端触控命中区与弹层可访问性基线

## 交付内容

- **触控基线**：`admin/assets/tokens.css` 增 `--tap-min:44px`；新增 `admin/assets/touch.css`（apple-theme 之后加载）：`@media (pointer: coarse)` → 48px，`html.tv-mode` → 0（P0 不改 TV 10-foot 几何）；非 TV 控件用 `max(原尺寸, var(--tap-min))` 只升不降；`.lib-check`/`.switch` 整行 label 命中区放大而视觉轨道/方框不变；固定顶栏/底栏滚动余量（`scroll-margin-block:84px / 80px+safe-area`）。
- **布局修复**：390px 资源库 `.lib-grid` 手机列 `minmax(0,1fr)` + `.lib-card{min-width:0}`，触控放大后操作按钮换行不再被裁切。
- **焦点陷阱**：新增 `admin/assets/focus-trap.js`（Tab/Shift+Tab 循环、focusin 守卫、背景 inert + aria-hidden、嵌套/释放还原、归还 opener）；`ui.js` 抽屉与 `global-search.js` 接入；搜索接入 pushState/popstate/history.back，选择结果 replaceState 替换搜索条目，不遗留空搜索层。
- **hover/focus**：`.card-hover`、`.lib-card`、`.adv-tile`、Apple `.quick-link.card` 的抬升/阴影收进 `(hover:hover) and (pointer:fine)`；补 focus-visible/focus-within 等价反馈；保留 reduced-motion。
- **测试**：新增 `tests/test_responsive_p0.py`（6 项静态契约）、`tests/test_responsive_p0_ui.py`（3 项离线 Playwright：真实 app.html + mock API + 控件矩阵，覆盖 390/600/768/834/1024 coarse、1440 fine、320/844×390 溢出、抽屉/搜索 30 次 Tab 循环、Escape/Back/结果导航）；`.github/workflows/tests.yml` browser-smoke 增加 P0 步骤；版本断言同步 `20261230p`。
- **文档/状态**：`docs/多端响应式设计审查.md`（前置）、`docs/源测试体系.md` §57、README、部署说明；`.planning/REQUIREMENTS.md` RSP-01..04、ROADMAP Phase 6、本 SUMMARY。

## 关键决策

- **P0 只改非 TV**：TV `--tap-min:0px` + 触控结构规则 `html:not(.tv-mode)`，保持 10-foot 几何与 D-pad 焦点顺序；TV 字号/安全区/高密度简化、双主导航留 P2。
- **floor 用 `max()` 而非 `!important`**：不缩小既有更大尺寸（preset 64、health chip 64、TV deck 64、TV 48/56 等）；直加的 min-width/min-height 只作用于非 TV。
- **触控放大后先保证内容可达**：资源库卡片允许收缩+换行；固定栏用 scroll-margin 防止焦点/tap 自动滚动后落在导航栏下导致点击偏移（320px 过滤重置回归即由此修复）。
- **焦点归还统一进 `trapFocus`**：抽屉保留既有 opener/Escape/Back/`data-tv-modal` 语义；搜索独立 `__tvboxSearch` history token，避免和抽屉的 `__tvboxDrawer` 冲突。
- **不引入依赖、不改 API/文案/信息架构/主题视觉语言**；仅新增一个纯前端聚焦模块和样式层。

## 验证

- **全量单测**：`python -B -m unittest discover -s tests -p "test_*.py"` → **440 tests OK**。
- **P0 浏览器回归**：`tests/test_responsive_p0_ui.py` 3 项通过（本地 Edge；CI 用 bundled Chromium）。
- **既有浏览器**：`tests/test_preset_import_ui.py` 4 项通过；完整 `tests/stage_mobile_smoke.py`（Edge 本地替换 chrome channel）通过（TV D-pad、冷启动 JS、320/360/375/390/844/1280 状态网格、多宽度 Android/Docker 冒烟）。
- **真页面 sweep**（非 TV 390 classic/apple、600、768、834 classic/apple、1024、1440；10 路由；80 次）：选中控件 0 个 < 阈值（coarse 48 / fine 44）；每次 `scrollWidth == 视口宽`；0 pageerror。
- **320px / 844×390**：7 路由 × classic/apple 均无页面级横向滚动；320 过滤重置可稳定点击。
- **焦点实测**：抽屉 14 次 Tab / 搜索 30 次 Tab 不逃逸；打开时 `.app` inert+aria-hidden，关闭恢复；Escape/Back 后焦点回到 opener；搜索跨路由跳转后 Back 回 dashboard 不重开搜索层。
- **截图目检**：390 概览/资源库（双主题）、834 概览/资源库/设置、1440 资源库/概览；无 pageerror。
- 说明：CI 运行结果需以 GitHub Actions 为准；本地浏览器为 Edge，CI 为 bundled Chromium。

## 限制与后续

- 未覆盖（按计划）：TV 10-foot/P2、600–839 导航与 768→769 外壳悬崖/P1、Android 系统栏 Apple 浅色同步/P1、折叠屏/分屏/容器查询/RTL/P3。
- 触控下限只覆盖 UI 交互控件（按钮/表单/开关/导航/表格操作等）；纯行内文本链接不强制 44px（WCAG 2.5.5 行内例外），高密度表格行内链接仍可读但未放大。
- `.switch`/`.lib-check` 命中区测试基于元素矩形与 label 行；不同 WebView 的 `:has()` 支持需 Android System WebView 105+（本项目现代 WebView 基线；旧内核仅退化 floor，不影响功能）。
- 回滚：回退 `admin/app.html` 资源版本、`touch.css`、`focus-trap.js`、相关 CSS/JS 即可；无数据/API 迁移。

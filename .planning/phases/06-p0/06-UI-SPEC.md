---
phase: "06"
slug: "p0"
status: approved
shadcn_initialized: false
preset: none
created: "2026-12-30"
---

# Phase 6 — P0 多端触控命中区与弹层可访问性 UI Design Contract

> 本 contract 锁定 P0 的触控、焦点与交互约束；不改变现有信息架构、双主题视觉语言、文案与 TV 10-foot 几何（TV 归 P2）。

---

## Scope Fence

- 适用：手机（<600 及 ≤768 现有手机壳）、平板（600–1100）、桌面 Web；Android WebView / iPad Safari / 桌面浏览器。
- 不适用：`html.tv-mode` 的 10-foot 字号与布局（P2）、600–839 导航档位改造（P1）、Android 系统栏主题同步（P1）。
- 不新增第三方依赖、不引入 Material 第三主题、不改业务 API/数据流、不改文案。

## Design System

| Property | Value |
|----------|-------|
| Tool | none（原生 HTML/CSS/JS，无构建链） |
| Preset | none |
| Component library | 现有自研组件（components.css / layout.css / pages.css / apple-theme.css） |
| Icon library | 现有内联 SVG sprite `#i-*` |
| Font | 现有 token：Fira Sans + 系统字体；Apple 主题使用 Apple 系统字体栈 |

## Component Inventory

No package to enumerate — this project is plain static assets, not a component package. Known components touched by P0:

| Component | Where | P0 change |
|-----------|-------|-----------|
| Button `.btn` / `.btn.sm` / `.btn.ghost` | components.css, apple-theme.css | 44px 桌面 / 48px coarse 下限，不缩小既有更大尺寸 |
| Icon button `.icon-btn` / `.nav-toggle` / `.nav-open` | layout.css | 同上；命中区 ≥44/48px |
| Chip `.chip` / segmented `.seg-btn` / tab `.subtab` | components.css, pages.css | 高度下限；保留横向滚动/换行 |
| Form controls `input` / `select` / `textarea` | components.css, touch.css | 高度下限；字号/视觉不变 |
| Switch `.switch` / checkbox `.lib-check` / label row | pages.css, touch.css | 可见轨道/方框不变；整块命中区 44/48px |
| Sidebar nav / help menu / bottom nav | layout.css | 导航项 ≥44/48px；底部导航保持 56px |
| Library card `.lib-card` + `.lib-acts` | pages.css | 允许网格/卡片收缩并换行，避免 320–390px 裁切操作 |
| Modal drawer & global search | ui.js, global-search.js, new focus-trap.js | 共用焦点陷阱、背景 inert、关闭归还、返回键关闭 |

## Spacing Scale

Declared values (multiples of 4):

| Token | Value | Usage |
|-------|-------|-------|
| xs | 4px | 行内 gap（`.row`） |
| sm | 8px | 控件间距、默认 gap |
| md | 16px | 卡片内边距/区块间距 |
| lg | 24px | 页面级间距 |
| xl | 32px | 大区块 |
| 2xl | 48px | P0 触控下限（coarse） |
| 3xl | 64px | TV deck、历史大控件既有尺寸（不动） |

- `--tap-min` = 44px（桌面）；`@media (pointer: coarse)` = 48px（手机/平板，Android Material 48dp + Web 44px floor 的严格者）。
- 例外/新增：非 TV 内容控件 `scroll-margin-block-start: 84px`、`scroll-margin-block-end: calc(80px + env(safe-area-inset-bottom))`，用于固定顶栏/底部导航避让；不属于间距 token，不影响视觉排布。

## Typography

| Role | Size | Weight | Line Height |
|------|------|--------|-------------|
| Body | 16px | 400 | 1.6（Apple 约 1.55） |
| Label | 14px（小标签 12.5–13px） | 500–600 | 1.5–1.6 |
| Heading | 22px | 600–700 | 1.3 |
| Display | 28px | 600 | 1.2 |

P0 **不调整字号/字重/行高**；TV 的 10-foot 字号属于 P2，另行 UI-SPEC。

## Color

沿用两套主题现有语义令牌，不新增颜色：

| Role | Classic dark | Apple light | Usage |
|------|--------------|-------------|-------|
| Dominant (60%) | `#0F172A` / `#0B1220` | `#f2f2f7` | 背景/页面 |
| Secondary (30%) | `#16203A` / `#1B2740` | `#fff` | 卡片/侧栏/弹层 |
| Accent (10%) | `#5AA2FF` / `#3D8BFD` | `#0062ce` 文字、`#0071ec` 主按钮 | 主操作、焦点环、选中态 |
| Destructive | `#EF4444` 语义色 | `#b3261e` 文字、`#de332a` 按钮 | 删除/危险操作 |

- Accent 仅用于主操作、当前导航/选中态、链接与焦点指示；不扩大其装饰面积。
- 焦点指示：经典 `:focus-visible` 2px `--ring` outline；Apple 2px `#007aff`；TV 继续使用既有 `tv-mode :focus` 光晕 + 1.012 缩放（不变）。
- 不更改对比度 token，不改变状态颜色语义。

## Copywriting Contract

P0 不新增界面文案；沿用现有文案与双语文案风格（中文为主）：

| Element | Copy |
|---------|------|
| Primary CTA | 现有「去检测中心」「一键检测」等不变 |
| Empty state heading | 现有「还没有扫描记录」等不变 |
| Empty state body | 现有引导文案不变 |
| Error state | 现有「读取失败」+ `e.message` 不变 |
| Destructive confirmation | 现有「删除这个源」/「此操作不可撤销」不变 |

## UI Considerations

| Category | Element(s) | Status | Resolution / Verification |
|----------|------------|--------|---------------------------|
| focus | Drawer / global search | covered | 打开后焦点进入弹层；Tab/Shift+Tab 循环 30 次不出弹层；关闭/取消/选择结果后背景 inert 清除；Escape/Backdrop/返回键路径明确 |
| focus restore | 抽屉 / 搜索 | covered | Escape、Backdrop、Android Back 关闭后焦点回到打开前元素；结果跳转不回到空搜索层 |
| overflow | 手机 320 / 横屏 844×390 | covered | 真实 dashboard + 组件矩阵 `scrollWidth <= innerWidth+1`；`.scroll` 表格内部滚动；资源库卡片允许收缩/换行 |
| long-text | 按钮/标签/卡片标题 | backstop | 沿用现有省略/换行策略；P0 不新增长文案；320px 与 200% 文字缩放由既有 stage smoke 覆盖 |
| touch | 按钮/芯片/输入/开关/表格操作 | covered | coarse 48px、desktop 44px；视觉轨道/复选框不变；2026-12-30 真页面 10 路由 sweep 0 个选中控件 < 阈值（TV 除外） |
| hover | 卡片/磁贴 hover 抬升 | covered | 仅在 `(hover:hover) and (pointer:fine)` 生效；`focus-visible`/`focus-within` 等价反馈；reduced-motion 继续禁用位移 |
| keyboard | 非 TV 键盘 | covered | 原生按钮/链接/表单；焦点陷阱仅作用于模态；TV D-pad 焦点路径不变（限定非 TV） |
| error | 热点页 | backstop | 无新增接口/错误文案；沿用现有网络/数据错误处理 |

## Registry Safety

| Registry | Blocks Used | Safety Gate |
|----------|-------------|-------------|
| N/A — no shadcn / third-party registry | none | not applicable |

## Checker Sign-Off

- [x] Dimension 1 Copywriting: PASS (no copy changes)
- [x] Dimension 2 Visuals: PASS (layout checked at 390/834/1440 screenshots; classic + Apple)
- [x] Dimension 3 Color: PASS (existing tokens unchanged)
- [x] Dimension 4 Typography: PASS (unchanged; TV deferred to P2)
- [x] Dimension 5 Spacing: PASS (44/48 floor via max(); fixed-bar scroll margins)
- [x] Dimension 6 Registry Safety: PASS (not applicable)
- [x] Dimension 7 Inventory Provenance: PASS (static assets inventoried from repo, no component package)

**Approval:** approved 2026-12-30（本阶段自审；由静态契约测试 + Playwright 回归 + 真页面 sweep 验证）

---
phase: "08"
slug: "p2-tv"
status: approved
shadcn_initialized: false
preset: none
created: "2026-12-30"
revised: "2026-12-30"
---

# Phase 8 — P2 TV 10-foot 字号、简化视图与底部 deck 唯一导航 UI Design Contract

> 本 contract 锁定 TV `html.tv-mode` 的 10-foot 设计层、56–64px 目标、stage/library/clients/help 简化视图，以及**最终 C 方案导航**：TV 隐藏侧栏，底部 5 项 deck + “更多页面”抽屉作为唯一一级主导航。非 TV 页面保持 P0/P1 原样。
> 修订记录：2026-12-30 首版按方案 A 实现“单侧栏”（`337f147`/`5efde77`）；验收反馈后按产品确认改为 C 方案（`00f0e6e`）。10-foot 令牌与页面精简保留。

## Scope Fence

- 适用：Android TV 宿主（1080p；HK1 实测 1920×1080 / density 240 → 1280×720 CSS 视口）与 `html.tv-mode` Web 模拟；classic + Apple 双主题。
- 不适用：非 TV 手机/平板/桌面（P0/P1 保持不变；手机底部导航保持原样）；P2-4 遥控器长文本输入（最近查询/语音/手机代填）留待后续。
- 保留：P0 焦点环/焦点陷阱、P1 三档导航与容器查询、双主题令牌、TV D-pad 分区、`prefers-reduced-motion`。

## Design System

| Property | Value |
|----------|-------|
| Tool | none（原生 HTML/CSS/JS） |
| Preset | none |
| Component library | 现有自研组件 + 新 `admin/assets/tv.css` TV 层 |
| Icon library | 现有内联 SVG sprite `#i-*` |
| Font | 现有系统字体栈（不变） |

## 10-foot Tokens (html.tv-mode)

| Token | Value | 用途 |
|-------|-------|------|
| `--tv-fs-body` | 20px | 正文/说明基准；body `font-weight:500`、`line-height:1.55` |
| `--tv-fs-sm` | 16.5px | `.hint` 次级说明 |
| `--tv-fs-btn` | 19px | 按钮文字（`.btn` / `.btn.sm`）与底部 deck 项 |
| `--tv-fs-title` | 22px | 卡片标题 `.card-title` |
| `--tv-fs-h2` | 30px | 页面二级标题（帮助 hero 32px） |
| `--tv-tap` / `--tap-min` | 56px | 按钮/输入/标签/开关/复选/底部 deck 命中区（deck 项 64px） |
| `--tv-pad` | 40px | TV 内容、顶栏与 deck 左右安全边距（tvOS 60pt ≈ 40 CSS px @1280） |

- 顶部栏压缩：`padding:12px 40px; min-height:76px`，`h1 28px`、`.sub 16px`，隐藏装饰 `.eyebrow`、`.kbd-hint` 与 `.nav-open`；classic 91px、Apple 89px。
- 隐藏侧栏后内容宽 1280px、内宽 1200px；`.content` 底部留 `calc(120px + env(safe-area-inset-bottom))`（deck 高 93px + 呼吸空间），避免最后内容被 deck 遮挡。
- 卡片内边距 24px；表体 17–18px；`.tag` 15px；KPI 行保持单行（数据含搜索异常/待确认时最多 7 列；k 15 / v 32 / sub 14）。

## Navigation Contract（C 方案，最终）

| 项 | 规格 |
|----|------|
| 侧栏 | `html.tv-mode .sidebar{display:none!important}`；DOM 保留供“更多”克隆链接，不占内容宽 |
| 底部 deck | `.bottomnav` 固定底部；`grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; z-index:60`；左右 40px + safe-area；上下 14px + safe-area；实测高 93px |
| 入口 | 导入源 `#/import`、检测中心 `#/stage`、客户端订阅 `#/clients`、设备连接 `#/devices`、更多 `button#bnMore` |
| deck 项 | `.bn-item` 64px 高、19px/600、24px 图标、行内 icon+label、圆角 14px、各 230×64；active 左侧 3px accent 条 + 高亮描边/渐变底 |
| 溢出高亮 | 非 deck 路由（概览/帮助/资源库/设置等）在 `syncBottomNav()` 中令 `#bnMore` 加 `.on`；deck 路由高亮对应项并设 `aria-current="page"` |
| 更多抽屉 | `openTvMore()` 恢复：1080px 宽抽屉 `#tvMore`（`.tv-more-drawer`）列出侧栏 18 个页面；`.tv-more-grid` 3 列、gap 12px；`.tv-more-item` 64px 高/19px/24px 图标，当前页 `.on` 并默认聚焦；`aria-expanded` 同步；`aria-controls` 在 `sideNav`/`tvMore` 间切换；打开后 `aria-controls="tvMore"` |
| 关闭/路由 | Escape/关闭按钮/遮罩关闭后焦点归还 `#bnMore`（经 drawer opener）；`aria-expanded=false`、controls 复位 `sideNav`；点击页面链接关闭抽屉并设置 `location.hash`；重复打开或已有 `[data-tv-modal]` 时忽略 |
| 主题 | classic 使用主题变量渐变/描边；Apple `html[data-ui-theme="apple"].tv-mode .bottomnav` 为半透明玻璃底、浅灰项、蓝色高亮；toast 上移 108px + safe-area |
| 移动端 | `<600` 底部导航/布局保持原样；所有 deck 规则仅在 `html.tv-mode` 生效 |

## Page Simplification Contract

| 页面 | 默认可见 | 展开/收起 | 主操作（可见） | 折叠次要操作（`更多` 展开后可见） |
|------|----------|-----------|----------------|--------------------------------------|
| 检测中心 `stage` | 前 8 行；按钮 2/行（检测 + 更多） | `显示全部（n）` ↔ `收起列表`；筛选/刷新后重置 | 检测 | 网络、本机实播、详情、转正 |
| 资源库 `library` | 3 列卡，前 6 张；按钮 2/卡（详情 + 更多） | `显示本页全部（n）` ↔ `收起列表`；翻页/筛选后重置 | 详情 | 编辑、复制接口、拨测、删除、转正 |
| 客户端订阅 `clients` | 订阅地址前 2 个客户端；首页包卡片主操作 + 更多 | `显示全部客户端（n）` ↔ `收起列表`；重新加载后重置 | 复制、预览、单链开关、导入包内 CMS、启用成人链接 | 首页包卡片：导入 JS 源、刷新、删除、复制 md5/JS 地址 |
| 帮助 `help` | 单列布局（`help-grid` 1 列） | — | 下载/主题/入口按钮 | —（不把 4 行接口表改卡片；17px 表格完整适配） |

- 通用 TV 操作折叠：`.tv-action-more` 仅 TV 显示；`.tv-secondary` TV 默认隐藏，`html.tv-mode .tv-actions-open .tv-secondary{display:inline-flex}`；document 级 `[data-tv-more]` 委托切换 `tv-actions-open`，同步 `aria-expanded`、按钮文案「更多/收起」，展开后聚焦 scope 内首个可用且可见的 `.tv-secondary`。
- 通用 TV 列表工具条 `.tv-list-tools.tv-only` 置于列表上方（`hint` 说明 + 56px 按钮）；默认 `display:none`，TV 下为 `flex`；非 TV 不渲染可见工具条。
- 列表显示上限：stage 保留既有 400 行上限、library 沿用每页大小；TV 仅通过 CSS 隐藏后续行/卡片并在切回时移除 `tv-show-all`。
- 帮助：单列、hero h2 32px、正文 19px、steps 19px、download 18px、表格 17px、`.help-table{min-width:0}`；表格完整落在 `.scroll` 内，无内部横滚。

## Focus & Scroll Contract

- `core.js` 全局 focusin 平滑滚动在 `html.tv-mode` 跳过（由 tv-nav 统一接管），避免 mousedown 聚焦后页面平移导致点击落空。
- `tv-nav.js` page zone 安全区：`safeTop = topbar.bottom + 16`；`deckTop = deck && getComputedStyle(deck).display !== "none" ? deck.getBoundingClientRect().top : innerHeight`；`safeBottom = Math.max(24, innerHeight - deckTop + 16)`；元素在 `[safeTop, innerHeight - safeBottom]` 内不滚动，否则居中滚动。
- D-pad：概览内容区 `ArrowDown` 4 步进入底部 deck（命中“客户端订阅”），`ArrowRight` 至“更多”，`Enter` 打开抽屉并聚焦当前页；`Escape` 关闭并把焦点还给 `#bnMore`；抽屉内链接可点击切换路由。检测中心 `ArrowDown` ≤10 步到首行「检测」→ `ArrowRight` 到「更多」→ `Enter` 展开并聚焦首个可用次操作。
- 现有 TV 焦点环（2px + 6px 光晕）、reduced-motion、drawer focus-trap（Tab 循环、背景 inert、Escape/遮罩/返回关闭）沿用。

## Spacing Scale

沿用 4/8/12/16/24/32/48/64 令牌；TV 结构值：内容/顶栏/deck 左右 40px、卡片内边距 24px、deck 项 64px 高 + gap 12px + 上下 14px、More 抽屉 1080px/3 列/gap 12px、列表工具条上方 20px。

## Typography

见 10-foot tokens；非 TV 字号体系不变（Body 16 / Label 14 / Heading 22 / Display 28）。TV 字重正文/控件 ≥500，标题 600–700（沿用既有标题字重）。

## Color

- 界面颜色令牌不变（经典深色 / Apple 浅色两套）；TV 层仅改字号、间距、目标与显隐，不新增硬编码主题色。
- 系统栏/`theme-color` 沿用 P1：classic `#0F172A`、Apple `#F2F2F7`；Android `TVBoxHost.setUiTheme` 同步。

## Copywriting Contract

| Element | Copy |
|---------|------|
| TV 底部 deck | `导入源` / `检测中心` / `客户端订阅` / `设备连接` / `更多`（`aria-label="更多页面"`） |
| 更多抽屉 | 标题「更多页面」；`#tvMore`；当前项高亮；关闭按钮「✕」/「关闭」 |
| 检测中心工具条 | `TV 精简视图：默认显示前 8 个，共 n 个`；按钮 `显示全部（n）` / `收起列表`；展开后 `已显示全部 n 个` |
| 资源库工具条 | `TV 精简视图：默认显示前 6 个，共 n 个`；按钮 `显示本页全部（n）` / `收起列表`；展开后 `已显示本页全部 n 个` |
| 客户端订阅工具条 | `TV 精简视图：默认显示前 2 个客户端，共 n 个`；按钮 `显示全部客户端（n）` / `收起列表`；展开后 `已显示全部 n 个客户端` |
| 次要操作折叠按钮 | `更多` ↔ `收起`，带 `aria-expanded` |
| 非 TV | 上述工具条、操作折叠与 TV deck 均不显示；既有文案不变 |

## UI Considerations

| Category | Element(s) | Status | Resolution / Verification |
|----------|------------|--------|---------------------------|
| navigation | TV 唯一主导航 | covered | 隐藏侧栏；底部 5 项 deck + More 抽屉；溢出页面高亮“更多”；Playwright 4 项含 D-pad 打开/关闭/跳转 |
| typography | TV body/buttons/deck/tables | covered | 20/500、按钮 19px、deck 19px、h1 28px、help h2 32px；P2 测试断言 |
| targets | TV controls & deck | covered | 核心控件、5 个 deck 项（64px）、18 个 More 项（64px）全部 ≥56px；全路由审计 0 个 bad |
| layout | TV shell/content | covered | 侧栏不占宽度；content 1280/内宽 1200；底部 padding 120px；无页面横向滚动（1280） |
| stage | 行/操作 | covered | 8 行、2 操作/行；更多展开→次要可见+焦点；显示全部 12 行；收起恢复；P2 浏览器回归 |
| library | 卡片/操作 | covered | 6 卡、2 操作/卡；更多→7 操作；显示本页全部 8 卡；收起恢复；P2 浏览器回归 |
| clients | 客户端/首页包 | covered | 默认 2/11 行、4 个行内链接；展开 11 行；30 个核心控件全部 ≥56px；首页包次要操作折叠；真页面探针 |
| help | 单列/表格 | covered | 单列、hero 32px、p 19px、table 17px 落在滚动容器内；无溢出 |
| focus/scroll | 首屏/底部 deck/抽屉 | covered | 首屏 KPI 不被顶栏遮挡；deck 安全区生效；D-pad 4 步入 deck、Right 至更多、Enter 打开；Escape 焦点归还；stage smoke 通过 |
| overflow | 1280 全页 | covered | 36 次全路由审计：scrollWidth=1280、无 pageerror、无 <56px 核心控件 |
| reduced motion | TV focus/scroll | backstop | 既有 reduced-motion 保留；tv-nav 滚动用 `behavior:auto`；P2 回归以 reduced_motion 跑 |
| system chrome | Android 系统栏 | covered (P1) | P1 实现与 CI 编译保持；HK1 为 TV 宿主（系统栏隐藏），手机/平板系统栏视觉另列真机 |

## Registry Safety

| Registry | Blocks Used | Safety Gate |
|----------|-------------|-------------|
| N/A | none | not applicable |

## Checker Sign-Off

- [x] Dimension 1 Copywriting: PASS（deck 五入口 + 更多页面抽屉 + 现有工具条/按钮文案成对）
- [x] Dimension 2 Visuals: PASS（1280×720 classic + Apple 全页带底部 deck；More 抽屉两主题；stage/library/clients/help 与展开状态）
- [x] Dimension 3 Color: PASS（无新硬编码主题色；Apple 玻璃底/蓝色高亮仅 TV 层；对比度沿用既有）
- [x] Dimension 4 Typography: PASS（body 20/500、btn 19、deck 19、h1 28、help h2 32；表格 17–18px）
- [x] Dimension 5 Spacing: PASS（40px 安全边距、56px 目标、deck 项 64px、顶部 91/89px、content 底部 120px）
- [x] Dimension 6 Registry Safety: PASS（不适用）
- [x] Dimension 7 Inventory Provenance: PASS（仅现有组件 + 新 `tv.css` 层；无第三方依赖）

**Approval:** approved 2026-12-30（本阶段自审；静态 5 项 + 真实 app 浏览器 4 项 + 完整 stage/TV 冒烟 + 36 次全路由审计 + 截图；HK1 C 方案真机/最终 APK 复装与系统栏/3 米边界见 VERIFICATION）

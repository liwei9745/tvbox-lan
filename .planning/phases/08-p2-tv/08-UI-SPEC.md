---
phase: "08"
slug: "p2-tv"
status: approved
shadcn_initialized: false
preset: none
created: "2026-12-30"
---

# Phase 8 — P2 TV 10-foot 字号、简化视图与单一导航 UI Design Contract

> 本 contract 锁定 TV `html.tv-mode` 的 10-foot 设计层：正文/字重/安全区、56–64px 目标、stage/library/clients/help 简化视图、单一侧栏主导航与焦点/滚动行为；非 TV 页面保持 P0/P1 原样。

## Scope Fence

- 适用：Android TV 宿主（1080p，实测 1920×1080 / density 240 → 1280×720 CSS 视口）与 `html.tv-mode` Web 模拟；classic + Apple 双主题。
- 不适用：非 TV 手机/平板/桌面（P0/P1 保持不变）；P2-4 遥控器长文本输入（最近查询/语音/手机代填）留待后续。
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
| `--tv-fs-btn` | 19px | 按钮文字（`.btn` / `.btn.sm`） |
| `--tv-fs-title` | 22px | 卡片标题 `.card-title` |
| `--tv-fs-h2` | 30px | 页面二级标题（帮助 hero 32px） |
| `--tv-tap` / `--tap-min` | 56px | 按钮/输入/标签/开关/复选命中区 |
| `--tv-pad` | 40px | TV 内容与顶栏左右安全边距（tvOS 60pt ≈ 40 CSS px @1280） |

- 顶部栏压缩：`padding:12px 40px; min-height:76px`，`h1 28px`、`.sub 16px`，隐藏装饰 `.eyebrow` 与 `.kbd-hint`；classic 实测 91px、Apple 89px。
- 侧栏：永久侧栏为唯一一级导航；宽度沿用 classic 244px / Apple 260px；导航项 56px 高、18px 字号、22px 图标；`html.tv-mode .bottomnav{display:none!important}`。
- 删除旧 TV 底部 deck 与 `tv-more` 抽屉（`layout.css`/`apple-theme.css`/`app.html` 清理），移动端底部导航仍保留并在 TV 下隐藏。
- 旧 TV 覆盖保留并抬升：quick-head/import/preset 操作 60px/19px；quick-opt 112px；preset-item 88px；adv-tile 96px。
- 卡片内边距 24px；表体 17–18px；`.tag` 15px；KPI 7 列单行保持，k 15 / v 32 / sub 14。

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
- 帮助：`.help-grid` 单列、hero h2 32px、正文 19px、steps 19px、download 18px、表格 17px、`.help-table{min-width:0}`；1280 下表格 892px 落在内容容器内。

## Focus & Scroll Contract

- TV 初始/方向键焦点由 `tv-nav.js`：`scrollToFocus` 对 page zone 增加安全区检查；元素已在 `topbar.bottom + 16` 与 `innerHeight - 24` 之间则不滚动，避免首屏 KPI 被顶栏卷走；否则居中滚动。
- `core.js` 全局 focusin 平滑滚动在 TV 下跳过（由 tv-nav 统一接管），避免 mousedown 聚焦后页面平滑移动导致点击落空/布局跳动。
- D-pad：页面内容区 `ArrowDown` 6 步到达首行「检测」；`ArrowRight` 到达「更多」；`Enter` 展开并把焦点移到首个可用次要操作；D-pad 到检测按钮/焦点高亮断言保留在 `stage_mobile_smoke.py`。
- 现有 TV 焦点环（2px + 6px 光晕）、reduced-motion 与侧栏/内容分区沿用；Escape/返回键语义沿用 P0。

## Spacing Scale

沿用 4/8/12/16/24/32/48/64 令牌；TV 结构值：内容/顶栏左右 40px、卡片内边距 24px、操作间距 10–14px、侧栏项 56px 高、列表工具条上方 20px。

## Typography

见 10-foot tokens；非 TV 字号体系不变（Body 16 / Label 14 / Heading 22 / Display 28）。TV 字重正文/控件 ≥500，标题 600–700（沿用既有标题字重）。

## Color

- 界面颜色令牌不变（经典深色 / Apple 浅色两套）；TV 层仅改字号、间距、目标与显隐，不引入新色值。
- 系统栏/`theme-color` 沿用 P1：classic `#0F172A`、Apple `#F2F2F7`；Android `TVBoxHost.setUiTheme` 同步。

## Copywriting Contract

| Element | Copy |
|---------|------|
| 检测中心工具条 | `TV 精简视图：默认显示前 8 个，共 n 个`；按钮 `显示全部（n）` / `收起列表`；展开后 `已显示全部 n 个` |
| 资源库工具条 | `TV 精简视图：默认显示前 6 个，共 n 个`；按钮 `显示本页全部（n）` / `收起列表`；展开后 `已显示本页全部 n 个` |
| 客户端订阅工具条 | `TV 精简视图：默认显示前 2 个客户端，共 n 个`；按钮 `显示全部客户端（n）` / `收起列表`；展开后 `已显示全部 n 个客户端` |
| 次要操作折叠按钮 | `更多` ↔ `收起`，带 `aria-expanded` |
| 非 TV | 上述工具条与按钮不显示；既有文案不变 |

## UI Considerations

| Category | Element(s) | Status | Resolution / Verification |
|----------|------------|--------|---------------------------|
| typography | TV body/buttons/nav/tables | covered | 1280×720 classic + Apple：body 20/500、按钮 19px、nav 18px、h1 28px；Playwright 断言 |
| targets | TV controls | covered | `.content` 核心控件（btn/btn.sm/seg/chip/subtab/switch/lib-check/input/select/more）全部 ≥56px；侧栏项 56px；浏览器回归 `bad=[]` |
| layout | TV shell | covered | 仅侧栏主导航；底部 deck 隐藏且 DOM 仍供手机；40px 安全边距；无页面横向滚动（1280） |
| stage | 行/操作 | covered | 8 行、2 操作/行；更多展开→次要可见+焦点；显示全部 12 行；收起恢复；P2 浏览器回归 |
| library | 卡片/操作 | covered | 6 卡、2 操作/卡；更多→7 操作；显示本页全部→8 卡；收起恢复；P2 浏览器回归 |
| clients | 客户端/首页包 | covered | 默认 2/11 行、4 个行内链接；展开 11 行；30 个核心控件全部 ≥56px；首页包次要操作折叠；真页面探针 |
| help | 单列/表格 | covered | 单列、hero 32px、p 19px、table 17px；892px 表格落在 1036px 内容宽内；无溢出 |
| focus/scroll | 首屏/D-pad | covered | 首屏 KPI 不被顶栏遮挡（scrollY=0）；D-pad 6 步到检测，更多展开聚焦；完整 stage smoke 通过 |
| overflow | 1280 全页 | covered | 各 TV 路由 `scrollWidth=1280`；无 pageerror |
| reduced motion | TV focus/scroll | backstop | 既有 `prefers-reduced-motion` 保留；tv-nav 滚动用 `behavior:auto`；P2 回归以 reduced_motion 跑 |
| system chrome | Android 系统栏 | covered (P1) | P1 实现与 CI 编译保持；HK1 为 TV 宿主（系统栏隐藏），手机/平板系统栏视觉确认另列真机项 |

## Registry Safety

| Registry | Blocks Used | Safety Gate |
|----------|-------------|-------------|
| N/A | none | not applicable |

## Checker Sign-Off

- [x] Dimension 1 Copywriting: PASS（新增文案与既有按钮文案一致；工具条说明/按钮/展开状态成对）
- [x] Dimension 2 Visuals: PASS（1280×720 classic + Apple 的 dashboard/stage/library/clients/help 截图；更多/显示全部展开状态截图）
- [x] Dimension 3 Color: PASS（无新色值；Apple 主题沿用；对比度沿用既有）
- [x] Dimension 4 Typography: PASS（body 20/500、btn 19、nav 18、h1 28、help h2 32；表格 17–18px）
- [x] Dimension 5 Spacing: PASS（40px 安全边距、56px 目标、24px 卡片内边距、顶栏 91/89px）
- [x] Dimension 6 Registry Safety: PASS（不适用）
- [x] Dimension 7 Inventory Provenance: PASS（仅现有组件 + 新 `tv.css` 层；无第三方依赖）

**Approval:** approved 2026-12-30（本阶段自审；静态契约 + 真实 app 浏览器回归 + 完整 stage/TV 冒烟 + 真页面截图；HK1 安装/截图与系统栏限制见 VERIFICATION）

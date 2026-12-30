---
phase: "07"
slug: "p1-android"
status: approved
shadcn_initialized: false
preset: none
created: "2026-12-30"
---

# Phase 7 — P1 平板自适应导航与 Android 系统栏主题 UI Design Contract

> 本 contract 锁定三档导航、内容驱动的设置/帮助列布局、以及 Android 系统栏跟随主题；不改变 P0 触控基线、视觉语言与 TV 10-foot 几何（P2）。

## Scope Fence

- 适用：手机（<600）、平板（600–839 Rail / ≥840 侧栏）、桌面 Web、Android 手机/平板宿主。
- 不适用：TV `html.tv-mode` 的 10-foot 字号/布局、高密度页面简化与双主导航（P2）；折叠屏/分屏（P3）。
- 保留：P0 的 44/48px 触控下限、焦点陷阱、双主题令牌、TV D-pad 几何。

## Design System

| Property | Value |
|----------|-------|
| Tool | none（原生 HTML/CSS/JS） |
| Preset | none |
| Component library | 现有自研组件（components/layout/pages/apple-theme） |
| Icon library | 现有内联 SVG sprite `#i-*` |
| Font | 现有系统字体栈（不变） |

## Navigation Contract

| 档位 | 视口 | 主导航 | 展开/折叠 | 内容宽 |
|------|------|--------|-----------|--------|
| Compact | <600px | 底部 Navigation Bar + 模态抽屉 | nav-open / 遮罩 / Escape / 点击链接关闭 | 视口宽 |
| Medium | 600–839px | 64px Navigation Rail（默认） | Rail 顶部 `.nav-toggle` 展开为 208px 内联侧栏；再点收起；偏好存 `tvbox.nav.medium` | 视口宽 − 64；展开时 −208 |
| Expanded | ≥840px | 永久侧栏（≤1100: 208px；>1100: 244px；Apple 主题沿用现有宽度） | `.nav-toggle` 折叠为 64px Rail；偏好存 `tvbox.nav` | 视口宽 − 侧栏宽 |

- 768→769 不再跨档：两者均为 64px Rail，内容宽差 1px。
- 600/840 是刻意档位边界（Android Window Size Class 600/840 + iPad regular 宽度）；`<600` 才保留底部 Tab Bar，避免 iPad 768 竖屏出现底部栏。
- Rail 标签视觉隐藏但保留可访问名称；为每个链接补 `title`；`nav-toggle` 的 `aria-label` 在「展开侧栏 / 收起侧栏」间切换，`aria-expanded` 同步。
- 首屏防闪：head 内联脚本在 600–839 且未保存 `tvbox.nav.medium=expanded` 时先加 `html.nav-auto-rail`，CSS 首绘即 Rail；模块初始化后改用 `.rail` 并移除预判类。

## Content Layout Contract

- `#page` 设置 `container-type:inline-size; container-name:page`；子布局按内容宽度而非视口宽度响应（导航档位切换会让内容宽非单调变化）。
- 设置页：内容盒 `<720px` 单列；`≥720px` 恢复 12 栏、常规卡片 6+6 两列（834 Rail 内容盒约 730px → 两列；1024 → 两列；840 展开侧栏内容盒约 592px → 单列；1280/1440 → 两列）。
- 帮助页：内容盒 `<940px` 单列；`≥940px` 恢复 1.45fr / 0.9fr 两列（834/1024 单列，1280/1440 两列）。
- 帮助表格：`.scroll table.tbl.help-table{min-width:640px}`，不再被旧的 `min-width:780px` 兜底规则撑宽；834/1024 在 `.scroll` 内完整显示，不产生表格内横向滚动。
- 不支持容器查询的旧引擎降级为单列（不破坏可读性）；现代 WebView/Safari 基线已在 P0 说明（`:has()`/容器查询）。

## Spacing Scale

沿用现有 4/8/12/16/24/32/48/64 令牌；新增/调整的结构值：Rail 64px、侧栏 208px（≤1100）/244px、内容内边距按现有 18–28px；无新视觉间距体系。

## Typography

不变：Body 16 / Label 14（小标签 12.5–13）/ Heading 22 / Display 28；Rail 标签在视觉上隐藏，不改变字号 token。TV 字号留 P2。

## Color

- 界面颜色令牌不变（经典深色 / Apple 浅色两套）。
- 新增系统栏/浏览器主题色同步：经典 `#0F172A`（浅色系统图标），Apple `#F2F2F7`（深色系统图标）；`<meta name="theme-color">` 同步更新。
- Android 宿主同时设置 `statusBarColor`/`navigationBarColor` 与 `safeRoot` 背景色，兼容 Android 15 edge-to-edge 忽略 bar color 的情况；系统图标外观由 `WindowInsetsControllerCompat` 按主题切换。

## Copywriting Contract

| Element | Copy |
|---------|------|
| 主导航展开/收起 | `aria-label`：展开时「展开侧栏」，收起时「收起侧栏」；无新增可见文案 |
| Rail 链接提示 | `title` 复用现有导航标签（概览/使用指南/导入源…） |
| 设置/帮助/下载/主题 | 现有文案不变 |

## UI Considerations

| Category | Element(s) | Status | Resolution / Verification |
|----------|------------|--------|---------------------------|
| navigation | 三档主导航 | covered | 390/599 抽屉；600/768/769/834/839 Rail 64；840/1024/1280 侧栏；768→769 内容宽差 1px；无横向滚动 |
| accessibility | Rail 链接 / nav-toggle | covered | 视觉隐藏标签保留 accessible name；role link「概览」可查；title 提示；aria-label/aria-expanded 同步 |
| state | Rail 展开/折叠偏好 | covered | `tvbox.nav.medium`（默认 rail）与 `tvbox.nav`（桌面）分离；刷新保持；跨档切换按各自偏好/默认 |
| layout | 设置/帮助 | covered | 容器查询：834/1024 设置两列、帮助单列且表格完全适配；840 设置单列；1280 帮助两列；无页面横向滚动 |
| overflow | 帮助表格 | covered | 834/1024 `tableScroll <= tableClient`；1280 两列时允许 `.scroll` 内滚动（保留原设计） |
| platform chrome | Android 系统栏 + theme-color | covered | JS 主题初始化/切换/跨标签同步均调用 `TVBoxHost.setUiTheme` 并更新 meta；宿主设置颜色、浅色图标标志、safeRoot 背景；CI Android 构建验证 |
| reduced motion | 抽屉/焦点过渡 | backstop | 既有 `prefers-reduced-motion` 规则保留；Rail 本身无动画；刷新/跨档不依赖动效 |
| TV | `html.tv-mode` | covered (negative) | P1 不改变 TV 几何/焦点；Rail 规则仅 ≥600；TV 1280 仍侧栏 + deck；P2 再提升 |

## Registry Safety

| Registry | Blocks Used | Safety Gate |
|----------|-------------|-------------|
| N/A | none | not applicable |

## Checker Sign-Off

- [x] Dimension 1 Copywriting: PASS（仅 aria-label/title，沿用现有标签）
- [x] Dimension 2 Visuals: PASS（600/768/834/840/1024 截图；经典 + Apple 抽样）
- [x] Dimension 3 Color: PASS（主题令牌不变；系统栏/主题色两值）
- [x] Dimension 4 Typography: PASS（不变；TV 留 P2）
- [x] Dimension 5 Spacing: PASS（Rail 64、侧栏 208/244、内容盒 720/940 容器阈值）
- [x] Dimension 6 Registry Safety: PASS（不适用）
- [x] Dimension 7 Inventory Provenance: PASS（静态资源与现有组件清单）

**Approval:** approved 2026-12-30（本阶段自审；静态契约 + 真实 app 浏览器回归 + 截图验证）

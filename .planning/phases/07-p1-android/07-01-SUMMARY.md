---
phase: 07-p1-android
plan: 01
status: complete
completed: 2026-12-30
requirements: [RSP-05, RSP-06, RSP-07]
---

# Phase 7 Summary: P1 平板自适应导航与 Android 系统栏主题同步

## 交付内容

- **三档导航**：`admin/assets/layout.css` 手机壳 768→599；600–839 默认 64px Rail（`html.nav-auto-rail` 首屏预判 + `.rail` 状态）；≥840 侧栏 208/244（Apple 260）；TV deck `min-width:769px` 保留。`admin/assets/app.html`：`mqCompact(≤599)`/`mqMedium(600–839)`、`navTier()`、`setRail()`、`syncNavForViewport()`；`tvbox.nav.medium`（默认 rail）与 `tvbox.nav`（默认 expanded）偏好分离；toggle 的 aria-label/aria-expanded 与链接 title；`openNav` 仅 compact；`?nav=rail|open` 兼容。
- **Rail 可访问性**：标签 1px 视觉隐藏保留可访问名称；38–48px 命中区（64px Rail 水平 padding 6px，链接实测 ≥49px 宽）；品牌竖排、分组分隔线、hover/focus 沿用 P0。
- **内容驱动布局**：`#page` 容器查询；设置默认单列 + `@container page (min-width:720px)` 12 栏（ID 卡片 span 6）；帮助默认单列 + `@container page (min-width:940px)` 两列；`.scroll table.tbl.help-table{min-width:640px}` 让 834/1024 表格完整适配；删除旧 `max-width:1100` 设置/帮助单列规则。
- **Android 系统栏/主题**：`MainActivity.kt` 新增 `applySystemBarTheme(theme)`（status/navigation bar 颜色、safeRoot 背景、WindowInsetsControllerCompat light bars）；`TVBoxHost.setUiTheme` 桥接；onCreate 默认 classic。`app.html` 增加 `meta[name=theme-color]` 与 head 同步；`theme.js` 的 `syncHostTheme` 在初始化/切换/跨标签时更新 meta 与宿主题；版本 `20261230q`。
- **测试/CI**：`tests/test_responsive_p1.py`（5 项静态）；`tests/test_responsive_p1_ui.py`（5 项 Playwright：三档宽度矩阵、768/769 连续、Rail 展开/持久化/跨档、compact 抽屉、设置/帮助容器列、TVBoxHost stub/meta）；CI browser-smoke 新增 P1 步骤；P0/布局/预览/版本断言同步。
- **文档/状态**：`docs/源测试体系.md` §58、README、部署说明、设计审查状态；ROADMAP Phase 7、REQUIREMENTS RSP-05..07、本 SUMMARY/VERIFICATION。

## 关键决策

- **600/840 为 Android Window Size Class 边界**：`<600` 才用底部 Tab Bar，768 竖屏 iPad 不再出现底部栏；768/769 同为 64px Rail（内容宽差 1px），消除旧外壳悬崖。
- **中档默认 Rail 但可展开**：点击 Rail 顶部按钮展开 208px 内联侧栏；medium 偏好单独保存，不污染桌面 `tvbox.nav` 偏好；重启/刷新保持用户选择。首屏预判避免整页侧栏→Rail 闪动。
- **设置/帮助按内容宽度而非视口**：导航档位切换让内容宽非单调（834 Rail 内容盒 730 → 840 侧栏内容盒 592）；容器查询使 834/1024 设置两列、840 单列，避免 300px 以下窄卡片；帮助 <940 内容盒单列，1280/1440 两列。旧引擎降级单列。
- **帮助表格不再被 780px 兜底撑宽**：`help-table` 640px 在 834/1024 完整适配；1280 两列时仍允许 `.scroll` 内部滚动（保持原设计）。
- **Android 系统栏不依赖非区 edge-to-edge**：同时设置 bar color、safeRoot 背景与 light icon flags，兼容 Android 15 强制 edge-to-edge 忽略 bar color 的情况；系统图标与 safeRoot 背景保持一致。
- **TV 不纳入 P1**：TV deck 媒体与 `tv-mode` 几何不变；TV 10-foot 提升留 P2。

## 验证

- **全量单测**：`python -B -m unittest discover -s tests -p "test_*.py"` → **450 tests OK**。
- **P1 浏览器**：`test_responsive_p1_ui.py` 5 项通过；**P0 浏览器** 3 项通过；`test_preset_import_ui.py` 4 项通过。
- **stage/TV 冒烟**：完整 `stage_mobile_smoke.py`（Edge 本地）通过（TV D-pad、cold JS、320/360/375/390/844/1280 状态网格、Android/Docker 页面冒烟）。
- **真页面 P1 探针**：390/599/600/768/769/834/839/840/1024/1280/1440 × dashboard/settings/help：无 pageerror、无页面横向滚动；600–839 Rail、840+ 侧栏 208、1280 Apple 260；设置 834/1024 两列、840 单列；帮助 834/1024 单列且表格 688/734px 完整适配；1280 帮助两列。
- **全路由 P1 审计**：600/768/769/834/839/840/1024/1280（含 834/840/1024/1280 Apple 抽样）× 10 路由 = 100 页面：0 横向滚动、0 pageerror、导航模式稳定（Rail 64 / 侧栏 208 或 260）。
- **截图目检**：600/834 Rail、834 Apple Rail、840 展开侧栏、834/1024 设置两列、834 帮助单列、1280 帮助两列。
- **CI/真机**：push `1dd41e6` 后 Unit Tests（browser-smoke 跑 P0 3 + P1 5 + 完整 stage/TV 冒烟）、Build Server Image、Build Android App 全部成功；fnOS 已更新到 `?v=20261230q`（`@container page`、help-table 640、theme-color/nav-auto-rail 均已验证，浏览器探针 available=true）；P1 APK 已在 HK1 安装并启动。

## 限制与后续

- TV 10-foot（字号/字重/安全区/高密度简化/统一主导航）仍归 P2；TV 600–839 窄场景未做专项。
- 840 侧栏下设置按内容阈值单列，属于有意设计；若产品要求 840 两列需重新评估卡片最小宽度或侧栏宽度。
- 旧引擎无容器查询时设置/帮助保持单列；Rail 视觉隐藏标签与 title 仍然可访问。
- 回滚：回退 `layout.css`、`pages.css`、`app.html`、`theme.js`、`MainActivity.kt`、版本与测试；无数据/API 迁移。

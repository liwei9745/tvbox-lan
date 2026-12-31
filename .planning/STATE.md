---
gsd_state_version: "1.0"
current_phase: 8
current_phase_name: P2 TV 10-foot 字号、精简视图与底部 deck 唯一导航
status: complete
last_updated: "2026-12-31T11:10:00.000Z"
last_activity: 2026-12-31
progress:
  total_phases: 8
  completed_phases: 8
  total_plans: 8
  completed_plans: 8
  percent: 100
stopped_at: "v0.6 development on feat/browser-runtime-gates: phases 9-16 delivered with CI and records (see docs/v0.6.0-交付状态.md); HK1 new-UI/system-bar/3m field checks and optional voice remain; release/deploy not done."
milestone: null
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-29; 多端设计/实现见 `docs/多端响应式设计审查.md`、`docs/源测试体系.md` §57/§58/§59).

**Core value:** 检测结论必须可信、可解释，并且不因一次网络抖动误判源的质量。
**Current focus:** 开发分支 `feat/browser-runtime-gates` 已推进全平台浏览器运行时、Android 离线自检、局域网协同与检测证据分级；本轮完成状态诊断、TV 源开关分页（197 条模拟、两主题、6 键到末项）、TV 备份页分页、TV 检测中心分页、TV 导入预设分页、TV 去重分组分页、TV 搜索最近查询、TV 返回键/帮助菜单浮层复核、手机紧凑导航抽屉返回键与 Phase 16 工作台脚本语法门禁。尚未安装 HK1 或更新飞牛；飞牛为 `b284207`。

## Current Position

Phase: 8 of 8 (P2 TV 10-foot 字号、精简视图与底部 deck 唯一导航)
Plan: 1 of 1 in current phase
Status: P2 C 关键路径已验证；v0.6 开发分支已实现源开关分页、备份页分页、检测中心分页、导入预设分页、去重分组分页、电视搜索最近页面与最近查询、TV 返回键/帮助菜单浮层复核、手机紧凑导航抽屉返回键与 Phase 16 工作台脚本语法门禁。电视新功能真机、手机/平板系统栏、3 米人工观感及其他输入替代方案仍待验收。
Last activity: 2026-12-31 — TV 源开关分页 `a277a54` 与工具栏遥控引导 `657e152` 已提交，文档完整性在 `05a9797` 恢复。两主题复测各 18 页，初始状态无不可达，详细结果见 `docs/源测试体系.md` §61。 电视全局搜索的双主题、返回与异步保护见 §62；最近查询见 §63；返回键与帮助菜单浮层复核见 §64；手机紧凑导航抽屉返回键见 §65；导入页手机扫码填写/上传复核见 §66；工作台脚本语法门禁见 §67；返回键焦点复核补强见 §68；质量门禁顺序收紧见 §69；TV 备份页分页见 §70；检测中心分页见 §71；导入预设分页见 §72；去重分组分页见 §73。

Progress: [██████████] 100%

## Performance Metrics

**Velocity:**
- Total plans completed: 8（含 P0、P1、P2 多端计划各 1）
- Average duration: same-session implementation
- Total execution time: 2026-12-29 ~ 2026-12-30 sessions

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| 1. P0-1 健康分 2.0 | 1 | 1 | - |
| 2. P0-2 真解码与媒体证据 | 1 | 1 | - |
| 3. P0-3 抗误判网络层 | 1 | 1 | - |
| 4. P1-1 健康趋势面板 | 1 | 1 | - |
| 5. P1-2 浏览器播放嗅探 | 1 | 1 | - |
| 6. P0 多端触控命中区与弹层可访问性基线 | 1 | 1 | - |
| 7. P1 平板自适应导航与 Android 系统栏主题同步 | 1 | 1 | - |
| 8. P2 TV 10-foot 字号、精简视图与底部 deck 唯一导航 | 1 | 1 | - |

**Recent Trend:**
- 检测质量 v0.4.0 / v0.5.0 已发布；工作区含双主题（5c4b3cd）、P0（4b7f091）、P1（1dd41e6）、P2 首版 A（337f147 + 5efde77，单侧栏）、P2 最终 C（00f0e6e，底部 deck 唯一导航）。
- P0：440 tests OK；P1：450 tests OK；P2 首版 A：458 tests OK；P2 最终 C：459 tests OK（TV 10-foot + 底部 deck/More 抽屉 + 精简视图 + 56px 目标）。

## Accumulated Context

### Decisions

- [P0 检测] webtv 加权健康分影子模式；旧 ok/fail 映射 play；L5 实播写 play；媒体探测统一 MEDIA_PROBE；DoH 仅故障回退；默认 1 次重试。
- [P1-1] 每日快照按日期 upsert，保留 90 天；store 只存键/分数/状态/维度计数，不存完整 URL；趋势 API 兼容无数据；趋势页原生 SVG。
- [P1-2] 浏览器嗅探为可选 sidecar（Playwright/Chromium），不可用时优雅跳过；不改变发布与自动转正策略；证据脱敏，不存 cookie/敏感头。
- [UI-1] 经典深色 / Apple 双主题并行，`?ui=` 首次生效后清理；高保真预览保留为只读参照（5c4b3cd）。
- [P0 多端] 桌面 44px / coarse 48px，`max(现有, var(--tap-min))` 只升不降；`.switch`/`.lib-check` 视觉不变、扩大 label 热区；P0 不改 TV 几何（`html.tv-mode{--tap-min:0px}`）。
- [P0 多端] 抽屉/搜索共用 `focus-trap.js`（Tab 循环、背景 inert+aria-hidden、归还 opener）；搜索 `__tvboxSearch` history + 结果 replaceState；固定栏 `scroll-margin` 避让；资源库卡片可收缩换行。
- [P1 多端] 三档导航：<600 抽屉+底栏；600–839 默认 64px Rail（medium 偏好 `tvbox.nav.medium`，可展开 208px）；≥840 侧栏（`tvbox.nav`）。768/769 同为 Rail；head 预判 `nav-auto-rail` 防闪；Rail 标签视觉隐藏保留可访问名称 + title。
- [P1 多端] `#page` 容器查询：设置 `@container page (min-width:720px)` 两列；帮助 `min-width:940px` 两列；`.scroll table.tbl.help-table{min-width:640px}`；旧引擎降级单列。
- [P1 多端] Android `TVBoxHost.setUiTheme` → `applySystemBarTheme`（#0F172A / #F2F2F7、safeRoot 背景、light icon flags）；`theme.js` 同步 meta theme-color；兼容 Android 15 edge-to-edge。
- [P2 TV 10-foot] 独立层 `tv.css`：body 20px/500、btn 19px、40px 安全边距、顶栏 91/89px；核心控件 ≥56px（含设置页内联 48px 覆盖）；内容底部 120px 为 deck 预留；帮助单列/17px 表格适配。
- [P2 TV 导航 A→C] 首版按审查方案 A 用单侧栏；用户反馈保留底部常用入口后改为 **C**：`html.tv-mode .sidebar{display:none!important}`；底部 5 项 deck（导入源/检测中心/客户端订阅/设备连接/更多）固定底部、项 64px/19px/24px 图标、左右 40px 安全边距；`.tv-more-drawer` 1080px/3 列/18 页/64px 项；`openTvMore` 恢复并同步 aria-expanded/aria-controls（tvMore/sideNav）、Escape 焦点归还 `#bnMore`、链接关闭路由；溢出路由高亮“更多”。
- [P2 TV 页面精简] stage 8 行（检测+更多）、library 6 卡（详情+更多）、clients 2/11 客户端（复制/预览/开关，首页包主操作+更多）；显示全部/收起在筛选/刷新/翻页后重置；更多展开聚焦首个可用次操作。clients 行内 URL 链接为 56px 统计例外。
- [P2 TV 焦点滚动] `tv-nav.js` page 安全区下沿按 deckTop（`safeBottom = max(24, innerHeight - deckTop + 16)`）；`core.js` focusin smooth 在 TV 跳过；D-pad ArrowDown 4 步入 deck、Right 至更多、Enter 打开并聚焦当前页。
- [P2 部署] 飞牛 Compose 托管镜像通过临时 `pull_policy: always` 重建更新 latest（`imageUpgrade` unchanged、`imagePull latest` 报已存在），随后恢复原 compose 并重建；最终 `00f0e6e`，镜像 ID `42a4529a…`、digest `dd3d4c48…`，compose 原始 1172 字节；临时文件/备份已清理。

### Pending Todos

- **HK1 C 方案真机**：Wi-Fi adb 在 force-stop/截屏/install 时反复离线/挂起，未抓取 C 方案真机画面/未复装 `00f0e6e` APK；已产出并下载 APK（run 52719073177），待稳定 adb 后复装与截图。
- **现场/真机**：Android 手机/平板系统栏颜色与图标深浅目检（HK1 TV 全屏下系统栏不可见）；HK1 3 米观看距离/过扫描人工确认。
- **P2-4**：最近查询、TV 返回键/浮层与手机扫码填写/上传已落地并验证（`docs/源测试体系.md` §63/§64/§66）；仅语音输入待做。
- **TV 长路径续作**：备份页（每页 5 条）、检测中心（每页 4 行）、导入预设（每页 6 项）与去重分组（每页 3 组）已分页；仍需用真实管理台重跑双主题焦点审计，确认剩余长位置与内容/名称信息组。
- **P3**：容器查询扩展/移动优先重构、逻辑属性/RTL、横屏/折叠屏/分屏、PWA、系统字号；Android/iPad 真机矩阵。
- 旧阶段（1–5）部分缺少 VERIFICATION 记录；若严格里程碑审计需补验证或归档。

### Blockers/Concerns

- 无阻塞项；HK1 Wi-Fi adb 不稳定是 C 方案真机抓屏/复装的唯一实际阻塞，C 方案已在与 HK1 一致的 1280×720 CSS 视口 + 飞牛真实资源上验证。
- 840 档位侧栏使内容盒约 592px，设置页按内容阈值退回单列（有意；非 TV）。
- HK1 为 TV 宿主、系统栏隐藏：系统栏颜色/图标与 3 米人工观感仍待真机/现场；P1 桥接/CI 编译通过。
- clients 行内 URL 链接（默认 4 个，高约 24px）为 56px 统计例外；如要求所有可聚焦元素 ≥56px 需另行调整。
- 本地浏览器为 Edge；CI browser-smoke 使用 bundled Chromium；部署/真机以 Actions、飞牛与 HK1 记录为准。

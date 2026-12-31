---
gsd_state_version: "1.0"
current_phase: 16
current_phase_name: 候选回归与交付
status: verifying
last_updated: "2026-12-31T15:06:00.000Z"
last_activity: 2026-12-31
progress:
  total_phases: 16
  completed_phases: 3
  total_plans: 8
  completed_plans: 8
  percent: 19
stopped_at: "fc935f3666 candidate evidence recorded; field checks and release approval outstanding. No deployment."
milestone: null
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-29; 多端设计/实现见 `docs/多端响应式设计审查.md`、`docs/源测试体系.md` §57/§58/§59).

**Core value:** 检测结论必须可信、可解释，并且不因一次网络抖动误判源的质量。
**Current focus:** 开发分支候选 `fc935f3666` 优先核对手机 APK；包内保留 0.5.1，不是正式 v0.6.0。[候选验收矩阵](../docs/v0.6.0-候选验收-fc935f3666.md) 分列五级证据，后续仅文档提交不替换候选 SHA。

## Current Position

Phase: 16 of 16 (候选回归与交付)
Plan: 9–16 为交付复核，未补造执行计划。
Status: 等待现场检查与试用反馈；未发布、未部署。
Last activity: 2026-12-31 — 复核扫码先预览、依赖冲突留箱、电视方向键和本机证据；v0.7 仅做独立离线研究。

Progress: 历史计划 8/8 已执行，但仅 3/16 个阶段（6–8）有完整的旧计划、摘要及验证记录；候选按分级矩阵记录，百分比不是放行标准。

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

- **HK1**：旧 C 方案和旧版局部记录均不代表当前候选；新包的安装、遥控、三米观感另待授权。
- **现场/真机**：Android 手机/平板系统栏颜色与图标深浅目检（HK1 TV 全屏下系统栏不可见）；HK1 3 米观看距离/过扫描人工确认。
- **P2-4**：最近查询和返回已落地；§66 仅旧记录，扫码预览确认及冲突处理见本次候选矩阵。真实手机扫码待验，语音可选。
- **TV 长路径**：新候选离线矩阵按页面状态计数，备份和导入仍有长路径；现场须另获许可，不运行依赖用户管理台的审计。
- **P3**：容器查询扩展/移动优先重构、逻辑属性/RTL、横屏/折叠屏/分屏、PWA、系统字号；Android/iPad 真机矩阵。
- 旧阶段（1–5）部分缺少 VERIFICATION 记录；若严格里程碑审计需补验证或归档。

### Blockers/Concerns

- 未放行：同版本号安装风险、HK1 与手机系统栏等现场证据、正式版本升级和发布批准均未解决。旧 UI 记录不可外推。
- 840 档位侧栏使内容盒约 592px，设置页按内容阈值退回单列（有意；非 TV）。
- HK1 为 TV 宿主、系统栏隐藏：系统栏颜色/图标与 3 米人工观感仍待真机/现场；P1 桥接/CI 编译通过。
- clients 行内 URL 链接（默认 4 个，高约 24px）为 56px 统计例外；如要求所有可聚焦元素 ≥56px 需另行调整。
- 当前候选：隔离 Chromium 148；CI 使用固定 Playwright。现场测试与正式升级另待授权。

---
gsd_state_version: "1.0"
current_phase: 8
current_phase_name: P2 TV 10-foot 字号、简化视图与单一导航
status: complete
last_updated: "2026-12-30T06:46:31.000Z"
last_activity: 2026-12-30
progress:
  total_phases: 8
  completed_phases: 8
  total_plans: 8
  completed_plans: 8
  percent: 100
stopped_at: "P0 + P1 + P2 complete; follow-ups: P2-4 remote text input, Android phone/tablet system-bar visual and 3m on-site viewing."
milestone: null
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-29; 多端设计/实现见 `docs/多端响应式设计审查.md`、`docs/源测试体系.md` §57/§58/§59).

**Core value:** 检测结论必须可信、可解释，并且不因一次网络抖动误判源的质量。
**Current focus:** P0 + P1 + P2 多端响应式已完成（2026-12-30）；TV 10-foot、单侧栏导航与 stage/library/clients/help 精简视图已上线并部署飞牛、HK1 真机验收。后续为 P2-4 遥控长文本输入、手机/平板系统栏视觉与 3 米人工观感现场确认。

## Current Position

Phase: 8 of 8 (P2 TV 10-foot 字号、简化视图与单一导航)
Plan: 1 of 1 in current phase
Status: Complete / verified（含 3 米人工与手机系统栏的明确待现场项）
Last activity: 2026-12-30 — TV 10-foot/单侧栏/页面精简；458 项单测、P2 静态 5 + 浏览器 3、完整 stage/TV 冒烟、36 次全路由 TV 审计、飞牛部署与 HK1 真机截图/主题切换通过。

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
| 8. P2 TV 10-foot 字号、简化视图与单一导航 | 1 | 1 | - |

**Recent Trend:**
- 检测质量 v0.4.0 / v0.5.0 已发布；工作区含双主题（5c4b3cd）、P0（4b7f091）、P1（1dd41e6）、P2（337f147 + 5efde77）。
- P0：440 tests OK，触控 44/48px + focus-trap + hover/focus；P1：450 tests OK，三档导航 + 容器查询 + Android 系统栏；P2：458 tests OK，TV 10-foot + 单侧栏 + 精简视图 + 56px 目标。

## Accumulated Context

### Decisions

- [P0 检测] webtv 加权健康分影子模式；旧 ok/fail 映射 play；L5 实播写 play；媒体探测统一 MEDIA_PROBE；DoH 仅故障回退；默认 1 次重试。
- [P1-1] 每日快照按日期 upsert，保留 90 天；store 只存键/分数/状态/维度计数，不存完整 URL；趋势 API 兼容无数据；趋势页原生 SVG。
- [P1-2] 浏览器嗅探为可选 sidecar（Playwright/Chromium），不可用时优雅跳过；不改变发布与自动转正策略；证据脱敏，不存 cookie/敏感头。
- [UI-1] 经典深色 / Apple 双主题并行，`?ui=` 首次生效后清理；高保真预览保留为只读参照（5c4b3cd）。
- [P0 多端] 桌面 44px / coarse 48px，`max(现有, var(--tap-min))` 只升不降；`.switch`/`.lib-check` 视觉不变、扩大 label 热区；P0 不改 TV 几何（`html.tv-mode{--tap-min:0px}`）。
- [P0 多端] 抽屉/搜索共用 `focus-trap.js`（Tab 循环、背景 inert+aria-hidden、归还 opener）；搜索 `__tvboxSearch` history + 结果 replaceState；固定栏 `scroll-margin` 避让；资源库卡片可收缩换行。
- [P1 多端] 三档导航：<600 抽屉+底栏；600–839 默认 64px Rail（medium 偏好 `tvbox.nav.medium`，可展开 208px）；≥840 侧栏（`tvbox.nav`）。768/769 同为 Rail；head 预判 `nav-auto-rail` 防闪；Rail 标签视觉隐藏保留可访问名称 + title。
- [P1 多端] `#page` 容器查询：设置 `@container page (min-width:720px)` 两列；帮助 `min-width:940px` 两列；`.scroll table.tbl.help-table{min-width:640px}`，834/1024 表格完整适配；旧引擎降级单列。
- [P1 多端] Android `TVBoxHost.setUiTheme` → `applySystemBarTheme`（#0F172A / #F2F2F7、safeRoot 背景、light icon flags）；`theme.js` 同步 meta theme-color；兼容 Android 15 edge-to-edge。
- [P2 TV] 10-foot 独立层 `tv.css`（touch.css 之后）：body 20px/500、btn 19px、nav 18px/56px、40px 安全边距、顶栏 91/89px；核心控件 ≥56px；覆盖设置页内联 48px 按钮。TV 以 1080p/density240 → 1280×720 为基准（HK1 实测）。
- [P2 TV] 单一侧栏主导航：TV 隐藏底部 deck，删除 deck/tv-more 代码；移动端底栏保留。页面精简：stage 8 行（检测+更多）、library 6 卡（详情+更多）、clients 2/11 客户端（复制/预览/开关，首页包主操作+更多）；显示全部/收起在筛选/刷新/翻页后重置；更多展开聚焦首个可用次操作。帮助单列 + 17px 表格适配。
- [P2 TV] 焦点滚动：`tv-nav.js` page zone 安全区不滚动；`core.js` focusin smooth 在 TV 跳过（修复点击位移）；D-pad 6 步到检测 → Right 到更多 → Enter 展开。clients 行内 URL 链接作为文本链接例外（高约 24px），复制/预览为 56px 主操作。
- [P2 部署] 飞牛 Compose 托管镜像通过 `pull_policy: always` 触发 Compose 重建更新 latest（临时修改后恢复原 compose）；GHCR `sha-337f147` 作为前置缓存；HK1 安装 TV flavor APK 并截图/遥控切换主题。

### Pending Todos

- **P2-4**：遥控器长文本输入替代（最近查询/预设/手机端代填；可选语音）；TV 返回键体验复核。
- **现场/真机**：Android 手机/平板系统栏颜色与图标深浅目检（HK1 TV 全屏下系统栏不可见）；HK1 3 米观看距离下的人工可读性/过扫描确认；P2 APK 最终修复构建（5efde77）在 HK1 复装确认。
- **P3**：容器查询扩展/移动优先重构、逻辑属性/RTL、横屏/折叠屏/分屏、PWA、系统字号；Android/iPad 真机矩阵（Android 手机/平板、iPad、HK1）。
- 旧阶段（1–5）部分缺少 VERIFICATION 记录；若严格里程碑审计需补验证或归档。

### Blockers/Concerns

- 无阻塞项。
- 840 档位侧栏使内容盒约 592px，设置页按内容阈值退回单列（有意；避免窄卡片）；若要求 840 两列需重新评估侧栏宽度/卡片最小宽度。
- HK1 为 TV 宿主，系统栏全屏隐藏，无法通过截屏确认系统栏颜色/图标；P1 桥接/CI 编译通过，手机/平板视觉仍待真机。3 米人工观感亦未由本会话完成。
- clients 行内 URL 链接（默认 4 个）不作为核心控件 56px 统计；如后续要求所有可聚焦元素 ≥56px，需改为非链接文本或收起 URL 文本。
- 本地浏览器验证为 Edge；CI browser-smoke 使用 bundled Chromium；部署/真机结果以 Actions、飞牛与 HK1 记录为准。

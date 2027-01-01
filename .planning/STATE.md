---
gsd_state_version: "1.0"
current_phase: 16
current_phase_name: 候选回归与交付
status: verifying
last_updated: "2027-01-01T06:15:00.000Z"
last_activity: 2027-01-01
progress:
  total_phases: 16
  completed_phases: 3
  total_plans: 8
  completed_plans: 8
  percent: 19
stopped_at: "v0.6.0/61 final candidate 3df1c63 verified: version sync (t3/t4 pass), same-SHA non-release CI, x86_64 API30 AVD app-smoke, 8 APK and desktop/server/Docker product checks, HK1 in-place upgrade 0.5.1/60 -> 0.6.0/61 and read-only recheck (no P0/P1); startup optimization not implemented; release approval outstanding; no tag/Release/image push/deploy/main merge."
milestone: null
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-29; 多端设计/实现见 `docs/多端响应式设计审查.md`、`docs/源测试体系.md` §57/§58/§59).

**Core value:** 检测结论必须可信、可解释，并且不因一次网络抖动误判源的质量。
**Current focus:** 定版候选 **`3df1c63`**（v0.6.0 / Android versionCode 61）已完成版本元数据同步与 README 发布说明（t2，t3 独立核验 PASS、t4 独立审查 pass）、白名单提交与同 SHA 五条非发布 CI/构建（t5）、8 APK 与桌面/独立服务端/Docker 产物校验、以及 HK1 TV/mobile 0.5.1/60→0.6.0/61 保留数据升级与只读复验（t6，无 P0/P1）。证据与未测项见 [v0.6.0 定版验收 · 3df1c63](../docs/v0.6.0-定版验收-3df1c63.md) 与 [交付状态](../docs/v0.6.0-交付状态.md)。**未发布**（未 tag/Release/推镜像/部署/合 main），启动优化未实施，正式发布需用户另行批准；`0df9fb6`（0.5.1/60）与 `f1c62a74`、`fc935f3666` 仅作历史基线与对照，后续仅文档提交不替换定版候选 SHA。

## Current Position

Phase: 16 of 16 (候选回归与交付)
Plan: 9–16 为交付复核，未补造执行计划。
Status: v0.6.0/61 定版候选 `3df1c63` 已核验（同 SHA 非发布 CI/AVD、8 APK 与全平台产物、HK1 原地升级与只读复验通过），等待用户人工验收与正式发布批准；未发布、未部署。
Last activity: 2027-01-01 — t7 新建 v0.6.0 定版验收报告 `docs/v0.6.0-定版验收-3df1c63.md`，更新交付状态、GSD 状态/路线图/需求与下载包 `C:/Users/Administrator/Downloads/TVBox-LAN-0.6.0-3df1c63/`；仅文档提交推送，候选代码自 t5 起未变；HK1 升级 0.6.0/61 成功；启动未优化；发布待批。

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
- [上一轮 t4/t7 TV 高频] 上一轮最终候选 `f1c62a74` 只加 TV 专属快捷区（备份页 `#tvBkNow`/`#tvExpZip`/附带 `#tvZipExport`，导入页 `#tvPresetImport`），复用既有立即备份/导出/导入与防重锁；旧控件全保留，仅 5 个实现/测试文件 + 计划文档提交。Chromium 双主题 0/1/3 键、HK1 真机 0/1/3 键（门槛 ≤6/≤6/≤8）；`#tvZipExport` 2 键为附带入口，非 G1 第四项。本轮 `0df9fb6` 沿用。
- [上一轮 t7 构建] 同一 SHA `f1c62a74` 的 CI：Unit Tests success（python-tests 720/101 skipped；新增 4 项浏览器 UI 测试在 browser-smoke 实际执行，P2 39、预设 12，0 skipped）；Android build+app-smoke x86_64 API30 AVD success；Integrated Desktop attempt 1 Windows 安装器退出 -1073741819，同 run 重跑 attempt 2 三平台 success；Standalone Server success；Docker amd64/arm64 verify success；release/publish 全部 skipped。8 APK 哈希与 SHA256SUMS 8/8 一致；v2 签名/证书 73e2a217…a5cd35/0.5.1-60/ABI 校验通过。
- [上一轮 t9 交付] 最终候选验收文档与交付状态索引记录同 SHA 证据、8 APK 哈希、未测项与发布前人工决策；版本仍 0.5.1/code 60，**未发布、未部署、未打标签、未推镜像、未合并 main**；建议仅隔离/已备份试用，正式发布待批准。
- [本轮 t3 复验] 隔离 Chromium（148）复验六项全部达标：P2-01 默认焦点=激活模式页签、一次 DOWN 到 `#btnQuick`、确认前零检测；P2-02 Android/TV 文案与桌面 ADB/URL/标点归一；P3-01 1280/1920 双主题间距 12px 无溢出；P3-02/O-1 激活页签独立内嵌环不裁剪，O-1 D→D→RIGHT 3 键到 `#tvPresetImport`；P3-03 脚本聚焦不遮标题/副标题/顶栏、DOWN 进内容。焦点矩阵 180 例/402 状态致命全 0；hard 诊断 471→525（+54 全部 stage、节点距离 −1/0/+1、非致命非验收阈值）；reverse=2 同一对未增；`tv_focus_audit.py` 与阈值未削弱、旧控件保留。
- [本轮 t4 启动基线] 已安装 `f1c62a74` 只读基线：TV 5 次 S1 1372.5 / S2 5141.5 / S3 18064.3 / S4 19296.6 / S5 20586.6ms；手机 3 次 1527.5 / 4964.5 / 5331.5 / 6391.9 / 7614.0ms；state SHA 恒 `f4edc06d…`、189 源、liveness idle、POST/写入 0、备份未变。TV S2→S3 约 12.9s 为主耗时；假设 `/api/state` 冷路径（全局 LOCK 内 stats/dup_groups/site_view+scan_py）+ 100ms 主机轮询 0.41s 节拍 + 500ms loopback probe 叠加；未改代码/未优化、不设门槛，建议单独立项先剖析再优化。F1 未测，F2 由安装执行者单列。
- [本轮 t5 审查] 独立审查 **pass**（无阻断发现）：11 个文件（8 assets+3 tests）、无后端/版本/Gradle/依赖/CI 改动、无新增 animation/transition；接受 P2-01 新焦点顺序与 hard +54 诊断；Chromium LEFT 落底部导航为环境限制，t7 实测 HK1 真实 LEFT；设备页既有只读 `POST /api/player-clients/scan`（scan+load，不 save/bind）保留合规，但 `resumePlayerClients` 在已保存绑定且 autoWake 开启时可能继续唤醒——t7 仅允许该只读 scan、禁手动按钮/绑定/唤醒、出现自动唤醒即停止；skip-link 局部覆盖首张 KPI 卡片符合合同并列为观察。
- [本轮 t6 集成] 白名单提交 `0df9fb648aed6d56443ee9dbf7ddb75ad38ba5d1`（12 文件：11 已审实现/测试 + t1 计划文档）推送 `feat/browser-runtime-gates`；同 SHA 五工作流全部 attempt 1 success：Unit Tests 53077200683（python-tests 730 tests/OK skipped=109；browser-smoke Playwright 1.55.0：P2 47、preset 12、stage smoke 通过、0 skip；p0 6/p1 13/adb 5/lan_selftest 21/tv_compat 2/manifest 7）、Android 53077222412（release build + API30 x86_64 AVD app-smoke 9 PASS、release skipped）、Integrated Desktop 53077228854（三平台 success、release skipped）、Standalone 53077234862（三平台 + verify-download、release skipped）、Server Image 53077241043（amd64+arm64 verify、publish skipped）；8 APK SHA256SUMS 8/8、v2 证书 `73e2a217…a5cd35`、包名/0.5.1/60/ABI 全通过；无失败无重跑。
- [本轮 t7 HK1 复验] 新候选 `0df9fb6` TV/mobile armeabi-v7a `adb install -r` 成功保留数据（firstInstallTime 未变、base.apk SHA 匹配、0.5.1/60）；六项逐项通过（P3-03 视觉通过：真实 Tab 17 次不遮标题/副标题/顶栏、仅局部覆盖首张 KPI 卡片约 3300/3520px²、DOWN 进内容；实际 D-pad LEFT 不进入 skip-link 而落底部导航，与旧候选正常冷启动一致，T5 追补接受为可接受行为变化，不写成 LEFT 通过）；TV state SHA 恒 `f4edc06d…`、189 源/bytes 8279529/disabled 0、liveness idle、parsecheck 不变、FATAL/业务写 POST 0；备份 4 文件大小/mtime 未变，`/api/backups` 30 条最新 07:50:03 早于 t4/t7（既有轮转 F4）；手机自有 sites=0；无 P0/P1。
- [本轮 启动对比/决策] 新候选 TV S3 中位 18483.7ms / S5 中点 20374.0ms（对比 t4 18064.3 / 20586.6，+419.4 / −212.6ms）；mobile 5340.8 / 7417.0（对比 5331.5 / 7614.0，+9.3 / −197.0ms）；同量级，不证明提速或降速、不设门槛。F2 升级首启单列（TV S1 1500.5/S2 6715.5/S3 19943.9/S4 23165.3/S5 24160.8ms；mobile S3 6931.2/S5 10477.8ms），不并入 S。**未实施启动优化**（方案 A 仅先测后定、未获批准），建议另立专项剖析 `/api/state` 冷路径与探测策略。
- [本轮 t8 交付] 新建 [质量加固验收](../docs/v0.6.0-质量加固验收-0df9fb6.md)，同步交付状态与 GSD；下载目录 `C:/Users/Administrator/Downloads/TVBox-LAN-0df9fb6/` 含 mobile arm64-v8a、mobile universal、TV armeabi-v7a 三包与报告（复算 SHA-256）；旧下载保留、未复制备份/密码/用户数据。版本仍 0.5.1/code 60；**未发布、未部署、未打标签、未推镜像、未合并 main**；建议交付隔离/已备份试用并做人工验收，不建议以当前 0.5.1/60 直接正式发布，定版/发布另行批准。
- [本轮 t5 定版提交与同 SHA 构建] 白名单提交 `3df1c63394ed252dd3baba72617835734cd75b83`（`chore(release): sync v0.6.0 metadata and README`，父 `d1165c3`；6 文件 +206/−5：`admin/admin.py` RELEASE_VERSION 0.6.0、`app/build.gradle` versionCode 61/versionName 0.6.0、`desktop/package.json` 0.6.0、`tests/test_update_platform.py` 断言 61、README 新增 1 行 v0.6.0 条目（第 167 行，1346 字符，与定版计划 §3.2 逐字节一致）、新增 `docs/v0.6.0-定版计划.md`）推送 `feat/browser-runtime-gates`。同 SHA 五条非发布工作流 attempt 1 全部 completed/success：Unit Tests 53095157661（python-tests 730 tests OK skipped=109 与 0df9fb6 基线一致；js-syntax 2 classic + 40 modules；browser-smoke 21/5/12/6/13/47/2/7 全 OK、0 失败；android-webview-offline/gecko-spike skipped）、Android 53095168509（release 构建 8 次 APK verified 含 S；x86_64 API 30 AVD app-smoke 9 PASS；release skipped）、Integrated Desktop 53095174809（三平台 success，产物 `TVBox-LAN-0.6.0-{win-x64.exe,mac-arm64.dmg,linux-x86_64.AppImage,linux-amd64.deb}`，三平台 bundled browser 检查 passed、Windows GUI smoke OK；release skipped）、Standalone Server 53095180592（package 三平台 + verify-download success；三 zip 内 RELEASE_VERSION=0.6.0；release skipped）、Server Image 53095186497（amd64+arm64 本地构建 push:false、断网 Chromium smoke OK；层内 RELEASE_VERSION=0.6.0；publish skipped）。8 APK SHA256SUMS 8/8、v2 签名证书 `73e2a217…a5cd35`（同 0df9fb6）、包名/0.6.0/61/ABI 全部通过；无 tag/Release/镜像推送/部署/main 合并。
- [本轮 t6 HK1 升级复验] HK1RBOX-X4（Android 11/API 30，armeabi-v7a，WebView 83.0.4103.120）TV/mobile 候选包 `adb install -r` 原地升级 **0.5.1/60→0.6.0/61 Success**（TV 13:51:21–26、mobile 13:51:28–33），未卸载/未清数据；firstInstallTime 未变（TV 2026-12-24 22:00:37、mobile 2026-12-25 13:05:35），lastUpdateTime 更新，设备 base.apk SHA 与候选 match=True，签名 `[f8476979]` 延续。安装前备份 4 文件大小/mtime 原样（未读密码；TV .ab 20,166,757 B、mobile .ab 7,760,821 B、invalid 549 B、password 24 B 仅元数据），`/api/backups` 30 条最新 07:50:03 前后一致（未重新解密备份）。TV state SHA 恒 `f4edc06d801bb4c41706636b5d07e0a1c04d343c3c9fa4727e9e00e978c6356a`（189 源、bytes 8,279,529、disabled 0、lives 1、publish 189、missing 186、orphan 0、dupName 2、dupContent 0、split 0、webSources 0）、liveness/parse 全程 idle；绑定 saved/clients 逐字段未变（uuid c468f7bf3dc20772、port 9979、autoWake=true、online=true），FongMi PID 13033 未变（STIME 20:48:57，早于升级）；未进入设备页、未绑定/唤醒。4 个 UI 会话约 1.2 MB logcat 与 9 个启动 run 中 FATAL/am_crash/ANR/POST /api//写/检测/绑定/唤醒标记全 0；mobile 自有 sites=0/bytes=0、会话内 state SHA 恒 `032871b3…1087`。只读界面：TV 状态诊断显示版本 0.6.0（13:58:45）、概览 189 源、经典↔Apple 并恢复经典；P2-01 默认焦点在激活「源检测」页签、「一键检测」无外环，一次 DOWN 后到「一键检测」，全程未确认、零检测、state 不变；WebView 自检通过（83.0.4103.120 / 283 ms / 离线 HLS-DASH、伪媒体、403、未验证实际源播放）；mobile 冷启动成功、版本 0.6.0、0 源、tvMode=false；最终 force-stop mobile 并恢复 TV 经典前台。**无 P0/P1**；未重跑六项完整矩阵/未进设备页/未重解密备份/未做真实源写入，限制见定版验收 §4.6、§6。
- [本轮 t6 启动观察] 定版候选 TV S 中位 S1 1425.5 / S2 5036.5 / S3 18092.5 / S4 19277.2 / S5 中点 20363.5ms（对比 0df9fb6 t7 1436.5/5085.0/18483.7/19204.6/20374.0，−11.0/−48.5/−391.2/+72.6/−10.5）；mobile 1449.5/4961.5/5311.7/6348.9/7509.4ms（对比 1463.5/4971.5/5340.8/6266.8/7417.0，−14.0/−10.0/−29.1/+82.1/+92.4）；各 n=3，同量级，仅观测、不设门槛、不宣称提速或降速。F2 升级首启单列（n=1）：TV S1 1473.0/S2 6691.0/S3 20796.0/S4 中点 23128.8/S5 中点 24168.2ms；mobile 1428.5/6670.5/6959.2/9535.2/10717.9ms。9 个启动 run invariant_ok=True、fatal=0、写入标记=0。**未实施启动优化**；主耗时仍是 TV `/api/state` 冷路径约 13s，建议另立专项先剖析再决定。
- [本轮 t7 交付] 新建 [v0.6.0 定版验收 · 3df1c63](../docs/v0.6.0-定版验收-3df1c63.md)，更新 [交付状态](../docs/v0.6.0-交付状态.md)、STATE/ROADMAP/REQUIREMENTS 与下载包 `C:/Users/Administrator/Downloads/TVBox-LAN-0.6.0-3df1c63/`（TV armeabi-v7a `e3c526e6…1232c`、mobile arm64-v8a `e1127d04…fe667`、mobile universal `54695090…3c21` 三新 APK + 报告 + `SHA256SUMS.txt`，逐个复算；保留旧 `TVBox-LAN-0df9fb6/` 等目录，未复制备份/密码/用户数据/临时证据）。本报告及索引提交为**纯文档**提交，候选代码 SHA 仍为 `3df1c63`，自 t5 起未变；**未发布、未部署、未打标签、未推镜像、未合并 main**；建议可作为 v0.6.0 正式发布候选，但正式发布需用户另行明确批准，人工验收缺口见定版验收 §6。

### Pending Todos

- **HK1**：定版候选 `3df1c63`（v0.6.0/61）TV/mobile armeabi-v7a 已原地升级并只读复验完成（t6：版本 0.6.0/61、firstInstallTime 未变、state SHA 恒 `f4edc06d…`、189 源、绑定/备份不变、P2-01 默认焦点/一次 DOWN、经典↔Apple、WebView 自检 283ms、mobile 0.6.0/0 源、无 P0/P1）；`0df9fb6`（0.5.1/60）与 `f1c62a74` 的 HK1 记录仅作历史基线。实体遥控、3 米观感、真实手机与写入型操作仍未验；定版轮次未重跑六项完整矩阵/未进设备页/未重新解密备份。
- **现场/真机**：真实 Android 手机的系统状态栏/导航栏颜色与图标、刘海/安全区、软键盘、150% 字号、读屏、真竖屏与相机扫码均未验（HK1 TV 全屏下系统栏不可见，`wm size 540x960` 覆盖不等同）；HK1 3 米观看距离/过扫描/实体遥控人工确认待做。
- **P2-4**：最近查询和返回已落地；§66 仅旧记录，扫码预览确认及冲突处理见本次候选矩阵。真实手机扫码待验，语音可选。
- **TV 长路径**：上一轮 `f1c62a74` 已将立即备份/导出 ZIP/预设导入缩短为 0/1/3 键，本轮 `0df9fb6` 沿用；hard 诊断 471→525（+54 仅 stage、节点距离 −1/0/+1、非致命、非验收阈值）；现场不运行依赖用户管理台的审计。
- **发布决策**：v0.6.0/61 已定版为 `3df1c63` 候选，建议可作为正式发布候选；tag/GitHub Release、Docker 镜像推送、飞牛部署、main 合并仍需用户另行明确批准并另备发布/回滚计划；人工验收缺口（实体手机/系统栏/软键盘/150%/读屏/真竖屏/相机扫码、实体遥控/3 米/过扫描、真实源写入/备份恢复/长稳/断电一致性）见定版验收 §6；启动优化单独立项、另行决定（未实施、不设门槛）。
- **P3 剩余/观察**：容器查询扩展/移动优先重构、逻辑属性/RTL、横屏/折叠屏/分屏、PWA、系统字号；Android/iPad 真机矩阵；F2 skip-link 局部覆盖首张 KPI 卡片（合同允许记录）、F6 设备页顶栏副标题 ADB/SSH 字样（低、范围外）；F1 LEFT 行为变化已接受为观察、不要求返工。
- 旧阶段（1–5）部分缺少 VERIFICATION 记录；若严格里程碑审计需补验证或归档。

### Blockers/Concerns

- 未放行：版本已定版为 v0.6.0/61（`3df1c63`）候选，但正式发布批准未解决——tag/GitHub Release/Docker 推送/飞牛部署/main 合并均未执行，需用户另行批准。HK1 定版轮次原地升级 0.5.1/60→0.6.0/61 成功、只读复验 P0=0/P1=0、无数据/绑定变化；真实手机/系统栏/软键盘/150%/读屏/真竖屏/相机扫码、实体遥控/3 米/过扫描、长稳/断电一致性、真实源写入未验；定版轮次未重跑六项完整矩阵/未进设备页/未重新解密备份；F1 LEFT 行为变化已接受为观察、F2/F3/F4/F6 见 0df9fb6 验收文档 §8；启动优化未实施、不设门槛。旧 UI 记录与旧 0.5.1 结果不可外推/替代。
- 840 档位侧栏使内容盒约 592px，设置页按内容阈值退回单列（有意；非 TV）。
- HK1 为 TV 宿主、系统栏隐藏：系统栏颜色/图标与 3 米人工观感仍待真机/现场；P1 桥接/CI 编译通过。
- clients 行内 URL 链接（默认 4 个，高约 24px）为 56px 统计例外；如要求所有可聚焦元素 ≥56px 需另行调整。
- 定版候选 3df1c63：同 SHA 非发布 CI（Playwright）、x86_64 CI AVD、HK1 真机（t6）证据分层记录；0df9fb6 的六项 UI 修复证据复用（行为路径 diff 证明未变）；启动优化未实施（方案 A 仅先测后定、未获批准）；正式发布另待用户批准；`0df9fb6`（0.5.1/60）与 `f1c62a74` 记录仅作历史基线，不替代定版证据。

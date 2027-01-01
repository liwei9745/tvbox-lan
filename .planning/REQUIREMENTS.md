# Requirements: TVBox-LAN

**Defined:** 2026-12-29
**Core Value:** 检测结论必须可信、可解释，并且不因一次网络抖动误判源的质量。

## v1 Requirements

### Health Score (P0-1)

- [x] **HLT-01**: 健康评分函数按搜索/详情/播放加权、平滑、延迟与结果数、最近播放方向计算分数与状态；无数据时为 unknown，支持旧数据回退。
- [x] **HLT-02**: 健康数据记录覆盖 CMS 搜索/详情/播放维度与 L5 真机实播；瞬时/未知错误不计失败；旧 ok/fail 数据映射为播放维度。
- [x] **HLT-03**: `/api/health/summary` 与 `/api/library` 暴露健康分/状态；资源库支持 `sort=health` 与「按健康分」选项并展示分数；不改变发布与 unified status（影子模式）。
- [x] **HLT-04**: 健康分公式、记录、旧数据兼容、排序 API/UI 均有测试；新增文档说明。

### Media Decode (P0-2)

- [x] **MED-01**: `_media_check` 使用 `MEDIA_PROBE` 而非硬编码地址；支持请求头与失败原因，不破坏 CMS 探测原有流程。
- [x] **MED-02**: `tools/media-probe.py` 输出更完整的流指标（video/audio/width/height/fps/bitrate/format/duration/elapsed）并对 ffprobe/HTTP/超时/无效数据做错误分类。
- [x] **MED-03**: `_deep_check_one` 将 ffprobe 结果与错误码纳入判定：HLS/直链在明确无效数据/无流/HTTP 4xx 时降级，超时/连接类不误降；保留 probe 证据。
- [x] **MED-04**: 媒体探针解析/分类、`_media_check` 入口、深检降级规则均有测试；新增文档说明。

### Network Resilience (P0-3)

- [x] **NET-01**: `_fetch_json` 支持 gzip 透明解压；检测 Content-Length 截断并重读；对 429/5xx/超时/连接重置做有限次退避重试，遵守 Retry-After（封顶），4xx 不重试。
- [x] **NET-02**: 新增 DoH 钉 IP 的 HTTP(S) 获取能力：解析 A 记录、保留 SNI/Host、跟随重定向、手动跨域重新解析；只在网络类失败或空列表时启用。
- [x] **NET-03**: `cms_probe` 在直接/代理失败或空列表时走 DoH 复验；成功后同一探测的搜索/详情沿用 DoH 通道，并在结果中留下 `via_doh` 证据；失败保持原有 `net`/`transient` 语义。
- [x] **NET-04**: gzip/截断/429/5xx/404、DoH 解析/钉 IP/重定向与 CMS 集成均有本地 mock 测试；新增文档说明。

## v0.5 Requirements (P1)

### Health Trends (P1-1)

- [x] **HTR-01**: 每日从当前健康分/证据生成紧凑快照写入 `data/health_history.json`；按日期 upsert、保留 90 天；容忍缺失/损坏文件；不存完整播放 URL。
- [x] **HTR-02**: CMS/引擎扫描完成、趋势 API 读取或手动快照按钮会生成/更新今日快照；不改变健康分、unified status、转正/发布。
- [x] **HTR-03**: `GET /api/health/trend?days=7..90` 返回逐日聚合（状态计数、平均分、搜索/播放成功率）与涨跌榜；`?key=` 返回逐源时间线；未知/空数据/缺名安全处理。
- [x] **HTR-04**: 新增「健康趋势」页面（范围切换、KPI、SVG 趋势图、涨跌榜、快照按钮、空状态）与资源库详情抽屉 sparkline；导航/路由注册，移动/TV 可用。
- [x] **HTR-05**: 纯函数、API、扫描接线、UI 静态/浏览器测试通过；更新文档与 GSD 阶段记录。

### Browser Sniff (P1-2)

- [x] **BRW-01**: 可选 `tools/browser-probe.py` sidecar（Playwright/Chromium）提供 `/health`、`/sniff`：捕获 m3u8/mp4/flv/mpd 请求与 video 事件、自动尝试播放、超时/并发/URL 安全限制、稳定错误码与脱敏证据。
- [x] **BRW-02**: admin 支持 `BROWSER_PROBE` 能力检测、手动嗅探 API；`_parsecheck_one` 在解析桥无媒体时回退浏览器；服务不可用时优雅提示且不改变旧结果。
- [x] **BRW-03**: 新增「浏览器嗅探」页面：服务状态、URL 嗅探结果、解析候选源扫描与回退结果、不可用安装提示；导航/路由与移动/TV 可用。
- [x] **BRW-04**: 本地测试页/Playwright（不可用时 skip）与 mock 服务/UI 静态/浏览器测试通过；补充 sidecar 安装与隐私/安全说明。

## v0.6 Requirements (P0 多端响应式与可访问性)

### Touch & Focus Baseline (P0)

- [x] **RSP-01**: 非 TV 控件建立 44px（桌面）/ 48px（`pointer: coarse` 手机、平板）命中区基线：`.btn`/`.btn.sm`、icon 按钮、chip、seg/subtab、select/input/textarea、表格行操作、侧栏/帮助菜单、主题切换、checkbox/switch 整行 label；用 `max()` 只升不降，不改变既有大尺寸与视觉轨道。
- [x] **RSP-02**: 抽屉与全局搜索统一 `trapFocus`：Tab/Shift+Tab 循环、背景 `inert` + `aria-hidden`、关闭/遮罩/Escape 归还焦点；搜索接入 history，Android 返回键先关闭弹层，结果跳转不留空搜索历史。
- [x] **RSP-03**: 卡片/磁贴 hover 抬升与阴影只在 `(hover: hover) and (pointer: fine)` 生效；`.card-hover`、`.lib-card`、`.adv-tile`、Apple `.quick-link.card` 提供 focus-visible/focus-within 等价反馈；TV `tv-mode` 几何与 D-pad 路径不变（P2 再处理）。
- [x] **RSP-04**: 新增静态契约测试（6 项）与 Playwright 回归（3 项：390/600/768/834/1024 coarse 48px、1440 fine 44px、320/844×390 无横向滚动、抽屉/搜索 30 次 Tab 循环）；纳入 CI browser-smoke；既有全量单测与 stage/TV 冒烟通过；补文档与 GSD 记录。

### Tablet Navigation & System Bars (P1)

- [x] **RSP-05**: 三档导航：<600 底部导航+抽屉；600–839 默认 64px Rail（可展开 208px，`tvbox.nav.medium` 偏好）；≥840 207–244px 侧栏（`tvbox.nav` 偏好）；768→769 不再跨档；首屏预判避免 Rail 闪动；Rail 链接保留可访问名称与 title，`nav-toggle` aria 状态同步。
- [x] **RSP-06**: `#page` 容器查询驱动设置/帮助布局：设置内容盒 ≥720px 两列（834/1024 两列，840 单列）；帮助 ≥940px 两列（834/1024 单列、1280 两列）；帮助表格 640px 在 834/1024 完整适配。
- [x] **RSP-07**: Android 系统栏/图标外观与 Apple/经典主题同步：`TVBoxHost.setUiTheme` 桥接、`applySystemBarTheme`（bar 颜色、light 图标标志、safeRoot 背景、edge-to-edge 兼容）、meta theme-color 同步；P1 静态+浏览器回归进入 CI，APK 构建/安装验证。

### TV 10-foot & Simplified Views (P2)

- [x] **RSP-08**: TV 10-foot 层（`html.tv-mode`，`tv.css` 在 `touch.css` 之后）：正文 20px/500/1.55、按钮 19px、卡片标题 22px、安全边距 40px、顶栏 12px 40px（高度 ≤110px）；核心控件（btn/seg/chip/subtab/switch/lib-check/输入/底部 deck 项）≥56px（deck 项 64px/19px）；**最终 C 方案：TV 隐藏侧栏，底部 5 项 deck（导入源/检测中心/客户端订阅/设备连接/更多）为唯一一级主导航，“更多”打开 1080px/3 列/18 页抽屉（64px 项），aria-expanded/aria-controls 同步，溢出路由高亮“更多”，Escape 归还焦点；内容底部预留 120px**；TV 下跳过全局 focusin 平滑滚动，`tv-nav` 按顶栏与 deck 安全区接管并避免首屏 KPI 被顶栏遮挡、焦点落到 deck 下。
- [x] **RSP-09**: TV 精简视图与显示全部：stage 默认 8 行（检测+更多）、library 默认 6 卡（详情+更多）、clients 默认 2 个客户端（复制/预览/单链开关，首页包卡片主操作+更多）；次要操作由 `[data-tv-more]` 展开，同步 `aria-expanded`、文案与首个可用次操作焦点；显示全部/收起在筛选/刷新/翻页后重置；help 单列、hero 32px、正文 19px、表格 17px 完整适配；非 TV 完全不受影响。
- [x] **RSP-10**: P2 回归与交付：5 项静态契约 + 4 项 Playwright（含底部 deck/More 抽屉/D-pad）进 CI；更新 TV deck/Apple/版本断言与 stage smoke D-pad 路径；全量 459 项单测与完整 stage/TV 冒烟通过；1280×720 classic/Apple 36 次全路由审计/截图与 deck/More 真实交互；飞牛部署到最终 `00f0e6e` 镜像；C 方案 HK1 真机/最终 APK 复装、Android 系统栏与 3 米人工观感的验证边界如实记录于 GSD Phase 8 与 docs §59。

## v0.6 发布前质量加固（方案 A，候选 0df9fb6）

计划由 [发布前质量加固计划](../docs/v0.6.0-发布前质量加固计划.md) 冻结；六项实现与分层验证完成，详见 [质量加固验收](../docs/v0.6.0-质量加固验收-0df9fb6.md)。勾选表示修复/验证完成，**不代表正式定版或发布批准**。

- [x] **QH-01（P2-01）**: TV 检测中心默认焦点改为激活模式页签，一次 DOWN 到 `#btnQuick`，确认前零检测请求；隔离 Chromium 复验、CI Playwright 1.55（p2_ui 47）、x86_64 AVD TV D-pad 与 HK1 双主题真机通过。
- [x] **QH-02（P2-02）**: Android/TV 设备页按平台显示限制说明、保留本机播放器客户端绑定，无桌面 URL/ADB 报错/双句号；桌面 ADB/URL 保留并统一标点。HK1 受控只读通过（仅既有只读 scan POST，无 bind/唤醒；副标题 ADB/SSH 字样 F6 为范围外观察）。
- [x] **QH-03（P3-01）**: 顶栏 meta 使用 margin 回退解决 WebView 83 无 flex gap；1280/1920 双主题 12px、无溢出/截断/重叠；HK1 手机包 1920×1080 约 16/15px。
- [x] **QH-04（P3-02）**: 设置页激活页签获焦显示独立内嵌焦点环（WebView 83 兼容、不裁剪）；HK1 经典+Apple 真机通过。
- [x] **QH-05（P3-03）**: TV skip-link 获焦不再遮标题/副标题/顶栏，DOWN 进内容；HK1 真实 Tab 17 次可达、仅局部覆盖首张 KPI 卡片（F2，允许记录）；实际 D-pad LEFT 不进入 skip-link 属已接受行为变化（T5 追补接受、不写成 LEFT 通过）。
- [x] **QH-06（O-1）**: 导入页激活页签获焦显示独立内嵌焦点环；D→D→RIGHT 3 键到 `#tvPresetImport`（HK1 双主题通过，未确认导入）。
- [x] **QH-07（启动测量，不优化）**: 建立 f1c62a74 的 t4 TV/手机冷启动 S0–S5 基线；新候选 t7 对比同量级（TV S3 18483.7 vs 18064.3ms，S5 20374.0 vs 20586.6ms），F2 升级首启单列；方案 A 仅先测后定，未获优化批准，**未实施启动优化、不设耗时门槛**；建议另立专项先剖析 `/api/state` 冷路径与探测策略。

## v0.6 候选验收（不改正式版本）

以下按整体验收勾选：**定版候选 3df1c63**（v0.6.0/61）的结果见 [v0.6.0 定版验收](../docs/v0.6.0-定版验收-3df1c63.md)；六项修复行为证据沿用 [质量加固验收](../docs/v0.6.0-质量加固验收-0df9fb6.md)，[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md) 与 [fc935f3666 矩阵](../docs/v0.6.0-候选验收-fc935f3666.md) 仅作历史基线。整体仍不勾选：正式发布未批准，真实手机/系统栏/软键盘/150% 字号/读屏/实体遥控/3 米/过扫描/断电一致性/真实源写入等未验，启动优化未实施。

- [ ] **RC-09**: 桌面安装/提取、独立服务端下载复验、Docker 双架构断网浏览器；缺一个平台就分列待验。
- [ ] **RC-10**: 核对手机与 TV 各四包的来源、签名及校验和；模拟器只证明受测 ABI 与离线样例。
- [ ] **RC-11**: 本机执行器、清单发现与播放分级；缺失、过期或取消不得写成播放成功。
- [ ] **RC-12**: 空键和重复分开；不扫描源、不启额外探针、不改配置，摘要脱敏。
- [ ] **RC-13**: 文件先暂存、预览、单批确认；冲突包不落脚本或直播；双主题分页、回填、返回后保焦。
- [ ] **RC-14**: 连续三天可比才作趋势解释；缺天或回退标证据不足，不自动转正或治理。
- [ ] **RC-15**: 触控、短屏、放大、底栏、遥控和减少动效分验；系统栏、三米观感与过扫描须现场检查。
- [ ] **RC-16**: 同一 SHA 记录离线全量、脚本、强制浏览器、成品和未验项；构建不等于发布许可。

## v0.6.0/62 手机反馈测试候选

[手机真机反馈修复 · 55a2922](../docs/v0.6.0-真机反馈修复-55a2922.md)。v0.6.0/62 测试候选 `55a2922` 已通过同 SHA 非发布 CI、AVD、8 APK 校验与 HK1 只读回归；Android 16 / WebView 143、播放器自动返回和后台播放待用户复测，未发布。

- [x] Android 隐藏 ADB、桌面保留，双主题、绑定直达和进度日志经隔离模拟验证；WebView 83 已通过 AVD 与 HK1 回归。
- [ ] 用户手机验证竖屏主题、自检、主动切走不抢焦、真实播放器与日志；不得用模拟或 83 代替。

## 历史 v0.6.0 定版（候选 3df1c63，不发布）

依据 [v0.6.0 定版计划](../docs/v0.6.0-定版计划.md) 与 [v0.6.0 定版验收 · 3df1c63](../docs/v0.6.0-定版验收-3df1c63.md)。勾选表示**定版候选**的版本、证据与交付物已验证，**不代表正式发布**；发布动作未执行、需用户另行批准。

- [x] **REL-01（版本同步）**: 服务端 `RELEASE_VERSION`、桌面 `package.json`、Android `versionName` 统一 **0.6.0**，Android `versionCode` **60→61**；`tests/test_update_platform.py` 实际断言 61 且保留动态一致性断言；`APP_VERSION`、夹具、历史 docs、工作流、依赖与业务代码未改（t2/t3 PASS/t4 pass）。
- [x] **REL-02（README 发布说明）**: README 在 v0.5.1 前新增 1 行 v0.6.0 条目（1346 字符，与定版计划 §3.2 逐字节一致）；历史条目未改；无 v0.7/Media3/Gecko/启动优化/已发布等禁用内容。
- [x] **REL-03（同 SHA 非发布 CI）**: 定版提交 `3df1c63394ed252dd3baba72617835734cd75b83` 的 Unit Tests 53095157661（python-tests 730 tests OK skipped=109、js-syntax 2 classic + 40 modules、browser-smoke 全 OK）、Android 53095168509（x86_64 API 30 AVD app-smoke 9 PASS）、Integrated Desktop 53095174809、Standalone Server 53095180592、Server Image 53095186497 均 attempt 1 completed/success；release/publish skipped；未运行 release-all/desktop/gecko；无 tag/Release。
- [x] **REL-04（8 APK 与全平台产物）**: 8 APK SHA256SUMS 8/8、apksigner v2、证书 `73e2a217…a5cd35`（同 0df9fb6）、包名 `com.liwei9745.tvboxlan(.mobile)`、versionName 0.6.0 / versionCode 61、native-code ABI 全部通过；桌面 `TVBox-LAN-0.6.0-*` 四产物；独立服务端三 zip 内 RELEASE_VERSION=0.6.0；Docker amd64/arm64 本地构建 revision=S、层内 0.6.0（未推送）。
- [x] **REL-05（HK1 保留数据升级与只读复验）**: HK1RBOX-X4 TV/mobile armeabi-v7a `adb install -r` 0.5.1/60→**0.6.0/61** Success（未卸载/未清数据，firstInstallTime 未变、base.apk SHA 匹配）；TV state SHA 恒 `f4edc06d801bb4c41706636b5d07e0a1c04d343c3c9fa4727e9e00e978c6356a`（189 源、bytes 8279529、disabled 0、lives 1、publish 189）、liveness/parse idle、备份 4 文件元数据与 `/api/backups` 未变、绑定 saved/clients 逐字段未变、FongMi PID 13033 未变、无业务写/FATAL；状态诊断显示 0.6.0；P2-01 默认焦点在激活源检测页签、一次 DOWN 到一键检测且未确认；经典↔Apple 切换恢复；WebView 自检 283ms；mobile 0.6.0/0 源；**无 P0/P1**；限制如实记录（未重跑六项完整矩阵/未进设备页/未重新解密备份/未真实源写入）。
- [x] **REL-06（启动观察，不优化）**: 定版候选 TV S 中位 S3 18092.5ms / S5 中点 20363.5ms（0df9fb6 t7：18483.7 / 20374.0），mobile 5311.7 / 7509.4ms（5340.8 / 7417.0），各 n=3、同量级、仅观测、不设门槛、不宣称提速或降速；F2 升级首启单列；**未实施启动优化**，建议单独立项先剖析 `/api/state` 冷路径。
- [x] **REL-07（报告、索引与下载包）**: 定版验收报告、交付状态、GSD STATE/ROADMAP/REQUIREMENTS 同步；下载包 `C:/Users/Administrator/Downloads/TVBox-LAN-0.6.0-3df1c63/` 含 TV armeabi-v7a、mobile arm64-v8a、mobile universal 三新 APK + 报告 + SHA256SUMS（逐个复算），保留旧下载目录；仅文档提交推送，候选代码自 t5 未变。
- [ ] **REL-08（正式发布，未批准）**: tag（含 v0.6.0）、GitHub Release、Docker 镜像推送、飞牛部署、合并 main 均未执行；需用户另行明确批准并准备发布/回滚计划。

## v2 Requirements

- 直播源多维测速排序、循环广告识别、冻结/解冻回归
- 基于历史数据的自动降级/恢复与阈值校准
- 2423 AES / JPEG+`**` / JSONC 等订阅容器兼容

## Out of Scope

| Feature | Reason |
|---------|--------|
| 自动按健康分发布/转正 | 权重未校准，先影子模式收集数据 |
| ML 预测源寿命 | 无稳定标签；规则/证据更可解释 |
| 新增第三方 Python 依赖 | 保持零依赖可部署，标准库可实现 |
| 修改发布/更新流程 | 本次只做检测质量，不触碰 v0.3.53 更新链路 |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| HLT-01..04 | Phase 1 | Complete |
| MED-01..04 | Phase 2 | Complete |
| NET-01..04 | Phase 3 | Complete |
| HTR-01..05 | Phase 4 | Complete |
| BRW-01..04 | Phase 5 | Complete |
| RSP-01..04 | Phase 6 | Complete |
| RSP-05..07 | Phase 7 | Complete |
| RSP-08..10 | Phase 8 | Complete |
| RC-09 | Phase 9 | 分级复核 |
| RC-10 | Phase 10 | 分级复核 |
| RC-11 | Phase 11 | 分级复核 |
| RC-12 | Phase 12 | 分级复核 |
| RC-13 | Phase 13 | 分级复核 |
| RC-14 | Phase 14 | 分级复核 |
| RC-15 | Phase 15 | 分级复核 |
| RC-16 | Phase 16 | 55a2922 / 62 构建与 HK1 已核，用户手机待测，发布待批 |

**Coverage:**
- v1 requirements: 12 total (all complete)
- v0.5 requirements: 9 total (all complete)
- v0.6 原多端要求：10 项历史计划完成；候选新增 8 项分级复核 + 方案 A 质量加固 7 项（QH-01..07 已验证）+ v0.6.0 定版 8 项（REL-01..07 已验证、REL-08 正式发布待批准；勾选不代表发布批准），整体待人工验收/发布批准。
- Mapped to phases: 39
- Unmapped: 0

---
*Requirements defined: 2026-12-29*
*Last updated: 2027-01-01 — 记录手机反馈测试候选 55a2922，保留历史候选证据。*

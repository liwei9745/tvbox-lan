# Roadmap: TVBox-LAN — 检测质量 P0 → P1 观测与嗅探 + 多端 P0 → P1 体验

## Overview

在 v0.3.53 稳定基线上，按 P0-1 → P0-2 → P0-3 的顺序提升检测的可信度与可解释性：先把现有 evidence 汇总成可排序的健康分（影子模式），再补强媒体真解码与错误分类，最后加固网络层的抗误判与 DoH 复验。每个阶段独立可发布、可回滚，不改变现有发布与更新流程。

Phase 6 起进入多端响应式与可访问性系列（v0.6）：P0 落非 TV 触控命中区与弹层焦点基线；P1 落三档导航（手机抽屉 / 平板 Rail / 桌面侧栏）、内容驱动的设置/帮助布局与 Android 系统栏主题同步；P2 TV 10-foot 见 Phase 8；阶段 9–16 按候选分级验收。

## Phases

- [x] **Phase 1: P0-1 健康分 2.0** — 加权健康评分、维度记录、API/UI 展示与按健康分排序（影子模式）
- [x] **Phase 2: P0-2 真解码与媒体证据** — MEDIA_PROBE 入口修正、ffprobe 指标与错误分类、深检使用分类结果
- [x] **Phase 3: P0-3 抗误判网络层** — gzip/截断/退避重试、DoH 钉 IP 复验、CMS 探测内聚
- [x] **Phase 4: P1-1 健康趋势面板** — 每日健康快照、趋势 API、趋势页与资源库 sparkline
- [x] **Phase 5: P1-2 浏览器播放嗅探** — 可选 Playwright 嗅探 sidecar、分享页媒体嗅探、解析检查回退与 UI
- [x] **Phase 6: P0 多端触控命中区与弹层可访问性基线** — 非 TV 44/48px 触控、抽屉/搜索焦点陷阱与返回键、hover/focus 分级、回归测试
- [x] **Phase 7: P1 平板自适应导航与 Android 系统栏主题同步** — 600–839 Rail / ≥840 侧栏、内容容器查询（设置/帮助）、Android 系统栏跟随主题、回归与 CI
- [x] **Phase 8: P2 TV 10-foot** — 五项底栏与更多；旧阶段完成不替代新包实测。
- [ ] **Phase 9: 跨平台自包含运行时** — RC-09
- [ ] **Phase 10: Android 离线探针** — RC-10
- [ ] **Phase 11: 本机执行与播放证据** — RC-11
- [ ] **Phase 12: 本机诊断** — RC-12
- [ ] **Phase 13: 扫码确认与遥控操作** — RC-13
- [ ] **Phase 14: 质量观察** — RC-14
- [ ] **Phase 15: 跨端与反馈** — RC-15
- [ ] **Phase 16: 候选回归与交付** — RC-16

## Phase Details

### Phase 1: P0-1 健康分 2.0
**Goal**: 把 CMS/引擎/真机/搜索证据汇总为可解释的加权健康分，资源库可按健康分排序，且不改变发布决策。
**Depends on**: Nothing (first phase)
**Requirements**: HLT-01, HLT-02, HLT-03, HLT-04
**Success Criteria** (what must be TRUE):
  1. 给定构造数据，评分结果符合公式且状态分级正确；旧 `ok/fail` 数据可回退计算。
  2. 一次 CMS 探测后，`health.json` 记录 search/detail/play 维度、搜索耗时/结果数；L5 实播通过/失败写入 play 维度。
  3. `/api/library?sort=health` 按健康分降序；页面有「按健康分」选项与分数展示；`/api/health/summary` 返回分数与状态。
  4. 不改变 unified status/转正/发布；新增测试与现有 252 项测试全部通过。
**Plans**: 1 plan

Plans:
- [x] 01-01: 健康分模块、存储/记录接入、API/UI 排序与测试

### Phase 2: P0-2 真解码与媒体证据
**Goal**: 所有媒体验证统一走 `MEDIA_PROBE`，ffprobe 输出可解释指标与错误码，深检只对明确失败降级。
**Depends on**: Phase 1
**Requirements**: MED-01, MED-02, MED-03, MED-04
**Success Criteria** (what must be TRUE):
  1. `_media_check` 在自定义 `MEDIA_PROBE` 下可用（不再依赖写死的 `172.17.0.1:18098`），并把 ffprobe 失败原因带出。
  2. media-probe 对样本 ffprobe JSON/stderr 输出 video/audio/width/height/fps/bitrate/format/error_code。
  3. 深检遇到 invalid data/no streams/HTTP 4xx 的错误码时降级；超时/连接类不误降；结果保留 probe 证据。
  4. 新增测试与现有测试全部通过，ffprobe 缺失时优雅降级。
**Plans**: 1 plan

Plans:
- [x] 02-01: 媒体探测服务增强、_media_check 修正、深检集成与测试

### Phase 3: P0-3 抗误判网络层
**Goal**: 对瞬时网络错误更稳健、对本地 DNS/代理问题可复验，并让 CMS 探测在 DoH 通道上保持一致。
**Depends on**: Phase 2
**Requirements**: NET-01, NET-02, NET-03, NET-04
**Success Criteria** (what must be TRUE):
  1. mock 服务下 gzip 响应可解析；声明 Content-Length 截断的响应会重读；429/5xx/超时有限重试并遵守封顶 Retry-After；404 不重试。
  2. DoH 解析 A 记录后钉 IP 获取，保留 SNI/Host，能跟随跨域重定向并重新解析；测试用本地 HTTP mock + 注入 resolver。
  3. 直接/代理失败或空列表时 `cms_probe` 走 DoH 复验；通过后搜索/详情沿用 DoH 并记录 `via_doh`；失败保持原错误语义。
  4. 新增测试与现有测试全部通过；无外网依赖。
**Plans**: 1 plan

Plans:
- [x] 03-01: fetch 重试/gzip/截断、DoH 模块、CMS 集成与测试

### Phase 4: P1-1 健康趋势面板
**Goal**: 每日保存可解释的健康快照，提供 7/30/90 天趋势面板与逐源 sparkline，帮助判断健康分是否需要校准、哪些源在变好/变差。
**Depends on**: Phase 3
**Requirements**: HTR-01, HTR-02, HTR-03, HTR-04, HTR-05
**Success Criteria** (what must be TRUE):
  1. 每日快照 upsert 到 `health_history.json`，保留 90 天，旧/坏文件可恢复，不保存完整播放 URL。
  2. 扫描完成与趋势 API/快照按钮会生成/更新今日快照；不改变健康分、unified status、转正/发布。
  3. `GET /api/health/trend` 返回总体聚合（状态计数、平均分、搜索/播放成功率）与涨跌榜；`?key=` 返回逐源时间线。
  4. 新增「健康趋势」页面（范围切换、KPI、SVG 趋势、涨跌榜、快照按钮、空状态）与资源库抽屉 sparkline；移动/TV 可用。
  5. 新增测试（纯函数、API、扫描接线、UI 静态/浏览器）且现有测试全部通过。
**Plans**: 1 plan

Plans:
- [x] 04-01: 健康历史模块/存储/API、趋势页与资源库 sparkline、测试

### Phase 5: P1-2 浏览器播放嗅探
**Goal**: 对服务端拿不到媒体的分享页/播放页，用可选的无头 Chromium 真实加载、嗅探 m3u8/mp4 请求并观察 video 事件；解析桥失败时作为回退证据，不改发布策略。
**Depends on**: Phase 4
**Requirements**: BRW-01, BRW-02, BRW-03, BRW-04
**Success Criteria** (what must be TRUE):
  1. `tools/browser-probe.py` 提供 `/health`、`/sniff`；捕获媒体请求与 video 状态，自动尝试播放，限制超时/并发/URL 安全，错误码稳定，输出脱敏证据。
  2. admin 支持 `BROWSER_PROBE` 能力检测、手动嗅探 API；`_parsecheck_one` 在解析桥无媒体时回退浏览器；服务不可用时优雅提示且不改变旧结果。
  3. 新增「浏览器嗅探」页面：服务状态、URL 嗅探结果、解析候选源扫描与回退结果、不可用安装提示；导航/路由可用。
  4. 新增测试（本地测试页 + Playwright 可用时、mock 服务、UI 静态/浏览器）与 sidecar 部署文档；现有测试全部通过。
**Plans**: 1 plan

Plans:
- [x] 05-01: browser-probe sidecar、admin 集成/回退、浏览器嗅探页面与测试文档

### Phase 6: P0 多端触控命中区与弹层可访问性基线
**Goal**: 在非 TV 的手机/平板/桌面建立 44px（`pointer: coarse` 为 48px）触控命中区基线；抽屉与全局搜索具备 Tab 焦点陷阱、背景 inert、关闭归还与返回键关闭；hover 位移受能力媒体守卫并具 focus parity。不改变 TV 10-foot 几何与信息架构。
**Depends on**: Phase 5
**Requirements**: RSP-01, RSP-02, RSP-03, RSP-04
**Success Criteria** (what must be TRUE):
  1. 390/600/768/834/1024（coarse）与 1440（fine）选中控件全部 ≥48/44px；TV 几何不变。
  2. 抽屉/搜索 Tab 30 次不逃逸，Escape/遮罩/返回键关闭并归还焦点；搜索接入 history，结果跳转不留空搜索层。
  3. 320 与 844×390 真实页面/组件矩阵无页面横向滚动；390px 资源库操作不被裁切。
  4. hover 抬升受 `hover:hover` 守卫并有 focus 等价；静态/浏览器回归 + 既有单测与 TV 冒烟通过。
**Plans**: 1 plan

Plans:
- [x] 06-01: 触控 floor（tokens/touch/max）、focus-trap 与抽屉/搜索接入、hover 守卫、静态+Playwright 回归、CI/文档

### Phase 7: P1 平板自适应导航与 Android 系统栏主题同步
**Goal**: 消除手机/平板/桌面的外壳悬崖：<600 保留底部导航+抽屉，600–839 默认 64px Rail（可展开），≥840 永久侧栏；设置/帮助按内容宽度分栏；Android 系统栏与 Apple/经典主题同步。
**Depends on**: Phase 6
**Requirements**: RSP-05, RSP-06, RSP-07
**Success Criteria** (what must be TRUE):
  1. 390/599 手机抽屉、600/768/769/834/839 Rail 64px、840/1024/1280 侧栏；768→769 内容宽差 1px；无横向滚动。
  2. Rail 链接保留可访问名称/title；`nav-toggle` 的 aria-label/aria-expanded 同步；medium 偏好与桌面偏好分离并跨刷新/跨档生效。
  3. 834/1024 设置两列、帮助单列且表格完整适配；840 设置单列；1280 帮助两列；无页面横向滚动。
  4. Android 系统栏颜色/图标与 theme-color 随主题切换；`TVBoxHost.setUiTheme` 桥接；APK 编译通过。
  5. P0 触控/焦点、TV D-pad 与既有单测/浏览器冒烟保持通过；P1 静态+浏览器回归进入 CI。
**Plans**: 1 plan

Plans:
- [x] 07-01: 三档导航 CSS/JS/防闪、容器查询设置/帮助、Android 系统栏桥接、P1 回归与文档

### Phase 8: P2 TV 10-foot 字号、简化视图与底部 deck 唯一导航
**Goal**: 让 1080p 电视在 2.5–3.5m 观看下可读、可遥控：TV 10-foot 字号/字重/安全区、56–64px 目标、stage/library/clients/help 简化视图与显示全部、**底部 5 项 deck + “更多页面”抽屉作为唯一主导航（隐藏侧栏，最终 C 方案）**；保持非 TV 页面与 P0/P1 不变。
**Depends on**: Phase 7
**Requirements**: RSP-08, RSP-09, RSP-10
**Success Criteria** (what must be TRUE):
  1. TV 1280×720（HK1 1920×1080 / density 240）正文 20px/500、按钮 19px、导航 19px、左右安全边距 40px；核心控件与底部 deck 项 ≥56px（实测 64px）；TV 隐藏侧栏，底部 5 项（导入源/检测中心/客户端订阅/设备连接/更多）为唯一主导航，“更多”打开全部页面抽屉。
  2. stage 默认 8 行（检测+更多）、library 默认 6 卡（详情+更多）、clients 默认 2 个客户端 + 主操作；更多展开聚焦首个可用次要操作；显示全部/收起在筛选/刷新/翻页后重置；帮助单列且表格完整适配；非 TV 不变。
  3. 首屏焦点不把 KPI 卷到顶栏下；D-pad 可到检测/更多并展开；所有 TV 路由无页面横向滚动或 pageerror。
  4. P2 静态 5 项 + 浏览器 4 项（含 More 抽屉/D-pad）进 CI；全量 459 项与完整 stage/TV 冒烟通过；飞牛部署到 C 方案镜像；C 方案 1280×720 全路由审计/截图；C 方案 HK1 真机、最终 APK 复装、系统栏主题与 3 米人工观感的验证边界如实记录。
**Plans**: 1 plan

Plans:
- [x] 08-01: tv.css 10-foot、底部 5 项 deck 唯一导航 + 更多抽屉（最终 C 方案）、页面精简与显示全部、P2 回归、飞牛部署与验证记录

最新证据：[手机真机反馈修复 · 55a2922](../docs/v0.6.0-真机反馈修复-55a2922.md)。v0.6.0/62 测试候选 `55a2922` 已通过同 SHA 非发布 CI、AVD、8 APK 校验与 HK1 只读回归；Android 16 / WebView 143、播放器自动返回和后台播放待用户复测，未发布。

历史基线：以下阶段为交付追踪，不补造历史计划或验收。代码/单测/模拟器/成品/真机按 **v0.6.0 定版候选** [定版验收 · 3df1c63](../docs/v0.6.0-定版验收-3df1c63.md) 独立记录（[质量加固验收 · 0df9fb6](../docs/v0.6.0-质量加固验收-0df9fb6.md) 为六项 UI 修复与行为证据来源，[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666 矩阵](../docs/v0.6.0-候选验收-fc935f3666.md) 仅作历史基线）；未勾选表示整体验收仍有缺口，不表示未实现。定版候选 `3df1c63`（**v0.6.0 / Android versionCode 61**，父 `d1165c3`）完成版本元数据/README/断言同步（t3 核验 PASS、t4 审查 pass）、同 SHA 五条非发布 CI/构建（Unit Tests 53095157661、Android 53095168509、Integrated Desktop 53095174809、Standalone Server 53095180592、Server Image 53095186497；release/publish skipped）、8 APK 与全平台产物校验、HK1 TV/mobile 0.5.1/60→0.6.0/61 保留数据升级与只读复验（t6，无 P0/P1、state SHA 恒 `f4edc06d…`、189 源）；六项 UI 逻辑与 `0df9fb6` 相同（diff 证明仅版本元数据/README/断言）；**未发布/未部署/未打标签/未推镜像/未合并 main**，正式发布待用户另行批准；启动优化未实施。

### Phase 9: 跨平台自包含运行时
**Goal**: 桌面安装/提取、独立服务端下载复验、Docker 双架构断网浏览器；缺一个平台就分列待验。
**Requirements**: RC-09
**Evidence**: [既有记录](phases/09-browser-runtime/09-01-VERIFICATION.md)；[质量加固候选矩阵](../docs/v0.6.0-质量加固验收-0df9fb6.md)（历史：[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666](../docs/v0.6.0-候选验收-fc935f3666.md)）

### Phase 10: Android 离线探针
**Goal**: 核对手机与 TV 各四包的来源、签名及校验和；模拟器只证明受测 ABI 与离线样例。
**Requirements**: RC-10
**Evidence**: [质量加固候选矩阵](../docs/v0.6.0-质量加固验收-0df9fb6.md)（历史：[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666](../docs/v0.6.0-候选验收-fc935f3666.md)）

### Phase 11: 本机执行与播放证据
**Goal**: 本机执行器、清单发现与播放分级；缺失、过期或取消不得写成播放成功。
**Requirements**: RC-11
**Evidence**: [质量加固候选矩阵](../docs/v0.6.0-质量加固验收-0df9fb6.md)（历史：[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666](../docs/v0.6.0-候选验收-fc935f3666.md)）

### Phase 12: 本机诊断
**Goal**: 空键和重复分开；不扫描源、不启额外探针、不改配置，摘要脱敏。
**Requirements**: RC-12
**Evidence**: [质量加固候选矩阵](../docs/v0.6.0-质量加固验收-0df9fb6.md)（历史：[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666](../docs/v0.6.0-候选验收-fc935f3666.md)）

### Phase 13: 扫码确认与遥控操作
**Goal**: 文件先暂存、预览、单批确认；冲突包不落脚本或直播；双主题分页、回填、返回后保焦。
**Requirements**: RC-13
**Evidence**: [质量加固候选矩阵](../docs/v0.6.0-质量加固验收-0df9fb6.md)（历史：[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666](../docs/v0.6.0-候选验收-fc935f3666.md)）

### Phase 14: 质量观察
**Goal**: 连续三天可比才作趋势解释；缺天或回退标证据不足，不自动转正或治理。
**Requirements**: RC-14
**Evidence**: [质量加固候选矩阵](../docs/v0.6.0-质量加固验收-0df9fb6.md)（历史：[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666](../docs/v0.6.0-候选验收-fc935f3666.md)）

### Phase 15: 跨端与反馈
**Goal**: 触控、短屏、放大、底栏、遥控和减少动效分验；系统栏、三米观感与过扫描须现场检查。
**Requirements**: RC-15
**Evidence**: [质量加固候选矩阵](../docs/v0.6.0-质量加固验收-0df9fb6.md)（历史：[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666](../docs/v0.6.0-候选验收-fc935f3666.md)）；真实手机/系统栏/软键盘/150%/读屏/实体遥控/3 米/过扫描仍未验

### Phase 16: 候选回归与交付
**Goal**: 同一 SHA 记录离线全量、脚本、强制浏览器、成品和未验项；构建不等于发布许可。
**Requirements**: RC-16
**Current evidence**: [手机真机反馈修复 · 55a2922](../docs/v0.6.0-真机反馈修复-55a2922.md)（手机反馈候选 0.6.0/62，实机验证仅 HK1；用户手机待测）。
**Previous evidence**: [v0.6.0 定版验收 · 3df1c63](../docs/v0.6.0-定版验收-3df1c63.md)（版本同步与 t3/t4 核验、同 SHA 五条非发布 CI/AVD、8 APK 与桌面/服务端/Docker 产物、HK1 升级与只读复验、启动观察、未测项与发布门禁）；六项修复行为证据沿用 [质量加固验收 · 0df9fb6](../docs/v0.6.0-质量加固验收-0df9fb6.md)（历史：[上一轮最终候选 f1c62a74](../docs/v0.6.0-最终候选验收-f1c62a74.md)、[fc935f3666](../docs/v0.6.0-候选验收-fc935f3666.md) 仅作历史基线）。定版候选 `3df1c63`（v0.6.0/61）：README 第 167 行新增 1 条（1346 字符）；Unit Tests 53095157661（python-tests 730 tests OK skipped=109、js-syntax 2 classic + 40 modules、browser-smoke 全部 OK）、Android 53095168509（x86_64 API 30 AVD app-smoke 9 PASS、release skipped）、Integrated Desktop 53095174809（三平台 `TVBox-LAN-0.6.0-*`、release skipped）、Standalone Server 53095180592（三平台 + verify-download、release skipped）、Server Image 53095186497（amd64+arm64 本地构建、publish skipped）均 attempt 1 success；8 APK SHA256SUMS 8/8、v2 签名 `73e2a217…a5cd35`、0.6.0/61/ABI 通过；HK1 TV/mobile `adb install -r` 0.5.1/60→0.6.0/61 成功、firstInstallTime 未变、state SHA 恒 `f4edc06d…`、189 源、liveness/parse idle、备份 4 文件元数据与 `/api/backups` 未变、绑定 saved/clients 逐字段未变、FongMi PID 13033 未变、无业务写/FATAL、无 P0/P1；P2-01 默认焦点在激活源检测页签、一次 DOWN 到一键检测未确认，经典↔Apple、WebView 自检 283ms、状态诊断显示 0.6.0；启动观察 TV S3 18092.5/S5 中点 20363.5ms、mobile 5311.7/7509.4ms（对比 0df9fb6 t7 18483.7/20374.0、5340.8/7417.0，各 n=3、同量级、不设门槛、不宣称提速/降速），F2 首启单列；**未实施启动优化**；正式发布（tag/Release/镜像推送/飞牛部署/合 main）**待用户另行批准**，本轮未执行。

## Progress

**Execution Order:**
历史计划：1 → 2 → 3 → 4 → 5 → 6 → 7 → 8；9–15 分项核验后，16 汇总同一候选的证据。

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. P0-1 健康分 2.0 | 1/1 | Complete | 2026-12-29 |
| 2. P0-2 真解码与媒体证据 | 1/1 | Complete | 2026-12-29 |
| 3. P0-3 抗误判网络层 | 1/1 | Complete | 2026-12-29 |
| 4. P1-1 健康趋势面板 | 1/1 | Complete | 2026-12-29 |
| 5. P1-2 浏览器播放嗅探 | 1/1 | Complete | 2026-12-29 |
| 6. P0 多端触控命中区与弹层可访问性基线 | 1/1 | Complete | 2026-12-30 |
| 7. P1 平板自适应导航与 Android 系统栏主题同步 | 1/1 | Complete | 2026-12-30 |
| 8. P2 TV 10-foot 字号、简化视图与底部 deck 唯一导航 | 1/1 | Complete | 2026-12-30 |
| 9. 跨平台自包含运行时 | — | 分级复核 | 待签核 |
| 10. Android 离线探针 | — | 分级复核 | 待签核 |
| 11. 本机执行与播放证据 | — | 分级复核 | 待签核 |
| 12. 本机诊断 | — | 分级复核 | 待签核 |
| 13. 扫码确认与遥控操作 | — | 分级复核 | 待签核 |
| 14. 质量观察 | — | 分级复核 | 待签核 |
| 15. 跨端与反馈 | — | 分级复核 | 待签核 |
| 16. 候选回归与交付 | — | 0.6.0/62 测试候选 55a2922 · 用户手机待测 | 不发布 |

---
phase: 08-p2-tv
plan: 01
status: complete
completed: 2026-12-30
requirements: [RSP-08, RSP-09, RSP-10]
---

# Phase 8 Summary: P2 TV 10-foot、精简视图与底部 deck 唯一导航（最终 C 方案）

> 2026-12-30 复核（`0cc9d1f`，以下早期记录为 `00f0e6e` 基线）：462 项测试通过；P2 静态 6 + 浏览器 6。两种主题各 18 页、719 个焦点位置，初始状态都可达且可回导航；256 个位置仍超过 8 步。飞牛独立容器为 `b284207`，未同步本轮 APK 资源。详见 `docs/源测试体系.md` §59。 HK1 已保留数据安装 `0cc9d1f`，真机截图与 ADB 方向键确认检测中心默认“一键检测”、高级工具/刷新能力往返及底栏不透字；未启动检测。

## 交付内容

- **导航修订（A→C）**：首版按审查报告方案 A 实现“仅左侧永久侧栏”（`337f147`、`5efde77`）；验收反馈希望保留底部常用入口。按产品确认改为 **C 方案**（`00f0e6e`）：**TV 隐藏侧栏，底部 5 项 deck（导入源/检测中心/客户端订阅/设备连接/更多）为唯一一级主导航**，“更多”打开全部 18 个页面的抽屉。移动端底部导航/布局保持不变。
- **10-foot 层**（`admin/assets/tv.css`，`touch.css` 之后）：正文 20px/500/1.55、按钮 19px、卡片标题 22px、内容/顶栏左右 40px、顶栏 12px 40px（classic 91px / Apple 89px，隐藏 eyebrow/kbd-hint/nav-open）；内容底部 `calc(120px + env(safe-area-inset-bottom))`；核心控件全部 ≥56px，并覆盖设置页内联 48px 的 3 个按钮；帮助单列（hero 32px/正文 19px/表格 17px 完整适配）；KPI 行保持单行（数据含搜索异常/待确认时最多 7 列）。
- **底部 deck**：固定底部、5 列等宽（`repeat(5,minmax(0,1fr))`、gap 12px、左右 40px + safe-area、上下 14px + safe-area）；`.bn-item` 64px 高/19px/600/24px 图标、各 230×64，deck 高 93px；active 左侧 3px accent 条 + 高亮；classic 用主题变量渐变，Apple 用半透明玻璃底/浅灰项/蓝色高亮；toast 上移 108px + safe-area。非 deck 路由（概览/帮助/资源库/设置等）在 `syncBottomNav()` 中让“更多”加 `.on`，deck 路由高亮对应项并设 `aria-current="page"`。
- **更多页面抽屉**：恢复 `openTvMore()`；`#tvMore`（`.tv-more-drawer`）宽 1080px、`.tv-more-grid` 3 列 gap 12px、18 个 `.tv-more-item` 64px/19px/24px 图标；当前页 `.on` 并默认聚焦；`aria-expanded` 同步；`aria-controls` 在 `sideNav`/`tvMore` 间切换；Escape/关闭/遮罩后焦点归还 `#bnMore` 且状态复位；点击链接关闭抽屉并切换 hash；防重复打开/已有模态时忽略。
- **页面精简（保留）**：stage 默认 8 行/2 操作行（检测+更多）；library 3 列 6 卡/2 操作卡（详情+更多）；clients 2/11 个客户端（复制/预览/单链开关）且 WebHome 首页包卡片主操作+更多；`更多` 展开后同步 aria 并聚焦首个可用次要操作；显示全部/收起在筛选/刷新/翻页后重置；帮助单列。
- **焦点/滚动**：`core.js` 全局 focusin smooth 在 TV 跳过（修复点击位移）；`tv-nav.js` page 安全区下沿按 deck 顶边（`safeBottom = max(24, innerHeight - deckTop + 16)`），既防首屏 KPI 被顶栏遮挡，也防焦点落到 deck 下；D-pad 概览 ArrowDown 4 步入 deck，Right 至“更多”，Enter 打开并聚焦当前页，Escape 焦点回 `#bnMore`；检测 D-pad 检测→更多→次操作保持。
- **测试/CI**：`tests/test_responsive_p2.py`（5 项静态）、`tests/test_responsive_p2_ui.py`（4 项 Playwright，新增底部 deck/More 抽屉/D-pad/跳转）；更新 `test_tv_deck_import_layout.py`、版本断言（s）、stage smoke；CI browser-smoke 保留 P2 步骤。
- **文档/部署**：`docs/源测试体系.md` §59、`docs/多端响应式设计审查.md` §5.9.1、README、部署说明；GSD Phase 8 / RSP-08..10 / STATE 8/8。飞牛更新到 `00f0e6e`（镜像 ID `42a4529a…`、digest `dd3d4c48…`）并恢复原 compose；HK1 尝试 C 画面/复装但受 Wi-Fi adb 不稳定限制，如实记录。

## 关键决策

- **最终选 C**：用户明确倾向保留底部常用入口（“TV 和移动端底部...更方便用户定位常用功能”），确认 C 方案；底部 5 项覆盖高频入口，其余 13 页收进“更多”抽屉；焦点模型保持单一主导航（deck 唯一）而非两套并列。
- **“更多”承载溢出路由位置**：抽屉包含侧栏全部 18 页（含概览/帮助），当前页高亮并聚焦；非 deck 路由让“更多”高亮，避免用户位置感丢失。
- **64px deck 项/18 页抽屉**：10-foot 目标高于普通 56px 基线；每项 64px/19px，加 icon，deck 高 93px；内容底部 120px 预留。
- **安全区随 deck 变化**：无侧栏后内容宽 1280/内宽 1200；tv-nav 安全区下沿按 deckTop 计算，避免焦点落到 deck 下。
- **保留 10-foot/精简**：导航重做不影响已通过的 10-foot 令牌、56px 修复、stage/library/clients/help 精简与无障碍行为。
- **部署可回滚**：fnOS Compose 托管镜像仍需临时 `pull_policy: always` 触发重建（`imageUpgrade` unchanged、`imagePull latest` 报镜像已存在）；部署流程备份原 compose → 临时文件重建 → 恢复原 compose → 再重建 → 清理备份/临时文件；最终 compose 1172 字节。

## 验证

- **全量单测**：`python -B -m unittest discover -s tests -p "test*.py"` → **459 tests OK**（Edge 本地）。
- **浏览器**：P2 4 项、P1 5 项、P0 3 项、preset 4 项通过；完整 `stage_mobile_smoke.py` 通过（TV D-pad、cold JS、320–1280 网格、Android/Docker 冒烟）。
- **全路由 TV 审计**：18 路由 × classic/Apple = **36 次 1280×720 加载**：0 页面横向滚动、0 pageerror、0 个核心控件 <56px；所有页面侧栏隐藏、底部 deck 5 项可见、底部 padding 120px；body 20/500、padding 40px、顶栏 91/89px。
- **真页面交互**：deck 5 项各 230×64、0 bad；More 抽屉 18 项 64px/19px、1080px/3 列、当前“概览”聚焦；Escape 焦点回 `#bnMore`、aria/controls 复位；点击资源库后 hash/高亮/抽屉状态正确；D-pad 4 步入 deck、Right 至更多、Enter 打开并聚焦；stage/library/clients 默认/展开/收起计数保持。
- **截图**：1280×720 classic + Apple 的 dashboard/stage/library/clients/help 10 张（均带底部 deck）、classic/Apple More 抽屉、展开状态；无遮挡/横向溢出；KPI 单行（当前数据 6 列，含待确认时 7 列）。
- **CI（`00f0e6e`）**：Unit Tests success（52718990997）、Build Server Image success（52718990984）、Build Android App success（52719073177）；此前 `337f147`/`5efde77` 全部 success。
- **飞牛**：容器最终 ImageID `sha256:42a4529a…`、label revision `00f0e6ec…`、created 2026-12-30T09:14:31Z；`/app` 为 `?v=20261230s`；`/assets/tv.css` 200/12268B（含 `sidebar{display:none}`、底部 deck、Apple deck、More 抽屉）；compose 恢复原始 1172 字节，备份/临时文件清理。
- **HK1（限制如实）**：首版 A 方案曾安装 `337f147` APK、抓取 1920×1080 截图、遥控切换 classic→Apple→classic；系统栏在 TV 全屏下不可见。C 方案后 HK1 Wi-Fi adb 在 force-stop/截屏/install 时反复离线、挂起或推送超时：`00f0e6e` APK 已构建（run 52719073177）并下载，但 **C 方案 HK1 真机截图与最终 APK 复装未完成**；`5efde77` APK 亦未复装。C 方案在与 HK1 实测一致的 1280×720 CSS 视口通过本地/飞牛真实资源验证。

## 限制与后续

- C 方案 HK1 真机截图、最终 APK 复装；Android 手机/平板系统栏视觉；3 米人工观感——均待现场确认。
- P2-4 遥控长文本输入替代未实施；clients 行内 URL 链接（默认 4 个，高约 24px）为 56px 统计例外；stage 保留 400 行渲染上限；`:has()` label 增强在旧 WebView 仅降级。
- 回滚：回退 `tv.css`/`app.html`/`tv-nav.js`/`layout.css` 与版本；飞牛可拉取旧镜像 tag（如 `sha-5efde77`、`sha-337f147`）重部署。

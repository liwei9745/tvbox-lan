---
phase: 08-p2-tv
plan: 01
status: complete
completed: 2026-12-30
requirements: [RSP-08, RSP-09, RSP-10]
---

# Phase 8 Summary: P2 TV 10-foot 字号、简化视图与单一导航

## 交付内容

- **10-foot 层**：新增 `admin/assets/tv.css`（`touch.css` 之后加载，仅 `html.tv-mode`）。正文 20px/500/1.55、`.hint` 16.5px、按钮 19px、导航 18px/56px、卡片标题 22px；内容/顶栏左右 40px、顶栏 12px 40px（classic 91px / Apple 89px，隐藏 eyebrow/kbd-hint）；核心控件 56px 基线（btn/btn.sm/icon-btn/seg/chip/subtab/输入/switch/lib-check/更多），并覆盖设置页内联 48px 按钮；卡片 24px、表格 17–18px、帮助单列（hero 32px/正文 19px/表格 17px 完整适配）；KPI 7 列单行保持。
- **单一主导航**：`html.tv-mode .bottomnav{display:none!important}`；左侧永久侧栏（classic 244 / Apple 260）成为唯一一级导航；删除 `layout.css`/`apple-theme.css` 的旧 TV deck、`.tv-more-*` 规则与 `app.html` 的 `openTvMore()`/`bnMore` TV 分支（移动端底栏 DOM/CSS 保留）。
- **页面精简**：
  - stage：默认 8 行、2 操作/行（检测+更多）；网络/本机实播/详情/转正交 `tv-secondary`；上方 `#tvShowAllRows` + `#tvRowsHint`；显示全部/收起切换 `#resCard.tv-show-all`；筛选/刷新重置。
  - library：3 列 6 卡、2 操作/卡（详情+更多）；编辑/复制接口/拨测/删除/转正交 `tv-secondary`；`#tvShowAllLib` + `#tvLibHint`；显示本页全部/收起切换 `#libGrid.tv-show-all`；翻页/筛选重置。
  - clients：默认前 2 个客户端（`#cliRows>div:nth-child(n+3)` 隐藏），`#tvShowAllClients` + `#tvClientsHint` 展开全部；WebHome 首页包卡片主操作「导入包内 CMS」+「更多」，次要操作折叠；复制/预览/单链开关/成人总闸保留。
  - help：单列、不把接口表改卡片；表格 892px 完整落在 1036px 内容宽内。
  - 通用：`[data-tv-more]` document 委托，同步 `aria-expanded`/文案「更多/收起」，展开后聚焦首个未禁用且可见 `.tv-secondary`；`.tv-list-tools.tv-only` 置于列表上方，非 TV 隐藏。
- **焦点与滚动**：`tv-nav.js` page zone 安全区（topbar.bottom+16 至 innerHeight−24 不滚动）；`core.js` focusin smooth 在 TV 跳过；修复首屏 KPI 被顶栏遮挡与 library「更多」首次点击失效。D-pad 路径改为 ArrowDown ≤10 步到首行检测 → Right → 更多 → Enter 展开（完整 stage smoke 通过）。
- **测试/CI**：新增 `tests/test_responsive_p2.py`（5 项静态）与 `tests/test_responsive_p2_ui.py`（3 项 Playwright）；`test_tv_deck_import_layout.py`、`test_apple_preview.py`、版本断言、`stage_mobile_smoke.py` 同步；`.github/workflows/tests.yml` 增加 P2 browser 步骤。
- **文档/部署**：`docs/源测试体系.md` §59、`docs/多端响应式设计审查.md` §5.9.1、README、部署说明；GSD Phase 8 / RSP-08..10 / STATE 8/8。飞牛更新到最终镜像 `5efde77`（临时 `pull_policy` 重建后恢复原 compose）；HK1 安装 P2 TV APK 并截图/主题切换。

## 关键决策

- **方案 A（单侧栏）**：TV 仅保留左侧永久侧栏；移除第二套主导航与旧 deck/更多抽屉，焦点模型更单向。
- **1080p → 1280×720**：HK1 实测 1920×1080 / density 240，20 CSS px ≈ 30 物理 px；以 1280×720 作为设计与自动化基准，并在 HK1 截图复核。
- **默认 8/6/2 与显示全部**：不改数据/API/分页；TV 仅用 CSS 折叠并通过 `tv-show-all` 展开；任何筛选/刷新/翻页/重新读取都重置为精简视图，避免旧状态误导。
- **更多展开自动聚焦**：展开后焦点落到首个可用且可见的次要操作，减少方向键步数；首行展开状态跨「显示全部」保留，收起后恢复默认 2 操作/行。
- **滚动冲突根治**：P2 发现 `core.js` smooth focus 滚动与 `tv-nav` 冲突导致 mousedown 后页面移动 77px、点击落空；TV 下交由 `tv-nav` 唯一接管，非 TV 保持原行为。
- **56px 全路由审计修复**：设置页 3 个带内联 `min-height:48px` 的 Android 按钮初始仅 50–52px；用 `html.tv-mode .content .btn[style*="min-height"]{min-height:56px!important}` 抬到 56px 后全路由审计 0 个核心控件不达标。
- **行内 URL 例外**：clients 订阅 URL 链接（默认 4 个，高约 24px）保留为可点击/可聚焦文本链接，不作为核心控件；复制/预览为 56px 主操作。
- **飞牛发布**：fnOS 的 `imageUpgrade` 对 Compose 托管容器/缓存返回 unchanged，`imagePull latest` 报「镜像已存在」；最终采用备份 compose → 临时加 `pull_policy: always` → Compose 重建（拉取新 latest）→ 恢复原 compose 再重建，清理全部临时文件。最终容器运行 `5efde77` 镜像且 compose 为原始 1172 字节。

## 验证

- **全量单测**：`python -B -m unittest discover -s tests -p "test*.py"` → **458 tests OK**（Edge 本地，含 P2 浏览器；修复 CSS 后再跑仍 OK）。
- **浏览器**：P2 3 项 OK；P1 5 项、P0 3 项、preset 4 项通过；完整 `stage_mobile_smoke.py` 通过（TV D-pad、cold JS、320–1280 网格、Android/Docker 冒烟）。
- **全路由 TV 审计**：18 路由 × classic/Apple = **36 次 1280×720 加载**：0 页面横向滚动、0 pageerror、0 个核心控件 <56px、无底部 deck；body 20/500、padding 40px、顶栏 91/89px、侧栏 244/260。
- **真页面交互**：stage 8/197 行与显示全部/收起；library 6/24 卡；clients 2/11 行、30/30 核心控件 ≥56px、展开 11 行；更多展开聚焦首个次要操作。
- **截图**：classic + Apple 的 dashboard/stage/library/clients/help 10 张 + 展开状态 + HK1 真机 classic/Apple，均目检无遮挡/横向溢出。
- **CI（`5efde77`）**：Unit Tests success（52697156904）、Build Server Image success（52697156862）、Build Android App success（52697200320）；`337f147` 三项亦全 success（Android 52689728048）。
- **飞牛**：容器运行镜像 `sha256:88a1fe90…`（revision `5efde776…`，created 2026-12-30T06:45:20Z）；`/app` 为 `?v=20261230r`，`tv.css` 200/9823B 含设置页 56px 覆盖与客户端精简，`core.js` 含 TV 守卫，`clients.js` 含 `tvShowAllClients`；compose 目录无临时文件。
- **HK1**：安装 P2 TV flavor APK（`337f147` 构建）成功；1920×1080 截图为 P2 UI；D-pad 上移→经典、右→Apple、OK 切换、再切回经典，两主题无裁切。TV 全屏下系统栏不可见，系统栏颜色/图标与 3 米人工观感待现场确认。最终修复构建 `5efde77` APK 已下载但 HK1 Wi-Fi adb 复装反复离线/推送超时未完成；HK1 当前从飞牛加载最新 `20261230r` 资源（设置页修复由服务端 CSS 生效）。

## 限制与后续

- P2-4 遥控长文本输入替代未实施；搜索/源地址仍依赖系统输入法。
- 最终 `5efde77` APK 的 HK1 复装为收尾项；已装 APK + 最新服务端资源完成 P2 真机验证。
- Android 手机/平板系统栏颜色/图标与 3 米人工观看需真机现场确认；P1 桥接/CI 编译保持通过。
- clients 行内 URL 链接为 56px 统计例外；stage 保留既有 400 行渲染上限。
- 回滚：回退 `tv.css`/`app.html`/`layout.css`/`apple-theme.css`/`core.js`/`tv-nav.js`/页面 JS 与版本；无数据/API 迁移。飞牛可拉取上一镜像 tag（如 `sha-337f147` 或旧 digest）重部署。

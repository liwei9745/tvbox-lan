---
phase: 04-health-trends
plan: 01
status: complete
completed: 2026-12-29
requirements: [HTR-01, HTR-02, HTR-03, HTR-04, HTR-05]
---

# Phase 4 Summary: P1-1 健康趋势面板

## 交付内容

- `admin/health_history.py`（新）：纯函数 `compact_item`、`snapshot_from_health`、`upsert_day`、`overall`、`for_key`、`today_str`、`startswith_date`；90 天保留、同日 upsert、坏/空数据容错、涨跌榜（首末有效分差 top5）、逐源时间线；只存 `s/st/so/sf/do/df/po/pf/ms`，不存 URL/名称/错误文本。
- `admin/admin.py`：`HEALTH_HISTORY_FILE/LOCK/DAYS`（7–90，env 可调）、`load/save_health_history`、`health_history_snapshot`、`ensure_health_history`、`api_health_trend`、`api_health_trend_snapshot`；GET `/api/health/trend`、POST `/api/health/trend/snapshot`；异步 CMS/引擎扫描与同步 CMS 扫描完成后 best-effort 写今日快照。
- 前端：`admin/assets/sparkline.js`（原生 SVG）、`admin/assets/pages/trends.js`（7/30/90 切换、4 KPI、平均分折线、每日状态堆叠条、涨跌榜、逐源抽屉、快照按钮、空/单日说明）、`admin/assets/pages/library.js`（详情抽屉 30 天 sparkline 与趋势链接）、`admin/app.html`（导入/路由 `#/trends`/侧栏「健康趋势」/TITLES）。
- 测试：`tests/test_health_history.py`（9）、`tests/test_health_trend_api.py`（8）。
- 文档：`docs/源测试体系.md` §46、README「健康趋势与浏览器嗅探」、`部署说明.md` §37.1。

## 关键决策

- 快照紧凑化 + 名称读取时映射：已删除的 key 自动剔除，历史文件不含名称与 URL，降低隐私与体积风险。
- 同日 upsert、90 天窗口（`HEALTH_HISTORY_DAYS` 7–90）；`GET /api/health/trend` 读取前补建今日快照但不重写已有；POST 强制刷新。
- 扫描触发放在 finally 且 best-effort，不改变扫描结果；**收尾顺序**为「先写记录/快照，再清 `ENGSCAN.running`」——避免既有测试（等待 running=false 后立即清理临时目录）与后台写入产生 Windows 清理竞态（全量测试暴露并修复）。
- 保持健康分影子模式：不改评分公式、`health.json`、unified status、转正/发布与更新链路。
- 前端零第三方依赖（原生 SVG），颜色复用 good/warn/bad 主题，移动/TV 可读。

## 验证

- 单测：9 + 8 项通过；最终全量 **375 项通过**（v0.4.0 基线 324 + P1 新增 51，含独立审查修复回归）。
- 真实浏览器（独立数据副本 + 14 天合成历史，端口 18194）：Playwright 桌面 1440px 与手机 375px 均 0 console error / 0 page error；KPI、2 张 SVG、10 个涨跌项、7 天切换、逐源抽屉 14 行、未知 key 空状态、快照 POST（190 个源）、资源库抽屉 sparkline 均通过；手机 `scrollWidth - innerWidth = 0`。截图：`%TEMP%\p1-trends-desktop.png`、`p1-trends-mobile.png`、`p1-trends-source-drawer.png`、`p1-library-detail-trend.png`。
- 静态：`git diff --check` 0；Python 编译通过；`node --check`（trends/library/sparkline）通过。
- 独立审查：见 `docs/源测试体系.md` §48 与下节（审查结论回填）。

## 回滚

- 仅新增 `data/health_history.json` 与 API/页面；回退 `admin/health_history.py`、路由与页面即可，既有 `health.json` 与发布链路零影响。
- 首次使用仅 1 天快照时显示说明，不补造历史；未来若让健康分参与发布决策需另开阶段（>=7 天趋势 + 样本量门槛）。

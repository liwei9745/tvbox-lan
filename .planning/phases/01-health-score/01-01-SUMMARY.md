# Phase 1 Plan 01 Summary: Health Score 2.0

**Status:** complete
**Completed:** 2026-12-29
**Requirements:** HLT-01, HLT-02, HLT-03, HLT-04

## What Was Built

- 新增 `admin/health_score.py`：纯函数评分（webtv 风格 search=1/detail=2/play=5、+4 平滑、命中数奖励、搜索/详情延迟扣分、最近播放 ±18、状态阈值、旧 ok/fail → play 回退）。
- `admin/admin.py`：
  - `health_update` 保留旧 top-level 语义并写 play 维度，旧数据自动回填；新增 `health_record_many` / `health_record` 写 search/detail/play 维度；`HEALTH_LOCK` + 原子写。
  - `cms_probe` 新增 `search_ms`、`detail_checked`、`detail_ok`、`detail_ms`、`detail_transient`；搜索门禁支持注入 fetcher。
  - `start_cms_scan` 与同步 `cms_scan` 均记录 search/detail（同步路径同时补 play 记录与证据字段，修复 GSD mapper 指出的漏接）。
  - L5 `api_player_clients test` 写入 play 维度。
  - `health_summary` / `/api/health` / `/api/library` 暴露 `healthScore`、`healthStatus`、`healthBreakdown`；`/api/library?sort=health` 按分排序，unknown 置后。
- `admin/assets/pages/library.js`：新增「按健康分」排序、卡片健康分标签、详情抽屉公式分解；修复辅助函数作用域，避免抽屉 ReferenceError。
- `docs/源测试体系.md` 新增第 42 节。

## Verification

- `tests/test_health_score.py`（9 项）：公式、阈值、旧数据回退、边界值。
- `tests/test_health_metrics.py`（11 项）：记录、异步/同步 CMS 扫描接线、L5 接线、`load_engine` 证据持久化、API 排序、UI 静态断言。
- 最终三阶段全量：**324 项通过**（基线 252；新增 72，其中 P0-1 20 项）；经 GSD 独立审查修复后复测通过。
- 浏览器实测（Playwright + 预览 18192，真实 190 源数据）：`/app#/library?sort=health` 下拉值 health、24 张卡片均显示健康分、详情抽屉显示公式分解、控制台 0 错误；`/api/library?sort=health` 返回健康分并降序，`/api/health/summary` 返回 good/warn/bad/unknown 聚合。

## Decisions / Deviations

- 健康分默认影子模式，不改变 `unified_status`、转正/降级、发布。
- 延迟/命中数只作用于已有样本的维度；L5 仅写维度不改变旧 `rate`。
- 无破坏性数据迁移。

## Self-Review / Risks

- 权重仍需生产数据校准；下一步观察 1–2 周再考虑自动排序/降级。
- `healthBreakdown` 增加 API 负载，后续可按需裁剪（当前 345 源规模可接受）。

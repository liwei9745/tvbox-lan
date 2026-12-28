# Phase 1 Context: P0-1 健康分 2.0

## Scope

把已有检测证据（CMS 搜索/详情、引擎媒体验证、TV 真机验证、L5 validation_evidence）汇总为一个可解释的加权健康分，并在资源库展示/排序；**不改变 unified status、转正/降级、发布逻辑**（影子模式）。

## Inputs

- 调研：webtv `SiteHealthStore` 的加权平滑公式（search=1, detail=2, play=5；+4 平滑；结果数 ≤20 ×1.2；搜索/详情延迟扣分；最近播放 ±18；90 天保留）；webtv 状态阈值。
- 现有代码：`admin/admin.py` 的 `health_update`、`health_summary`、`cms_probe`、`cms_scan`、`api_library`、`/api/health`；`admin/validation_evidence.py`；`admin/assets/pages/library.js`。
- 数据：`data/health.json` 旧结构 `{"items": {key: {ok, fail, last_ok, last_fail}}}`。

## Decisions

1. **公式移植**：采用 webtv 公式并保留其可解释性；时间戳用秒，延迟用毫秒；无数据返回 unknown。
2. **旧数据回退**：既有 `ok/fail` 计数全部视为 play 维度（现有调用点代表可用性/播放验证）；`last_ok/last_fail` 回填 play 的时间。新维度缺失按 0 处理。
3. **记录维度**：
   - search：`search_state == "ok"` 计成功；`polluting / unsearchable / list_only` 计失败；`unknown / unchecked` 不计；记录 `search_ms`（整个搜索门禁耗时）与 `search_items`。
   - detail：详情阶段拿到播放地址计成功；明确失败且非 transient 计失败；记录 `detail_ms`。
   - play：现有 `health_update` 与 L5 实播证据写入 play 维度；新增 play 记录同时更新 top-level（仅 `health_update` 旧路径保持该行为，L5 只写维度，避免改变旧 rate 语义）。
4. **API/UI**：`/api/health/summary` 每条加 `healthScore`、`healthStatus`、`healthBreakdown`；`/api/library` 行加同样字段，`sort=health` 按分数降序；library 下拉增加「按健康分」，行/抽屉展示分数。
5. **影子模式**：不修改 `unified_status`、不改变转正/发布条件。仅排序/展示/存储。
6. **测试**：评分公式单测（含旧数据、unknown、边界延迟/结果数/最近播放）、CMS 记录集成、L5 记录、API 排序与静态 UI 断言。

## Out of scope

- 自动降级/恢复/发布权重（需历史校准）。
- 90 天趋势存储与图表。
- webtv 的 90 天 prune（记录保留策略后续再加，本期不自动清理旧数据）。

## Risk

- 延迟惩罚可能对慢而可用的源不利；先影子模式，后续用数据校准权重。
- 旧数据映射为 play 可能导致初始分数偏向旧计数；可在后续版本补充历史维度回填。

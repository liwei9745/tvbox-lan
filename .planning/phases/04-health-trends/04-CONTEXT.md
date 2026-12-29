# Phase 4 Context: P1-1 健康趋势面板

## Scope

为 v0.4.0 的健康分补充逐日历史与可视化：每日快照、趋势 API、健康趋势页、资源库逐源 sparkline。**不改变**健康分公式/记录语义、unified status、转正/发布。

## Data

- 新文件 `data/health_history.json`：
  ```json
  {"version":1,"updated":1730000000,"days":{"YYYY-MM-DD":{"ts":...,"total":190,
    "items":{"key":{"s":51.3,"st":"good","so":1,"sf":0,"do":1,"df":0,"po":1,"pf":0,"ms":1}},
    "summary":{"counts":{"good":...,"warn":...,"bad":...,"unknown":...},"scored":...,"avg":...,"search_ok":...,"search_fail":...,"play_ok":...,"play_fail":...}}}}
  ```
- 只存 score/status/维度计数/samples；**不存 URL、名称、cookie、错误文本**。
- 站点集合取当前 `sites.json`；已删除 key 自动剔除；无 health 数据 → unknown。
- 保留 90 天（日期字符串比较）；按日期 upsert；损坏/缺失文件当作空历史，不抛错。
- 同日多次快照覆盖当天（保留最新状态）。

## Triggers

- CMS 异步/同步扫描、引擎扫描完成时调用 `health_history_snapshot()`（best-effort，不影响扫描结果）。
- `GET /api/health/trend` 读取前确保今日快照存在（如果今天还没有则生成；已有则直接读，避免频繁写）。
- `POST /api/health/trend/snapshot` 强制刷新今日快照（UI 按钮/测试）。
- 快照写入用 `HEALTH_HISTORY_LOCK` + 原子写，独立于 `health.json`。

## API

- `GET /api/health/trend?days=30`（clamp 7–90）：
  - `{ok, days:[{date,total,scored,avg,counts,search_ok,search_fail,play_ok,play_fail,search_rate,play_rate}], meta:{first,last,days,updated}, movers:{up:[...],down:[...]}, sources:[{key,name,score,status,delta,first,last}]? }`
  - `movers`：窗口内首个与最后有效分数差，top 5 上升/下降（至少 2 个有效点）。
  - 名称从当前 `sites.json` 映射；缺失用 key。
- `GET /api/health/trend?key=<key>&days=30`：
  - `{ok, key, name, current:{score,status}, points:[{date,score,status,search_ok,...,samples}], days, meta}`
- 空数据/无历史：200 返回空数组，不报错。
- 错误参数回退默认值；不依赖外网。

## UI

- 新页面 `admin/assets/pages/trends.js`，路由 `#/trends`，侧栏「源治理 → 健康趋势」。
  - 范围 7/30/90；KPI（已评分/平均分/今日状态/较 7 天前变化）；SVG 平均分折线 + 状态堆叠条；涨跌榜；「生成今日快照」按钮；空状态与说明；响应式/TV 可读。
  - 纯原生 JS + SVG，不引入第三方图表库。
- 资源库详情抽屉增加「健康趋势（30 天）」sparkline + 变化；异步读取，失败/无历史显示提示。

## Tests

- `tests/test_health_history.py`：快照构建/upsert/90 天清理/损坏文件/聚合/涨跌榜/逐源/无数据。
- `tests/test_health_trend_api.py`：admin 读取/查询/snapshot POST/扫描接线/参数边界；可复用 `load_admin`。
- 前端静态断言 + 本地 Playwright 浏览器验证（趋势页/抽屉 sparkline/0 console error）。

## Risks

- 历史文件会随 90 天增长（约 2–4MB）；只保存紧凑字段，读写加锁。
- 新部署首日只有 1 个点：图表需优雅显示单点/空状态；UI 说明「数据从 v0.5.0 开始积累」。
- 快照在扫描线程内写入避免阻塞；异常吞掉但不影响扫描。

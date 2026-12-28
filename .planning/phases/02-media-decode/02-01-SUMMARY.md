# Phase 2 Plan 01 Summary: Media Decode & Evidence

**Status:** complete
**Completed:** 2026-12-29
**Requirements:** MED-01, MED-02, MED-03, MED-04

## What Was Built

- `tools/media-probe.py`：抽出 `extract_metrics` / `classify_error` / `probe` 纯函数；输出 fps、bit_rate、video_bit_rate、streams、elapsed_ms、error_code；错误码覆盖 ffprobe 缺失、超时、HTTP 401/403/404/4xx/5xx、invalid data、no streams、network、unknown。保留旧字段与 /probe 接口。
- `admin/admin.py`：
  - 新增 `_media_check_detail`，统一走 `_probe_media`（MEDIA_PROBE + headers），删除硬编码 `172.17.0.1:18098`；保留 Range → ffprobe → 代理顺序；`_media_check` 兼容包装。
  - `cms_probe` 使用 detail 版本并记录 `media_error`（如 HTTP_FORBIDDEN）。
  - `_probe_media` 失败返回 `PROBE_UNAVAILABLE`。
  - 深检新增 `_MEDIA_HARD_FAIL_CODES` / `_MEDIA_PROBE_ENV_CODES` / `_should_downgrade_probe`；保存 `probe_ok`、`probe_error_code` 与扩展 probe 字段；无效数据/无流/HTTP 4xx/5xx 才降级，超时/网络/探针不可用不降级；weak 保留具体失败原因。
- `docs/源测试体系.md` 新增第 43 节。

## Verification

- `tests/test_media_probe_service.py`（8 项，含 URL 脱敏）
- `tests/test_media_check.py`（6 项，含 text/html HEAD 不掩盖 probe 格式）
- `tests/test_deep_probe_rules.py`（6 项，含 HLS 深检集成与脱敏）
- 最终三阶段全量：**324 项通过**（P0-2 新增 20 项）；经 GSD 独立审查修复后复测通过。

## Decisions / Deviations

- 不依赖真实 ffprobe/外网做测试；全部使用 mock。
- 未做 2 秒吞吐采样（列后续）；首分片 ffprobe 留待后续。
- 深检错误文案由「拉不到媒体」改为保留具体 probe 错误（诊断性提升）。

## Self-Review / Risks

- `_probe_media` 对每个失败候选会多一次本地探针调用；保留原超时上限。
- `FFPROBE_NOT_FOUND` 不降级，避免未安装 ffprobe 的宿主误判源失效。

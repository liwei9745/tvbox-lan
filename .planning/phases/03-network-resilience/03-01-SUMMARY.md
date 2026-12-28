# Phase 3 Plan 01 Summary: Network Resilience

**Status:** complete
**Completed:** 2026-12-29
**Requirements:** NET-01, NET-02, NET-03, NET-04

## What Was Built

- `admin/admin.py`：
  - `_http_get_bytes` / `_fetch_json`：Accept-Encoding gzip + 透明解压；Content-Length 截断重读；408/429/5xx/超时/连接重置/IncompleteRead 等**默认 1 次重试（最多 2 次请求）**、0.35s 指数退避；Retry-After 封顶 2s；4xx 不重试；最终抛出底层异常；JSON 前剥离 BOM。
  - `cms_probe`：直连网络失败且代理失败、或空列表时走 DoH 复验；成功后 `via_doh=true`，搜索门禁/详情沿用 DoH；记录 `doh={ok, reason, ip, final, hops, error?}`；HTTP 4xx/5xx 不触发；DoH 失败保持原 net/transient 语义；`_cms_transient_exception` 识别 DohError。
  - 健康摘要与 `source_agent` 暴露 `viaDoh`、`mediaError` 证据。
- 新增 `admin/doh_pin.py`：DoH A 记录解析（doh.pub → Cloudflare）、pinned HTTP(S)Connection（保留 Host/SNI）、跨域重定向重新解析、gzip、字节/跳数上限、`TVBOX_DOH=0` 开关；`DohResolveError` / `DohFetchError`。
- `docs/源测试体系.md` 新增第 44 节。

## Verification

- `tests/test_fetch_resilience.py`（11 项，含 gzip 上限/deadline/Retry-After 封顶）
- `tests/test_doh_pin.py`（12 项，本地 HTTP mock + 注入 resolver + deadline/gzip 上限）
- `tests/test_cms_doh_fallback.py`（9 项，含 408/429/500/504 不走 DoH、截断走 DoH、类型分类）
- 最终三阶段全量：**324 项通过**（P0-3 新增 32 项）；经 GSD 独立审查修复后复测通过。

## Decisions / Deviations

- 默认重试从计划初稿的 2 次调整为 1 次（最多 2 次请求），控制批量检测延迟；`_fetch_json(retries=...) ` 可显式调高，文档/计划已同步。
- DoH 只做故障复验，不替代正常请求；应用默认启用，可通过环境变量关闭。
- 同步 `cms_scan` 结果补齐 `via_doh`/`doh`/`media_error` 等字段，保证两条扫描路径证据一致。

## Self-Review / Risks

- DoH 只解析 A 记录；Retry-After 仅支持秒数；DoH 解析请求仍受本机网络/代理影响。
- 极端慢源在故障路径上可能多耗几次超时；可在运行环境设置 `TVBOX_DOH=0`。
- 独立代码审查（GSD reviewer）结果在收尾记录中附注。

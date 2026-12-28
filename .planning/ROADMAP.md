# Roadmap: TVBox-LAN — 检测质量 P0

## Overview

在 v0.3.53 稳定基线上，按 P0-1 → P0-2 → P0-3 的顺序提升检测的可信度与可解释性：先把现有 evidence 汇总成可排序的健康分（影子模式），再补强媒体真解码与错误分类，最后加固网络层的抗误判与 DoH 复验。每个阶段独立可发布、可回滚，不改变现有发布与更新流程。

## Phases

- [x] **Phase 1: P0-1 健康分 2.0** — 加权健康评分、维度记录、API/UI 展示与按健康分排序（影子模式）
- [x] **Phase 2: P0-2 真解码与媒体证据** — MEDIA_PROBE 入口修正、ffprobe 指标与错误分类、深检使用分类结果
- [x] **Phase 3: P0-3 抗误判网络层** — gzip/截断/退避重试、DoH 钉 IP 复验、CMS 探测内聚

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

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2 → 3

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. P0-1 健康分 2.0 | 1/1 | Complete | 2026-12-29 |
| 2. P0-2 真解码与媒体证据 | 1/1 | Complete | 2026-12-29 |
| 3. P0-3 抗误判网络层 | 1/1 | Complete | 2026-12-29 |
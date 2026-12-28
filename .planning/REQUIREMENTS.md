# Requirements: TVBox-LAN

**Defined:** 2026-12-29
**Core Value:** 检测结论必须可信、可解释，并且不因一次网络抖动误判源的质量。

## v1 Requirements

### Health Score (P0-1)

- [x] **HLT-01**: 健康评分函数按搜索/详情/播放加权、平滑、延迟与结果数、最近播放方向计算分数与状态；无数据时为 unknown，支持旧数据回退。
- [x] **HLT-02**: 健康数据记录覆盖 CMS 搜索/详情/播放维度与 L5 真机实播；瞬时/未知错误不计失败；旧 ok/fail 数据映射为播放维度。
- [x] **HLT-03**: `/api/health/summary` 与 `/api/library` 暴露健康分/状态；资源库支持 `sort=health` 与「按健康分」选项并展示分数；不改变发布与 unified status（影子模式）。
- [x] **HLT-04**: 健康分公式、记录、旧数据兼容、排序 API/UI 均有测试；新增文档说明。

### Media Decode (P0-2)

- [x] **MED-01**: `_media_check` 使用 `MEDIA_PROBE` 而非硬编码地址；支持请求头与失败原因，不破坏 CMS 探测原有流程。
- [x] **MED-02**: `tools/media-probe.py` 输出更完整的流指标（video/audio/width/height/fps/bitrate/format/duration/elapsed）并对 ffprobe/HTTP/超时/无效数据做错误分类。
- [x] **MED-03**: `_deep_check_one` 将 ffprobe 结果与错误码纳入判定：HLS/直链在明确无效数据/无流/HTTP 4xx 时降级，超时/连接类不误降；保留 probe 证据。
- [x] **MED-04**: 媒体探针解析/分类、`_media_check` 入口、深检降级规则均有测试；新增文档说明。

### Network Resilience (P0-3)

- [x] **NET-01**: `_fetch_json` 支持 gzip 透明解压；检测 Content-Length 截断并重读；对 429/5xx/超时/连接重置做有限次退避重试，遵守 Retry-After（封顶），4xx 不重试。
- [x] **NET-02**: 新增 DoH 钉 IP 的 HTTP(S) 获取能力：解析 A 记录、保留 SNI/Host、跟随重定向、手动跨域重新解析；只在网络类失败或空列表时启用。
- [x] **NET-03**: `cms_probe` 在直接/代理失败或空列表时走 DoH 复验；成功后同一探测的搜索/详情沿用 DoH 通道，并在结果中留下 `via_doh` 证据；失败保持原有 `net`/`transient` 语义。
- [x] **NET-04**: gzip/截断/429/5xx/404、DoH 解析/钉 IP/重定向与 CMS 集成均有本地 mock 测试；新增文档说明。

## v2 Requirements

- 无头 Chromium 分享页嗅探与 browser 播放事件
- 90 天逐源健康趋势与对比图
- 直播源多维测速排序、循环广告识别、冻结/解冻回归
- 基于历史数据的自动降级/恢复与阈值校准
- 2423 AES / JPEG+`**` / JSONC 等订阅容器兼容

## Out of Scope

| Feature | Reason |
|---------|--------|
| 自动按健康分发布/转正 | 权重未校准，先影子模式收集数据 |
| ML 预测源寿命 | 无稳定标签；规则/证据更可解释 |
| 新增第三方 Python 依赖 | 保持零依赖可部署，标准库可实现 |
| 修改发布/更新流程 | 本次只做检测质量，不触碰 v0.3.53 更新链路 |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| HLT-01..04 | Phase 1 | Complete |
| MED-01..04 | Phase 2 | Complete |
| NET-01..04 | Phase 3 | Complete |

**Coverage:**
- v1 requirements: 12 total
- Mapped to phases: 12
- Unmapped: 0

---
*Requirements defined: 2026-12-29*
*Last updated: 2026-12-29 after P0-1..P0-3 verification (312 tests).*
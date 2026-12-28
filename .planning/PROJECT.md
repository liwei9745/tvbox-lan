# TVBox-LAN

## What This Is

TVBox-LAN 把 TVBox / FongMi 等点播与直播源做成一个可在局域网部署的服务端：集中管理源库、执行分层可用性检测、生成多种空壳配置，并提供网页试播、桌面/移动客户端与 Android 真机实测能力。目标用户是自建影视聚合的家庭/小团队运维者，核心诉求是「发出去的源在真实客户端里能播」。

## Core Value

**检测结论必须可信、可解释，并且不因一次网络抖动误判源的质量。** 搜索、详情、播放和真实客户端证据要能汇总成一个稳定、可追溯的分数，指导排序、排障与发布，而不是简单的成功/失败计数。

## Requirements

### Validated

- ✓ L0–L5 分层检测、CMS 直连探测与搜索污染门禁 — v0.3.x，已有生产数据
- ✓ Globalping 外部多节点拨测、libretv 基线、Conflux 扩展运行时 — v0.3.x
- ✓ L5 真机/本机 FongMi 实播证据（`validation_evidence.json`）— v0.3.x
- ✓ 单机/多端部署、Android 应用内更新闭环 — v0.3.53 已在 HK1 真机验证

### Active

- [ ] **HLT**: 健康分 2.0 — 加权、平滑、可解释的健康评分，接入 CMS/引擎/真机证据，支持按健康分排序（影子模式，不改发布决策）
- [ ] **MED**: 真解码与媒体证据 — 修正媒体探针入口，ffprobe 指标与错误分类，深检对 HLS/直链的解码判定
- [ ] **NET**: 抗误判网络层 — JSON 获取的 gzip/截断/退避重试，本机 DoH 钉 IP 复验与证据

### Out of Scope

- 自动根据健康分调整发布/转正策略 — 本期只做影子模式与排序，自动决策需先积累校准数据
- 机器学习/预测模型 — 当前没有稳定标签与足够历史，规则评分更可解释
- 重写检测体系或引入外部服务依赖 — 保持 Python 标准库为主，新增能力可降级
- 无头 Chromium 分享页嗅探 — 列为下一阶段候选，不在本次 P0 范围
- 重做移动端/桌面端 UI — 仅增加资源库健康分排序与展示

## Context

- 最新正式版：v0.3.53（15 个平台资产，HK1 真机应用内升级验证通过）。
- 生产环境：飞牛 OS 单容器，约 345 个源、104 个已发布；HK1 上约 189 个源。
- 现有检测：`admin/admin.py` 的 `cms_probe`（list → 搜索门禁 → detail → 媒体探测）、`_deep_check_one`（L1–L3 深度复核）、`_media_check`（Range/ffprobe/proxy）、`health_update`（简单 ok/fail 计数）、`admin/source_agent.py`（规则诊断）、`admin/validation_evidence.py`（L5 实播证据）、Globalping（外部节点）。
- 依据 2026-12-29 的调研：webtv 的 `SiteHealthStore` 加权健康分、juhe-subhub 的 DoH 钉 IP 与 last-good-wins、freearhey/channel-sentinel 的 ffprobe 错误分类、maccms 的搜索门禁与历史快照。详见 `docs/源测试体系.md` 新一轮设计记录。
- 主要代码为 Python 3 标准库单文件 `admin/admin.py`（12k+ 行），测试在 `tests/`，当前 252 项单测通过。

## Constraints

- **Runtime**: 服务端以 Python 标准库为主；媒体探测依赖宿主 `ffprobe`（`tools/media-probe.py`），缺失时必须优雅降级，不得让检测崩溃。
- **Compatibility**: 生产 `data/health.json` 可能还是旧结构（只有 ok/fail）；新代码必须读取旧数据并回退，不得要求手工迁移。
- **No silent behavior change**: 健康分 2.0 初期只展示、排序与采集，不改变 unified status、转正/降级/发布逻辑。
- **Network safety**: DoH 直连只在直接/代理失败且属于网络类故障时尝试；不绕过现有安全边界；超时与重试有上限。
- **Test**: 所有新逻辑必须有单元测试或使用本地 mock 服务的集成测试；不能依赖真实外网；保留现有 252 项测试通过。
- **Performance**: 批量检测不得因重试/DoH 翻倍超时；重试只针对瞬时错误，最多 2 次，退避有上限。
- **Branch**: 在 `feat/detection-p0` 上开发，按阶段提交，最终由人工/PR 审核后合并。

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| 健康分采用 webtv 的加权/平滑公式（search=1, detail=2, play=5） | 开源实践验证，可解释、可在线累积，适合我们现有 `health.json` | — Pending |
| 旧 `ok/fail` 计数映射为 play 维度，新维度增量记录 | 保证旧生产数据平滑升级，不丢历史 | — Pending |
| 健康分先影子模式，不接发布/转正 | 权重需用我们自己的数据校准，避免误伤 | — Pending |
| 媒体探测统一走 `MEDIA_PROBE`，ffprobe 错误分类后再决定降级 | 当前 `_media_check` 硬编码 `172.17.0.1:18098`，非 Docker 部署会失效 | — Pending |
| DoH 只作为网络类失败的同机复验通道，并记录 `via_doh` | 与 Globalping 外部视角互补，不替代正常路径 | — Pending |

---
*Last updated: 2026-12-29 after GSD onboarding and P0 planning.*

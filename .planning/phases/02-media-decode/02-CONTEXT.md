# Phase 2 Context: P0-2 真解码与媒体证据

## Scope

让媒体探测（`_media_check`、`_probe_media`、`tools/media-probe.py`）与深检（`_deep_check_one`）的 ffprobe 证据一致、可解释，并在明确失败时降级；不引入新运行时依赖。

## Facts (verified in code)

- `_media_check` 的 ffprobe 阶段写死 `http://172.17.0.1:18098/probe`，而 `_probe_media` 使用 `MEDIA_PROBE` 环境变量；单容器/非 Docker 下前者可能不可用。
- `_deep_check_one` 已对 best URL 调用 `_probe_media`，但只在非 HLS 或错误文本含 codec/invalid data 时降级；缺少结构化错误码与完整指标；probe 字段只保存 video/audio/height/format/error。
- `tools/media-probe.py` 用 ffprobe 读取 codec/width/height/format/duration，错误截取 stderr 尾部 300 字符；没有 fps/bitrate/错误码/耗时。
- HLS 已校验 `#EXTM3U`、CODECS、首个分片有字节；ffprobe 是对 best URL 的直接验证。

## Decisions

1. `_media_check` 统一走 `MEDIA_PROBE` + headers；保留先后顺序（Range → ffprobe → proxy），返回 (ok, ct) 兼容旧调用，并新增 detail 版本返回错误码/证据。
2. media-probe 服务拆分纯函数 `extract_metrics(stdout)` 与 `classify_error(stderr, returncode, exc)`，输出 `ok/video/audio/width/height/fps/bitrate/format/duration/error/error_code/elapsed_ms`。错误码：`OK, FFPROBE_NOT_FOUND, FFMPEG_TIMEOUT, HTTP_FORBIDDEN, HTTP_NOT_FOUND, HTTP_UNAUTHORIZED, HTTP_4XX, HTTP_5XX, NETWORK, FFMPEG_INVALID_DATA, NO_STREAMS, FFMPEG_UNDEFINED`。
3. 深检使用错误码决定降级：`FFMPEG_INVALID_DATA`、`NO_STREAMS`、`HTTP_4XX`、`HTTP_5XX` 且非空错误 → 对 HLS/直链都降级；`FFMPEG_TIMEOUT/NETWORK/FFPROBE_NOT_FOUND` 不降（可能是本机探测环境问题）。保留 `probe_* ` 字段。
4. ffprobe 缺失/超时必须优雅降级，不让检测异常；cms_probe 的 media_ok 仍以 Range/ffprobe/proxy 的综合结果为准，不因探针服务不可用而误判死。
5. 测试不依赖真实 ffprobe；用 importlib 加载 media-probe 纯函数并 mock subprocess，用 mock HTTP/media-probe 服务测试 `_media_check`。

## Out of scope

- 真实吞吐测量（2 秒采样/ffmpeg 解码；列为后续增强）。
- 无头 Chromium 嗅探。
- 修改 HLS 解析/选线策略。

# Phase 5 Context: P1-2 浏览器播放嗅探

## Current capability (verified)

- `player/player.py` 已有基于 HTTP GET + 正则的 `extract_media/sniff_play_url` 与 `/parse`；只能看静态 HTML/iframe，无法执行 JS。
- 解析桥（18092）是外部 systemd 服务，内部调用 `player /parse`；不是无头浏览器。
- 生产 Docker 镜像（server/Dockerfile）**不含 Playwright/Chromium**；本地测试环境有 Playwright + Chrome。
- `_parsecheck_one`：home→detail→play→解析桥，解析桥没有媒体时标记 weak。

## Design: optional browser-probe sidecar

- 新增 `tools/browser-probe.py`（Playwright sync API，可选依赖 `playwright` + Chromium）。默认监听 127.0.0.1:18093（可配 `BROWSER_PROBE_HOST/PORT`）；token 可选 `BROWSER_PROBE_TOKEN`。
- admin `BROWSER_PROBE` 默认 `http://172.17.0.1:18093`（与 media-probe/parse bridge 同模式）；通过 `/health` 检测可用性，不可用时全部优雅跳过。
- service API:
  - `GET /health` → `{ok, service:"tvbox-browser-probe", playwright:bool, browser:"chromium", version, active, max_concurrent}`
  - `GET|POST /sniff`（GET: query `url`, `timeout`?,`wait`?；POST: JSON 同字段）→
    ```json
    {"ok":true,"url":"final page URL","title":"...","media":[{"url":"full media url",
      "redacted":"https://host/…","kind":"hls|file","status":200,
      "content_type":"...","source":"request|response"}],
     "best":{"url":"...","redacted":"...","kind":"..."},
     "video":{"found":true,"current_time":1.2,"ready_state":3,"paused":false,"duration":0,"error":""},
     "requests":123,"elapsed_ms":2345,
     "error_code":"OK|NO_MEDIA|NAVIGATION_TIMEOUT|INVALID_URL|URL_BLOCKED|BROWSER_ERROR|BROWSER_UNAVAILABLE",
     "error":""}
    ```
  - URL 只允许 http/https；默认阻止 localhost/私网/链路本地/metadata IP（`BROWSER_PROBE_ALLOW_PRIVATE=1` 可放开，测试时使用）；不携带 cookie；不持久化凭据。
  - 自动点击常见播放按钮（.play-btn/.vjs-big-play-button/.plyr__control--overlaid 等）并可对 `video.play()` 尝试；拦截 request/response URL 匹配 `.m3u8|.mp4|.flv|.mpd`（忽略 .ts 片段），DOM 兜底；等待 video 事件/currentTime>0；总超时默认 20s，等待默认 8s；并发默认 2（信号量）。
  - 错误码稳定、脱敏；响应不返回 HTML/cookie/headers。
- admin:
  - `BROWSER_PROBE` env；`browser_probe_status()` 查询 /health（短超时）；`_browser_sniff(url, ...)` 调用；失败返回 `{ok:false,error_code:"PROBE_UNAVAILABLE"}`。
  - `GET /api/browser/status`；`POST /api/browser/sniff {url}`（只允许 http/https；返回脱敏结果；不持久化全 URL）。
  - `_parsecheck_one`：解析桥无媒体且 probe 可用时，调用 `_browser_sniff(play_url)`；若找到媒体，`status="browser"`、`browser={ok,media:[redacted],best_redacted,error_code,elapsed_ms,video}`；`media` 存脱敏 URL（不存完整 token）；原 weak 语义在浏览器失败时保留。
  - 不自动转正/发布；不改 deep 批量策略（避免为全部源增加浏览器耗时）。
- UI `admin/assets/pages/browser.js`，路由 `#/browser`，侧栏「浏览器嗅探」：
  - 服务状态卡（可用/不可用 + 安装提示）。
  - 手动 URL 嗅探表单 + 结果（候选媒体 host/path、video 状态、错误码/耗时）。
  - 「解析候选源扫描」：POST /api/parsecheck（空 keys 用默认候选）并轮询 GET /api/parsecheck；表格显示源、status（含 browser）、媒体/错误；提示 browser 结果来自浏览器。
  - 移动/TV 可读；不可用时禁用按钮并说明。

## Tests

- `tests/test_browser_probe_service.py`：本地 HTTP 测试页（JS 注入 video/m3u8 请求，模拟点击）；用真实 Playwright/Chromium（缺失时 skip）；验证 /health、/sniff 媒体发现、video 状态、NO_MEDIA、URL 限制（127.0.0.1 需 allow_private 或测试参数）、超时/并发边界。服务函数应可单测。
- `tests/test_browser_admin.py`：mock doh? no；mock `urlopen` / probe service；测试 status/sniff/permission/error、`_parsecheck_one` 回退、不存全 URL、parsecheck 状态。
- UI 静态断言 + 本地 Playwright（mock 或真实 sidecar）验证浏览器页/解析检查结果。
- 更新 docs、README、部署说明（sidecar 安装：`pip install -r tools/requirements-browser.txt && playwright install chromium`；或 Docker 命令），不修改生产镜像依赖。

## Risks

- 浏览器嗅探耗时/资源高：仅手动或 parsecheck 候选回退，不进入全量扫描；超时/并发限制。
- 反爬/登录/验证码页面可能无媒体：返回 NO_MEDIA 并保留错误；不误判源死。
- sidecar 暴露提供任意 URL 访问：默认仅 127.0.0.1、可选 token、URL 安全限制；文档说明风险。
- 本地测试使用 127.0.0.1 需开启 allow-private 或注入 resolver；测试环境隔离。

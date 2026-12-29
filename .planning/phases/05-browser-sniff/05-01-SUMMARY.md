---
phase: 05-browser-sniff
plan: 01
status: complete
completed: 2026-12-29
requirements: [BRW-01, BRW-02, BRW-03, BRW-04]
---

# Phase 5 Summary: P1-2 浏览器播放嗅探

## 交付内容

- `tools/browser-probe.py`（新，v0.1.0）：可选 Playwright/Chromium sidecar；`GET /health`、`GET|POST /sniff`；自动点击播放、捕获 m3u8/mp4/flv/mpd 请求与 video 状态、DOM 兜底；URL 安全（http/https、私网/回环/链路本地/metadata 拦截、Clash fake-IP 放行）、token（`X-Browser-Probe-Token`/`?token=`）、并发信号量（默认 2，满则 BUSY）、超时/等待夹取、稳定错误码、错误 URL 清洗、脱敏字段。
- `tools/requirements-browser.txt`（`playwright>=1.40`）、`tools/browser-probe.service`（systemd 示例，token 建议 EnvironmentFile）。主镜像 `server/Dockerfile` 未改。
- `admin/admin.py`：`BROWSER_PROBE`（默认 `http://172.17.0.1:18093`）、`BROWSER_PROBE_TOKEN`、`browser_probe_status()`、`_browser_sniff()`、`_parsecheck_browser_fallback()`、GET `/api/browser/status`、POST `/api/browser/sniff`；`_parsecheck_one` 仅 weak + probe 可用时回退，成功 → `status="browser"` + 脱敏 `browser` 证据；失败保留原 weak 与解析桥错误。
- `admin/assets/pages/browser.js` + `app.html` 路由/侧栏「浏览器嗅探」/TITLES：服务状态与安装提示、手动 URL 嗅探（结果表/video/错误码/耗时）、解析候选源扫描（默认/自填 key、轮询、browser 证据）；不可用时禁用嗅探并提示。
- 测试：`tests/test_browser_probe_service.py`（19；纯函数 + 真实浏览器，含 SSRF 路由拦截/BUSY/日志脱敏回归，缺浏览器自动 skip）、`tests/test_browser_admin.py`（15；真实本地 mock sidecar，含路径 token/非 http 回退回归）。
- 文档：`docs/源测试体系.md` §47、README、`部署说明.md` §37.2（安装/systemd/Docker/主服务配置/安全/排障/回滚）。

## 关键决策与实现要点

- **可选、可降级**：不配置/不启动 sidecar 时，手动嗅探返回 `PROBE_UNAVAILABLE`、parsecheck 跳过回退并保留旧 weak 语义；不进入全量扫描，不自动转正/发布。
- **开箱即用（后续增强）**：Docker 全合一镜像内置 Playwright + headless shell（`--only-shell`），entrypoint 自动拉起并生成容器内 token；admin 另有 `BROWSER_PROBE_AUTOSTART=1` 兜底（仅回环、30s 限频、幂等、<1024 端口不启动、外部地址不拉起），本地/桌面部署在 tools/ 与 playwright 齐备时也能零配置可用。
- **浏览器回退顺序/渠道**：优先 bundled Chromium；缺失时回退系统 `chrome`/`msedge`（`--channel`/`BROWSER_PROBE_CHANNEL` 可指定）；`/health` 的依赖/浏览器检查缓存 60s。
- **URL 安全与 fake-IP**：严格拦截私网/回环/链路本地/metadata（metadata 在 `ALLOW_PRIVATE=1` 下仍拦截）；Clash/mihomo 会把公网域名解析到 `198.18.0.0/15`，默认放行该基准网段（`BROWSER_PROBE_BLOCK_BENCHMARK=1` 可关），否则 fake-IP 环境全部公网目标被误拦。
- **脱敏分层**：sidecar 按契约返回 `url`（完整）与 `redacted`（scheme+host+path）；admin 只保存/返回脱敏值（media/best/page/error/title 均再处理），不存 Cookie/请求头/HTML/完整 media query token。parsecheck 既有 `play_url`/`parse` 字段保持旧行为。
- **错误码**：业务失败统一 HTTP 200 + `error_code`（便于 admin 取得稳定码）；仅鉴权失败 401、body 非法 400、未知路径 404。
- **测试素材**：测试内嵌 1.7KB WebM（base64），本地测试页点击 `.play-btn` 触发 m3u8 请求与真实 video 播放（验证 readyState 4 / currentTime>0），不依赖 ffmpeg。

## 验证

- sidecar：`python -B -m unittest discover -s tests -p "test_browser_probe_service.py"` → 19 项通过（含 HTTP token/GET/POST/400/404、超时、NO_MEDIA、DOM 兜底、私网拦截、fake-IP）。
- admin：`test_browser_admin.py` → 15 项通过（状态/嗅探脱敏/非法 URL/回退/保留 weak/不转正/路由/文档/主镜像无 Chromium）。
- 全量：**375 项通过**（基线 324 + P1 51；修复既有测试与快照写入的 Windows 清理竞态后连续通过；独立审查 2 阻塞 + 5 警告修复后复测通过，见 docs §48）。
- 真实联调（18194 预览 + 本地 sidecar 18093 + 本地测试页 18199）：状态「可用」；手动嗅探发现 2 个媒体（hls/mp4）、`video readyState=4 currentTime>0.01 paused=false`、页面内容无 `SECRET`；解析结果表显示 browser/weak 证据；非法 key 提示无候选；不可用（停 sidecar）时状态「未连接」、按钮禁用、`/api/browser/sniff` 返回 `PROBE_UNAVAILABLE`；桌面/375px 手机 0 console error、手机无横向溢出。截图：`%TEMP%\p1-browser-page.png`、`p1-browser-sniff-result.png`、`p1-browser-unavailable.png`、`p1-browser-mobile.png`。
- 静态：`git diff --check` 0；Python 编译通过；`node --check`（browser.js）通过。
- 独立审查：见 `docs/源测试体系.md` §48（结论回填）。

## 偏差与过程记录

- `browser-probe` 子代理长时间未落盘可验收文件，主线程接管 sidecar 实现、测试与文档；子代理提供的环境结论（bundled Chromium 缺失、Clash fake-IP、线程可用性、WebM 素材思路）已吸收。
- 期间修复：sidecar `--print-health` 未传 `sys.argv` 导致误启动服务；Clash fake-IP 误拦公网；页面 `finished` 时间戳格式导致「Invalid Date」；扫描收尾与既有测试的临时目录清理竞态。

## 已知限制

- 无头浏览器无法解决登录/验证码/反爬；NO_MEDIA 不判源失效。
- DNS 解析校验与浏览器实际连接之间仍有重绑定窗口；仅建议回环/内网 + token 使用，公网部署需出口防火墙。
- 页面同步阻塞 JS 可能令 `page.evaluate` 超过 wait 预算（goto/launch/总截止仍生效）。
- 依赖调用方（admin）脱敏；sidecar 响应中 `media[].url` 为完整 URL（契约保留），不要暴露 sidecar 到不可信网络。
- 浏览器启动/健康检查有 1–3s 开销；仅按需触发。

## 回滚

- 不配置 `BROWSER_PROBE` 或停 sidecar 即可禁用；主服务/解析桥/旧 parsecheck 结果不受影响，主镜像无变化；卸载 playwright 不影响其他功能。

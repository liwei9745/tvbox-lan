# TVBox-LAN JS 运行时开发计划与策略

> 对齐版本：**v0.3.47**（2026-12-26）　下一目标：**v0.3.48**
>
> 本文件已替换旧版《第三阶段：JS 运行时可行性与离线验收》。旧版写于 Android 未内嵌 Node 之前；其中「Android 不提供 Node 执行器 / 仅桌面离线自检」的描述已经过时。

## 1. 目标与原则

- Android 手机 / TV 在 **没有 Docker、没有远程电脑** 时也能做普通 JS 预检与 Conflux 扩展检测。
- 节点执行能力用真实 `/health` 证明；没有真机验证的 ABI / 系统版本不得写成「已验证」。
- `node:vm`、超时、worker_threads **都不是安全沙箱**；只允许导入可信 JS 源，不把 JS executor 暴露公网。
- 默认使用完整 nodejs-mobile（full）。lite 仅作为手动可选实验，因为 lite 没有 `Intl`。
- 失败要显式暴露并尽量自动降级（例如远程执行器失败回退内置 Node），不能静默失败。

## 2. 当前基线（v0.3.47，2026-12-26）

### 2.1 Android 内嵌 Node

- nodejs-mobile **Node 24.24.0**；`NodeBridge.kt` 用 `node::Start` 在 `:server` 进程启动 `tools/jsdev/worker.mjs`，监听 `127.0.0.1:18097`。
- `worker_threads` 隔离执行：普通 JS 检测在 Worker 中跑 `runOne`；Conflux 在独立 Worker 中跑 `conflux-run.mjs`。
- `workerData` / `parentPort` 回传结果；启动后 `process.chdir(HOME)` 解决 Android 上相对路径 EROFS 问题。
- 同步 HTTP 用 SharedArrayBuffer + Atomics.wait（Android 没有 curl.exe）；`syncFetch` 支持 HTTP 代理 + HTTPS CONNECT 隧道 + 重定向。
- 代理覆盖 `req/http`、JS 源码下载、ESM 拉取和 Conflux `ctx.http`；沿用设置里的 `net.proxy_url`。
- NodeBridge 把状态写到 `tvbox-data/node_executor.json`：`starting / running / exited / failed` + exit code/错误信息。
- 设置页「重启 App 重载内置 Node」通过 `TVBoxHost.restartApp()`：先杀掉 `:server` 进程（Node 所在），再杀主进程；AlarmManager 重新打开 MainActivity → 新 `:server` → 新 Node（v0.3.45 修复）。

### 2.2 资源保护

- JS 任务并发：`JSDEV_MAX_CONCURRENT` 默认 **2**（1–8），排队等待，`/health` 报告 `active/queued/limit`。
- 每个 worker 的 V8 old space 上限：`JSDEV_WORKER_MAX_OLD_MB` 默认 **256MB**。
- 单任务超时由既有 `/test`（120s）/`/scan`（90s 每源）/`/conflux`（150s）控制。

### 2.3 状态、指标与诊断

- `/api/runtime → capabilities.jsEngine`：`mode / online / state / version / error / active / queued / limit / uptimeSec / startedAt / rssMb / heapUsedMb / jobs`。
- `jobs` 统计：`total / succeeded / failed / lastMs / lastAt / lastError`。
- v0.3.47 设置页显示「内存 xx MB」，新增「复制 JS 诊断」按钮，可一键复制含 jsEngine 指标的 JSON。
- `node_executor.json` 失败原因、Fallback 提示、远程 unreachable 状态都在界面上可见。

### 2.4 构建与发布

- Android build：AGP ABI splits（arm64-v8a / armeabi-v7a / x86_64）+ `universalApk=true`；每次构建 **8 个 APK**（mobile + TV × 3 ABI + universal）。
- v0.3.46 尺寸（full nodejs-mobile）：armeabi-v7a **51.79 MiB**、arm64-v8a **53.23 MiB**、x86_64 **54.51 MiB**、universal **104.06 MiB**。
- 两个 workflow 的 Verify：每个 split 只允许本 ABI 的 libnode/libpython；universal 必须三 ABI 全含。
- `nodejs-mobile-lite` 试验：split 约 **46.05 / 47.45 / 48.64 MiB**，universal **86.68 MiB**；代价是 **没有 Intl**（`typeof Intl === undefined`）。所以正式 Release 永远默认 full；`android.yml` 支持手动 `workflow_dispatch` 输入 `node_runtime=lite`。
- CI：`.github/workflows/tests.yml` 在 push / PR / workflow_dispatch 自动运行 189 个 Python 单测（Python 3.11 + player/requirements.txt）和全部 `tools/jsdev/**/*.mjs` 的 `node --check`。
- Release：`tests.yml` 通过后 bump main → 推 tag `vX.Y.Z` → GitHub Actions Unified Release → 15 个资产（8 Android + 7 其他平台），检查 latest / `isPrerelease=false` → 补 release notes。
- v0.3.47 是当前 latest 正式版，15 assets。

### 2.5 已验证矩阵

| 项目 | 结果 |
|---|---|
| HK1 / Android 11 / **armeabi-v7a** | v0.3.47 已实测：Node v24.24.0 ready、JS 预检通过、设置页/诊断复制正常、restartApp 真机成功 |
| 用户手机 / arm64-v8a | 已实测 JS 预检通过 |
| x86_64 split | 未真机 / 模拟器确认 |
| Android 7–15 / HyperOS | 仅 Android 11 真机覆盖，其他未验证 |
| 长时间 / 大源 / 多源并发 | 未系统压测 |
| ABI 拆分包 install | armeabi-v7a split 真机成功；arm64-v8a 手机用户验证通过 |

## 3. 本轮 P2-1：远程执行器失败自动回退（v0.3.48）

### 问题

设置里填了远程 JS 地址后，如果远程不可达，`node_ready()` / `/api/js/*` 会直接不可用，即使内置 Node 是好的。

### 设计

- 新增 `admin.js_dev_active(force=False)`：带约 2 秒缓存，返回 `base/token/healthy/health/configured_remote/using_remote/fallback/fallback_error`。
- 远程配置存在时先探测 `remote/health`（1.2s timeout）。远程失败就用 `JS_DEV` 的 `/health` 再探测；本地健康则回退。
- `detection_capabilities`、`node_ready`、`js_dev_call` 统一用 `js_dev_active()`；`js_dev_call` 若远程中途失败还会 force 重新解析并重试本地一次。
- `jsEngine` 回退时：`mode=embedded/local`、`online=true`、`state=ready`、`fallback=true`、`fallbackFrom=remote`、`error` 提示「远程 JS 执行器未连通，已回退内置/本机 Node」。
- 设置页保存测试与 UI 状态要明确显示回退，不能误报「已连接」。

### 验收标准

1. 远程 down + 本地 up：`nodeRunner=true`、`jsEngine.fallback=true`、`jsEngine.fallbackFrom=remote`；JS `/test` 成功。
2. `js_dev_call` 的请求 URL 指向本地 JS_DEV base。
3. 远程 up：仍用远程，`mode=remote`，`fallback=false`。
4. 远程 down + 本地也 down：`online=false`、`state=unreachable`、错误可见。
5. 设置保存后 UI 显示「远程未连通，已自动回退内置/本机 Node」。
6. 更新 test_remote_jsdev（含新 fallback 用例）；全量 189 tests 通过。

## 4. 后续 P2 backlog（按优先级）

1. **P2-2 排队超时 + 任务取消**：开发分支已实现有界 FIFO 队列（默认 8 个等待位、最长 60 秒，由 `JSDEV_QUEUE_LIMIT` / `JSDEV_QUEUE_TIMEOUT_MS` 调整）；满队或等待超时返回 HTTP 503。单源调用可向 `/api/js/test` 提交 `jobId`，并通过 `/api/js/cancel` 取消排队或执行中的同一任务。检测中心的单源 JS 检测通过 `/api/js/scan` 传递 `jobId`，同一行显示等待结果的总耗时，并允许取消；取消不写检测结果。旧执行器继续支持原预检，不显示取消按钮。未发布。HK1（Android 11 / armeabi-v7a）已用验收分支 APK 实测排队取消、运行中取消、重新检测及空闲恢复，未更改源库或设置；离线浏览器已验证触屏、键盘，以及启用 `tv-nav` 后模拟遥控器方向键移动焦点、确认取消与重试。HK1 WebView 实体遥控器入口仍待实测。
2. **P2-3 诊断 v2（开发分支已实现，未发布）**：执行器只在内存保留最近 20 条任务结算摘要，重启清空。记录任务类型、结果类别、结束时间、排队与执行耗时；满队、等待超时和排队取消没有执行耗时。设置页「复制 JS 诊断」请求 `/api/js/diagnostics` 取最新 JSON，包含应用版本、运行环境、Android 运行时 ABI、Node 版本和可用指标；旧执行器不返回历史时仍可导出。导出不包含 URL、源码、任务编号、路径、令牌或原始错误文本。验收构建 `51951664135` 在 HK1 实测通过诊断接口、成功/失败历史和脱敏；桌面 Chrome 验证复制的 JSON 与 HK1 返回一致。Android WebView 剪贴板和实体遥控器仍待现场确认。
3. **P2-4 能效 / 内存**：先测 `dumpsys meminfo` PSS 和启动耗时；评估首次 JS 预检才启动 Node / 低内存设备降低并发上限。当前 rssMb 是 Node 所在 `:server` 进程的 RSS（含 Python 与共享库），不要当纯 Node 堆。HK1 诊断验收构建在冒烟后单次采样：`:server` PSS 91,751 KiB、RSS 181,192 KiB；仅作基线，不代表 Node 单独占用或优化收益。
4. **P2-5 工程可靠性**：把 worker 并发/队列/代理/health 集成测试加入 CI；Windows desktop smoke 安装器出现过一次 `0xC0000005`，可加安装器重试；发布资产完整性检查可自动。
5. **P2-6 设备矩阵**：x86_64 模拟器、Android 7/8/10/12/13/15、HyperOS 冒烟（安装 → JS 预检 → Conflux → 重启 Node）。
6. **P2-7 文档清理**：持续同步本文件、README、release notes；旧版本 notes 的错误 ABI 声明以最新更正为准。

## 5. 发布与验证策略

- 小步提交到 `feat/true-device-batch` / main；每次改完先跑 `python -B -m unittest discover -s tests -p "test*.py"`，并检查 `node --check tools/jsdev/**/*.mjs`。
- 先分支 `workflow_dispatch android.yml` 得到新 APK，装 HK1（armeabi-v7a）实测；成功后才 bump tag 发 Unified Release。
- 发布后必须验证：run conclusion=success、release latest 且非 prerelease、资产数量/命名/大小、release notes。
- 失败不掩盖：例如 Windows desktop job 一次失败后，`gh run rerun --failed` 重试；记录清楚是哪一步、是否通过。
- 未验证的 ABI / 设备要直说「未验证」；若之前写错（HK1 曾被写成 arm64），要更正 release notes + README。
- 安全边界：JS executor 默认只听 `127.0.0.1:18097`；对外暴露必须配置 `JSDEV_TOKEN`，不要把后台或执行器暴露公网。

## 6. 主要代码入口

- `tools/jsdev/worker.mjs`：worker 入口、队列、health、代理 fetch、resourceLimits、job 统计。
- `tools/jsdev/lib/sync-http.mjs` / `sync-http-worker.mjs`：同步 HTTP / 代理 / 重定向。
- `admin/admin.py`：`js_dev_active`、`detection_capabilities`、`js_dev_call`、`node_ready`。
- `admin/assets/pages/settings.js` / `stage.js`：JS 引擎状态、复制诊断、fallback 提示。
- `apps/tvbox-lan-android/.../NodeBridge.kt` / `MainActivity.kt` / `ServerService.kt`：内嵌 Node、state 文件、restartApp。
- `.github/workflows/tests.yml` / `android.yml` / `release-all.yml`：CI、ABI split、Unified Release。

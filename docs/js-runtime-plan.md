# TVBox-LAN JS 运行时开发计划与策略

> 对齐版本：**v0.3.49**（2026-12-28）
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
- 设置页「重启 App 重载内置 Node」通过 `TVBoxHost.restartApp()`：只重建承载 Node 的 `:server` 与当前 Activity（`stopService` → 等待旧 `:server` 退出 → `startForegroundService` → `recreate()`），不结束主进程，也不依赖 AlarmManager 后台拉起 Activity（提交 `1e73d25`，随 v0.3.49 发布）。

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
| HK1 / Android 11 / **armeabi-v7a** | `c529ec7` 默认预启动包的应用内停服/启动/重载与 JS 预检通过（ADB 注入返回/方向/确认及设置页触摸）；Android 11 的按需模式仍仅做过较早 `50f68da` 验收 |
| 小米 10 / Android 13 / arm64-v8a | `1e73d25` 按需与预启动包的停服/启动/重载、首次 JS 预检通过；`c529ec7` 默认包覆盖后预设目录返回 15 项（含 4K-AV 两项），见 P2-4 |
| x86_64 split | 未真机 / 模拟器确认 |
| Android 7–10 / 12 / 14–15 / HyperOS | 未验证；已真机覆盖 Android 11（HK1）与 Android 13（小米 10） |
| 长时间 / 大源 / 多源并发 | 未系统压测 |
| ABI 拆分包 install | armeabi-v7a split 真机成功；arm64-v8a 手机用户验证通过 |

## 3. 历史 P2-1：远程执行器失败自动回退（v0.3.48）

以下是 v0.3.48 的历史验收。Android 后续分支的内置执行器策略见第 4 节；非 Android 平台仍保留远程兼容。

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
3. **P2-4 能效 / 内存（原型已在 HK1 验证）**：`experiment/jsdev-on-demand` 通过被动查询不唤醒、并发首请求和远程离线回退验收。常规发布仍预启动；扩大设备和生命周期验收前不改变默认行为或并发策略。
4. **P2-5 工程可靠性**：worker 队列、取消及 health 集成测试已接入 CI；独立 `browser-smoke` 任务使用固定版本 Playwright 与受管 Chromium，必跑预设导入和检测中心／内置 Node 设置回归。缺少依赖或浏览器时直接失败，不静默跳过。Android 独立构建在上传前核对 APK 的源码提交、Node 启动模式、手机／TV 包名、ABI 和签名，工作流产物附带 `SHA256SUMS`；下载解压后可在产物根目录运行 `sha256sum -c SHA256SUMS`。按需开关和正式默认值不变。后续补代理集成覆盖与 Windows 安装冒烟的暂态故障处理。
5. **P2-6 设备矩阵**：x86_64 模拟器、Android 7/8/10/12/13/15、HyperOS 冒烟（安装 → JS 预检 → Conflux → 重启 Node）。
6. **P2-7 文档清理**：持续同步本文件、README、release notes；旧版本 notes 的错误 ABI 声明以最新更正为准。

### P2-4：HK1 进程冷启动基线（2026-12-27）

- 设备：HK1，Android 11 / `armeabi-v7a`。安装包：诊断验收构建 `51951664135`（`a4a9d88`，完整 Node）。每轮强停并重新打开应用，保留应用数据和系统页缓存；不是重启设备或首次安装测试。
- 从主机发起 `am start -W` 前开始，通过独立 ADB 转发并行探测管理接口响应和 Node `/health`。服务就绪后等待 10 秒，读取 `:server` PSS/RSS，然后通过管理 API 运行首个内联合成 JS 任务。Activity `TotalTime` 是 Android 原生启动统计，不代表 WebView 工作台已加载。
- 复现：`python -B tests/android_jsdev_startup_bench.py --adb <adb路径> --serial <专用测试设备> --runs 3 --idle-seconds 10`。脚本会强停测试应用，不要在正在使用的设备上运行；不会清除源库、设置，也不会覆盖已有固定转发端口。

| 指标 | 三次观测 | 中位数 |
| --- | --- | --- |
| 管理接口就绪 | 18,541 / 16,981 / 16,137 ms | 16,981 ms |
| Node 就绪 | 2,881 / 2,945 / 2,899 ms | 2,899 ms |
| Activity `TotalTime` | 718 / 805 / 733 ms | 733 ms |
| 首次 JS 预检（服务已就绪） | 824 / 876 / 803 ms | 824 ms |
| 空闲 `:server` PSS | 92,344 / 92,470 / 92,974 KiB | 92,470 KiB（90.3 MiB） |
| 空闲 `:server` RSS | 180,920 / 181,056 / 181,612 KiB | 181,056 KiB（176.8 MiB） |

首批只测启动与内存的三轮得到管理接口中位数 16,785 ms、Node 2,885 ms、PSS 92,674 KiB，可作复测对照。当前 PSS/RSS 包含 Python、Node 和共享库，无法单独估算 Node 常驻内存；两个就绪时间之差也不能作为可节省的启动时间。当前 Native 初始化先于 Python 服务启动，因此不能单凭 Node 较早就绪就断言它不在关键路径上。

### P2-4：同机 Android 对照（2026-12-27）

- HK1、Android 11、`armeabi-v7a`，同一应用数据；未清除设备缓存或设置。正常组使用完整 Node，构建 `51951664135` 和复建 `52007491301`。控制组 `bfa8609`（构建 `52007464947`）仅在打包代码中绕过 `NodeBridge.ensureStarted`，仍携带同样的 Node 二进制，不会用于发布。
- 依次执行正常 → 控制 → 恢复正常，每组三轮。换包后先预热一次以避开初次资源解包；每轮强停应用，管理服务就绪后等待 10 秒采样。控制组加 `--node-off`，验证本机/远程执行器均未就绪，不执行首个 JS。

| 三轮中位数 | 正常（前） | 控制（Node 未启动） | 正常（恢复后） |
| --- | ---: | ---: | ---: |
| 管理接口就绪 | 18,472 ms | 15,442 ms | 17,445 ms |
| Node 就绪 | 2,917 ms | — | 2,890 ms |
| Activity `TotalTime` | 732 ms | 728 ms | 770 ms |
| 首次 JS 预检（服务已就绪） | 886 ms | — | 873 ms |
| 空闲 `:server` PSS | 92,285 KiB | 44,370 KiB | 92,145 KiB |
| 空闲 `:server` RSS | 180,856 KiB | 132,932 KiB | 180,752 KiB |

控制组管理接口就绪中位数比两侧快约 2.0–3.0 秒，PSS 低约 46.7 MiB。这是当前设备上没有启动内嵌 Node 的整进程差异，不能当成 Node 堆大小、跨设备收益或已实现的按需启动收益。HK1 最终已恢复正常 APK，三轮首次 JS 预检均通过。

**按需启动原型（独立分支，不改变默认配置）。** 保留明显的「待启动 / 启动中 / 就绪 / 失败」状态。纯状态查询与导出不得启动 Node；首个需要内置执行器的实际任务（含远程不可用且允许回退）才初始化。并发首请求共用一次启动，已有健康远程执行器时不拉起内置 Node。若原型未通过首次任务、并发、故障回退、重载与真机复测，保留现有启动策略；不做同进程卸载或空闲重启。仅 `experiment/jsdev-on-demand` 分支手动运行 `android.yml` 并选 `jsdev_on_demand=true` 才生成启用包；默认和统一发布仍预启动。真机复测在正常包上先建立基线，安装同签名实验包后用基准脚本加 `--on-demand` 和 `--on-demand --parallel-first` 验证，然后恢复正常包。

### P2-4：HK1 按需启动原型（2026-12-27）

- 独立构建 `52012143747`（`dc9c9dd`，手动启用实验开关）。三次冷进程启动后，管理接口就绪中位数 **14,625 ms**，等待 10 秒后的 `:server` 空闲 PSS **44,893 KiB**（43.8 MiB），首次内联合成 JS 预检 **2,428 ms**。被动 `/api/runtime` 和 `/api/js/diagnostics` 在预检之前均保持 Node 未启动。
- 与上节恢复后的三轮正常包中位数相比，本次管理接口约早 2.8 秒，空闲 PSS 约低 46.1 MiB；首个 JS 任务约多等 1.56 秒。不同轮次的对比只对 HK1 测试条件成立。
- 两个并发首请求均通过（较慢者 2,544 ms），启动单飞由单元测试另行覆盖。配置不可达回环远程节点后，首次 JS 实际回退并通过（2,332 ms），测试后验明恢复原设置。最终已恢复常规预启动 APK，首个 JS 冒烟通过。
- 同源码 `6f36d47` 签名构建：默认预启动 `52055918893`，按需 `52055923835`。HK1 各两轮 `--verify-relaunch`：系统强停后 `:server` 和两个监听端口均消失，重开得到新 PID，首次 JS 成功且 PID 不再变化。按需组状态/诊断不启动 Node；默认组在首个任务前 Node 已就绪。
- 本次短样本中位数（预启动 → 按需）：管理接口 15.47 → 14.66 秒，空闲 PSS 90.7 → 42.2 MiB，首次 JS 0.88 → 2.36 秒。两次各两轮不是长期性能结论；HK1 已恢复同源码默认包并复测成功。
- 上述性能轮次使用 ADB 强停/重开。另在 HK1（Android 11 / `armeabi-v7a`）用签名验收构建 `52097423412`（`50f68da`）完成应用内操作验收，未用系统强停代替。
- 实体遥控器操作「停止服务」后，管理、播放接口均无 HTTP 响应，Android 无前台服务登记；该构建下 `:server` 进程仍保留。操作「启动服务」后两个接口在原进程恢复，Node 保持待启动；合成 `REOPEN_OK` 预检通过后变为就绪。
- 该构建的 AlarmManager 重载实现下，操作「重启 App 重载内置 Node」后主进程及 `:server` 均更换，首次状态为按需／待启动。合成 `RELOAD_OK` 预检通过，并在同一个新服务进程进入就绪（Node v24.24.0）。该轮未验证 Node 已运行时仅点「停止服务」是否关闭 Node 监听。
- 该构建（`50f68da`）的上述观察不代表当前生命周期实现；随后在小米 10（Android 13 / arm64-v8a，`com.liwei9745.tvboxlan.mobile`）上复现并修复了两个 Android 平台问题（实验提交 `65ac5ad`、`1e73d25`）。以下真机操作由 ADB 驱动应用 UI（返回键、触摸、设置页按钮），未用系统强停代替应用内停止、启动和重载；仅在准备冷启动基线时用 `am force-stop` 清理进程。
- **Node 运行中停服遗留监听（`65ac5ad`）**：在 `50f68da` 上点击应用内「停止服务」后，18090/18091 已无 HTTP 响应，但 18097 仍返回 200。修复为 `ServerService.onDestroy()` 清理 Python 监听后结束专用 `:server` 进程（Node 与该进程同生命周期，结束时避免同进程重复初始化原生 Node 运行时），下次启动服务得到新的 `:server` 和新 Node。
- **小米 10 复测（构建 `52285325035`，`65ac5ad`，按需包）**：应用内启动服务后新 `:server` 为 `12651`，Node `on-demand/dormant`、18097 无响应；合成 `FIX65_STOP_OK` 预检通过后 `ready`（v24.24.0）。Node 运行中点击「停止服务」后，`:server` `12651` 退出，仅主进程 `12101` 保留，18090/18091/18097 均无 HTTP 响应，Android 不再登记 ServerService；点击「启动服务」后 `:server` `13345`、Node 回到 `dormant`，合成 `REOPEN_65_OK` 预检通过并在同一新 `:server` 内进入 `ready`。
- **小米 10 重载被系统拦截（`1e73d25`）**：在 `65ac5ad` 上点击「重启 App 重载内置 Node」，原实现结束主进程后用 AlarmManager 拉起 MainActivity；小米 10 系统日志记录 `Background activity start ... allowBackgroundActivityStart: false`，应用进程退出后未自动回到前台。现在 `restartApp()` 只停止承载 Node 的 `:server`，等待旧进程退出后重新启动前台服务并 `recreate()` 当前 Activity；主进程保留，不依赖后台启动 Activity。
- **小米 10 双模式复测（`1e73d25`；按需构建 `52287490284`、预启动构建 `52287497783`）**：两个 APK 的签名、包名、提交、模式与 `SHA256SUMS` 均核对通过，同签名覆盖安装保留应用数据。按需包冷开为 `on-demand/dormant/online=false`、18097 无响应；合成 `RELOAD1E_OK` 预检通过后变为 `ready`（v24.24.0）。设置页显示「当前启动方式：按需启动」「内置 Node v24.24.0 · 运行中」；点击重载后主进程 `16299` 保留、`:server` 从 `16443` 变为 `17044`、界面自动回到 MainActivity、Node 回到 `dormant` 且 18097 无响应；合成 `POST_RELOAD_OK` 预检通过后在 `:server` `17044` 内进入 `ready`（该包未重复跑停服/重开；停服修复同上，`ServerService` 未再改动）。
- **小米 10 预启动包（`1e73d25`）**：冷开即 `eager/ready/online=true`（v24.24.0），18097 健康，无需先跑 JS 任务。应用内「停止服务」后仅主进程 `17835` 保留，18090/18091/18097 均无 HTTP 响应；应用内「启动服务」后新 `:server` `18301` 自动进入 `eager/ready`、18097 健康。设置页显示「当前启动方式：随服务启动」「内置 Node v24.24.0 · 运行中」；点击重载后主进程 `17835` 保留、`:server` 从 `18301` 变为 `18787`、界面自动回到 MainActivity、Node 直接 `eager/ready`；合成 `EAGER_RELOAD_OK` 预检通过。后续 `c529ec7` 在同一分支加入 4K-AV 内置预设；小米 10 已覆盖安装该默认包，运行时预设目录返回 15 项（含两项 4K-AV），并更新开发计划。
- **HK1 复测（`c529ec7` 默认预启动包 `52290876018`，Android 11 / `armeabi-v7a`）**：覆盖安装 `tv/release/app-tv-armeabi-v7a-release.apk` 保留应用数据，冷开 `:server` 为 `19473`、Node `eager/ready`；设置页显示「当前启动方式：随服务启动」「内置 Node v24.24.0 · 运行中」，预设目录返回 15 项含 `4k-av-xbpq` / `4k-av-py`。用 ADB 注入返回/方向/确认键操作服务中心「停止服务」：`:server` 退出、仅主进程 `19376` 保留，18090/18091/18097 均无 HTTP 响应；再操作「启动服务」：新 `:server` `19941` 自动进入 `eager/ready`。通过 ADB 注入触摸进入设置并点击「重启 App 重载内置 Node」后，主进程 `19376` 保留、`:server` 由 `19941` 换为 `20431`、界面自动回到 MainActivity、Node 保持 `eager/ready`、18097 健康；合成 `HK1_RELOAD_OK` 预检通过。以上未用系统强停代替应用内停止、启动或重载。本地在加入 4K-AV 预设后完整测试 222 项通过；PY 离线快照与 v0.3.49 版本号随后发布前再跑回归。

### arm64-v8a 手机版人工验收

1. 从实验构建下载 Android artifact，解压后选择 `mobile/release/app-mobile-arm64-v8a-release.apk`；确认不是 TV 或 universal 包。先准备同签名且版本码不低于测试包的恢复包，避免需要卸载或清理数据。
2. 对照「按需开启」与「按需关闭」两个同源码包。按需组冷开 App 后打开「设置 → 网络与分流 → 内置 Node」，确认「当前启动方式：按需启动」和「待启动」，复制诊断或刷新状态仍应保持未运行；第一次手动 JS 预检应通过，之后刷新显示 Node 就绪。关闭组显示「随服务启动」，在第一次任务之前应已就绪。
3. 用应用自身的服务控制执行停止 → 重新打开 → 手动启动；用设置的「重启 App 重载内置 Node」另测一轮。在按需包中应再次看到待启动，之后的首次 JS 预检仍可通过。记录机型、Android 版本、安装包模式、每步实际结果；若安装签名冲突，先停止测试而不要卸载。

### Android 设置与预设导入（后续开发）

- Android 设置将内置 Node 独立展示，同时显示启动策略（按需或随应用启动）和当前状态。预启动包正常运行时不会显示「待启动」；按需包一旦执行过 JS，状态也会变为「运行中」，因此不能用单张状态截图判断启动策略。
- Android 只使用内置 JS 执行器，不再使用历史保存的远程覆盖设置；不清除既有配置，不改变 Docker、桌面或独立服务端的远程执行器兼容性。网络代理设置与此独立，仍保留。
- 预设接口批量导入显示真实完成数，并逐条显示处理结果。进度反映已结束的接口请求，不代表全部成功；网盘域名监测替换仍是独立操作。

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

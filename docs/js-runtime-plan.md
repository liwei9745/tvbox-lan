# 第三阶段：JS 运行时可行性与离线验收

建议先在桌面端验证一个随包、可审计的 CatVod 单文件样例。Android 手机和 TV 继续做静态识别与校验，另行验证隔离引擎。**样例返回预期 JSON，不代表外部包可执行、源可播放或可发布。**

本轮落地：桌面「帮助 → JS 离线自检」使用 Electron utilityProcess 启动固定样例，分发在 resources/js-demo 下；脚本按 LF 规范化后核对 SHA-256，10 秒超时。也可在仓库根运行 `node apps/tvbox-lan-desktop/offline-demo.cjs`。只验证随包样例，不接受外部输入，不开启端口，不修改 nodeRunner 或源数据。Windows 安装后冒烟流程会执行同一自检。下述其他引擎、权限隔离和外部脚本兼容工作仍为计划。

## 现有能力与缺口

| 对象 | 仓库证据与实际含义 |
| --- | --- |
| 单文件爬虫 | `tools/jsdev/run-spider.mjs` 通过 `lib/catvod-host.mjs` 在 Node `vm` 中调用首页、分类、详情、搜索和播放解析函数。宿主模拟部分客户端 API；`req/http` 依赖 `curl.exe`，`local` 读写工具目录的 `.store.json`。不能直接假设 Linux、macOS、Android 上行为相同。 |
| 工作台执行器 | `tools/jsdev/worker.mjs` 提供 `/health`、`/test`、`/scan`、`/conflux`。单测和批扫按任务启动 `--single` 子进程，分别限时 120/90 秒；深测 `passed` 只要求有首页分类且分类列表非空，不要求详情、播放成功。`/health` 不执行样例。 |
| 模块和扩展 | Worker 尝试加载可选 `esbuild`、`undici`，但 `tools/jsdev/package.json` 未声明这两项。ESM 自动打包要求 URL，部分依赖仅有占位实现；部分 T3 入口可经 `__spider.__jsEvalReturn()` 识别。`conflux-run.mjs` 使用另一套 `definePackage` 接口，即使只读元数据也先执行脚本。不能统一按普通爬虫处理。 |
| 首页包 | `tools/jsdev/webhome/build-webhome.mjs` 生成首页脚本及校验文件。`admin/admin.py` 的 `bundle_harvest` 下载、比对摘要并提取候选 URL；`md5_ok` 可为真、假或无期望值时的空值，与 `ok` 分开。`index.js.md5` 不是爬虫入口，校验一致也不是可信来源证明。 |

### 构建与运行分开判断

- **Electron 一体包**：`.github/workflows/integrated-desktop.yml` 与 `release-all.yml` 的桌面任务使用 Node 20 构建，Windows x64、macOS arm64、Linux x64 先用 PyInstaller 打包 Python 服务，再由 `apps/tvbox-lan-desktop/package.json` 将 `server-dist` 作为额外资源。`server/pyinstaller.spec` 未列入 jsdev 或独立 Node；`main.js` 启动或复用本地服务，渲染进程开启上下文隔离及沙箱、关闭 Node 集成。构建机有 Node、主进程能用 Node 都不等于安装包已启动执行器。
- **独立服务与容器**：`server/standalone.py` 默认 `JS_DEV` 指向回环地址的 18097 端口。`server/Dockerfile` 全合一镜像从 `node:22-bookworm-slim` 复制 node 并包含 `tools/jsdev`，入口脚本会启动 18097 的 worker；`docker-compose.yml` 另加 `tvbox-jsdev` 服务，admin 的 `JS_DEV` 指向它。独立服务端 zip 与桌面一体版在release-all中由 setup-node 把 node(.exe) 拷到 `tools/jsdev`，`server/standalone.py` 自动启动 worker并随进程退出清理。Windows 源码开发可手工 `PORT=18097 ALLOW_PRIVATE=1 node tools/jsdev/worker.mjs` 并把 admin 的 JS_DEV 指到它。
- **Android 手机 / TV**：`apps/tvbox-lan-android/` 下的 Gradle 配置为 AGP 8.5.2、Kotlin 1.9.24、Chaquopy 16.1.0 / Python 3.11、minSdk 24、compile/target 35、armeabi-v7a / arm64-v8a / x86_64。`android.yml` 与 `release-all.yml` 用 JDK 17、Gradle 8.7，准备 admin、player 和 tools/catpaw 资源，没有 jsdev 或独立 JS 引擎。`ServerService.kt` 启动 Chaquopy，`tvbox_boot.py` 进程内运行双服务，默认把 `JS_DEV` 指向禁用占位端口。`MainActivity.kt` 的 WebView 只作为工作台界面，不应承载导入脚本。

`admin/runtime_checks.py` 当前通过 `/health` 的 `ok` 和服务名 `tvbox-jsdev` 同时设置 `nodeRunner` 与 `jsRuntime`，另有 `jsStatic`、`md5Check`。Android 不探测 Node；`admin/admin.py` 的 `node_ready` 和 `js_dev_call` 也明确拦截 Android。无执行器时 `/api/js/test`、`/api/js/scan`、`/api/js/batch` 返回 503。`admin/assets/pages/stage.js` 用 `nodeRunner` 控制批扫等入口。**不可为点亮自检而把这些通用开关设为真。**

## 验证策略与后续工作

1. **仅支持固定样例。** 仅在用户手动选择菜单或安装器冒烟测试时运行，不提供可接收源码的入口。使用经审核并固定摘要的 `tools/jsdev/samples/spider-demo.js`；不接收 URL、源码、路径、代理、站点 key 或外部依赖。不走 `bundle_harvest`、批扫或一键检测。`js_scan` 即便不转正也会写判定并可能降级已有站点。
2. **先验证桌面离线进程。** 使用 Electron 内置 Node 和最小自检脚本，置于 ASAR 外资源，利用进程消息单次返回结果，不启动监听端口。不直接复用原 Worker 的 `/tmp/`、`/app/conflux-run.mjs`、URL `pathname` 和 `process.execPath` 假设；后者在 Electron 下不一定是独立 Node。只复用动作约定，替换有副作用的宿主。再对 macOS arm64、Linux x64 分别检查架构、执行权限、签名及无系统 Node 环境。
3. **独立记录结果。** 建议以 `engine / profile / action / status / elapsedMs / reason` 返回本次诊断，区分未安装、未授权、格式不支持、超时、返回结构错误和通过；只标记 `offline-demo`，不写源库、发布清单或播放结论。ESM、多文件包、依赖客户端桥接的 WebHome、drpy、Conflux、加密或未知格式均不进入此路径。
4. **Android 单独立项。** 若确需端内执行，先评估能覆盖两个 ABI 与最低 API 的嵌入式引擎（如 QuickJS）及其许可、体积、内存/中断控制。用不导出、隔离 UID 的独立服务和受限 IPC 运行同一个离线样例，不给 WebView 注入执行桥。引擎不是 Node；需单独声明支持的动作和宿主接口，不能靠修改 `JS_DEV` 解锁。未通过前保留现有降级。

### 离线验收表

| 检查 | 预期结果 |
| --- | --- |
| 固定样例首页、分类、搜索 | 首页恰有电影、电视剧、动漫三类；分类 `tid=2, pg=1` 返回 `2-a`、`2-b`；搜索词“测试”返回“测试 搜索结果”。校验实际字段，不只看退出码或 `passed`。 |
| 扩展到详情、播放解析 | 详情传数组 `ids=["2-a"]`，返回相同 ID；播放解析 `parse=0`，回传输入地址，不请求媒体。现有 Worker 深测给详情传字符串，而样例取 `ids[0]`，不能据其布尔值判定 ID 正确。 |
| 禁用、运行时缺失、错误服务、未知包 | 未执行且给出原因，不把环境问题记作坏源；静态检查仍可用。沿用 `tests/test_runtime_checks.py` 的模拟服务思路，覆盖 Android 手机与 TV 均不探测 Node。 |
| 输入越界、任务挂起、输出超限、进程退出 | 用模拟适配器验证拒绝和回收；下一次正常样例仍能跑。检查无监听、无外连、无跨任务存储、无残留子进程和临时文件，站点及发布状态前后相同。 |

## 外部代码执行前必须满足的隔离条件

- **权限与生命周期**：`node:vm`、普通子进程和超时都不是权限边界。每任务使用操作系统强制的低权限隔离环境；只读引擎和输入、独立临时目录、内存态 `local`，不继承用户环境、凭据、工作台数据或可写共享目录。禁止启动其他程序。不能落实隔离的平台保持关闭。
- **网络与入口**：离线配置在系统层禁网，禁用 `req/http`、代理、依赖下载、原生桥和任意文件访问。当前 Worker 默认监听所有网卡，入口 URL 检查不覆盖全部宿主请求和模块加载，不能直接随客户端开放。若未来确需联网，应另设受控代理，限制目标、协议、解析地址、重定向、响应大小和时限，拒绝本机、私网、链路本地及元数据地址。
- **资源与数据**：父进程独立计时，对 CPU、内存、进程数、并发、输入输出和日志设硬上限；超限终止整个任务进程树并在所有退出路径清理。校验 IPC 消息来源、结构和大小，只返回脱敏摘要。隔离不可用、校验失败或权限不明时拒绝执行，不退回主进程、Python 服务或页面直接求值。


## CatPaw CommonJS 猫爪源

部分「猫影视Node index」是 CatPaw 引导壳（CommonJS，导出 start/stop，并 require node:http/https/fs 等内置模块，下载并启动自己的 Fastify 服务）。jsdev worker 现在自动识别（module.exports + require + start），在隔离子进程里提供 catServerFactory / catDartServerPort、用临时 DEV_HTTP_PORT 调 start({sites:{list:[]}})，再请求 /check（run=true）与 /config（站点），请求 stop 后返回 catpaw:true。admin js_scan 将其判为 catpaw_ok（猫爪服务可用），计入 okCount 且不再降级已转正源。普通 CatVod/FongMi JS 源仍走原 vm sandbox 路径。

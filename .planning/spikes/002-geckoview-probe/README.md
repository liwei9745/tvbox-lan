# GeckoView 随包引擎实验

**结论：GeckoView 128.0.3 能在独立 APK 中替代系统 WebView 执行固定离线探针逻辑；内置 WebExtension 已实测可在网络栈之前拦截未列入精确 URL 白名单的 HTTP 请求、允许首跳后的 302 未授权目标，以及未授权 WebSocket。它仍是旁路研究内核，尚未并入正式 TVBox-LAN，亦不等于可用于任意在线网页。**

## 问题与答案

系统 WebView 路线已经能在 Android 11 模拟器的 WebView 83 上完成受控离线自检。本实验检验两件事：
1. 当设备系统 WebView 较旧时，APK 是否可以自带一个内核，完成同一类固定页面、JavaScript 动态请求、HLS/DASH 结构检查与假媒体反例。
2. 随包内核是否会响应内置 WebExtension 的请求级白名单，并在请求到达网络之前拒绝同源但未授权的路径。

- **能做什么**：独立 x86_64 实验 APK 中，GeckoView 加载回环固定页面，执行动态 fetch，识别合成 HLS/DASH，拒绝 HLS MIME 的 HTML 伪媒体并读到 403。内置扩展只允许六个精确 HTTP URL；页面另请求同源且未列入白名单的 `/blocked.m3u8`，一个被允许的 `/redirect.m3u8`（服务器返回 302 到未授权的 `/blocked-redirect.m3u8`），以及未授权的 WebSocket `ws://127.0.0.1:46761/blocked.ws`。扩展在这三处目标到达回环服务器前取消它们并回传拦截事件。
- **不能推断什么**：没有接入正式工作台、WebView 桥或 Python 服务；没有真实源、公网网页、在线媒体、TLS 公网证书、重定向链、HLS/DASH 解码或实播；没有 HK1、其他 ARM 设备、Android TV 或遥控器验收。请求白名单是固定地址表，不是用户授权、许可证、持久化策略或完整在线隔离。

## 最终实测（含请求级白名单）

[多通道路径验证 52907652938](https://github.com/liwei9745/tvbox-lan/actions/runs/52907652938) 使用开发提交 `1b66b59`，在空白、飞行模式的 Android 11 x86_64 模拟器运行。系统仍安装 Google WebView 83.0.4103.106，但实验进程的 observed UA 是 `Mozilla/5.0 (Android 11; Mobile; rv:128.0) Gecko/128.0 Firefox/128.0`，结果为 GeckoView 128.0.3。

| 项目 | 最终观察 |
| --- | --- |
| 内核 APK 内置验证 | `engine=geckoview`、`version=128.0.3`、`status=pass`、`manifest=pass` |
| 允许的请求证据 | `requestsOk=true`、`unexpected=0`；服务器只记录 `probe.html`、`index.m3u8`、`manifest.mpd`、`fake.m3u8`、`denied.m3u8`、`redirect.m3u8`（允许首跳） |
| 请求策略证据 | `policyReady=true`、`policyBlocked=true`、`policyBlockedPaths=3`；日志分别记录直接路径、302 目标和 WebSocket 路径被 `webRequest` 取消；`/blocked.m3u8`、`/blocked-redirect.m3u8`、`/blocked.ws` 都没有到达服务器 |
| 页面实际渲染 | 可见「GeckoView fixture: PASS」、observed UA、`policy blocked: true`、`redirect blocked: true`、`ws blocked: true` 和回环 origin；截图 1080×1920 |
| 本次自检耗时 | 2965 ms（从 Activity 创建到结果写出，含扩展安装等待；单次，不作性能承诺） |
| 实验 APK | 90,858,969 字节（86.65 MiB），debug 签名，仅 x86_64，包含引擎但未包含正式应用 Python/Node/资源 |
| 内存同次采样 | 主进程 153,964 KB PSS，`:tab24` 88,001 KB，`:gpu` 53,444 KB；合计 295,409 KB（288.5 MiB）PSS；三段 RSS 合计 693,352 KB（677.1 MiB） |
| 同提交回归 | Python 646 项、跳过 71；JS、浏览器、离线 WebView 仪器均通过 |

不含扩展策略的基线 [52903474199](https://github.com/liwei9745/tvbox-lan/actions/runs/52903474199) 已通过相同 HLS/DASH/假媒体/403 样例，耗时 2182 ms，合计 PSS 269.6 MiB。直接路径实验 [52905227584](https://github.com/liwei9745/tvbox-lan/actions/runs/52905227584) 为 2756 ms、284.1 MiB；重定向实验 [52906606889](https://github.com/liwei9745/tvbox-lan/actions/runs/52906606889) 为 2949 ms、286.2 MiB；本次增加 WebSocket 后为 2965 ms、288.5 MiB。这些是不同运行的瞬时采样，策略实验约增加十几至二十 MiB PSS，不作精确增量承诺。

**脚本修订透明记录**：首个构建运行 [52900886770](https://github.com/liwei9745/tvbox-lan/actions/runs/52900886770) 中引擎实际已返回 `status=pass`，但验收脚本错误地要求桌面 UA `Gecko/20100101` 而标红。改为匹配实测移动 UA（并排除 Chrome/AppleWebKit）后 [52902005228](https://github.com/liwei9745/tvbox-lan/actions/runs/52902005228) 通过。随后发现截图可能在界面绘制完成前捕获，于是让原生先发布状态、脚本等待 3 秒再用 UIAutomator 断言状态并截图；请求策略实验沿用这一最终态取证流程。

最终截图与机器可读结果保存在该次运行的 `gecko-probe-evidence` 制品（保留 3 天）：`evidence/gecko.png`、`result.txt`、`window.xml`、`logcat.txt`、`meminfo-summary.txt`。截图仅来自一次性模拟器。

**工具观察**：GeckoView 在 UIAutomator 层级中可能显示为 `android.webkit.WebView` 类名，因此不能用控件类名判定内核。本实验通过 BuildConfig 版本、observed UA、CSP 页面返回内容与引擎结果交叉确认。

## 内置扩展白名单如何验证

`assets/probe-extension/` 是随实验 APK 打包的 Manifest V2 内置扩展，由 `ensureBuiltIn(resource://android/assets/probe-extension/, probe-policy@example.com)` 安装。

- `webRequest.onBeforeRequest` 使用 `blocking` 监听 `<all_urls>`；只有六个完整 URL 在允许集合中，其余一律 `cancel: true`。扩展还向原生回传脱敏的 block 事件（host、port、path、method、resource type，不含完整 URL/query）。
- 固定回环服务器绑定 `127.0.0.1:46761`。`/blocked.m3u8` 故意不在白名单，但如果代码错误放行到服务器，服务器会返回 200 与合法 HLS——因此本实验不依赖 DNS 失败或 404 来冒充拦截。`/redirect.m3u8` 在白名单中并返回绝对 302 `Location: http://127.0.0.1:46761/blocked-redirect.m3u8`；第二跳不在白名单，若放行同样会得到合法 200 HLS。
- 页面脚本在 CSP `connect-src 'self' ws://127.0.0.1:46761` 下尝试直接 fetch `/blocked.m3u8`、跟随 `/redirect.m3u8` 的 302、发起未授权 WebSocket `ws://127.0.0.1:46761/blocked.ws`，并读取四个允许资源。只有两个未授权 fetch 都 reject、WebSocket 未打开，原生收到针对三个 host/port/path 的 WebExtension 事件（`policyBlockedPaths=3`），且服务器只收到六个允许 HTTP 请求、没有收到禁止目标时，才形成 `status=pass`。原生在页面通过和三条扩展拦截证据齐备后才写结果，避免异步消息丢失造成误通过。WebSocket 实验只证明连接在到达服务器前被取消，没有验证成功建立 WebSocket 或收发消息。
- 该白名单只覆盖这一固定样例。已验证直接 HTTP 请求、同源 302 重定向目标和 WebSocket 连接会按同一精确列表匹配；没有验证公网 TLS 主机、多跳/跨域重定向与 DNS 变化、WebRTC、下载、弹窗、自定义协议、扩展进程运行中崩溃或禁用、用户授权与撤销、失败后的完整 fail-closed 行为。这些仍是正式在线探针必须先解决的条件。

## 版本、权限与体积

| 项目 | 观察 |
| --- | --- |
| 本次固定版本 | `org.mozilla.geckoview:geckoview-x86_64:128.0.20240725162350` |
| 内核版本 / minSdk | `MOZ_APP_VERSION=128.0.3`、`MIN_SDK_VERSION=21` |
| 项目工具链 | Java-only 实验工程；AGP 8.6.0、Gradle 8.7、compileSdk 35、minSdk 24；Gradle 元数据声明的 Kotlin stdlib 1.9.24 / AndroidX Core 1.13.1 与现有项目一致 |
| 官方最大版本限制 | 2026-12-31 查询的 162.0.20261218144139 要求 `minCompileSdk=37.2`，超出当前项目 compileSdk 35 / AGP 8.6 能力，未并入本实验 |
| 合并清单权限 | `INTERNET`、`ACCESS_NETWORK_STATE`、`HIGH_SAMPLING_RATE_SENSORS`、`WAKE_LOCK`、`MODIFY_AUDIO_SETTINGS`，以及 GeckoView 的 `DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION` |
| x86_64 AAR 声明大小 | 81,087,060 字节（约 77.3 MiB），不是 APK 增量或安装占用 |

128 是为匹配现有工具链选用的 2024 年版本。若将来要用于真实在线页面，需重新评估当前维护的 GeckoView、更新 AGP/compileSdk 及安全补丁策略；不能把 128 作为长期发行内核。实验 APK 的 86.65 MiB 也不等于接入正式包后的增量，正式 APK 更包含 Python、Node、资源和多架构支持。

内存是单个 x86_64 模拟器在空白配置下的结果，未与生产 WebView 路径做同条件对照，也不能推算 HK1 的峰值或长期驻留。三个进程的数字表明随包内核是重要资源成本，必须先做设备分级测量。

## 实现与安全边界

- 独立 Gradle 工程，包名 `org.example.geckoprobe`，只构建 x86_64 调试包；正式 `apps/tvbox-lan-android` 构建文件没有 GeckoView 依赖。
- 由 `.github/workflows/android-gecko-spike.yml` 定义手工验证，当前开发分支通过已有手动测试入口按需调用：`gh workflow run tests.yml --ref feat/browser-runtime-gates -f gecko_spike=true`。普通 push / pull_request 不带该布尔输入，不运行本实验；无发布作业、标签触发或秘密变量。
- 实验 APK 的 INTERNET 权限仅用于应用内回环样例服务器；服务只响应固定路径，页面无地址输入框或原生 JS 桥。模拟器同时开启飞行模式并关 Wi-Fi / 移动数据。
- 唯一内联脚本由 CSP SHA-256 锁定；`connect-src 'self'` 限制页面请求同源，样式只有静态内联规则；会话使用私密模式。
- **固定样例约束和请求白名单不等于在线隔离**：该引擎仍有公网访问能力，扩展仅有一条硬编码实验策略，尚未处理扩展生命周期或全部网络通道，也没有面向用户的授权流程。生产在线探测仍需接入当前维护内核、用户授权与撤销、重定向与 DNS 复核、全通道取消、隔离会话、证据脱敏和可信更新机制。
- 官方 GeckoView 采用 MPL 2.0；本实验不作为发行物。若纳入正式分发，需要补充许可证、源代码/通知义务及安全更新计划。

## 为什么暂不并入正式包

1. **集成未完成**：正式工作台自身仍由系统 WebView 提供；仅把探针换成 GeckoView 不能让应用整体摆脱系统内核。需要隔离会话/IPC、状态桥、取消/超时/进程恢复及资源释放。
2. **在线边界尚未完整**：请求级白名单的 HTTP、同源 302 和 WebSocket 固定样例通过，但公网 TLS、跨域重定向链、其他协议、扩展崩溃/禁用和用户授权撤销未验证。真实浏览不能直接以当前样本外推安全。
3. **设备兼容性未证明**：仅 x86_64 API 30 模拟器；未测 armeabi-v7a HK1、arm64 手机、Android TV 系统或遥控器路径。
4. **成本需要分级**：86.65 MiB 的独立调试 APK 与约 284 MiB PSS 的三进程组合对低内存电视盒是显著成本；需要与轻量 WebView 选项做同一场景对照。

因此默认建议仍是系统 WebView 的受控离线探针；GeckoView 作为按要求提供“真正随 APK 内核”的独立增强实验继续推进。

## 运行与复现

工作流安装 Android 35 工具链和 Gradle 8.7，在独立目录执行 `gradle assembleDebug`，验证 APK 包名不是正式应用，创建空白 API 30 x86_64 AVD，断网安装启动，读取 `run-as` 结果、UIAutomator、截图、全进程内存和系统 WebView provider 记录，退出时终止模拟器。

静态契约：`python -B tests/test_geckoview_spike.py`。Java 源码已用 `android-35/android.jar` 与 AAR 的 `classes.jar` 做本地编译检查；实际加载、渲染与 JavaScript 结果由模拟器产出。

启动入口：`.planning/spikes/002-geckoview-probe/app/src/main/java/org/example/geckoprobe/MainActivity.java`；固定回环服务器：同目录 `FixtureServer.java`；页面：`app/src/main/assets/probe.html`；扩展：`app/src/main/assets/probe-extension/`；验证脚本：`check.sh`。

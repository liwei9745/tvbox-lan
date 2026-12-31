# Phase 10A：Android 离线 WebView 能力实验

**状态：共享自检已接入 Android 手机和 TV 开发版，未验证真实来源播放。** 原型 [52769875242](https://github.com/liwei9745/tvbox-lan/actions/runs/52769875242) 与共享实现 [52772975758](https://github.com/liwei9745/tvbox-lan/actions/runs/52772975758) 均在 x86_64 API 30、Google WebView 83.0.4103.106 收到 `page=true`、`request=true`、`status=pass`、`INSTRUMENTATION_CODE: -1`。与 HK1 的 83.0.4103.120 同主版本，但不能替代 HK1 实测。

## Android 解析与浏览器服务的默认边界

手机与 TV 内置服务默认不配置 `PARSE_BRIDGE` 或 `BROWSER_PROBE`，也不尝试拉起桌面探针。状态页将 `parseBridgeConfigured`（有配置，不等于能连接）与 `available`（外部浏览器探针就绪）分开；没有解析桥时关于页不构造健康请求。桌面及 Docker 原有默认值不变。

- 未配置两项服务时，自动检测到本地播放器返回播放地址为止；不把这个地址发往 Docker 默认主机。已有地址但无探针时记为 `environment_unavailable`，不据此判定源失效。用户发起的源检测本身仍可能联网；这不是全应用禁网。
- 仍支持管理员在启动环境中显式指定服务。只指定探针时跳过解析桥；两者均配置且解析桥已发现媒体时不再请求探针。外部服务会收到完成任务所需的地址，仅应配置可信目标。固定离线自检与局域网配对均不会自动配置这些目标。
- Android 新解析记录及旧记录的 API 回读仅保留必要字段。剔除播放页和媒体地址、原始解析响应、Cookie、请求头、自由文本错误和事件消息；普通源标识保留，URL 等非标准标识以摘要代替。查询旧记录不改写原文件，已有文件未清理。发现媒体仅保留观察标志，`playbackVerified` 始终为 `false`。

复验：从仓库根目录运行 `python -B .planning/spikes/001-android-probe/observe.py`，对照[原始研究基线](../.planning/spikes/001-android-probe/README.md)。手机和 TV 合成运行结果均为状态及解析请求列表为空、不保留原始页面、无空地址异常、未调用 DNS 或 socket connect。另见 [服务配置测试](../tests/test_android_probe_defaults.py) 和 [历史与显式服务测试](../tests/test_android_parse_privacy.py)。这些是 Python 合成环境与浏览器页面验证，不是新版 APK 网络抓包、HK1 或真实播放验收。

## 入口与边界

在开发版内置工作台打开「浏览器嗅探 → 本机 WebView 自检」或「检测中心 → 高级工具 → 浏览器嗅探 → 本机 WebView 自检」。仅这两个本机顶层工作台路由可在前台启动，离开、切后台或按取消时停止；固定 1 秒静音样例和四个离线清单相关请求，整次 15 秒超时。页面不会提交源地址、修改配置或启动扫描。单独的 WebView 实例不添加任何原生接口；控制方法由工作台已有的本地顶层桥提供，不能接收任意页面或脚本。
- Android 与独立仪器测试共用 `OfflineMediaCheck.java`、`OfflineManifestProbe.java` 及 `assets/diagnostics/probe.html`。独立仪器包只打入上述生产资源和自指向测试入口，不含用户配置，不声明网络权限。
- [APK 构建 52772986247](https://github.com/liwei9745/tvbox-lan/actions/runs/52772986247) 的 TV / mobile 各四种架构均通过原签名、ABI、来源检查。下载后再对 8 个实际 APK 逐个核对 SHA256SUMS、准确的 HTML 夹具字节、含 startMediaCheck 的页面模块和 DEX 的 OfflineMediaCheck 类标记，8/8 通过。成品门禁已增加两个静态资源的必需条目。未安装到 HK1。
- 自检通过只证明受控样例请求、固定清单内容判断和音频元数据加载；自动检测仍按服务端能力判断，不能将此结果用于转正、发布或认定网页可播放。
- 页面回归使用模拟原生桥验证延迟注入、旧批次成功不串用、证据不全不通过、主动取消及切页取消；不是端到端真机测试。
- 双入口提交 `c1fc62e`：[运行 52777746439](https://github.com/liwei9745/tvbox-lan/actions/runs/52777746439) 的 Android 11 / WebView 83.0.4103.106 仪器结果为 `page=true`、`request=true`、`status=pass`、`-1`；浏览器冒烟、JS 及 Python 测试均通过。自动解析记录不可替代真机实播证据。

### 取消和重试（开发提交 `29c67d3`）

- **独立仪器**：[运行 52882544128](https://github.com/liwei9745/tvbox-lan/actions/runs/52882544128) 的 Android 11 / Google WebView 83.0.4103.106 作业通过。第一实例发起本地加载后立即取消两次，尝试再次启动同一实例；到第二实例完成时，第一实例只有一次完成回调（`firstStatus=cancelled`、`firstCallbacks=1`）。新实例报告 `page=true`、`request=true`、`status=pass`、`elapsedMs=390`、结果码 `-1`。390 ms 是本次检查耗时，不是样例媒体时长或性能承诺。
- **页面与桥接**：运行中替换桥接对象会停止旧检查并提示用户手动重试；页面重新可见时不会自动运行。每次点击使用当前接口。原生耗时使用单调时钟，旧版接口未提供耗时时不显示数字。浏览器模拟接口覆盖重复注入、迟到成功、模拟隐藏和恢复、重复取消及手动重试，不代表实际 Activity 切后台实测。
- **成品**：[构建 52882550248](https://github.com/liwei9745/tvbox-lan/actions/runs/52882550248) 的 mobile 与 TV 各四种 APK 均通过签名、ABI、提交来源和校验值检查。每个包的静音样例 HTML、工作台 HTML、两处入口 JS 和共享自检 JS 均按当前源码逐字节比对。发布作业跳过。
- **边界**：独立仪器不加载 Kotlin 桥和生产工作台，APK 资源一致性也不能代替整包安装运行。首次提交的 Python 回归有一项旧缓存版本断言失败，后续只更新测试契约和说明，要求两处入口加载同一版本的共享模块。

### 整包启动验收（独立于上面的静音样例）

开发分支手动调度 `android.yml`。`app-smoke` 使用只读仓库权限，不继承构建作业的签名环境变量。它下载同次构建的产物，在安装前按 `SHA256SUMS` 检查 mobile、TV 两个同类型的 x86_64 包。仅使用一次性 GitHub 托管 Linux 环境、空白 API 30 模拟器、飞行模式及断开的 Wi-Fi / 移动数据。未授权使用已连接设备。

每版先全新安装，再启动实际 MainActivity；读取模拟器本地工作台的 `/api/runtime` 和 `/api/state`，核对平台、版本、ABI、电视模式和空源列表，同时要求 UIAutomator 在对应包的 WebView 中识别「源总数」与「快速开始」。强制停止该模拟器中的测试应用，重新启动，再次核验。每版结束后卸载，退出时清理临时模拟器。截图仅来自空白模拟器，CI 中保留 7 天。

[首轮 52884198863](https://github.com/liwei9745/tvbox-lan/actions/runs/52884198863) 四次工作台检查完成，但 TV 画面实际为竖屏，不算横屏通过。[复测 52885520983](https://github.com/liwei9745/tvbox-lan/actions/runs/52885520983) 在 TV 安装前遇到系统 `wm help` 返回 255。后续改为检查实际 PNG 的宽高，不仅依据系统设置或 TV 标识。

[最终构建 52886628209](https://github.com/liwei9745/tvbox-lan/actions/runs/52886628209)，提交 `27d9f9a`，Android 11 / Google WebView 83.0.4103.106。8 个 APK 完成构建校验；其中 2 个 x86_64 分包安装运行，4 次启动均通过。发布作业跳过。

| 安装包 | 冷启动 | 停止应用后重启 |
| --- | --- | --- |
| mobile x86_64 | 1080×1920，手机版工作台 | 1080×1920，手机版工作台 |
| TV x86_64 | 1920×1080，电视版工作台 | 1920×1080，电视版工作台 |

[常规回归 52886626000](https://github.com/liwei9745/tvbox-lan/actions/runs/52886626000)：Python 601 项、跳过 61 项；浏览器、JS 与检测中心冒烟通过。模拟器在 Android 构建工作流中实际运行。

这不是 HK1 或 ARM 真机验收。TV 版本使用横置的 API 30 手机模拟器，不代表 Android TV 系统或实体遥控器。手机提示网络不可用符合断网条件；界面层级出现文字不保证所有控件都在首屏可点。此轮整包仅验工作台启动与重启，未从整包点击自检按钮、导入源、实播或验证后台保活。独立仪器结果不能替代这些场景。

### 整包内的本机 WebView 自检

[首次完整交互 52888080374](https://github.com/liwei9745/tvbox-lan/actions/runs/52888080374)，开发提交 `284ab3d`。空白 Android 11 模拟器上分别安装 mobile 和 TV 的 x86_64 分包，重启应用后通过 UIAutomator 定位本应用 WebView 内的「更多 → 浏览器嗅探 → 本机 WebView 自检」。模拟器点按界面控件，不注入脚本、不替换原生接口、不直接调用自检 API。点击前要求显示待检查提示，不能已有成功文案。

- 只接受同一工作台 WebView 中完整的离线成功说明、未验证实际播放提示、与系统当前 WebView 相符的版本和非负毫秒耗时。前后按本机只读接口检查空源列表，解析检测快照须保持一致且初始为空闲、无结果。
- 首轮 Google WebView 83.0.4103.106，手机 862 ms、TV 2210 ms。截图发现 TV 按钮的焦点提示与结果文字紧贴；旧版不支持 flex 间距，后续用明确外边距替代，并覆盖禁用 flex 间距时的焦点避让。
- [间距修正后复验 52889271648](https://github.com/liwei9745/tvbox-lan/actions/runs/52889271648)，提交 `e28b8d9`：8 个包完成构建校验，实际安装 mobile 与 TV 两个 x86_64 包。两版均完成冷启动、停止后重启、页面点按和结果回读。手机 1080×1920，426 ms；TV 1920×1080，1646 ms；系统及两端结果均为 WebView 83.0.4103.106。检查结果与焦点框已分开，空源列表和解析快照未变。耗时是单次记录，不作性能比较。
- [同提交回归 52889269005](https://github.com/liwei9745/tvbox-lan/actions/runs/52889269005)：Python 608 项，跳过 61 项，JS 和浏览器专项通过。普通 push 不跑模拟器，以上整包证据来自手动 Android 工作流。
- **不能外推**：上述结果证明已安装工作台到本机桥接的固定样例路径。不是 Android TV 系统、物理遥控器、HK1、ARM 或真实源播放验收。没有对实际媒体执行嗅探，没有把此结果作为源质量或发布依据。

### 整包内的清单自检与纯遥控路径（提交 `2666875`）

[整包验收 52895438231](https://github.com/liwei9745/tvbox-lan/actions/runs/52895438231) 使用空白断网 Android 11 x86_64 模拟器、Google WebView 83.0.4103.106。8 个 APK 完成构建校验，实际安装手机与 TV 两个 x86_64 分包。发布作业跳过。

| 版本与路径 | 冷启动、停止后重启 | 实际自检与结果 |
| --- | --- | --- |
| mobile x86_64 | 两次均 1080×1920、空源列表 | 重启后点按界面，585 ms；同一应用 WebView 显示完整离线清单通过说明 |
| TV x86_64 | 两次均 1920×1080、空源列表 | 重启后点按，2439 ms；再次冷启动只用方向键，265 ms |

- TV 纯按键路径：顶栏「帮助」→ `LEFT`、`DOWN`、`LEFT`×4 到「更多」→ `RIGHT`×4 选中底栏「更多」→ `CENTER`；抽屉内 `RIGHT`、`DOWN` 选中「浏览器嗅探」→ `CENTER`；`DOWN` 选中「本机 WebView 自检」→ `CENTER`。每次确认前从 UIAutomator 核对唯一焦点、目标区域和启用状态；«浏览器嗅探»还必须位于标题为「更多页面」的右侧抽屉内。焦点不符立即丢弃截图并失败，不改为点按。
- 通过依据为同一应用 WebView 中完整成功文案，含未验证实际播放、当前系统 WebView 版本、非负耗时，以及「离线 HLS / DASH、伪媒体与拒绝检查通过」。另要求 `/api/browser/status` 返回 Android、外部探针未配置、解析桥未配置、不可用且无地址，前后空源列表与解析快照未变。
- 上轮 [52890882670](https://github.com/liwei9745/tvbox-lan/actions/runs/52890882670) 的测试在确认前停止；截图焦点实际在「帮助」。本轮修正验收脚本对嵌套 WebView 中同一焦点的重复计数，增加抽屉范围判定，并调整按键起点。浏览器测试覆盖默认快速链接、无焦点和帮助按钮三种起点；这不是应用界面的大范围导航改造。
- 同提交 [普通回归 52895437205](https://github.com/liwei9745/tvbox-lan/actions/runs/52895437205)：Python 640 项、跳过 71 项；浏览器冒烟含 TV 交互 23 项、清单反例 7 项，JS 和检测中心冒烟通过。普通推送不运行模拟器；本次独立仪器也在手动构建流程先执行并通过。

**结论与边界**：这是已安装工作台 → 本机桥接 → 原生 WebView → 动态合成清单与拒绝反例的整包验收；不是 HK1、ARM 或 Android TV 系统验收，不是实体遥控器兼容性测试，也不是任意网页、在线媒体或真实播放验证。TV 使用横屏手机模拟器。耗时是单次记录，不作性能比较。
### 重跑验收

在功能分支手动调度 `tests.yml`。`android-webview-offline` 仅允许一次性 GitHub 托管 Linux runner；使用临时签名、独立包和空白 AVD，拒绝使用已有 ADB 设备。读取 API、模拟器标志、飞行模式和 WebView provider；未声明任何权限的夹具在禁用网络加载的条件下验证本地静音音频、清单与反例。脚本 `scripts/check_android_webview.sh` 严格检查取消状态、回调次数、重试后的页面和请求、清单及拒绝校验、未实播声明、最终状态、非负耗时及结果码并在退出时关闭模拟器。普通 push 不执行模拟器，不能将跳过当成通过。

## 范围与判据

应用模块 minSdk 24、compile/target 35，未配置 AndroidX 测试 runner 或 androidTestImplementation。为避免加载生产进程，`apps/tvbox-lan-android/app/src/androidTest/standalone/` 独立打包，不走 connectedAndroidTest。系统 Instrumentation 只以自身包为目标，没有 Activity、服务、网络权限或业务依赖。必须使用空白、断网、一次性模拟器，不在 HK1 或用户设备运行。

- 本地资产通过 `loadDataWithBaseURL` 载入，`.invalid` 仅作固定基址和请求标识。CSP 按 SHA-256 固定唯一内联脚本，只允许指定的音频和四个请求路径。WebView 禁止网络、文件、content 访问和页面跳转；原生端只为精确匹配的 GET 子资源提供内存响应，其余请求一律返回 403。页面的 fetch 禁止携带凭据和跟随重定向。无任意 URL、脚本或外部参数入口，不宣称本进程有独立 Cookie 存储。
- `page=true` 要求完成回调、地址和标题匹配；`request=true` 要求实际收到该媒体请求。原生只读表达式检查 `currentSrc`、`paused`、`readyState` ≥ HAVE_METADATA、时长误差小于 0.01 秒，并读取页面清单终态。新版还必须满足下述全部条件。
- `asset-error` 表示夹具缺失，`state-error` 表示 DOM 或求值不符，`media-error` 表示媒体元素报错，`manifest-error` 表示清单、反例或拒绝状态不符，`missing-request` 表示状态符合但未观察到回调。主线程定时 15 秒未完成返回 `timeout`，应结合状态及各项报告定位；进程崩溃或无结果不能算通过。
- API 30 满足 evaluateJavascript（19）、WebResourceRequest 回调（21）和新版导航回调（24）。WebView 83 无需新语法或 AndroidX WebKit，但网络阻断可能早于拦截，未附着窗口的 WebView 也可能不预载；模拟音频只提供完整 WAV，不模拟 Range。失败时保留隔离条件，不放开网络重试。此实验不证明实际播放、视频解码、任意网页、重定向、MSE/blob、DRM 或后台可用性。

### 清单自检 v1 的通过条件

1. 页面动态 `fetch` 四个固定资源。HLS 检查标签与片段名；DASH 通过 XML DOM 检查命名空间、层级和固定表示信息。只验证内置的合成结构，不校验任意清单，不请求或解码片段。
2. 伪媒体必须在返回 200、扩展名和 MIME 均为 HLS 时识别为 HTML 错误页；拒绝样例必须实际读到 403，网络错误不能替代该证据。
3. 原生线程记录四个不同请求，重复请求不能补足缺项。页面、WAV、四个请求及内容判断全部通过才报告 `manifestSuite=1`、`hls=true`、`dash=true`、`rejectedFake=true`、`denied=true`、`status=pass`。这四个布尔值是整套校验通过后的确认，不用于诊断部分通过；取消或失败均不签发。`playbackVerified=false`。仪器另要求结果码 -1 和上次取消仅回调一次。
4. 工作台不接受缺项、版本不明、类型错误或声明已实播的新报告。完全不带新版字段的旧报告仍仅显示 WAV 结果。检查失败或取消不改变源状态。

### 清单自检 v1 实测（开发提交 `4dfdfdb`）

[手动仪器和完整回归 52894509920](https://github.com/liwei9745/tvbox-lan/actions/runs/52894509920) 在断网、空白 Android 11 x86_64 模拟器、Google WebView 83.0.4103.106 上运行。首次取消仅回调一次，新实例报告 `page=true`、`request=true`，上述四项证据均为 `true`，`manifestSuite=1`、`playbackVerified=false`、`status=pass`、结果码 `-1`。单次耗时 896 ms，不是性能承诺。

- 同提交 Python 631 项、跳过 71；独立 Chromium 作业中 TV 交互 23 项，固定清单页面 7 项均通过。后者覆盖正常结果、HLS 返回 HTML、非 MPD XML、伪媒体变真清单、拒绝误返 200、请求失败、有效清单却返回 404。[普通推送 52894506959](https://github.com/liwei9745/tvbox-lan/actions/runs/52894506959) 也通过；普通推送不运行模拟器。
- JVM 另验证请求方法、主框架、路径、参数、重复请求与新实例状态。此轮 Android 仪器使用共享 Java 与实际页面，不包含工作台 Kotlin 桥。工作台的报告处理通过模拟桥验证；`4dfdfdb` 验收时尚未完成新版 mobile / TV 整包与 HK1 或 ARM 真机验收，后续整包结果见下文。无真实源或公网网页输入，不验证 HLS / DASH 解码、实播或通用在线探测。

## 离线复现

在上述 standalone 目录运行 PowerShell，使用空的 build 目录、JDK 和已安装的 SDK 35。每步检查退出码，失败即停。

```powershell
$a = "$env:ANDROID_HOME/platforms/android-35/android.jar"
$b = "$env:ANDROID_HOME/build-tools/35.0.0"
New-Item -ItemType Directory -Path build/classes,build/assets/diagnostics -Force | Out-Null
Copy-Item ../../main/assets/diagnostics/probe.html build/assets/diagnostics/
javac --release 8 -classpath $a -d build/classes OfflineProbe.java ../../main/java/com/liwei9745/tvboxlan/OfflineMediaCheck.java ../../main/java/com/liwei9745/tvboxlan/OfflineManifestProbe.java
& "$b/aapt2.exe" link -I $a --manifest AndroidManifest.xml -A build/assets -o build/probe.apk
jar cf build/classes.jar -C build/classes .
& "$b/d8.bat" --lib $a --min-api 24 --output build build/classes.jar
jar uf build/probe.apk -C build classes.dex
& "$b/zipalign.exe" -f 4 build/probe.apk build/aligned.apk
& "$b/zipalign.exe" -c 4 build/aligned.apk
& "$b/aapt2.exe" dump xmltree build/aligned.apk --file AndroidManifest.xml
```

早期 Windows 本地编译使用已有的 tvbox-apk-verifier-sdk 中的 android-35/android.jar 与 SDK Build Tools 35.0.0。JDK 25 提示 Java 8 目标过时；编译、链接、DEX、对齐检查成功。清单反查包名与 targetPackage 均为 `org.example.offlineprobe`，没有 uses-permission。未签名、未安装。`Get-Command emulator -ErrorAction SilentlyContinue` 无结果，`Test-Path "$env:USERPROFILE/.android/avd"` 为 False，未发现可用隔离模拟器。

如需本地复验，仅在经批准的离线 API 30 空白模拟器中，以专用测试密钥通过 apksigner 签名并验证后，使用明确的模拟器序列号安装测试包。先通过 `adb -s emulator-5554 shell dumpsys webviewupdate` 核实实际 provider 为 83.x（示例序列号须替换并确认），再执行 `adb -s emulator-5554 shell am instrument -w org.example.offlineprobe/.OfflineProbe`。记录实际 API、provider 版本及上述全部返回字段，销毁一次性模拟器。其他版本结果单列，不可代替 83.x。

## 随包 GeckoView 独立实验（不并入正式包）

为评估系统 WebView 旧版或缺失时的替代方案，另建独立 x86_64 GeckoView 128.0.3 调试 APK 与手动 GitHub 托管模拟器验证，不改正式 Gradle 依赖。前一轮 [52903474199](https://github.com/liwei9745/tvbox-lan/actions/runs/52903474199) 已用独立引擎通过 HLS / DASH、HTML 伪媒体、403 和五条固定请求，页面渲染「GeckoView fixture: PASS」，observed UA 为 Firefox 128（系统仍安装 WebView 83）。

[直接路径白名单实验 52905227584](https://github.com/liwei9745/tvbox-lan/actions/runs/52905227584) 加入随包 Manifest V2 WebExtension，以 `webRequest.onBeforeRequest` 阻塞模式仅允许精确回环 URL。页面主动请求同源但未授权的 `/blocked.m3u8`，扩展在网络栈前取消并回传路径；服务器本来会对此返回 200 HLS，但实际未收到（`unexpected=0`）。[重定向验证 52906606889](https://github.com/liwei9745/tvbox-lan/actions/runs/52906606889) 增加允许首跳 `/redirect.m3u8` 返回 302 到未授权 `/blocked-redirect.m3u8`，扩展在第二跳再次拦截。[多通道验证 52907652938](https://github.com/liwei9745/tvbox-lan/actions/runs/52907652938) 再加入未授权 WebSocket `ws://127.0.0.1:46761/blocked.ws`，三条拦截路径与允许请求均通过。

[全生命周期验证 52909993864](https://github.com/liwei9745/tvbox-lan/actions/runs/52909993864) 保持正常路径三类拦截通过（4206 ms，含 1500 ms 测试等待）。正常加载前须查询扩展列表并确认固定 id 与 `enabled=true`；固定故障开关验证扩展缺失返回 `policy-unavailable`（`policyReady=false`），就绪后被禁用返回 `policy-disabled`（`policyReady=true`），两者均 `pageStarted=false`、`requested=`、`unexpected=0`，未加载页面。新增运行中场景：页面只加载了允许的 `/probe.html` 后注入禁用，页面暂时等待 1500 ms；原生每 150 ms 查询扩展并在 1543 ms 返回 `policy-disabled-midrun`、关闭会话，`requested=probe.html`、`unexpected=0`，禁止目标均未到达服务器。截图里浏览器旧帧仍显示 running，原生区域显示失败。

这是**独立引擎固定样例和硬编码白名单**证据，不是正式工作台、HK1 / ARM、公网页面或真实播放验收；直接 HTTP、同源 302 与 WebSocket 阻断、加载前缺失/禁用保护，以及有暂停窗口的固定样例运行中禁用中止均已通过。**运行中测试依赖 150–300 ms 轮询和 1500 ms 页面等待，不能保证任意持续活跃页面或扩展进程崩溃时没有竞态窗口。** 同样未验证公网 TLS、跨域多跳重定向、WebRTC/下载等其他通道和用户授权后的完整在线隔离。实验 APK 仅 x86_64、86.65 MiB，包含内核但不含正式应用的 Python / Node / 多架构资源；本次正常场景采样主进程、`:tab13`、`:gpu` 合计 PSS 286.3 MiB、RSS 670.2 MiB（无扩展基线 269.6 MiB；早期策略单次采样 284.1～288.5 MiB，波动明显）。同提交 Python 647 项、跳过 71。最新版 162 要求 compileSdk 37.2，当前选用 128 仅为工具链兼容实验；不能把该旧版直接作为长期在线内核。

完整复现、权限、体积、内存数据和限制见 [GeckoView 随包引擎实验](../.planning/spikes/002-geckoview-probe/README.md)。该实验由 `tests.yml` 的手动 `gecko_spike` 输入按需调用，普通推送与正式构建不启用；下一步若推进在线模式，仍需当前维护内核、扩展进程崩溃等运行中竞态的处理、用户授权/撤销、DNS 与跨域重定向复核、WebRTC/下载等其他通道的取消和证据脱敏。

## 解析检测证据（Phase 11 首批）

两处入口共用同一套显示逻辑：检测中心 → 高级工具 → 浏览器嗅探，以及独立的浏览器嗅探页。自检仅在用户主动触发后运行；收起卡片、切换页面或退到后台时取消。页面回归使用模拟接口，覆盖同一批数据的两处汇总、结果、日志、取消与迟到响应；不触发真实扫描。

`GET /api/parsecheck` 在读取结果时增加 `evidence`，保留旧 `status`，不回写历史、不改变转正。`playbackVerified` 始终为 `false`，表示这条解析记录不能证明实播，而非断言这个源无法播放。实际设备实播证据仍由 `validation_evidence` 单独维护。

| level | 依据与显示 |
|---|---|
| `media_found` | 解析桥返回非空候选地址，或浏览器成功且有媒体记录；标记「未验证实际播放」 |
| `environment_unavailable` | 当次有探针或浏览器不可用的明确记录；不据此判源失效 |
| `inconclusive` | 媒体不足、超时、繁忙、地址受限，或旧记录证据不充分 |
| `unsupported` | 该源类型不支持当前解析检查 |
| `failed` | 检测步骤失败，并非自动转为失效源 |

离线实验与本机自检不替代在线业务能力，也不会将地址转交局域网设备。协同功能需另行建立配对、明确授权、撤销和证据归属机制。
# Android 内置浏览器探针：本机方案与随包内核评估

基线 `d81b684`，2026-12-31。研究问题：在手机和电视上，现有离线自检能否直接替代电脑或 NAS 的浏览器回退？

**不能直接替代。建议把探针逻辑随 APK 交付，默认使用独立的系统 WebView 实例。** 如果要求探测内核也随 APK 更新，另做 GeckoView 实验包。旧 WebView 83 只运行固定离线样例，不能把它当作安全的任意网页加载器。本报告没有启用在线探测。

## 已验证的范围

- [Android 原型记录](../../../docs/Android受控WebView原型.md)和[整包测试](https://github.com/liwei9745/tvbox-lan/actions/runs/52889271648)：Android 11 x86_64 模拟器、Google WebView 83.0.4103.106；手机和横屏 TV 版均可通过工作台点按触发原生自检。不是 HK1、ARM、实体遥控器或真实播放验证。
- [OfflineMediaCheck](../../../apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/OfflineMediaCheck.java) 阻断网络、文件和 content，只给固定请求返回 1 秒静音 WAV；核对请求、暂停状态、元数据、时长。没有加载源页面。不能把此通过记为在线探针可用。
- [后续分支运行](https://github.com/liwei9745/tvbox-lan/actions/runs/52890882670)：构建和手机自检通过，TV 冷启动通过，但首次确认前检查得到两个焦点匹配，已停止。该次 TV 未触发自检，不能推断内核失败或遥控流程成功。

## 断网对照实验

从仓库根目录使用项目 Python 测试环境运行 `python -B .planning/spikes/001-android-probe/observe.py`。脚本用临时数据目录和 Android 运行标志，模拟已满足资格的首页、详情、播放结果，拦截请求和快照写入。末尾断言没有调用 socket connect 或 DNS。观察值用于记录基线，不是要求新版本继续保留这些行为。

| 场景 | 手机和 TV 的共同观察 | 对设计的影响 |
|---|---|---|
| 仅查询状态 | 尝试 `172.17.0.1:18093/health`，不带页面地址 | 应读取本机能力，不应默认查询 Docker 主机 |
| 已取得合成播放页，解析桥不可达 | 先构造 `172.17.0.1:18092/parse`，查询参数包含完整合成地址，再尝试上述健康检查；未调用 `/sniff` | 禁用未授权外部请求；40 秒和 5 秒是超时参数，不是实测耗时 |
| 两个地址均为空 | 没有网络调用，但解析步骤仍构造相对地址，错误含编码后的地址片段 | 需要显式跳过，不是简单置空或指向死端口 |
| 模拟健康响应 | 同样 `ok=true`，WebView 且 `playwright=false` 被拒，Chromium 且 `playwright=true` 通过 | 单列本机能力；不要谎报 Playwright |
| 解析快照 | 截获的序列化内容保留完整合成 `play_url`，包括查询参数 | 结果写入前使用字段白名单；错误、事件和 API 回读也要脱敏 |

这是对 Python 请求构造与序列化的测试，**不是 Android 抓包，没有证据表明真实地址已发送**。无可用探针时为 `weak / environment_unavailable / probe_unavailable`，`playbackVerified=false`。不能据此判源失效。

定位：[Android 启动](../../../apps/tvbox-lan-android/app/src/main/python/tvbox_boot.py)没有覆盖这两个默认地址；[服务端](../../../admin/admin.py) 的 `browser_probe_status`、`_parsecheck_one`、`_parsecheck_browser_fallback`、`save_parsecheck` 分别负责可用性、解析、回退及快照。已有浏览器子结果的脱敏不覆盖整个解析记录。

## 内核选择

| 方案 | 能提供什么 | 决定 |
|---|---|---|
| 独立 Android WebView | 应用内运行，不需配对电脑、NAS、独立浏览器应用或 ADB；依赖设备可用的 WebView 提供程序 | 默认。先做离线多样例，旧版不放开外网 |
| GeckoView | 可将探测内核随 APK 分发，不受系统 WebView 版本直接支配 | 作为可选实验版。工作台本身仍使用系统 WebView；仅替换探针不能解决系统 WebView 缺失 |
| [Playwright Android](https://playwright.dev/docs/api/class-android) | 实验性 Android 自动化，官方要求授权的 ADB 等外部条件 | 不作为 APK 内置引擎，不为此开启调试或移植桌面二进制 |

[AOSP WebViewClient](https://raw.githubusercontent.com/aosp-mirror/platform_frameworks_base/master/core/java/android/webkit/WebViewClient.java) 说明 `shouldInterceptRequest` 不覆盖 blob、javascript 和后续重定向；回调不在 UI 线程。[WebResourceRequest](https://raw.githubusercontent.com/aosp-mirror/platform_frameworks_base/master/core/java/android/webkit/WebResourceRequest.java) 没有响应体、响应状态、响应 MIME 或 POST 正文。能看到某次请求，不等于能拿到最终响应。MSE 的 blob 引用不能当作可复用媒体地址；未观测到流也不等于不可播。

### 随包引擎的实际成本线索

Mozilla Maven 同版 `162.0.20261218144139` Gradle 元数据。以下是 AAR 文件的声明大小（字节除以 1,048,576），**不是** APK 增量、安装占用或运行内存。

| 官方构件 | 字节 | MiB |
|---|---:|---:|
| [geckoview-armeabi-v7a](https://maven.mozilla.org/maven2/org/mozilla/geckoview/geckoview-armeabi-v7a/162.0.20261218144139/geckoview-armeabi-v7a-162.0.20261218144139.module) | 91037705 | 86.8 |
| [geckoview-arm64-v8a](https://maven.mozilla.org/maven2/org/mozilla/geckoview/geckoview-arm64-v8a/162.0.20261218144139/geckoview-arm64-v8a-162.0.20261218144139.module) | 94011155 | 89.7 |
| [geckoview-x86_64](https://maven.mozilla.org/maven2/org/mozilla/geckoview/geckoview-x86_64/162.0.20261218144139/geckoview-x86_64-162.0.20261218144139.module) | 99211771 | 94.6 |
| [geckoview](https://maven.mozilla.org/maven2/org/mozilla/geckoview/geckoview/162.0.20261218144139/geckoview-162.0.20261218144139.module) | 251108842 | 239.5 |

项目[构建配置](../../../apps/tvbox-lan-android/build.gradle)使用 Kotlin 插件 1.9.24、AGP 8.6.0；该构件声明 Kotlin stdlib 2.4.21、AndroidX Core 1.19.1、Media3 等依赖。需隔离验证仓库来源、元数据兼容、minSdk 24 / compileSdk 35、各 ABI 原生库与 [MPL 2.0 等分发要求](https://maven.mozilla.org/maven2/org/mozilla/geckoview/geckoview-armeabi-v7a/162.0.20261218144139/geckoview-armeabi-v7a-162.0.20261218144139.pom)。版本差异是风险，不是已证明编译失败。
[GeckoRuntime](https://raw.githubusercontent.com/mozilla-firefox/firefox/main/mobile/android/geckoview/src/main/java/org/mozilla/geckoview/GeckoRuntime.java) 每进程仅一个实例，[会话设置](https://raw.githubusercontent.com/mozilla-firefox/firefox/main/mobile/android/geckoview/src/main/java/org/mozilla/geckoview/GeckoSessionSettings.java) 有私密模式和上下文区分。仍需实测资源观测覆盖、会话清理、冷启动、峰值内存、进程回收、安装增量及内核补丁更新；不能由 Maven 清单推断 HK1 可用。

## 建议的实现与停止条件

1. **先消除默认外发和记录风险。** Android 明确区分未配置、本机、已授权协同。未授权时跳过外部解析、健康检查和嗅探；桌面与 Docker 保留原有行为。对未配置、取消、受限、无媒体分开判定。只留引擎、类型、耗时、计数、脱敏原因，不存原始地址、请求头、Cookie、页面正文；不擅自迁移或清除旧记录。
2. **只允许本机前台发起。** 工作台只提交固定样例 ID；原生端用非导出组件和专用进程承载单个任务。已有 `:server` 通过应用内受限 IPC 收取带任务 ID 的结构化结果，不新增可被局域网调用的任意 URL 接口。重复点击报忙；退出、取消、超时或渲染进程消失时释放实例、只回调一次，丢弃迟到结果。不得绑定工作台的 JS 桥、文件选择、权限、登录态或下载。
3. **先离线验证。** 禁网、只响应合成域名和固定资源。覆盖静音 WAV、HLS/DASH 清单、动态 fetch、伪装成媒体的 HTML、空响应、拒绝、超时、取消和重试。分别记录自检、请求候选、受控响应内容、元数据、实际播放；后缀或 MIME 单独不足，清单验证不是解码；本阶段全部 `playbackVerified=false`。不改源、不转正、不发布。
4. **隔离能力必须实测。** API 28+ 的 [WebView 数据目录](https://raw.githubusercontent.com/aosp-mirror/platform_frameworks_base/master/core/java/android/webkit/WebView.java) 要在探针进程任何 WebView 初始化前独立设置；[多配置文件](https://raw.githubusercontent.com/androidx/androidx/androidx-main/webkit/webkit/src/main/java/androidx/webkit/WebViewCompat.java) 仅运行时能力支持才使用。不同进程不等于不同 UID 或网络隔离。不能验证会话独立时只做封闭样例，不能清理工作台 Cookie 来模拟隔离。
5. **在线模式另设放行条件。** 先考虑将用户授权测试页和资源通过受控原生客户端验证后供离线 WebView 使用，明确这不等于通用网页浏览。若需真实联网，必须能约束每一跳目的地址、DNS、重定向、子资源和非 HTTP 通道，拒绝回环、内网、链路本地及非授权域名。[代理](https://raw.githubusercontent.com/androidx/androidx/androidx-main/webkit/webkit/src/main/java/androidx/webkit/ProxyController.java) 是进程级功能，[默认规则](https://raw.githubusercontent.com/androidx/androidx/androidx-main/webkit/webkit/src/main/java/androidx/webkit/ProxyConfig.java) 存在隐式绕过；不能仅凭请求回调、代理或独立进程证明安全。无法证明则不加载。旧 WebView 83 固定离线，后续仅限用户明确授权的测试环境。
6. **验收分层。** 先验证手机和 TV 两种运行配置下零未授权请求、快照不含敏感标记以及非 Android 回归；再验双版 x86_64 整包和新旧 WebView。ARMv7 / ARM64 的设备稳定性、HK1 的内存和遥控器操作另行授权验证。随包方案只有在这些指标对比后再决定是否纳入发行。

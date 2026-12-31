# GeckoView 随包引擎实验

**状态：构建与验证中，不是正式 Android 应用依赖。** 本实验检查 GeckoView 能否作为独立于系统 WebView 的内置探针内核，在一次性断网 Android 11 x86_64 模拟器上执行固定页面、JavaScript 动态请求、HLS / DASH 结构识别与伪媒体反例。

## 与正式应用的隔离

- 位于独立 Gradle 工程，包名 `org.example.geckoprobe`，只构建 x86_64 实验包；正式 `apps/tvbox-lan-android` 构建文件无 GeckoView 依赖。
- 只由 `.github/workflows/android-gecko-spike.yml` 手动触发，`contents: read`，无发布、标签触发、秘密变量或生产签名。
- 实验 APK 声明 INTERNET 仅用于应用内回环样例服务器（`127.0.0.1` 随机端口）；服务只响应固定 HTML、HLS、DASH、伪 M3U8 与 403，录制到的路径须完全匹配。模拟器同时开启飞行模式并关 Wi-Fi/移动数据。
- 固定页面无地址输入框、原生 JS 桥或任意导航；唯一内联脚本由 CSP SHA-256 锁定且 `connect-src 'self'`。实验使用私密模式的 GeckoView 会话。
- 这些约束只说明**固定样例实验**的范围，不代表任意网页在线探针已获隔离：引擎仍能访问循环地址，正式在线探测还需要请求级出口控制、重定向、DNS 与证据脱敏。

## 版本选择依据

2026-12-31 查询 Mozilla Maven：最新 `162.0.20261218144139` 的 AAR 要求 `minCompileSdk=37.2`，项目的 compileSdk 35 / AGP 8.6.0 不兼容。`128.0.20240725162350` 要求的最小 compileSdk 或 metadata 与项目兼容，Gradle 元数据声明 Kotlin stdlib 1.9.24、AndroidX Core 1.13.1（与项目相同）；其 `BuildConfig.MIN_SDK_VERSION=21`、`MOZ_APP_VERSION=128.0.3`。这些是制品元数据，不代替运行实测。

x86_64 AAR 声明文件大小 81,087,060 字节；不是 APK 增量。实验 APK 的实际大小由 CI 记录。

## 设计

`FixtureServer` 在应用进程内绑定 127.0.0.1 随机端口，只响应五个固定路径。`MainActivity` 用私密模式 `GeckoSession` 加载 `/probe.html`，页面动态 `fetch` 四个响应，按标签/XML 结构识别 HLS 与 DASH、把带 HLS MIME 的 HTML 判为伪媒体并验证 403。页面以标题回报状态；原生另核对五个请求均已收到且没有未知路径，才将 `status=pass` 写入应用私有结果文件。只有约 60 秒超时或引擎崩溃/缺失才失败。与正式探针不同，本实验不加载媒体元素、不测试音频时长。

## 运行方式（仅 GitHub 托管 runner）

新工作流在合入默认分支前不能直接按文件名调度，因此开发分支通过现有手动入口按需调用：`gh workflow run tests.yml --ref feat/browser-runtime-gates -f gecko_spike=true`。普通推送不会把 `gecko_spike` 设为 true，不调用本实验；合入默认分支后也可直接手动调度 `android-gecko-spike.yml`。工作流安装 Android 35 工具链、Gradle 8.7，于独立目录执行 `gradle assembleDebug`，随后验证 APK 包名不是正式应用，创建空白 API 30 x86_64 AVD、开启飞行模式安装并启动，读取 `run-as` 结果、截图和系统 WebView provider 记录，退出时终止模拟器。普通推送不执行本实验，也不产生正式发行。

静态契约：`python -B tests/test_geckoview_spike.py`。Java 源码可在临时目录以 `android-35/android.jar` 和 AAR 的 `classes.jar` 编译；实际加载、渲染与 JS 结果只能由模拟器产出。

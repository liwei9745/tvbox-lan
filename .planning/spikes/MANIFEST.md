# Spike Manifest

## Ideas

### android-local-probe

研究 TVBox-LAN 手机与 TV 版在设备本机运行浏览器探针的可行性，区分自带探测逻辑和自带内核。

**Requirements:**

- 优先研究 Android；不改真实源，不操作用户设备，不部署、发布。
- 模拟请求、模拟器整包、ARM 真机和实际播放分别记录。
- 系统 WebView 是默认离线路线；随包 GeckoView 单独实验，不直接把新依赖加入正式包。

## Spikes

| # | Idea | Name | Type | Validates | Verdict | Tags |
|---|---|---|---|---|---|---|
| 001 | android-local-probe | [Android 内置浏览器探针](001-android-probe/README.md) | standard | 离线自检能否直接承担 Android 解析回退？ | 不能直接替代；断网复现默认外部请求构造 | Android, WebView |
| 002 | android-local-probe | [GeckoView 128 随包引擎实验](002-geckoview-probe/README.md) | standard | 独立内核能否在断网模拟器执行固定动态清单检查？ | 通过固定回环样例、HTTP/同源302/WebSocket 白名单及加载前与暂停样例运行中扩展撤销保护；APK 86.65 MiB、策略 PSS 约 286–288 MiB；未并入正式包 | Android, GeckoView, WebExtension, x86_64 |
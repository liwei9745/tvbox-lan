# Spike Manifest

## Ideas

### android-local-probe

研究 TVBox-LAN 手机与 TV 版在设备本机运行浏览器探针的可行性，区分自带探测逻辑和自带内核。

**Requirements:**

- 优先研究 Android；不改真实源，不操作用户设备，不部署、发布。
- 模拟请求、模拟器整包、ARM 真机和实际播放分别记录。

## Spikes

| # | Idea | Name | Type | Validates | Verdict | Tags |
|---|---|---|---|---|---|---|
| 001 | android-local-probe | [Android 内置浏览器探针](001-android-probe/README.md) | standard | 离线自检能否直接承担 Android 解析回退？ | 不能直接替代；断网复现默认外部请求构造 | Android, WebView, GeckoView |

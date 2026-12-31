---
spike: "003"
idea: android-local-probe
name: android-playback
type: standard
validates: "固定的四秒无声视频，在离线环境中能否区分首帧、连续推进、提前结束与正常收尾？"
verdict: PARTIAL
related: ["001", "002"]
tags: [Android, Media3, ExoPlayer, offline]
---

# 003 · Android 本机视频验证：先把“有画面”和“播完了”分开

**建议：保留系统 WebView 做离线探针；下一步用独立、无网络权限的 Media3 实验包验证固定视频，不把 GeckoView 当作播放器升级，也不改 v0.6 候选包。** 接口足以设计验证；本次仅在电脑上解码了自制视频、用模拟事件测试了判定逻辑。没有运行 Android 播放器，不能宣称 Android 已播、画面持续可见、设备兼容或资源已回收。

## 验证问题与边界

基线 `feat/browser-runtime-gates@43fbf5f`。如果半段样例既有首帧又有递增时间戳，只看这些就会误判。分别记录 **请求/清单 → 首帧 → 持续进度 → 达到预期结尾**，另记终止原因和清理结果。各级不互相替代。即使将来离线视频确实播完，也只证明该样例在该环境可播；真实源仍是 `playbackVerified=false`，不写健康、解析快照、转正或配置。

## Research · 方案对照

| 方案 | 有哪些证据 | 不足与决定 |
| --- | --- | --- |
| [系统 WebView 探针](../001-android-probe/README.md) | [后续整包记录](../../../docs/Android受控WebView原型.md) `2666875` / #52895438231：8 包校验，断网 API 30 x86_64、WebView 83，安装手机与横屏 TV 两包。[自检](../../../apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/OfflineMediaCheck.java) 要求静音 WAV **暂停**、请求及约 1 秒时长；[仪器断言](../../../apps/tvbox-lan-android/app/src/androidTest/standalone/OfflineProbe.java) 检查取消一次回调、HLS/DASH、伪媒体、拒绝与未实播。 | 不含视频首帧或连续解码；依赖系统提供程序。保留默认，不把清单里的分片名当作可播视频。 |
| [独立 GeckoView 128.0.3](../002-geckoview-probe/README.md) | #52909993864：固定回环动态清单、HTTP/302/WS 白名单和限定撤销场景；x86_64 调试 APK 86.65 MiB，三进程合计 PSS 单次 286.3 MiB。 | 不是视频播放测试、峰值或正式包增量。引擎补丁、扩展维护和授权边界复杂，不能替代现有工作台。 |
| Media3 / ExoPlayer | 原生视频渲染事件、播放位置和错误码可独立观测；不用把网页或候选地址送进播放器。 | 不是网页解析器；本次只做代码评估与模拟。优先验证单个内存 MP4，暂不引入流媒体模块、外部解码器或后台服务。 |

前两项是仓内历史记录，不是本轮重跑。下列接口以 AndroidX **1.5.1** 源码为参照，不是发行选版或新增依赖。

## 如何复现与观察结果

从仓库根执行。JDK 17+ 源文件模式；Python 3、含 libx264 的 FFmpeg 与 ffprobe 在 PATH 中。两个实验**独立**，Java 不读取 Python 的输出。没有 URL、媒体文件参数、临时视频、设备访问或联网步骤。

```text
python -I -B .planning/spikes/003-android-playback/fixture.py
java -XX:-UsePerfData --source 17 .planning/spikes/003-android-playback/PlaybackModel.java
```

1. [fixture.py](fixture.py)：由 `testsrc2` 在内存生成 160×90、10 fps、4 秒、无音轨、H.264 Baseline、分片 MP4，硬上限 256 KiB。ffprobe 只读管道，核对单一视频轨、解码帧数及逐帧 PTS。Python 3.13.7 / FFmpeg、ffprobe 8.0 实测 47,652 字节，SHA-256 `e5ca74e700dc62499fb71e4910b67926fd9877f380193114f23491b4c8d62d2b`。不同编码器构建可能产生不同字节，跨版本比较以轨道和时间戳为准；将来实验包装入固定字节时另锁摘要。
2. [PlaybackModel.java](PlaybackModel.java)：JDK 25.0.2、`--source 17` 实测 **28 条模拟轨迹**，退出码 0。每行 `mock` 输出相对毫秒、首帧时刻（−1 表示无）、最后采样位置、末段进度、终态、清理和模型判断。只允许一条完整正例，其余均不接受；每条断言释放钩子只执行一次，迟到事件不能改写结果。日志时间是注入值，非性能数据。

| 反例或对照 | 本轮观察 | 对判定的影响 |
| --- | --- | --- |
| 完整片 / 只留前两个完整分片 / HTML 假视频 | 主机分别解出 40 帧（0–3900 ms）、20 帧（0–1900 ms）、0 帧 | 半段也能连续推进；要检查预期终点，不能只看首帧、首秒或自然结束。 |
| 模拟首帧 100 ms，末采样 3500 ms，4100 ms 收到结束 | 结束位置 4000 ms 接受；3600 ms 拒绝；过旧样本拒绝 | 首帧、推进、结尾三项独立。无首帧、停滞、暂停、位置跳变、重复首帧、时钟回退和采样空窗也拒绝。 |
| 模拟取消、超时及重试 | 进度充分后取消仍不接受；10 秒边界的结束事件按超时；上一轮迟到首帧不能补下一轮 | 一轮一个对象；需另验 Android 定时器与生命周期。 |
| 模拟释放异常 | 已到结尾但释放期间回调 1003 → `CLIP_ENDED / ERROR`；取消后释放抛异常 → `CANCELLED / THREW` | 原因与清理分栏，二者都不接受。正常返回也不等于已证明无泄漏。 |

## Android 对接设计（未构建、未实测）

1. **固定输入**：独立包、前台单任务，不复用正式进程、服务、JS 桥、Cookie 或数据库。合并清单须检查无网络、媒体库、存储等权限；不接外部 Intent 数据。只读内置、限长、验摘要的合成字节。用 [ByteArrayDataSource](https://raw.githubusercontent.com/androidx/media/1.5.1/libraries/datasource/src/main/java/androidx/media3/datasource/ByteArrayDataSource.java) 的 `UriResolver` 对唯一内部标识做全等检查，否则抛 `IOException`；字节数组构造器本身忽略 URI。以该工厂创建 [ProgressiveMediaSource](https://raw.githubusercontent.com/androidx/media/1.5.1/libraries/exoplayer/src/main/java/androidx/media3/exoplayer/source/ProgressiveMediaSource.java)，显式 `setMediaSource`，不走默认网络工厂；无 DRM、字幕、广告和重定向。
2. **首帧和时钟**：在 [ExoPlayer](https://raw.githubusercontent.com/androidx/media/1.5.1/libraries/exoplayer/src/main/java/androidx/media3/exoplayer/ExoPlayer.java) 的同一应用 Looper 注册 [Player](https://raw.githubusercontent.com/androidx/media/1.5.1/libraries/common/src/main/java/androidx/media3/common/Player.java) 监听器，绑定已创建、可见且固定的 Surface，`prepare()` 后 `play()`。只认本轮 `onRenderedFirstFrame`，不认 `STATE_READY`、时长或网页事件。首帧可能因重置输出重发，换面、跳转、`onPositionDiscontinuity`、变速或换片直接中止本轮。首次渲染不证明屏幕可见，也不证明后续每一帧都更新。
3. **进度**：正常播放没有逐步进度回调。用单调时钟和约 500 ms 定时采样 `isPlaying`、`getCurrentPosition()`；非播放或停滞重置连续段。当前试验阈值为相邻 250–750 ms、至少两次正增量且累计 ≥900 ms，拒绝倒退和超出时钟容差的快跳。`STATE_ENDED` 时停止采样，独立读终点（勿先送入一次暂停样本）；要求最近一次有效位置 ≥3500 ms、距结束 ≤750 ms、总耗时 ≥3900 ms、终点 4000±50 ms。阈值只适用这个 1× 样例，调度拥塞可误拒，尚需校准。
4. **异常与退出**：按 [PlaybackException](https://raw.githubusercontent.com/androidx/media/1.5.1/libraries/common/src/main/java/androidx/media3/common/PlaybackException.java) 选定错误码区分资产 I/O、容器解析、解码器启动、格式/能力、解码中断、视频处理、播放器超时与未知；未识别的错误不通过，不记录异常原文。准备前启动独立 10 秒总期限，到期调用 `tick`，每次处理事件也复核时间；主线程卡死需外层测试超时兜底。返回、取消、失焦退后台、Surface 丢失或组件销毁时终止；重入报忙；取消不自动重试。
5. **释放**：先锁定业务终态、撤销计时与采样，再在原 Looper 调 `release()`。[ExoPlayerImpl.release](https://raw.githubusercontent.com/androidx/media/1.5.1/libraries/exoplayer/src/main/java/androidx/media3/exoplayer/ExoPlayerImpl.java) 可在返回前向监听器发送超时错误；过早移除监听会漏报。保留清理观察直到返回，再断引用、释放自行持有的 Surface（不释放系统所有的 Surface）、只发一次脱敏结果。回调异常、抛错、释放未返回或进程中断都不能标为清理成功。

## 尚未验证与下一步门槛

- **实播**：本轮 PATH 中无 Gradle、emulator，未配置 SDK 环境变量；未构建 APK，未操作模拟器或真机。先在断网、可丢弃 x86_64 AVD 上测上述正反例，记录播放器事件、Surface 有效期、两次不同画面、帧统计、超时/取消/重启、释放与零外部请求。音轨、HLS/DASH 分片、长时播放及真实源均未测，不以这个样例推断。
- **内存与包体**：同一工具链、ABI、签名和压缩设置，比较空壳、仅样例、样例加播放器三包的 APK 字节和安装占用；同环境记录空闲、解码峰值、释放后及连续 20 轮后 PSS、图形缓冲和编解码器占用。小样例大小不代表解码内存；无 Media3 APK 增量、峰值或泄漏结论。
- **维护与 ARM**：[正式构建基线](../../../apps/tvbox-lan-android/app/build.gradle) minSdk 24、compileSdk 35，三 ABI。重新选择维护中的同版 Media3 模块，核对 AGP、AndroidX、传递依赖、许可、合并权限及 `UnstableApi` 变动。ARMv7 地址空间、ARM64 厂商 MediaCodec、低内存电视盒、驱动与 Surface 重建均不能由 x86_64 外推。ARM 与实体遥控验收需另行授权。
- **交互**：将来只允许本机显式发起，双主题、48 dp 以上触控、方向键可取消，返回后还焦。显示“正在检查离线样例 / 已取消 / 样例未播完”，不抢焦、支持减少动效与读屏；无证据时显示“尚未验证”，不把样例状态写成源可用。

本目录可独立移除；不修改共享研究索引、正式依赖、权限、打包配置或回归门禁。

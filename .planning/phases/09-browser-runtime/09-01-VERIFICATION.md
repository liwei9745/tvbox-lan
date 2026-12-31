# Phase 9A — 自包含浏览器成品验收（2026-12-30）

## 目标与非目标

- 用户直接启动 Windows/Linux/macOS 的随包服务端，不依赖系统 Python、Node 或 Chrome 来运行浏览器探针。单独注册的外部探针保持原配置，显式关闭优先。
- 本阶段不把“发现媒体”当作已播放；不改源配置或转正规则。Android 受控能力实验独立于桌面运行时；生产端暂不宣称支持浏览器回退。

## 问题与修复

v0.5.0 run 52469974803 的五个桌面/独立任务都在下载后才设置浏览器目录，复制时报告 `no bundled browser runtime`。现在预先设置缓存，强制复制，并阻止缺失运行时的成品通过。冻结程序提供 `--browser-probe --print-health` 和 `--browser-selftest`；后者用离线 Chromium 执行自有 JS、验证 DOM。服务端管理本机探针，默认使用独立回环端口、临时令牌、父进程管道；进程退出后受限频重启。Electron 和启动脚本不再调用系统 Python。

## 分层证据

- 源码及集成：本地 `python -B -m unittest discover -s tests -p "test*.py"`，指定 Playwright 隔离缓存后 478 项通过。
- Windows x64：在临时目录从受控项目文件打包（Python 3.13，PyInstaller 6.22.3，Playwright 1.60.0，Chromium headless shell 148.0.7778.96）。`scripts/verify_bundled_probe.py` 清除浏览器路径和开发依赖路径，在独立工作目录检查成品：探针健康、离线浏览器 JS/DOM、主程序自动拉起探针、主程序退出后端口释放通过。此项是开发机上的隔离验证，不等于全新系统或最终安装器。
- 运行 52764649252：Docker AMD64 和 ARM64 均以原生 CPU、无网络容器启动 Chromium 161.0.8219.4，离线脚本、布局和截图通过；publish 跳过。
- 功能分支 `feat/browser-runtime-gates` 首轮 52764661474：Windows 安装后的桌面端、Linux 独立 ZIP / AppImage / deb 验收通过。Windows 独立 ZIP 在 Git Bash 误用 GNU tar 读取 ZIP，非浏览器故障；改用 Python zipfile。另修复 Inno 中文资源缺失时的编译错误并加入独立安装器安装后自检。
- [复测 52765738530](https://github.com/liwei9745/tvbox-lan/actions/runs/52765738530)：逐项读取成品日志，Windows x64 的独立 ZIP、Inno 安装后目录和桌面安装包，Linux x64 的 ZIP、AppImage、deb，macOS ARM64 的 ZIP 和 DMG 共 8 类均输出离线 DOM 成功、探针自动启动与退出清理成功。仅针对 `c745c81` 产物；并不证明任意网站或媒体实播。正式发布任务跳过。
- Docker 仅在双架构离线截图成功后才允许主分支或 server 标签发布；功能分支不推镜像。正式版仍要求 v 标签。
- Android 原型见 `docs/Android受控WebView原型.md`。未在用户 HK1 安装测试包。
- 独立审查后增加第二层门禁：在 `TVBOX_VERIFY_MANAGED_PROBE=1` 的成品验收进程内，真实托管子进程以业务使用的校验代理、Chromium 启动参数和上下文配置渲染固定离线 DOM。验证时禁止系统浏览器兜底。只有管理端携带临时凭据才获得明确的自检标记，不改变普通用户的轻量健康检查。已在本地 Windows 冻结包验证离线执行、标记交接和父进程退出后端口释放。
- 辅助独立版和一体版工作流现已接入同样的预置缓存和成品门禁。纯客户端工作流不携带服务端，不作同样宣称。
- [一体化桌面复测 52773548346](https://github.com/liwei9745/tvbox-lan/actions/runs/52773548346)：Linux 3 条（构建目录、deb、AppImage），Windows 与 macOS 各 2 条（构建目录、安装后或挂载后），均有 managed proxy / offline DOM / authenticated handoff 成功日志。首轮 52771859504 的 Unix 校验脚本缺少 fi，已修正并加入 Bash 语法回归。
- [独立 ZIP 52771849791](https://github.com/liwei9745/tvbox-lan/actions/runs/52771849791)：Windows、Linux 各 2 条托管证明；macOS 两次均未分配到托管 runner（重试 job 163348004469 为 cancelled、steps 为空，GitHub 报告 arm64 容量不足）。不将此项记为通过。
- 本轮完整测试共 508 项，507 通过、1 项仅 POSIX 的保护测试在 Windows 跳过；Git Bash 单独验证了非托管环境退出码 2。另通过 7 项 TV 浏览器测试，其中模拟缺失 `replaceChildren` 的回归覆盖了浏览器嗅探状态、趋势空态和更新失败提示。
- [Android 实验 52769875242](https://github.com/liwei9745/tvbox-lan/actions/runs/52769875242) 在 API 30 / Google WebView 83.0.4103.106 观察到预期本地音频请求并验证了时长。尚未在生产 APK 或用户的 HK1 上验证。

## 工作台诊断门禁

Windows 开发机构建的隔离成品通过原有健康检查、托管进程离线 JS、鉴权交接、新增的 `POST /api/browser/selftest` 以及随后 `GET /api/browser/status` 的结果回读和退出清理。新鲜探针的初始状态必须是 `untested`，最后必须是 `passed` 且含完成时间，不能仅依赖健康接口。下文分别记录后续独立包和一体版的 CI 复验。

## 历史缺口

统一成品构建 52777760173 的 Linux、Windows 和 Android 作业均通过；macOS ARM64 因 GitHub 托管 runner 容量不足再次取消（无构建步骤），当时未能复验增强版独立 ZIP。没有发布。

## 独立 ZIP 复验（2026-12-31，开发分支 `fc54904`）

[独立包 52873442406](https://github.com/liwei9745/tvbox-lan/actions/runs/52873442406) 使用 `target=all`。手动构建只读，不能进入发布作业。标签推送仍要求全平台。若只需复验某平台，在开发分支手动选择 `windows`、`linux` 或 `macos`，不得把单平台结果作为其它平台的证明。

验收对象为本次构建产出的指定 ZIP，而不是通配符匹配的任意归档。核对运行器系统和架构，在带空格的独立目录解压，检查对应启动脚本存在（Unix 需可执行），然后运行解压的冻结程序。每个平台在构建目录和 ZIP 解压目录各需一组：离线 JS/DOM、托管代理与鉴权交接、工作台诊断及状态回读、父进程退出后的端口释放。诊断前必须未测，回读时要求同一探针地址、仍有鉴权证明、检查时间位于这次请求和回读之间、耗时是非负整数。

| 平台 | 日志 | 本次 ZIP 字节数 | ZIP SHA-256 |
| --- | --- | ---: | --- |
| Windows x64 | [两组通过](https://github.com/liwei9745/tvbox-lan/actions/runs/52873442406/job/163684336538) | 265132376 | `04c7c95dfffbcd50a97080d49083b04a1b909753ef249ba4701bc6c8f5453623` |
| Linux x64 | [两组通过](https://github.com/liwei9745/tvbox-lan/actions/runs/52873442406/job/163684337077) | 288591911 | `3bc128c69770b0e549c044b8350c29d7c69d731d3d7a43c58b81dc3ff31c6cc3` |
| macOS ARM64 | [两组通过](https://github.com/liwei9745/tvbox-lan/actions/runs/52873442406/job/163684336960) | 230254364 | `2cc68387f58ae6d6ff1ea97cccaea57412e23b073f10813e27b154b8f8e2079d` |

校验值对应上传前的产品 ZIP，不是 GitHub Actions 外层 artifact 的摘要。通过只代表该提交在对应运行器完成上述操作，不证明启动脚本已被双击运行、任意媒体可播、正式签名或全新系统兼容。没有发布。

[同提交回归 52873438923](https://github.com/liwei9745/tvbox-lan/actions/runs/52873438923)：Python 任务 568 项、跳过 56 项，另行执行浏览器与检测中心冒烟通过；未运行手动 Android 模拟器。

## 一体版同提交复验（`fc54904`）

[桌面构建 52875261065](https://github.com/liwei9745/tvbox-lan/actions/runs/52875261065) 的三项构建通过，release 跳过。与独立包使用同一套浏览器自检及新鲜诊断回读。这里的组数包含构建目录检查，不等于成品数量。

- [Windows x64](https://github.com/liwei9745/tvbox-lan/actions/runs/52875261065/job/163690368641)：2 组（构建、安装后）。安装后工作台、状态与试播服务健康接口均返回 200；运行中重装、二次启动、Electron GUI 冒烟通过。下载并查看 CI 的 1008×655 截图，确认隔离空配置的概览、导航及快速开始正常渲染；结果记录截图 67740 字节，Node 离线演示 5 项成功。卸载步骤记录 `UNINSTALL OK`，不等于已核查残留文件。
- [Linux x64](https://github.com/liwei9745/tvbox-lan/actions/runs/52875261065/job/163690368473)：3 组（构建目录、deb 提取目录、AppImage 提取目录）。
- [macOS ARM64](https://github.com/liwei9745/tvbox-lan/actions/runs/52875261065/job/163690368130)：2 组（构建目录、只读挂载 DMG 后的应用资源目录）。
- Linux 和 macOS 验证的是包内服务端与浏览器，不是图形桌面启动、系统安装/卸载、签名或公证验收。本次没有重跑独立 Inno 安装器、Docker 或 Android；历史结果仅适用于各自提交。

## `fc54904` 独立审查时的缺口（后续复验见下节）

- 独立 ZIP 的浏览器校验直接执行二进制，未验证启动脚本内容或内置 JS 预检 worker。Windows 一体版的 Node 冒烟结论不可外推到独立 ZIP。
- 当前平台校验仅在上传前记录产品摘要，发布端仍需增加三个目标完整性、下载后重新计算摘要及发布文件白名单检查；本次未进入发布流程。
- 诊断时间戳已限定在本次请求区间内，耗时目前仅校验非负整数，尚未和实测时长做交叉校验。

## 启动脚本、内置 Node 和下载后复验（`cca3a1e`）

[独立包 52877352354](https://github.com/liwei9745/tvbox-lan/actions/runs/52877352354) 三个构建和 `verify-download` 全部通过，发布跳过。测试对象是本节所列的独立 ZIP，非上一节的一体版。

- 从带空格的解压路径，在不同工作目录调用 Windows 批处理、Linux shell 或 macOS command 启动脚本，传入 `--jsdev-selftest`。冻结程序仅接受随包的 Node，调用 `worker.mjs --single`，校验内置固定样例的内容摘要、三个首页分类、分类列表、详情和演示播放地址解析。没有请求播放地址，也不启动常驻 JS 服务。
- 三端各有两组浏览器验证（构建目录和解压后）：离线脚本与 DOM、托管代理与鉴权交接、工作台自检及状态回读、退出释放。耗时不得超过实际请求至回读的单调时钟区间加 100 毫秒。
- 每个上传目录只有产品 ZIP 和对应的 `.zip.sha256`。独立下载任务按平台目录精确检查目标集合和文件类型，拒绝额外文件、空文件、链接和异常摘要。重新计算的三个 ZIP 摘要与各自打包日志一致。摘要用于检测文件变化，不是独立数字签名。

| 目标 | ZIP 字节数 | 上传前与重新下载后 SHA-256 |
| --- | ---: | --- |
| linux-x64 | 288594012 | `9f756871f076b4e48a776313c05c1044eeb1d4d5c31c2df937595021c6cd1396` |
| macos-arm64 | 230256586 | `77ee07328b463f614650d4696331ccd58e006d0579ae5627729601c3c9a9e7f7` |
| windows-x64 | 265134289 | `6e4b0abfc64fdc4967f805c1c650cef7ce6dd35abc7afbec5cee169db745b113` |

[同提交回归 52877349582](https://github.com/liwei9745/tvbox-lan/actions/runs/52877349582)：Python 共 578 项、跳过 56 项，另有 JS 语法和浏览器专项通过，手动 Android 模拟器未运行。

仍未验证：日常无参数双击启动、独立版常驻 Node HTTP 服务、任意源实播和系统签名。正式发布作业已改为在发布机上要求三个目标重新校验，仅允许三个指定 ZIP；只做了流程契约测试，不曾执行正式发布。

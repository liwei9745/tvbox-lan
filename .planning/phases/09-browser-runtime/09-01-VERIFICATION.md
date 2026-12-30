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

Windows 开发机构建的隔离成品通过原有健康检查、托管进程离线 JS、鉴权交接、新增的 `POST /api/browser/selftest` 以及随后 `GET /api/browser/status` 的结果回读和退出清理。新鲜探针的初始状态必须是 `untested`，最后必须是 `passed` 且含完成时间，不能仅依赖健康接口。其它平台此轮新增门禁待 CI 实测。

## 待办

统一成品构建 52777760173 的 Linux、Windows 和 Android 作业均通过；macOS ARM64 因 GitHub 托管 runner 容量不足再次取消（无构建步骤），需要单独复验增强版独立 ZIP。没有发布。

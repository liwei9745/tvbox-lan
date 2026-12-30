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
- 功能分支 `feat/browser-runtime-gates` 首轮 52764661474：Windows 安装后的桌面端、Linux 独立 ZIP / AppImage / deb 验收通过。Windows 独立 ZIP 在 Git Bash 误用 GNU tar 读取 ZIP，非浏览器故障；改用 Python zipfile。另修复 Inno 中文资源缺失时的编译错误并加入独立安装器安装后自检。macOS 与 Windows 复测结果待记录。
- Docker 仅在双架构离线截图成功后才允许主分支或 server 标签发布；功能分支不推镜像。正式版仍要求 v 标签。
- Android 原型见 `docs/Android受控WebView原型.md`。未在用户 HK1 安装测试包。

## 待办

确认各平台工作流；检查最终压缩包、安装后桌面服务目录与双架构容器。随后验证受控 Android 原型、设计平台能力与检测证据模型，严禁把环境缺失算作源失败。

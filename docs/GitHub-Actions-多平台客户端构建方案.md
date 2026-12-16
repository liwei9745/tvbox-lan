# 用 GitHub Actions 构建各平台客户端（研究 + 方案）

## 一、结论：可行，两条路

TVBox-LAN 本身是「服务端 + 配置地址」，没有自己的客户端软件。要把体验做成「开箱即用」，最自然的是做一个轻量桌面壳：内置服务地址、自动探测、一键打开工作台/配置页。

| 方案 | 体积 | 上手难度 | 适合 |
| --- | --- | --- | --- |
| **Electron**（已实现脚手架） | ~90MB/平台 | 低（纯 JS） | 复用工作台网页，三平台一套代码 |
| Tauri | ~10MB | 中（要 Rust 工具链） | 想更小、更原生，但投入大 |

选 **Electron + electron-builder**，GitHub Actions 三平台矩阵构建（win/mac/linux × x64/arm64）。

## 二、实现（已落地脚手架）

- `apps/tvbox-lan-desktop/`：
  - `main.js`：BrowserWindow + IPC（读配置、探测服务 `/api/state`、打开外部链接）；
  - `preload.js`：contextBridge 暴露 `tvboxlan` API；
  - `renderer/index.html`：首屏（服务地址输入、测试连接、打开工作台/配置页）；
  - `package.json`：electron-builder 配置（win nsis / mac dmg / linux AppImage+deb）；
  - `README.md`：发版与本地开发说明。
- `.github/workflows/desktop.yml`：
  - push 标签 `desktop-v*` 或手动 `workflow_dispatch` 触发；
  - matrix：`windows-latest`（x64/arm64）、`macos-latest`（x64/arm64）、`ubuntu-latest`（x64/arm64）；
  - `electron-builder --<platform> --<arch> --publish never` → 上传 artifact → tag 时用 `softprops/action-gh-release` 建 Release。
- 发版命令：
  ```bash
  git tag desktop-v1.0.0 && git push origin desktop-v1.0.0
  ```

## 三、注意点

- 仓库 Actions 权限已开（`allowed_actions: all`），无需额外设置；
- macOS 产物未签名/公证：用户首次打开需右键「打开」或在系统设置里放行（后续可加 Apple 签名 secrets）；
- arm64 在托管 runner 上可能缺交叉编译工具，`fail-fast: false` 让 x64 正常产出；
- electron 下载在 CI 中走 npm 缓存；如网络慢可换 npmmirror（`ELECTRON_MIRROR`）；
- 后续如需内置播放器：Electron 可集成 mpv（子进程）或 `<video>`/hls.js；
- 另一个更轻的做法：不做客户端，只把「配置地址」做成二维码 + 一键复制（电视端已有 TVBox/OK影视/猫源客户端）。

## 四、现状与下一步

- 当前只做了**脚手架 + workflow**，尚未在 GitHub 上跑过构建（需要推 tag）；
- 下一步：推一个 `desktop-v1.0.0` tag 触发构建，看 Actions 结果并按报错调（常见：electron 下载慢、mac 签名、arm64 runner 缺失）。

# TVBox-LAN 桌面客户端

把 TVBox-LAN 的局域网工作台包装成桌面程序：**Windows / macOS / Linux 开箱即用**，装完双击，填（或自动探测）你的 NAS 地址即可。

## 发版（GitHub Actions 自动构建）

推送一个 tag 即可触发三平台构建并自动创建 Release：

```bash
git tag desktop-v1.0.0
git push origin desktop-v1.0.0
```

也可以在 GitHub 仓库的 **Actions → Build Desktop Client → Run workflow** 手动触发（只产 artifact 不建 Release）。

构建产物（Release 附件）：
- Windows: `TVBox-LAN-1.0.0-win-x64.exe` / `-win-arm64.exe`（NSIS 安装包）
- macOS: `TVBox-LAN-1.0.0-mac-x64.dmg` / `-mac-arm64.dmg`
- Linux: `TVBox-LAN-1.0.0-linux-x64.AppImage` / `.deb`（arm64 同理）

## 本地开发

```bash
cd apps/tvbox-lan-desktop
npm install
npm start
```

## 客户端做什么

1. 首次启动自动探测 `http://192.168.100.5:18090` 与 `http://127.0.0.1:18090`；
2. 填服务器地址 → 测试连接 → 点「连接并打开工作台」在浏览器或内置窗口打开；
3. 一键打开猫源订阅地址 `/catpaw/index.js.md5`、TVBox 配置 `/tvbox.json`；
4. 配置保存在系统 userData 目录（`tvbox-lan-desktop.json`），下次自动带回。

## 说明

- 目前是 **Electron 壳 + 复用工作台网页**；如果后续要做原生播放器（mpv），可以把它接进 Electron 的 `BrowserWindow` 或换成 Tauri + mpv 方案。
- 构建矩阵里的 arm64 平台在 GitHub 托管 runner 上可能需要额外模拟；Windows/Linux arm64 若失败会自动跳过（fail-fast: false），不影响 x64 产物。

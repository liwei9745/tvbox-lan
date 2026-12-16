# TVBox-LAN 桌面客户端

把 TVBox-LAN 的局域网工作台包装成桌面程序：**Windows / macOS / Linux 开箱即用**，装完双击，点「自动发现」或填 NAS 地址即可。

## 功能

- **自动发现局域网服务**：UDP 广播（端口 37020）+ 本机网段 1-254 扫描（端口 18090），列出所有 TVBox-LAN 服务，点一下填入；
- **服务地址配置**：手动填 `http://NAS_IP:18090`，一键「测试连接」；
- **二维码**：把后台地址和猫源订阅地址（`/catpaw/index.js.md5`）生成二维码，手机/电视扫码直接打开；
- **一键打开**：连上后打开工作台、配置页（`/arcane.json`）；
- 配置存系统 userData（`tvbox-lan-desktop.json`），下次自动带回。

## 发版（GitHub Actions 自动构建）

推送 tag 触发三平台构建并自动创建 Release：

```bash
git tag desktop-v1.0.0
git push origin desktop-v1.0.0
```

也可以在 GitHub 仓库 **Actions → Build Desktop Client → Run workflow** 手动触发（只产 artifact，不建 Release）。

产物（Release 附件）：
- Windows：`TVBox-LAN-<版本>-win-x64.exe` / `-win-arm64.exe`（NSIS 安装包）
- macOS：`TVBox-LAN-<版本>-mac-x64.dmg` / `-mac-arm64.dmg`
- Linux：`TVBox-LAN-<版本>-linux-x64.AppImage` / `.deb`

> 目前版本 **v0.1.2**（2026-12-16 首次三平台构建成功）：
> https://github.com/liwei9745/tvbox-lan/releases/tag/desktop-v0.1.2
> 资产：`TVBox-LAN-0.1.2-win-x64.exe` / `-win-arm64.exe`、`-mac-x64.dmg` / `-mac-arm64.dmg`、`-linux-x86_64.AppImage` / `-linux-amd64.deb`（arm64 同）。

## 本地开发

```bash
cd apps/tvbox-lan-desktop
npm install
npm start
```

## 说明

- Electron 壳 + 复用工作台网页；后续可接原生播放器（mpv 子进程 / Video.js）。
- macOS 产物未签名：首次打开需右键「打开」放行。
- arm64 在托管 runner 上可能缺少交叉编译工具，`fail-fast: false` 保证 x64 正常产出。

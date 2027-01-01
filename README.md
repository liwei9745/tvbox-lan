# TVBox-LAN

把一批 **TVBox / FongMi 的 Python 源**（`from base.spider import Spider`）变成一台局域网服务端：
电视端只填一个地址就能用，后台能测活、**网页试播**、批量管理、多格式导入导出，并同时输出 **TVBox / OK影视 / 天光云影 / 猫影视** 四种空壳能吃的配置。

> 只服务局域网，自带 Python 引擎在服务端跑；电视端不需要 root、不需要装 Python。

---

## 它解决什么问题

你手上有一堆 `.py` 蜘蛛源，直接丢给电视端会遇到三件事：

1. 源散落在各个文件夹里，哪個还能用、哪个已经死了，没人知道；
2. 想加/删/改一个源，得把手机或电视端的配置重来一遍；
3. 不同空壳（TVBox、OK影视、天光云影、猫影视）配置格式还不一样。

TVBox-LAN 把这三件事收到服务端：一台 NAS 上跑三个容器，配置、导入、试播、导出全在浏览器里完成。

## 功能

| # | 功能 | 说明 |
|---|---|---|
| 1 | **网页试播** | 服务端真的执行 py 源，拿到直链后用 `<video>` / hls.js 直接播；带 `Referer/UA` 代理、m3u8 分片重写、`parse=1` 网页嗅探 |
| 2 | **可播性检测 + 批量禁用** | 逐个源真跑「首页 → 分类 → 详情 → 播放」，结果分 可播 / 半残 / 播不了；一键停用不可播的源 |
| 3 | **多格式导入** | `.py`、`.zip`、`.tar.gz`、TVBox/猫影视 `.json`（远程 py 自动下载）、`.m3u`/`.txt` 直播表、配置地址（多仓再拉一层） |
| 4 | **一键导出** | 完整 zip（四种配置 + 直播 + 全部 py + README）或单个配置文件 |
| 5 | **多空壳接口** | TVBox/影视仓、OK影视、天光云影、猫影视（苹果CMS 桥）、单源 CMS、直播 m3u/txt |
| 6 | **管理后台** | 看板、源管理（多维筛选 / 多选批量）、**源开关**（逐源启用/停用，含已停用源）、去重、直播、备份恢复、测活、审计 |
| 7 | **直连/需代理标注** | 路由器侧实测后推送，看板出统计、源列表逐行标注（直连 / 代理），可按分流筛选 |
| 8 | **服务端代理设置** | 后台可配 http/socks5 代理，试播、导入、测活、播放代理立即生效 |
| 9 | **内置预设源** | 导入源的「预设接口目录」内置「4K-AV JZ定制 XBPQ」和「4K-AV JZ定制 PY」两项（来自用户提供的使用说明，随包分发）。XBPQ 完整保留 `jar/ext` 配置供 TVBox/FongMi 等客户端运行；PY 使用随包内置并校验 SHA-256 的脚本快照离线导入，保存到本地。第三方源，实际播放取决于外部站点、JAR/脚本运行环境与网络 |
| 10 | **在线更新** | 后台定时检查新版本并在侧栏显示提醒；「版本更新」页按运行端/ABI 自动匹配安装包；GitHub 直连 + 实测可用镜像线路（gh-proxy.org / ghproxy.net / gh-proxy.com），Range 实测后自动选最优，也可手动选线路并记住；下载失败自动换线；下载前自动备份；Android 可直接下载并拉起系统安装器 |
| 11 | **健康趋势 + 浏览器嗅探（v0.5 P1）** | 「健康趋势」7/30/90 天面板与资源库 sparkline（每日快照，影子模式）；Docker 全合一**内置**浏览器嗅探（Playwright headless shell，开箱即用）：**自动检测源（无需填写地址）**——解析桥没出媒体时用无头 Chromium 从 JS 分享页嗅探媒体并回退，可自动挑选/检测全部源、实时进度与停止（见下文「健康趋势与浏览器嗅探」） |
| 12 | **双主题：经典深色 / Apple 风格** | 顶栏「经典 / Apple」可随时切换并记住选择（`/app?ui=apple` / `/app?ui=classic`；手机端在「帮助」菜单切换）。Apple 主题基于 Apple HIG：玻璃侧栏/工具栏、浅色分组背景、22px 圆角白色卡片、系统字体与系统蓝交互；**复用全部现有功能**。另保留只读高保真设计参照 `http://<后台地址>/assets/apple-preview/index.html`（分组列表、健康色带、Sheet 等更完整的 Apple 布局），详见 `admin/assets/apple-preview/README.md`。触控与键盘：非 TV 手机/平板/桌面控件命中区至少 44px（`pointer: coarse` 为 48px）；抽屉/全局搜索支持 Tab 焦点循环、背景 `inert`、Escape/返回键关闭与焦点归还；**TV 10-foot（P2）**：正文 20px/500、按钮与核心控件 ≥56px、左右安全边距 40px；**TV 隐藏侧栏，底部 5 项 deck（导入源/检测中心/客户端订阅/设备连接/更多）为唯一主导航**，「更多」打开全部 18 个页面的抽屉；检测中心默认 8 行、资源库默认 6 卡、客户端订阅默认 2 个客户端并可「显示全部」，次要操作收进「更多」；帮助单列且表格适配。多端设计审查见 `docs/多端响应式设计审查.md`。平板/手机外壳：<600px 底部导航+抽屉；600–839px 默认 64px Rail（可展开为侧栏）；≥840px 永久侧栏。设置/帮助按内容宽度分栏（834/1024 设置两列、帮助单列且表格适配）；Android 系统栏/下拉主题色跟随经典/Apple 主题。 |

## 架构

推荐部署是单容器 `tvbox-lan`（[docker-compose.allinone.yml](docker-compose.allinone.yml)），一个容器内同时运行 nginx、管理后台、试播服务和 Node JS 执行器：

```
浏览器 / 电视端
      │
      ├── :18080  nginx       静态配置 + py 文件（只发文件，不执行）
      ├── :18090  管理后台    admin（纯标准库，零第三方依赖）
      ├── :18091  试播服务    player（深度复核 / 苹果CMS 桥 / 媒体代理）
      │                         └─ 每个源一个子进程执行 base.spider 兼容层
      └── :18097  JS 执行器   Node worker（JS 预检 / Conflux / 猫爪源，默认只绑宿主机回环）
```

- **深度复核**依赖的试播服务与 **JS 预检**依赖的 Node 执行器都已内置在上述单容器镜像中，由 entrypoint 自动启动，**不需要再单独部署 `tvbox-player` 或 `tvbox-jsdev`**。
- 旧的多容器布局 `docker-compose.yml`（`tvbox-lan` + `tvbox-admin` + `tvbox-player` + `tvbox-jsdev`）仍保留兼容，适合想单独重启/替换某个服务的场景。
- 数据都在 `data/`：`inbox` 收件箱、`backups` 备份、`deleted` 归档、`disabled.json`、`liveness.json`、`usability.json`、`audit.log`；`www/` 是订阅与静态文件目录。
- Android 版、桌面一体版和独立服务端 zip 也各自自带试播服务与 Node 执行器，装好即用，不需要 Docker。

## 快速开始

前提：Linux（飞牛 OS / Debian / 群晖都行）+ Docker + Docker Compose。

```bash
git clone https://github.com/<you>/tvbox-lan.git && cd tvbox-lan
docker compose -f docker-compose.allinone.yml up -d
```

> 这一条命令只会启动 **一个** `tvbox-lan` 容器：nginx、管理后台、试播服务（深度复核）和 Node 执行器（JS 预检）全部在内，无需再单独部署 `tvbox-player` 或 `tvbox-jsdev`。旧版多容器布局仍可用 `docker compose up -d`（[docker-compose.yml](docker-compose.yml)）。

然后：

1. 打开 `http://NAS_IP:18090`（后台）；
2. 「导入」页拖入你的 `.py` / `.zip`，或把文件丢进 `data/inbox/` 点「导入收件箱」；
3. 「接口」页复制地址，填到电视端：
   - TVBox / 影视仓：`http://NAS_IP:18080/tvbox.json`
   - OK影视：`http://NAS_IP:18080/ok.json`
   - 天光云影：`http://NAS_IP:18080/tgyy.json`
   - 猫影视：`http://NAS_IP:18080/api/cfg/catvod`
4. 想验证源能不能播：后台「试播」页选一个源，点海报就能在网页里播。

> 本仓库**不包含**任何第三方蜘蛛源，请自备（示例配置里 `sites` 为空）。

## 接口一览

| 用途 | 地址 |
|---|---|
| TVBox / 影视仓 | `http://NAS_IP:18080/tvbox.json` |
| OK影视（FongMi） | `http://NAS_IP:18080/ok.json` |
| 天光云影 | `http://NAS_IP:18080/tgyy.json` |
| 猫影视 CatVod | `http://NAS_IP:18080/api/cfg/catvod` |
| 苹果CMS 单源 | `http://NAS_IP:18091/cms?key=站点key` |
| 直播 m3u（合并后） | `http://NAS_IP:18091/live.m3u` |
| 直播 txt | `http://NAS_IP:18091/live.txt` |
| 管理后台 | `http://NAS_IP:18090` |
| 导出 zip | `http://NAS_IP:18090/api/export?fmt=zip` |

### 绿色订阅 / 全面订阅与成人总闸

「客户端订阅」页每条客户端链接都有两条固定地址：

- `?view=green`：只保留内容分级为 green 的源（按源名称排除 🔞 / 18禁 / 成人关键词；当前示例 188 → 122）
- `?view=full`：全部源（含成人源；当前 188 站、66 个成人源）；不带 view 参数时默认 full，兼容旧地址

每条「全面」链接有独立单链开关；页面顶部还有**成人订阅总闸**，批量控制所有包含成人源的全面链接。关闭总闸后这些地址返回 403，`view=green` 的绿色链接不受影响。策略保存在 `data/subscription_policy.json`，不改源库、不改检测状态。

> 使用了 nginx 的部署：`tvbox.json` / `ok.json` / `ok-safe.json` / `tgyy.json` / `catvod.json` 必须反向代理到 admin（不能继续直接静态 serve），否则 `view=green` 过滤和总闸会被 nginx 绕过。根目录 `nginx.conf`（Docker Compose）和 `server/nginx.conf`（一体镜像）已更新。


### 猫影视为什么能跑 py 源

猫影视的站点只吃 `csp_xxx`（jar）或苹果CMS 的 JSON 接口，不能加载远程 `.py`。所以 `tvbox-player` 里做了一个苹果CMS v10 兼容层：

```
GET /cms?key=py_xxx&ac=list|detail&t=分类&pg=1&wd=关键词
  └─ 服务端执行 homeContent / categoryContent / detailContent / playerContent
     └─ 转成 {code,msg,page,pagecount,list[{vod_play_from,vod_play_url,...}]}
```

代价是每个请求都要起一次子进程（5～15 秒），好处是电视端**不需要 Python 引擎**也能点播。

## 健康趋势与浏览器嗅探（P1）

- **健康趋势**（内置，无需额外服务）：「源治理 → 健康趋势」按 7/30/90 天展示每日平均健康分、状态构成、进步/退步 Top5；资源库详情抽屉显示单源 30 天 sparkline。每日快照存 `data/health_history.json`，只存分数/状态/维度计数（不存 URL/名称/错误文本）；健康分仍为影子模式，不参与转正/发布。
- **浏览器播放嗅探**（可选 sidecar）：`tools/browser-probe.py` 用 Playwright 无头 Chromium 加载 JS 分享页，捕获 m3u8/mp4/flv/mpd 请求与 video 状态；工作台「采集与检测 → 浏览器嗅探」与检测中心「高级工具 → 浏览器嗅探」以**自动检测源**为主、**无需填写任何地址**：点「自动检测待解析源」自动挑选状态为「可解析」的本地 Python 源和常见分享页候选（没有匹配时回退全部本地 Python 源），也可选「检测全部本地源」；逐个跑 首页 → 详情 → 播放 → 解析桥，解析桥没出媒体时用无头浏览器加载播放页回退（结果标记「浏览器发现」）。**只检测本地 Python 源**——CMS/远程 API 源请用「CMS 直连检测」，JS 源请用「JS 源本地测试」。并发检测、**进度条 + 实时运行日志**（开始/每源结果/完成/停止）、可随时停止；只做检测证据，不改变转正/发布。手动 URL 嗅探收进「高级」折叠，仅调试用。概览页「系统状态」提供状态与快捷入口。**未安装/未配置 `BROWSER_PROBE` 时自动检测仍可运行（仅解析桥步骤）；Android 电视/手机端不内置浏览器，页面会明确提示「Android 端未内置浏览器（解析桥不受影响）」。**

**开箱即用（v0.5.0 起）**：Docker 全合一镜像与独立服务端 zip / 桌面一体版安装包均已内置 Playwright + Chromium headless shell（安装包约 +100~130MB）——下载解压/安装后直接启动即可用，无需任何配置（启动脚本自动设置浏览器路径并拉起探针；不想要可删除包内 `ms-playwright/` 目录）。仅在用「NAS 宿主机 Python 直跑」等裸环境时才需要手动安装（二选一：Playwright Chromium，或系统 Chrome/Edge）：

```bash
pip install -r tools/requirements-browser.txt && playwright install chromium
BROWSER_PROBE_TOKEN=<随机串> python tools/browser-probe.py --host 127.0.0.1 --port 18093
```

然后在主服务环境设置 `BROWSER_PROBE` 与相同的 `BROWSER_PROBE_TOKEN`，重启主服务：

- standalone / 桌面版：`BROWSER_PROBE=http://127.0.0.1:18093`；
- Docker 全合一（默认 `172.17.0.1:18093`）：让 sidecar 监听宿主机可达地址（或单独容器映射 `18093`），确保容器能访问。

安全边界：sidecar 默认仅监听 `127.0.0.1`、仅允许 http/https、默认拦截私网/回环/metadata 地址（`BROWSER_PROBE_ALLOW_PRIVATE=1` 仅供测试，metadata 始终禁止），并支持 `BROWSER_PROBE_TOKEN`；不要暴露公网。浏览器证据只保留脱敏 host/path，不保存完整 media URL query token、Cookie 或请求头。详见 `部署说明.md` 第三十七节。

## 在线更新与线路

后台左侧「版本更新」用于检查并获取新版本：

- **自动匹配安装包**：Android 手机版 / TV 版按当前 ABI 自动选择（附 universal 兼容包）；Windows / macOS / Linux 桌面版与独立服务端各自匹配；Docker 容器会显示宿主机更新命令。
- **自动选线 + 手动选线**：检测时并行探测 GitHub 直连与预设镜像线路（`gh-proxy.org`、`ghproxy.net`、`gh-proxy.com`），用 Range 请求实测可用性与延迟，默认自动选质量最好的可用线路；也可以在「下载线路」下拉框手动指定，选择会记住，改回「自动」即恢复自动选优。
- **版本信息回退**：优先使用 GitHub Release API；直连不稳时自动尝试镜像 API、`releases.atom` 与发布页，尽量拿到真实资产名、大小与 SHA-256。
- **更新提醒**：服务端每 6 小时自动检查一次新版本（`TVBOX_UPDATE_CHECK_INTERVAL` 可调，`TVBOX_UPDATE_CHECK=0` 可关闭）；发现新版本时侧栏「版本更新」显示「新版本」徽标，同一版本每个浏览器只弹一次提示。打开更新页或「重新检测」会刷新提醒缓存。
- **下载失败自动换线**：自动或手动选中的线路下载失败（连接中断、超时、文件不完整等）时，会自动切换到下一条实测可用的线路；全部线路失败后仍可点「重试下载」。用户主动取消不会触发换线。
- **更新前自动备份**：下载新版本前自动生成一份完整可移植 ZIP（源配置、脚本、设置、历史数据，**不含密钥**）保存到 `data/backups/`，保留最近 3 份；更新页可直接下载备份，恢复入口在「备份与回滚 → 可移植 ZIP 备份」。备份失败不会阻断下载，但会在更新页提示；底部也可手动点「立即备份」。
- **安装方式**：Android 版可直接下载并拉起系统安装器（校验签名、包名与 versionCode）；桌面版 / 独立服务端下载安装包后由你手动安装；Docker 容器不能自替换，按页面命令在宿主机执行 `docker compose pull` / `up -d`。
- **是否需要 GitHub 代理**：国内网络直连 `api.github.com` 或下载可能失败/很慢，预设镜像线路就是为此准备的；直连可用时会与镜像一起测速并自动选更快的线路。

## 检测中心的真机实测

- 「深度复核」需要试播服务，「JS 预检」需要 Node 执行器。**推荐的全合一单容器（[docker-compose.allinone.yml](docker-compose.allinone.yml) / `ghcr.io/liwei9745/tvbox-lan:latest`）、独立服务端 zip、桌面一体版和 Android 版都已内置这两个环境并自动启动**，无需单独部署 `tvbox-player` 或 `tvbox-jsdev`。源码直接运行 `python server/standalone.py --no-browser` 也会一并启动管理后台、试播服务和 Node 执行器；JS 预检优先用 `tools/jsdev/node(.exe)`，源码模式找不到时回退系统 `node`。
- 「真机实测」在 **ADB 在线设备**（`adb devices`）、**本机检测到 FongMi API**，或**已绑定保存过本机客户端**（即使客户端当前没开）时可选；后一种情况会先自动唤醒客户端。
- 一键检测勾选「真机实测」：有本机 FongMi API 时逐源走客户端 API（`/device`→`/action push`→`/media` 等），自动切换到下一个候选、结束调用停止并返回管理台，实播证据写入 `validation_evidence` 并刷新「本机实播通过」；数量上限由设置里 `tv.max_tv`（默认 6）控制。
- 只有 ADB 连接、没有本机 API 时走原有 ADB 真机实测路径（需要可用的 ADB 真机控制服务）。
- 设备连接页「本机播放器客户端自动连接」：自动扫描回环 9978–9998；Android 客户端内还能枚举已安装的 FongMi / OK系包并经 `TVBoxHost` 冷启动，等 `/device` 本地 API 上线后自动绑定，持久化到 `data/player_client.json`（uuid / port / packageName / autoWake）。下次打开设备页或开始真机实测会自动唤醒已绑定客户端；可手动解除绑定；测试结束不会自动关闭客户端。
- 设备页已移除「最终播放 URL」手动输入。所有逐源播放验证都在检测中心：「真机实测」勾选后按源通过 `/api/player-clients/source-context` 自动取该源的最终播放 URL，再经 `/action push` + `/media` 判定；不同源各自传入自己的 URL。
- 「JS 预检」需要 Node 执行器 `tools/jsdev/worker.mjs`。**推荐的全合一单容器（[docker-compose.allinone.yml](docker-compose.allinone.yml) / `server/Dockerfile` 镜像）已内置 Node 执行器**（自动启动，容器内 `JS_DEV` 指向 `http://127.0.0.1:18097`），不再需要单独的 `tvbox-jsdev` 容器。从 v0.3.35 起，release-all 的独立服务端 zip（Windows/macOS/Linux）与桌面一体版（Windows/macOS/Linux）也随包携带 Node runtime（构建时由 setup-node 拷贝到 `tools/jsdev/node(.exe)`），`server/standalone.py` 自动启动 worker，无需手动安装 Node。源码运行也可以直接 `python server/standalone.py --no-browser`：它会同时启动管理后台、试播服务与 Node 执行器（系统装有 Node 时源码模式自动回退，无需单独运行 worker）；手动方式仍是 `PORT=18097 ALLOW_PRIVATE=1 node tools/jsdev/worker.mjs` 并设置 admin 的 `JS_DEV`。从 v0.3.41 起，Android/TV 可在「设置 → 网络与分流 → 远程 JS 执行器」填写局域网 JS 执行器的地址（如全合一容器映射出的 `http://192.168.100.5:18097`）与令牌，复用该执行器做 JS 预检；宿主机需设 `JSDEV_BIND_IP=0.0.0.0` 公开 18097，并务必配置 `JSDEV_TOKEN`。
- 从 v0.3.42 起，Android 版（手机/TV）内置 nodejs-mobile Node 24，运行时自动启动本地 jsdev worker，普通 JS 预检与 Conflux 扩展检测均可本机独立完成，不需要 Docker 或远程 JS 执行器。仍可在设置里填远程地址来覆盖本机执行器。内嵌模式用 `worker_threads` 隔离执行，并用 SharedArrayBuffer/Atomics.wait 做同步 HTTP；libnode 含 arm64-v8a/armeabi-v7a/x86_64，HK1（Android 11）实为 armeabi-v7a 设备：v0.3.46 的 armeabi-v7a split 已在其真机验证；arm64-v8a 手机端已由用户实测 JS 预检通过；x86_64 尚未真机确认。
- v0.3.43：`/api/runtime` 的 `capabilities.jsEngine` 会显示 JS 引擎状态（mode、online、version、state、error）；设置页和检测中心显示内置 Node 是否就绪/失败原因，并移除过时的「Android TV 未内置 Node」文案。Android 内嵌模式的同步 HTTP 现在也遵循设置里的代理（HTTP/HTTPS CONNECT）。
- v0.3.44：内嵌 JS 任务并发限 2（可调 JSDEV_MAX_CONCURRENT）、每个 worker 内存上限 256MB（JSDEV_WORKER_MAX_OLD_MB）、/health 报告 active/queued/limit；设置页增加「重启 App 重载内置 Node」按钮（TVBoxHost.restartApp）。v0.3.45 修正：重启时同时结束 :server 服务进程（Node 所在）与主进程，避免只重启 Activity、Node 未重载。 可选实验：GitHub Actions 手动运行 Build Android App 时可设 `node_runtime=lite`，使用 nodejs-mobile-lite（约省 5–6MiB，但无 Intl）；正式 Release 仍默认 full。内嵌代理覆盖 JS 源码下载、ESM 拉取与 Conflux ctx.http，并支持重定向。`/api/runtime` 的 `nodeRunner=false` 时该项灰色不可勾选，这是设计而非故障。
- v0.3.47：`/health` 与 `capabilities.jsEngine` 增加 `uptimeSec`、`startedAt`、`rssMb`、`heapUsedMb`、`jobs{total,succeeded,failed,lastMs,lastAt,lastError}`；设置页显示内存并新增「复制 JS 诊断」按钮。用户手机端 arm64-v8a JS 预检已实测通过。
- v0.3.48：远程 JS 执行器的 `/health` 失败时自动回退内置/本机 Node，`jsEngine` 显示 `fallback:true` / `fallbackFrom:"remote"`，设置页提示「远程未连通，已自动回退内置/本机 Node」。`docs/js-runtime-plan.md` 已更新为 v0.3.47 基线 + P2 计划（含本轮 fallback 设计）。
- v0.3.49：Android 内嵌 Node 生命周期完善：JS 任务有界队列、单源取消与最近 20 条脱敏诊断；周期任务随服务退出。应用内「停止服务」会结束承载 Node 的 `:server` 进程（18097 随服务关闭）；「重启 App 重载内置 Node」只重建 `:server` 与当前界面，不再依赖后台拉起 Activity；小米 10（Android 13）按需/预启动双包与 HK1（Android 11，`c529ec7` 默认包）均通过 ADB 应用内验收。签名 APK 上传前核对提交、启动模式、包名、ABI、资产与签名并输出 `SHA256SUMS`。预设目录新增 4K-AV JZ定制 XBPQ / PY：XBPQ 完整保留客户端 `jar/ext` 配置，PY 使用随包脚本快照离线导入。预设目录同步刷新：ghfast.top 镜像改用 gh-proxy.org，恢复猫爪/豆儿公开共享鉴权入口，并以实测活跃的潇洒、神秘、泥潭、路也迢迢、catbox 猫源替换已下线的 Vox、嗷呜、雪乃与豆儿旧条目。电视端导入页支持遥控器方向键选中预设源并滚动页面，预设导入进度条与实时日志带运行态动效；未勾选时明确提示「请先勾选」。Android 默认仍预启动，按需包继续通过实验分支 `android.yml` 手动构建。
- v0.3.50：**在线更新修复与全合一部署固化**。修复 v0.3.49 改为多 APK 命名（手机/TV × ABI）后更新页只认旧 `-android.apk` 的问题：Android 现按当前版本/ABI 自动选择安装包（附 universal 兼容包），下载与安装继续校验签名、包名与 versionCode；版本检测支持经镜像 API / `releases.atom` / 发布页回退，更新线路刷新为实测可用的 `gh-proxy.org`、`ghproxy.net`、`gh-proxy.com` 与直连，Range 实测后自动选最优，也支持手动选线并记住。全合一单容器成为推荐部署：镜像补齐 `tools/catpaw` 与 JS 执行器监听，入口脚本改用 POSIX 兼容监控（修复 dash 不支持 `wait -n` 导致容器启动即退出的问题），源码 standalone 找不到随包 Node 时回退系统 `node`；检测中心一键检测选项补充多选说明、可用条件与禁用原因。**Android 升级说明：v0.3.49 及更早因旧匹配规则无法在线发现新版本；v0.3.50 / v0.3.51 因更新桥未注入也无法应用内安装；Android 请手动安装 v0.3.52 或更新版本，从 v0.3.52 起后续更新可在线完成。**
- v0.4.0：**检测质量 P0：健康分 2.0 / 真解码证据 / 抗误判网络层**。新增可解释加权健康分（搜索/详情/播放维度，搜索命中数、延迟与最近播放方向；旧 `health.json` 自动映射；资源库可按健康分排序并查看公式分解；**影子模式，不改变发布/转正/可用状态判定**）；媒体探测统一 `MEDIA_PROBE`，media-probe 输出 fps/bitrate 与稳定错误码（invalid data、no streams、HTTP 4xx/5xx、超时、network、ffprobe 缺失），深检仅对明确媒体失败降级；`_fetch_json` 支持 gzip、Content-Length 截断重读、408/429/5xx 有限重试与 Retry-After 封顶；新增 DoH 钉 IP 复验（仅网络类失败或空列表时触发，成功后同一探测的搜索/详情沿用 DoH 并留下 `via_doh` 证据，`TVBOX_DOH=0` 可全局关闭）。**Android 升级：v0.3.52 及以上可直接应用内在线升级到 v0.4.0；v0.3.50 / v0.3.51 及更早仍需手动安装一次 v0.3.52 或更新版本。**
- v0.6.0：**质量加固、多端电视体验与本机诊断**。修复发布前质量加固六项：TV 检测中心默认焦点移到当前激活模式页签（未确认不会触发一键检测）；Android/TV 设备连接页不再显示桌面 ADB/URL 报错，保留本机播放器客户端自动连接；手机宽屏顶栏「0 源」与搜索/帮助间距过窄；设置页与导入页激活页签新增独立可辨的 TV 焦点环；TV「跳到内容」链接获焦时不再遮挡标题。多端与电视：<600px 底部导航+抽屉、600–839px 64px Rail、≥840px 侧栏三档导航；非 TV 控件命中区至少 44px（`pointer: coarse` 48px），抽屉与全局搜索支持 Tab 焦点循环、背景 `inert`、Esc/返回关闭与焦点归还；TV 10-foot 正文 20px、核心控件 ≥56px、底部 5 项 deck 唯一主导航、「更多页面」抽屉列全部 18 页，源开关/备份/检测中心/导入预设/去重列表分页；TV 全局搜索无需输入法即可打开 18 个页面并复用最近查询（最多 6 条、仅本机 `localStorage`、可清除），返回键关闭帮助菜单/更多抽屉/手机导航抽屉并归还焦点；Android 系统栏与下拉主题色随经典/Apple 切换。状态诊断与证据分层：设置新增「状态诊断」，只读展示运行端与版本、数据目录可写与剩余空间、源配置计数、本机播放端连通、解析检测与浏览器探针是否配置（不发起真实源、外部探针或联网检查，不回显源名/地址/令牌/异常原文），支持重新诊断与复制摘要；解析结果新增 `media_found` / `environment_unavailable` / `inconclusive` / `unsupported` / `failed` 证据等级，`playbackVerified` 恒为 `false`，发现媒体不当作实播、不据此判源失效或转正；健康趋势新增近期质量复核（播放失败、连续下降、继续观察、未见新增异常；证据不足单列），只做观察提示，不自动扫描或改源。扫码上传：手机扫码上传本地源先在接收端列出本批名称、数量与大小并标注「尚未导入」，点「确认导入本批」才导入且只导入本批已保存文件名；取消不导入、文件留在收件箱；连按只提交一次；过期或清单无效时拒绝并提示核对收件箱。Android 本机诊断：手机/TV 版可在「浏览器嗅探 → 本机 WebView 自检」运行固定离线样例（静音音频、离线 HLS/DASH 清单、HTML 伪媒体与 403 拒绝检查），显示系统 WebView 版本与耗时，明确「未验证实际源播放」，不改源状态、不自动配置外部探针或解析桥；Android 默认不配置解析桥与浏览器探针，解析记录仅保留必要字段（不含播放页/媒体地址、原始响应、Cookie、请求头与错误原文）。构建与交付：桌面一体版、独立服务端与 Docker 镜像内置受管 Chromium 探针并在打包后执行离线浏览器自检，三平台启动器与随包 Node 执行固定离线预检，下载成品逐包核对 SHA-256；工作台 2 个经典脚本与 40 个 ES 模块纳入语法门禁，`js-syntax` 通过后才运行浏览器冒烟。
- v0.5.1：**开箱体验与观测完善**。Windows 桌面版安装器支持自选安装目录；独立版/桌面版可在「设置 → 维护 → 数据保存目录」修改数据保存位置并一键迁移（整目录复制校验、自动重启、旧目录保留）；浏览器嗅探改为**自动检测源**（无需填地址：自动挑选可解析源与常见 JS 分享页候选，也可检测全部源，支持并发、实时进度与停止）；检测中心「高级工具」按钮重做为带图标/说明的分组操作卡片；修复独立 Windows Inno Setup 安装包编译（SourceDir 相对路径）。
- v0.5.0：**观测与嗅探 P1：健康趋势面板 + 浏览器播放嗅探（开箱即用）**。新增每日健康快照（`data/health_history.json`，只存分数/状态/维度计数，不存 URL/名称，90 天保留）与「健康趋势」页（7/30/90 天平均分折线、状态堆叠条、涨跌榜、逐源抽屉，影子模式）；资源库详情抽屉新增 30 天 sparkline。新增可选 `browser-probe`：无头 Chromium 真实加载 JS 分享页，捕获 m3u8/mp4 等媒体请求与 video 状态，解析桥未出媒体时自动回退（结果标记「浏览器发现」，不改变转正/发布）；**Docker 全合一镜像、独立服务端 zip、桌面一体版安装包均已内置 Playwright + Chromium headless shell，下载即用无需安装**（独立 Windows 另提供 Inno Setup 安装器 `*-setup.exe`，含中文向导/桌面快捷方式/可选开机自启）；带 SSRF 防护（私网/组播/metadata 拦截、非规范 IPv4 归一化、本地校验代理防重定向与 DNS 重绑定）与全链路脱敏（只存 host/文件名）。独立 Windows 安装器可勾选开机自启与桌面图标。
- v0.3.53：**Android 更新兜底与说明修正**。Android 平台若检测不到本机安装器桥（旧版或异常构建），更新页不再给出无效的“下载安装包”按钮，而是明确提示并引导到 GitHub 发布页手动下载；同步修正 v0.3.50 / v0.3.51 的 Android 升级条件说明。
- v0.3.52：**Android 更新桥热修**。修复 `MainActivity` 设置自己的 WebViewClient 后没有把 `onPageStarted/onPageFinished` 转发给 `UpdateBridge`，导致 `window.TVBoxAndroid` 未注入、更新页按钮只显示“下载安装包”而无法走原生下载/安装的问题；同时移除 `UpdateBridge` 对 `webViewClient` 的覆盖。**v0.3.50 / v0.3.51 的 Android 端需手动安装 v0.3.52 一次；从 v0.3.52 起后续版本可应用内在线升级。**
- v0.3.51：**在线更新体验补全**。侧栏新增「新版本」徽标与每版本一次提示，后台定时检查更新并缓存结果（不再由每个浏览器每天触发一次完整线路探测）；更新下载失败自动切换下一条可用线路（浏览器/桌面/独立服务端与 Android 原生下载均支持，全部失败后可重试，主动取消不换线）；下载新版本前自动创建更新前备份（完整可移植 ZIP，不含密钥，保留最近 3 份，可在更新页下载或从备份中心恢复，失败不阻断下载）。
- 从 v0.3.36 起，JS 预检支持 **CatPaw 猫爪源 CommonJS 引导壳**（`module.exports/export start` + Node 内置 `require`）：worker 在隔离子进程里 require 并调用 `start(config)`，提供 `catServerFactory`，启动临时端口后校验 `/check` 与 `/config` 站点数，返回 `catpaw_ok`（显示「猫爪服务可用」），计入通过并可自动转正，不会把已转正猫爪源降级。单个 JS 源大小上限已提高到 16MB（10MB 级 CatPaw bundle 可测）。

## 移动端（Android 手机 / 平板 / 电视）

Android 应用已内置完整服务端（Chaquopy Python 3.11 + 全部依赖 + 管理后台 + 试播），装完打开就自动起服务并进入工作台：

- 从 v0.3.46 起 APK 按 ABI 拆分：下载 `TVBox-LAN-<版本>-android-mobile-arm64-v8a.apk`（绝大多数现代手机）或 `TVBox-LAN-<版本>-android-tv-arm64-v8a.apk`（Android TV）；旧 32 位设备选 `-armeabi-v7a.apk`，x86_64 模拟器选 `-x86_64.apk`，不确定选 `-universal.apk`（兼容全部 ABI，体积最大）。也可到 https://github.com/liwei9745/tvbox-lan/releases/latest 选择；
- 手机版与电视版分开打包（不同包名；电视版带 leanback 启动入口 + TV banner，无需触摸屏）；
- 从 v0.3.0 起，Android / Windows / macOS / Linux / 独立服务端共用同一个版本号，全部资产放在同一个 GitHub Release 里。
- 其他设备（电视/电脑）连 `http://手机IP:18090/arcane.json` 即可使用手机上的源；
- 也可以不装 App，直接手机/平板浏览器访问 `http://NAS_IP:18090/app`（工作台已响应式适配）。

iOS 说明：iOS 不允许普通 App 常驻后台运行本地服务，建议 iPhone/iPad 直接用 Safari 打开 NAS 工作台（可「添加到主屏幕」）。

详见 `docs/移动端方案.md`。

## 一体化桌面版（客户端 + 内置服务端）

一个安装包包含**完整的 TVBox-LAN 服务端 + 桌面客户端**，装完双击就自动启动服务并打开工作台，什么都不用配：

| 系统 | 安装包 |
| --- | --- |
| Windows (x64) | `TVBox-LAN-<版本>-win-x64.exe` |
| macOS (arm64) | `TVBox-LAN-<版本>-mac-arm64.dmg` |
| Linux (x64) | `TVBox-LAN-<版本>-linux-x86_64.AppImage` / `.deb` |

> 注：v0.3.36 因 GitHub arm64 macOS runner 持续排队超时，macOS 临时改用 x64 构建（`TVBox-LAN-0.3.36-mac-x64.dmg` / `TVBox-LAN-0.3.36-server-macos-x64.zip`，Apple Silicon 可用 Rosetta）；之后版本恢复 arm64。

特性：

- 启动时自动拉起内置服务端（PyInstaller 打包：Python 运行时 + requests/bs4/lxml/Pillow 等全部依赖 + 管理后台 + 试播服务）；
- 就绪后直接在内置窗口加载工作台（`http://127.0.0.1:18090/app`），不依赖系统浏览器；
- 数据目录：默认 `<userData>/server-data`（Windows 在 `%APPDATA%\TVBox-LAN\server-data`）；可在后台「设置 → 维护 → 数据保存目录」改到其他磁盘并一键迁移现有数据（整目录复制校验、自动重启生效、旧目录保留），支持手动输入绝对路径或点「浏览文件夹」逐级选择宿主机目录；
- Windows 安装器支持自选安装目录（向导中可修改）；安装目录与数据目录相互独立，覆盖安装/升级不丢数据；
- 仍然保留「连接远程 NAS」的启动页：自动发现局域网服务 + 二维码，也能当纯客户端用；
- 菜单「文件 → 启动页」可切回发现/二维码页；窗口关闭即停掉内置服务进程。

下载地址（GitHub Releases）：https://github.com/liwei9745/tvbox-lan/releases

构建：`.github/workflows/release-all.yml`（统一发布：Windows/macOS/Linux 一体化桌面版 + Android APK + 独立服务端），推 tag `v*` 触发。旧的 `.github/workflows/integrated-desktop.yml` 保留用于历史 `app-v*` tag。

## 独立服务端（免安装，下载即用）

不想装 Docker / Python / 任何依赖？下载独立版服务端压缩包，解压后双击启动，浏览器会自动打开工作台。

| 系统 | 压缩包 | 启动方式 |
| --- | --- | --- |
| Windows (x64) | `tvbox-lan-server-windows-x64.zip` | 解压后双击 `Start-TVBox-LAN.bat` |
| macOS (arm64) | `tvbox-lan-server-macos-arm64.zip` | 解压后双击 `Start-TVBox-LAN.command` |
| Linux (x64) | `tvbox-lan-server-linux-x64.zip` | 解压后运行 `./start-tvbox-lan.sh` |

下载地址（GitHub Releases）：https://github.com/liwei9745/tvbox-lan/releases

首次启动会在 `~/.tvbox-lan` 创建数据目录（Windows 为 `C:\Users\<你>\.tvbox-lan`）；默认端口：工作台 `18090`、试播 `18091`。
Windows 还提供 Inno Setup 安装版 `TVBox-LAN-<版本>-server-windows-x64-setup.exe`（可自选安装目录、桌面快捷方式、可选开机自启），与 zip 并存。

- 数据目录可在后台「设置 → 维护 → 数据保存目录」改到其他磁盘并一键迁移（整目录复制校验、自动重启、旧目录保留）；显式 `--data` 启动时仍优先于页面设置。Docker / Android 不支持此项（Docker 请改挂载卷）。

常用参数：

```bash
tvbox-lan-server --port 18090 --player-port 18091   # 改端口
tvbox-lan-server --data /path/to/data             # 改数据目录
tvbox-lan-server --no-browser                     # 不自动打开浏览器
```

- 打包已内置：Python 运行时、requests / bs4 / lxml / pycryptodome / Pillow 等依赖、管理后台前端与资源、试播服务；
- 构建方式：统一发布工作流 `.github/workflows/release-all.yml`（同一 Release 中包含 `TVBox-LAN-<版本>-server-*.zip`）；旧的 `.github/workflows/server-standalone.yml` 保留用于历史 tag；
- 说明：Linux 包为 x64，macOS 包为 arm64（GitHub 免费 runner）；其他架构可自行 `pyinstaller server/pyinstaller.spec`。

## 服务端（开箱即用 Docker）

一条命令起全部服务（nginx 静态 + 管理后台 + 试播服务 + Node JS 执行器 + 猫爪模板）：

```bash
docker run -d --name tvbox-lan \
  -p 18080:80 -p 18090:8000 -p 18091:8001 -p 127.0.0.1:18097:18097 \
  -v tvbox-data:/srv/data -v tvbox-www:/srv/www \
  --restart unless-stopped \
  ghcr.io/liwei9745/tvbox-lan:latest
```

- 打开 `http://NAS_IP:18080` 即为工作台（80 端口也直接托管工作台/API）
- **深度复核（试播）和 JS 预检（Node）都在这同一个镜像里**，无需单独运行 `tvbox-player` 或 `tvbox-jsdev`。只在容器内使用时不必映射 `18097`；要让 Android/TV 远程复用 JS 执行器，再映射 `0.0.0.0:18097:18097` 并设置 `JSDEV_TOKEN`。
- 推荐用 Compose 管理：`docker compose -f docker-compose.allinone.yml up -d`（单容器）；旧的 `docker compose up -d` 仍兼容多容器布局。
- 镜像由 GitHub Actions 自动构建：推 tag `server-v*` 或 push main 即更新 `ghcr.io/liwei9745/tvbox-lan:latest`（amd64 + arm64）

## 桌面客户端（开箱即用）

不想手动找 TVBox / OK影视 / 猫源客户端？可以直接下载 TVBox-LAN 桌面客户端：

- 支持 **Windows / macOS / Linux**（x64 + arm64）；
- 内置**局域网自动发现**（UDP 广播 + 网段扫描），点一下就找到你的 NAS 服务；
- 生成**二维码**（后台地址 / 猫源订阅地址），手机电视扫码直达；
- 普通用户只需要：**下载 → 双击 → 点「自动发现」→ 一键打开工作台**。

下载地址（GitHub Releases）：

```
https://github.com/liwei9745/tvbox-lan/releases
```

发版方式：推 tag `desktop-v*` 触发 GitHub Actions 自动构建三平台安装包（详见 `apps/tvbox-lan-desktop/README.md` 与 `docs/GitHub-Actions-多平台客户端构建方案.md`）。

## 目录结构

```
├── docker-compose.allinone.yml  全合一单容器（推荐：nginx + admin + player + Node + 猫爪模板）
├── docker-compose.yml     多容器兼容布局（nginx + admin + player + jsdev）
├── nginx.conf              旧多容器布局的静态托管 + 相对路径改写
├── deploy.sh               飞牛/Dein 上一键部署与自检（旧多容器布局）
├── server/                 全合一服务端 Docker 镜像（nginx+admin+player+Node+猫爪模板）
├── admin/
│   ├── admin.py            后台服务（纯标准库）
│   ├── shells.py           多空壳配置生成 / 导出
│   ├── ui.html             单页界面
│   └── hls.min.js          本地 hls.js
├── player/
│   ├── player.py           试播服务 + /cms 桥 + /p 代理
│   ├── runner.py           单源子进程执行器
│   └── base/spider.py      base.spider 兼容层
├── apps/tvbox-lan-desktop/  桌面客户端（Electron，三平台）
├── .github/workflows/       GitHub Actions 三平台构建工作流
├── www/                    nginx 静态目录（tvbox.json + py/）
├── data/                   收件箱 / 备份 / 归档 / 状态（不入库）
└── live-iptv-api/          可选：Guovin/iptv-api 直播源（18081）
```

## 已知限制

| 限制 | 原因 | 绕法 |
|---|---|---|
| 3 类源不能网页试播 | `import java`（jar 壳）、源自己起常驻本地服务、需要专用解析器 | 电视端播；或换线路 |
| 浏览器播不了 H.265 | 浏览器解码能力 | 电视端播 |
| 猫影视桥偏慢 | 每个请求一个子进程 | 接受；或改用 TVBox 系 |
| 直播填的是聚合地址 | `lives` 只存 txt/m3u 地址 | `/live.m3u` 会自动合并 |
| 后台默认无密码 | 局域网自用 | 设 `ADMIN_PASSWORD`，见 `部署说明.md` 第八节 |

## 安全

- **JS 执行器默认只监听 `127.0.0.1`**（`JSDEV_HOST` 可改）。全合一容器内为 `0.0.0.0` 才能经端口映射供局域网复用；**不映射 `18097` 时它只在容器内可达**，`docker-compose.allinone.yml` 默认只绑宿主机 `127.0.0.1`。standalone 源码模式强制回环。Android/TV 远程复用时在 `.env` 设 `JSDEV_BIND_IP=0.0.0.0`，并务必同时设置 `JSDEV_TOKEN`。可用 `JSDEV_TOKEN` 设共享 token：admin 的 `js_dev_call` 会带 `X-JSDev-Token` 头，worker 用 `timingSafeEqual` 校验；未设时保持旧行为（旧多容器 Compose 的独立 `tvbox-jsdev` 容器同样需设 `JSDEV_HOST=0.0.0.0`）。standalone / 全合一 Docker 每次启动自动生成随机 token。**JS 预检会执行导入的 JS 源码和 CatPaw 的 Node require，仍不是强沙箱；只导入可信源，不要把 JS 执行器或后台暴露公网。**

- 默认监听 `0.0.0.0` 且后台无鉴权，**不要直接暴露到公网**；要暴露请走反代 + `ADMIN_PASSWORD` + HTTPS。
- 服务端会执行你导入的 `.py`，请只导入可信来源的源。旧多容器布局里管理后台以 `1000:1001` 运行；全合一镜像因内置 nginx 以 root 启动，请只挂载必要目录、不要暴露公网。
- 可选 `browser-probe`（18093）会用无头浏览器访问用户给定的分享页：默认只监听回环、仅 http/https、默认拦截私网/回环/metadata（Clash fake-IP 的 `198.18.0.0/15` 默认放行，可用 `BROWSER_PROBE_BLOCK_BENCHMARK=1` 关闭）、可设 `BROWSER_PROBE_TOKEN`；不要暴露公网。它不进入主镜像，不保存 Cookie/请求头，浏览器证据只保留脱敏 host/path。

## 免责声明

本项目只是播放器/源的**自托管工具**，不提供、不存储、不分发任何影视内容。你导入的源、以及由此产生的访问行为，由你自行负责。

## License

MIT

# TVBox JSMd5 / CatVod JS 源 本地开发与测试环境

> 结论先说：**这条方向很适合当前项目**——它能把"JS 源/js.md5 包"的验证从「安卓模拟器里点 UI」变成「Node 里毫秒级跑一遍」，适合做成工作台的自动预检；但**不能**用来构建 ArcaneTV 客户端本身（官方只发 APK，源码未公开）。

## 1. 调研：这些东东是怎么开发出来的

### 1.1 ArcaneTV 客户端

从官方 APK `ArcaneTV-20.2-arm64.apk` 逆向可见：

| 证据 | 说明 |
| --- | --- |
| `classes*.dex` + `lib/arm64-v8a/` | Kotlin/Java + 原生库 |
| `libquickjs-android-wrapper.so` | QuickJS 运行时（跑 JS 爬虫） |
| `libchaquopy_java.so` / `libpython3.10.so` / `assets/chaquopy/` | **Chaquopy**：在 Android 里内嵌 Python 3.10（跑 py 爬虫） |
| `libmpv`/`libffmpeg`/`libass` | Media3/ExoPlayer + FFmpeg + libass 播放内核 |
| `com.nexttgtv.app.plugin.*` | 插件系统（JAR/JS/PY 接口、FongMi 兼容层 `FongmiConfigClient`） |
| `assets/logvar/*.cjs` + `libnode` | 内置 Node 运行时资源包 |

**开发环境推断**：Android Studio（Gradle/AGP + Kotlin + Jetpack Compose）+ NDK（FFmpeg/mpv/libass 交叉编译）+ Chaquopy + QuickJS 封装；它本身是 FongMi/NextTGTV 系的分支（APK 里 `assets/licenses/fongmi/` 有 FongMi 来源声明）。源码未公开，**只能拿 APK 在模拟器/真机上验证，无法自行构建**。

### 1.2 `index.js.md5`（WebHome 首页包）

`index.js.md5` = 一个 **WebHome 首页应用包** 的校验文件（内容就是 `index.js` 的 MD5 十六进制），客户端用它判断首页包是否需要更新。

首页包本身是「HTML + JS 打包成单文件 index.js」，由 webhtv 的 **webhome-devkit** 这类脚手架开发：

- `webhome-devkit/templates/homepages/basic-homepage.html`（首页模板）
- `templates/extensions/`（插件模板）、`examples/`、`docs/`、`skills/`
- 开发：前端工程（Vite/esbuild 打包）→ 产出 `index.js` → 计算 MD5 得 `index.js.md5` → 托管到 http(s)
- 运行时：客户端下载 index.js → 校验 MD5 → 在 WebView 里跑 → 通过 `window.fongmiBridge` / homePage 与原生播放器交互

### 1.3 JS 源（spider.js / CatVod JS 爬虫）

社区最完整的开源开发仓库是 **TVSpider-js**（juejijianghuaa/TVSpider-js）：

- `js/*.js`：每个站点一个爬虫（douban.js、huya.js…）
- `nodejs/`：esbuild / rollup / babel / nodemon / eslint 配置
- `package.json` 依赖：axios、crypto-js、log4js、qs、tunnel
- `build.py`：生成配置、产出 dist 分支
- 宿主 API：`req/http`、`local`、`md5X/aesX`、`js2Proxy` 等（由 TVBox 客户端注入）

开发环境 = **Node.js + VS Code + esbuild/rollup（可选 Python 构建脚本）**，在 Node 里用宿主 API 的 shim 就能本地跑/测。

## 2. 本目录搭好的本地环境（无需模拟器）

```
tools/jsdev/
├── package.json
├── lib/catvod-host.mjs      # CatVod/FongMi 宿主 API shim（req/http/local/md5/aes/base64/js2Proxy…）
├── run-spider.mjs           # 单文件 JS 源测试 CLI（home/category/detail/search/player）
├── samples/
│   ├── spider-demo.js       # 离线演示源（验证 harness）
│   └── spider-remote.js     # 走真实 HTTP 的演示源
├── webhome/
│   ├── src/                 # WebHome 源码（index.html + main.js）
│   ├── build-webhome.mjs    # 构建 index.js + index.html + index.js.md5
│   ├── mock-host.mjs        # 本地托管 + mock 客户端接口
│   └── dist/                # 构建产物（含 md5）
└── README.md
```

> 只依赖 Node 自带的 `fetch`/`vm`/`crypto`/`child_process`（同步 req 用系统 curl 实现），**不需要 npm install**。

### 2.1 测试一个 JS 源

```bash
# 离线演示
node run-spider.mjs samples/spider-demo.js --action home
node run-spider.mjs samples/spider-demo.js --action category --args "tid=2"
node run-spider.mjs samples/spider-demo.js --action search --args "wd=测试"

# 真实网络（把 host 换成你的源地址）
node run-spider.mjs samples/spider-remote.js --action home

# 也可以直接跑 URL 上的 spider.js
node run-spider.mjs https://example.com/spider.js --action home
```

输出为 JSON（含 rule、函数名、耗时、结果、spider 日志）。

### 2.2 构建并验证 js.md5 首页包

```bash
node webhome/build-webhome.mjs        # 产出 dist/index.js、index.html、index.js.md5
node webhome/mock-host.mjs 18088      # 本地托管，浏览器打开 http://127.0.0.1:18088/
```

构建出的 `index.js.md5` 与文件实际 MD5 一致（已验证：`6df5d27c…`），客户端更新逻辑与此一致。

## 3. 本环境已做的验证（实测）

| 测试 | 结果 |
| --- | --- |
| 离线 spider：home/category/search | ✅ 返回 class 与列表 JSON |
| 真实 HTTP spider（req 同步） | ✅ 从工作台 `/t.json` 读到 5 个真实站点 |
| WebHome 构建 + MD5 校验 | ✅ 生成的 md5 与文件实际值一致 |
| WebHome 本地托管 + 浏览器渲染 | ✅ 页面正常渲染 mock 数据（截图可查） |

## 4. 与当前开发的契合度建议

**适合做的：**

1. **JS 源自动预检**：把 `run-spider.mjs` 接到工作台（Node 容器/独立 worker），对导入的 `.js` 源自动跑 `homeContent`，判定"能跑/不能跑"，不用再靠模拟器 UI 点击；
2. **js.md5 包解析**：已有 bundle 解析（WebHome 识别 + 提取 CMS/JS 候选），可再加"本地跑首页包 JS"的静态检查；
3. **批量回归**：一次跑几十个 js 源，结果入检测记录/候选区。

**不适合 / 不建议的：**

1. 自行构建 ArcaneTV 客户端（闭源，重build无意义）——客户端最终兼容性仍用模拟器/真机验证；
2. 直接把 drpy/加密(`ENC1:`)包当标准 JS 源跑——需要额外运行时，现有环境只覆盖标准 CatVod/FongMi JS 源。

**推荐下一步**：在工作台加一个 Node 侧执行器（例如 docker `node:22-alpine` 容器挂载 `tools/jsdev`），暴露 `POST /api/js/test` 给检测中心，把"JS 源检测"从模拟器链路里独立出来。


## 5. 已接入工作台（Node 执行器）

部署方式（NAS 上已运行）：

```bash
docker run -d --name tvbox-jsdev --restart unless-stopped \
  -p 18097:18097 -e PORT=18097 -e ALLOW_PRIVATE=1 \
  -v /vol1/1000/docker/tvbox-lan/tools/jsdev:/app -w /app \
  node:22-alpine node worker.mjs
```

工作台接口：

| 接口 | 作用 |
| --- | --- |
| `POST /api/js/test` | 单个 JS 源测试：`{key}` / `{url}` / `{script}` |
| `POST /api/js/scan` | 批量测试配置里所有 `.js` 源，可选 `promote` 自动转正通过的 |
| `GET /api/js/results` | 最近一次测试结果 |

检测中心「高级工具 → JS 源本地测试」已接入，实测输出：

- 可运行：正常返回 homeContent 的站点数；
- **需构建**：ESM（import/export）源，需先打包成单文件；
- 不可运行：非爬虫脚本（如 AppV7 应用脚本）。

## 6. 适合当前开发吗

**适合**：JS 源检测已从"模拟器里点 UI"变成"Node 里毫秒级执行"（单源几十毫秒），可批量、可自动转正、可入检测记录。下一步优化：给执行器内置 esbuild，自动把 ESM 源打成单文件后再测。

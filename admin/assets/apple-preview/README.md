# TVBox LAN · Apple 风格备用方案（设计预览）

这是一套独立于当前深色控制台的 Apple Human Interface Guidelines 风格提案，只读预览、不写入配置、不启动任务。

> **正式应用已支持双主题**：顶栏「经典 / Apple」可在经典深色控制台与 Apple 主题之间即时切换并记住选择；Apple 主题复用全部现有功能（入口 `/app?ui=apple`）。本目录是只读的高保真设计参照，展示更完整的 Apple 布局模式（健康色带、分组列表等）。

## 查看方式

- 本地 / 飞牛：`http://<后台地址>/assets/apple-preview/index.html`
- 或从当前后台「使用指南」页的「Apple 风格备用方案」按钮打开。

## 内容

- **概览**：源健康色带 + 7 类状态图例、快速开始分组列表、最近扫描、系统状态、待处理。
- **资源库**：真实分页 / 状态筛选 / 搜索；点击源打开 Apple 风格 Sheet 详情。
- **检测中心**：源检测 / 真机测试分段控件、选项开关、最近扫描摘要、L5 实机状态条。
- **设置**：网络与分流、扫描与实机、发布与通知、源登录、维护五个分段；镜像当前设置页的 12 栏两列 + 通栏条结构；数据目录支持真实宿主机文件夹选择 Sheet。
- 支持浅色 / 深色（工具栏切换仅用于预览评审；正式接入后应跟随系统外观，不提供应用内外观开关）与 390px 移动端悬浮 Tab Bar。

## 设计基线

- 布局：macOS 宽屏 260px 玻璃侧栏 + 玻璃工具栏；<900px 切换为居中悬浮 Tab Bar（`sidebars.md` / `toolbars.md` / `designing-for-macos.md`）。
- 材质：内容层使用标准分组卡片，Liquid Glass 近似材质仅用于侧栏、工具栏与 Tab Bar（`materials.md › Liquid Glass`）。
- 组件：分组列表（`lists-and-tables.md`）、分段控件（`segmented-controls.md`）、按钮样式（`buttons.md`）、Sheet（`sheets.md`）、搜索字段（`search-fields.md`）。
- 字体与令牌：`apple-style.css` 来自 `apple-design` 技能；系统字体栈、Body 17 / Headline 17 / Footnote 13 / Caption 12；触控目标 ≥44px；焦点环 3px；支持 reduced motion / reduced transparency / increased contrast。
- 对比度：`node scripts/contrast.mjs admin/assets/apple-preview/apple-style.css --tokens references/tokens.md` 全部通过（27 项令牌一致，浅/深色文字对均 ≥4.5:1）；库项首字图标自定义色对实测 4.53–7.64:1。

## 实现边界

- 页面通过 GET 读取本机 `/api/governance`、`/api/state`、`/api/library`、`/api/engine/scan`、`/api/settings`、`/api/service/status`、`/api/data-location`、`/api/runtime`、`/api/publish`、`/api/browser/status`；仅目录选择使用 `POST /api/data-location/browse`（只读目录列表）。
- 所有设置保存 / 检测 / 删除 / 刷新按钮均为预览：只弹出提示，不调用写入接口；开关仅改变本地视觉状态。
- 其余页面（导入、客户端订阅、设备等）沿用相同组件与模式，待方案确认后再逐页接入。

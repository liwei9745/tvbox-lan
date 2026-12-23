/* ============ pages/help.js：使用说明与平台客户端指引 ============ */
import { card, tag } from "../ui.js";

export default async function help(root){
  root.innerHTML =
    '<div style="max-width:960px;margin:0 auto;display:flex;flex-direction:column;gap:16px">' +
      '<div class="card" style="background:linear-gradient(135deg,rgba(59,130,246,0.1),rgba(147,51,234,0.1));border:1px solid rgba(59,130,246,0.2)">' +
        '<h2 style="margin:0 0 8px 0;font-size:20px;display:flex;align-items:center;gap:8px">' +
          '<svg class="ico" style="width:24px;height:24px;color:var(--accent)"><use href="#i-tv"/></svg>' +
          'TVBox-LAN · 全平台使用指南与版本指引' +
        '</h2>' +
        '<p style="margin:0;color:var(--muted);line-height:1.6">' +
          '欢迎使用 TVBox-LAN！本系统将您的 Python 蜘蛛源与 CMS 接口统一收归至局域网服务端，电视及手机端只需填入一个接口地址即可开箱即用。' +
        '</p>' +
      '</div>' +

      card("🚀 一分钟快速上手",
        '<div style="display:flex;flex-direction:column;gap:12px;line-height:1.6">' +
          '<div><b>1. 导入源</b>：前往左侧「<a href="#/import" style="color:var(--accent)">导入源</a>」，上传您的 <code>.py</code> 蜘蛛源、<code>.zip</code> 压缩包，或远程 JSON 订阅地址。</div>' +
          '<div><b>2. 测活与转正</b>：前往「<a href="#/stage" style="color:var(--accent)">检测中心</a>」一键扫描，系统会自动测试首页、分类与播放，过滤失效源。</div>' +
          '<div><b>3. 复制接口填入电视端</b>：前往「<a href="#/clients" style="color:var(--accent)">客户端订阅</a>」，复制对应的订阅地址（如 TVBox / OK影视 / 天光云影）。</div>' +
        '</div>'
      ) +

      card("📱 全平台统一下载 · 同一版本同一个 Release",
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px">' +
          '<div class="card flat" style="border:1px solid var(--line);padding:14px">' +
            '<div style="font-weight:600;font-size:15px;margin-bottom:6px;display:flex;align-items:center;gap:6px">' +
              '<svg class="ico" style="width:18px;height:18px"><use href="#i-phone"/></svg> Android 手机版 / 电视版 (APK)' +
            '</div>' +
            '<p class="hint" style="margin:0 0 10px 0;line-height:1.5">内置完整 Python 3.11 服务端，装完打开即自动启动后台并进入工作台。手机版与电视版分开安装：手机版提供触屏界面和联网/后台权限引导，电视版保留 TV banner 与遥控方向键适配。</p>' +
            '<div class="row" style="gap:8px">' +
              '<a href="https://github.com/liwei9745/tvbox-lan/releases/latest" target="_blank" class="btn sm primary">下载 Android APK</a>' +
              '<span class="hint" style="font-size:12px">⚠️ 旧版签名不同请先卸载</span>' +
            '</div>' +
          '</div>' +

          '<div class="card flat" style="border:1px solid var(--line);padding:14px">' +
            '<div style="font-weight:600;font-size:15px;margin-bottom:6px;display:flex;align-items:center;gap:6px">' +
              '<svg class="ico" style="width:18px;height:18px"><use href="#i-tv"/></svg> Windows / macOS / Linux 桌面版' +
            '</div>' +
            '<p class="hint" style="margin:0 0 10px 0;line-height:1.5">一体化客户端：内置完整 PyInstaller 服务端 + Electron 桌面窗口，双击即用，自动托盘后台常驻。Windows / macOS / Linux 安装包与 Android APK 同在最新统一 Release 中。</p>' +
            '<div class="row" style="gap:8px">' +
              '<a href="https://github.com/liwei9745/tvbox-lan/releases/latest" target="_blank" class="btn sm primary">下载桌面版安装包</a>' +
            '</div>' +
          '</div>' +

          '<div class="card flat" style="border:1px solid var(--line);padding:14px">' +
            '<div style="font-weight:600;font-size:15px;margin-bottom:6px;display:flex;align-items:center;gap:6px">' +
              '<svg class="ico" style="width:18px;height:18px"><use href="#i-database"/></svg> Docker / NAS 容器部署' +
            '</div>' +
            '<p class="hint" style="margin:0 0 10px 0;line-height:1.5">适合飞牛 OS、群晖、Debian 等 NAS 环境，通过 Docker Compose 一键启动 Nginx + Admin + Player。</p>' +
            '<div class="row" style="gap:8px">' +
              '<a href="https://github.com/liwei9745/tvbox-lan" target="_blank" class="btn sm ghost">查看 GitHub 源码</a>' +
            '</div>' +
          '</div>' +
        '</div>'
      ) +

      card("📺 电视空壳软件推荐与接口对应表",
        '<div style="overflow-x:auto">' +
          '<table style="width:100%;border-collapse:collapse;font-size:14px">' +
            '<thead><tr style="border-bottom:2px solid var(--line);text-align:left"><th style="padding:8px">空壳客户端</th><th style="padding:8px">对应后台接口地址</th><th style="padding:8px">特点</th></tr></thead>' +
            '<tbody>' +
              '<tr style="border-bottom:1px solid var(--line)"><td style="padding:8px"><b>TVBox / 影视仓</b></td><td style="padding:8px"><code style="background:var(--bg);padding:2px 6px;border-radius:4px">/tvbox.json</code></td><td style="padding:8px">最经典的开源多仓空壳，完美支持 Spider。</td></tr>' +
              '<tr style="border-bottom:1px solid var(--line)"><td style="padding:8px"><b>OK影视 (FongMi)</b></td><td style="padding:8px"><code style="background:var(--bg);padding:2px 6px;border-radius:4px">/ok.json</code></td><td style="padding:8px">轻量快速，界面现代，对点播和直播极佳。</td></tr>' +
              '<tr style="border-bottom:1px solid var(--line)"><td style="padding:8px"><b>天光云影</b></td><td style="padding:8px"><code style="background:var(--bg);padding:2px 6px;border-radius:4px">/tgyy.json</code></td><td style="padding:8px">功能丰富的家庭影音空壳。</td></tr>' +
              '<tr><td style="padding:8px"><b>猫影视 (CatVod)</b></td><td style="padding:8px"><code style="background:var(--bg);padding:2px 6px;border-radius:4px">/api/cfg/catvod</code></td><td style="padding:8px">通过内置苹果CMS桥接支持 Python 蜘蛛源。</td></tr>' +
            '</tbody>' +
          '</table>' +
        '</div>'
      ) +
    '</div>';
}

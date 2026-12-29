/* ============ pages/help.js：使用说明与平台客户端指引 ============ */
import { card } from "../ui.js";

export default async function help(root){
  root.innerHTML =
    '<div class="help-layout">' +
      '<section class="card help-hero">' +
        '<div class="help-hero-icon" aria-hidden="true"><svg class="ico" focusable="false"><use href="#i-tv"/></svg></div>' +
        '<div class="help-hero-text">' +
          '<div class="eyebrow">使用指南</div>' +
          '<h2>TVBox-LAN 全平台使用指南</h2>' +
          '<p>把 Python 蜘蛛源与 CMS 接口统一收归到局域网服务端，电视和手机只需填入一个接口地址即可开箱即用。</p>' +
          '<div class="row" style="gap:8px;margin-top:12px"><a class="btn primary sm" href="#/import">导入源</a><a class="btn ghost sm" href="#/stage">检测中心</a><a class="btn ghost sm" href="#/clients">客户端订阅</a><a class="btn ghost sm" href="/assets/apple-preview/index.html" target="_blank" rel="noopener">Apple 风格备用方案</a></div>' +
        '</div>' +
      '</section>' +
      '<div class="help-grid">' +
        '<div class="help-col">' +
          card("一分钟快速上手",
            '<ol class="help-steps">' +
              '<li><b>导入源</b><span>前往「<a href="#/import">导入源</a>」，上传 <code>.py</code> 蜘蛛源、<code>.zip</code> 压缩包，或填写远程 JSON 订阅地址。</span></li>' +
              '<li><b>测活与转正</b><span>前往「<a href="#/stage">检测中心</a>」一键扫描，系统会自动测试首页、分类与播放，过滤失效源。</span></li>' +
              '<li><b>复制接口填入电视端</b><span>前往「<a href="#/clients">客户端订阅</a>」，复制对应的订阅地址（如 TVBox / OK影视 / 天光云影）。</span></li>' +
            '</ol>'
          ) +
          card("电视空壳软件推荐与接口对应表",
            '<div class="scroll">' +
              '<table class="tbl help-table">' +
                '<thead><tr><th>空壳客户端</th><th>对应后台接口地址</th><th>特点</th></tr></thead>' +
                '<tbody>' +
                  '<tr><td><b>TVBox / 影视仓</b></td><td><code>/tvbox.json</code></td><td>最经典的开源多仓空壳，完美支持 Spider。</td></tr>' +
                  '<tr><td><b>OK影视 (FongMi)</b></td><td><code>/ok.json</code></td><td>轻量快速，界面现代，对点播和直播极佳。</td></tr>' +
                  '<tr><td><b>天光云影</b></td><td><code>/tgyy.json</code></td><td>功能丰富的家庭影音空壳。</td></tr>' +
                  '<tr><td><b>猫影视 (CatVod)</b></td><td><code>/api/cfg/catvod</code></td><td>通过内置苹果CMS桥接支持 Python 蜘蛛源。</td></tr>' +
                '</tbody>' +
              '</table>' +
            '</div>'
          ) +
        '</div>' +
        '<div class="help-col">' +
          card("全平台下载",
            '<div class="help-downloads">' +
              '<div class="help-download">' +
                '<div class="help-download-head"><span class="help-download-ico" aria-hidden="true"><svg class="ico" focusable="false"><use href="#i-phone"/></svg></span><b>Android 手机版 / 电视版</b></div>' +
                '<p>内置完整 Python 3.11 服务端，装完打开即自动启动后台并进入工作台。手机版提供触屏界面和联网/后台权限引导；电视版保留 TV banner 与遥控方向键适配。</p>' +
                '<div class="row" style="gap:8px"><a href="https://github.com/liwei9745/tvbox-lan/releases/latest" target="_blank" rel="noopener" class="btn primary sm">下载 Android APK</a><span class="hint">旧版签名不同请先卸载</span></div>' +
              '</div>' +
              '<div class="help-download">' +
                '<div class="help-download-head"><span class="help-download-ico" aria-hidden="true"><svg class="ico" focusable="false"><use href="#i-tv"/></svg></span><b>Windows / macOS / Linux 桌面版</b></div>' +
                '<p>一体化客户端：内置完整 PyInstaller 服务端 + Electron 桌面窗口，双击即用，自动托盘后台常驻。桌面安装包与 Android APK 同在最新统一 Release 中。</p>' +
                '<div class="row" style="gap:8px"><a href="https://github.com/liwei9745/tvbox-lan/releases/latest" target="_blank" rel="noopener" class="btn primary sm">下载桌面版安装包</a></div>' +
              '</div>' +
              '<div class="help-download">' +
                '<div class="help-download-head"><span class="help-download-ico" aria-hidden="true"><svg class="ico" focusable="false"><use href="#i-database"/></svg></span><b>Docker / NAS 容器部署</b></div>' +
                '<p>适合飞牛 OS、群晖、Debian 等 NAS 环境，通过 Docker Compose 一键启动 Nginx + Admin + Player。</p>' +
                '<div class="row" style="gap:8px"><a href="https://github.com/liwei9745/tvbox-lan" target="_blank" rel="noopener" class="btn ghost sm">查看 GitHub 源码</a></div>' +
              '</div>' +
            '</div>',
            '<span class="hint">同一版本 · 同一个 Release</span>'
          ) +
        '</div>' +
      '</div>' +
    '</div>';
}

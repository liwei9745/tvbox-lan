/* ============ pages/compat.js：兼容与回滚 ============ */
import { api, esc, toast, $ } from "../core.js";
import { card, tag, empty } from "../ui.js";

const MAP = [
  ["旧版 看板", "#/dashboard", "概览 · KPI / 系统状态"],
  ["旧版 候选区", "#/stage", "检测中心 · 引擎/真机 + 单源检测"],
  ["旧版 在线源", "#/import?tab=web", "导入源 · 在线源"],
  ["旧版 源管理", "#/library?tab=table", "资源库 · 表格视图"],
  ["旧版 试播", "#/ops?tab=play", "运行 · 单源诊断"],
  ["旧版 导入", "#/import", "导入源 · 文件/地址/收件箱"],
  ["旧版 去重", "#/dedupe", "源治理 · 重复清理"],
  ["旧版 直播", "#/live", "交付 · 直播源"],
  ["旧版 备份", "#/backup", "系统 · 备份与回滚（含 9 种导出）"],
  ["旧版 设置", "#/settings", "系统 · 设置（5 个 Tab）"],
  ["旧版 资源库", "#/library", "源治理 · 资源库"],
  ["旧版 接口 / 空壳", "#/clients", "交付 · 客户端订阅（含预览）"]
];

export default async function compatPage(root){
  root.innerHTML =
    card("旧版能力对照",
      '<div class="hint">旧版每个页面在新版的位置；点击直达。旧版仍可通过 <a href="/legacy" target="_blank" rel="noopener">/legacy</a> 打开（30 天过渡期）。</div>' +
      // TV 只让整页纵向滚动，避免表头遮住回移的焦点。类选择器也覆盖运行时晚到的情况。
      '<style>.compat-map{max-height:52vh}html.tv-mode .compat-map{max-height:none}</style>' +
      '<div class="scroll compat-map" style="margin-top:12px">' +
        '<table class="tbl"><thead><tr><th>旧版页面</th><th>新版位置</th><th>说明</th><th>操作</th></tr></thead><tbody>' +
        MAP.map(([old, href, note]) =>
          "<tr><td>" + esc(old) + "</td><td class='mono hint'>" + esc(href) + "</td>" +
          "<td class='hint'>" + esc(note) + "</td>" +
          '<td><a class="btn ghost sm" href="' + esc(href) + '">打开</a></td></tr>').join("") +
        "</tbody></table></div>") +
    card("旧版已下线",
      '<div class="row" style="gap:6px">' + tag("已移除", "ok") + tag("旧版控制台不再提供") + "</div>" +
      '<div class="hint" style="margin-top:8px">旧版工作台（ui.html）已删除，相关旧地址（/stage、/settings、/play 等）会重定向到新版工作台。</div>') +
    card("下线计划",
      '<div class="hint" style="line-height:1.9">' +
        "· 第 1–30 天：/legacy 只读保留，导航仅保留本页入口；<br>" +
        "· 第 30 天后：可移除 admin/ui.html，/legacy 返回说明页；<br>" +
        "· 导出/备份数据不受影响（data/backups 仍在）。" +
      "</div>");
}

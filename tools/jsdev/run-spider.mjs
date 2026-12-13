#!/usr/bin/env node
/** 用法：
 *   node run-spider.mjs samples/spider-demo.js --action home
 *   node run-spider.mjs https://xxx/spider.js --action category --args tid=1,pg=1
 *   node run-spider.mjs ./spider.js --action detail --args id=123
 * 支持 FongMi/CatVod 单文件 JS 源（homeContent/categoryContent/detailContent/searchContent/playerContent）。
 */
import vm from "node:vm";
import { loadSpider } from "./lib/catvod-host.mjs";

const ACTIONS = {
  home: ["homeContent", "home"],
  category: ["categoryContent", "category"],
  detail: ["detailContent", "detail"],
  search: ["searchContent", "search"],
  player: ["playerContent", "play"]
};
// 每个动作对应的位置参数（从 --args 里取）
const CALL_SPEC = {
  categoryContent: ["tid", "pg", "filter", "extend"],
  detailContent: ["ids"],
  searchContent: ["wd", "quick"],
  playerContent: ["flag", "id", "vipFlags"]
};

function parseArgs(argv) {
  const out = { action: "home", args: {}, file: "" };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--action") out.action = argv[++i];
    else if (a === "--args") {
      for (const kv of String(argv[++i] || "").split(";")) {
        const [k, ...v] = kv.split("=");
        if (k) out.args[k] = v.join("=");
      }
    } else if (!a.startsWith("--") && !out.file) out.file = a;
  }
  return out;
}

const main = async () => {
  const { file, action, args } = parseArgs(process.argv.slice(2));
  if (!file) { console.error("用法: node run-spider.mjs <spider.js|url> --action home"); process.exit(2); }
  const t0 = Date.now();
  const sp = await loadSpider(file);
  const fns = ACTIONS[action] || ACTIONS.home;
  const fnName = fns.find((n) => sp.fns.includes(n)) || null;
  if (!fnName) {
    console.log(JSON.stringify({ ok: false, error: "脚本里没有找到 " + fns.join(" / ") + " 函数", name: sp.name,
      rule: sp.rule ? { title: sp.rule.title, host: sp.rule.host } : null, functions: sp.fns.slice(0, 40) }, null, 2));
    process.exit(1);
  }
  let result;
  try {
    const spec = CALL_SPEC[fnName] || [];
    const expr = spec.length
      ? "return await " + fnName + "(..." + JSON.stringify(spec.map((k) => args[k])) + ");"
      : "return await " + fnName + "();";
    const call = vm.runInContext("(async () => { " + expr + " })()", sp.ctx);
    result = await call;
  } catch (e) {
    console.log(JSON.stringify({ ok: false, error: String(e && e.message || e), fn: fnName, name: sp.name }, null, 2));
    process.exit(1);
  }
  console.log(JSON.stringify({ ok: true, name: sp.name, fn: fnName, ms: Date.now() - t0,
    rule: sp.rule ? { title: sp.rule.title, host: sp.rule.host } : null, result }, null, 2).slice(0, 8000));
  const logs = (sp.logs || []).slice(-20);
  if (logs.length) console.error("\n[spider logs]", logs.map((x) => x[0] + ": " + x[1]).join("\n"));
};
main().catch((e) => { console.error("ERROR", e); process.exit(1); });

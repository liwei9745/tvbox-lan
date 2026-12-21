"use strict";
// Never accepts a URL, path, or code from the renderer. vm is NOT a sandbox for external sources.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { createHash } = require("node:crypto");
const assert = require("node:assert/strict");
const expected = "1d0f29f2f16ccc992fca81361ca9fe90e078c94160b806b85c66bd8505f2f49d";

function runDemo() {
  const file = path.basename(__dirname) === "js-demo"
    ? path.join(__dirname, "spider-demo.js")
    : path.resolve(__dirname, "../../tools/jsdev/samples/spider-demo.js");
  const js = fs.readFileSync(file, "utf8").replace(/\r\n/g, "\n");
  assert.equal(createHash("sha256").update(js).digest("hex"), expected);
  const ctx = vm.createContext(Object.create(null), {codeGeneration:{strings:false, wasm:false}});
  vm.runInContext(js, ctx, {timeout: 500});
  assert.equal(ctx.homeContent().class.map(x => x.type_name).join(","), "电影,电视剧,动漫");
  assert.equal(ctx.categoryContent("2", 1).list.map(x => x.vod_id).join(","), "2-a,2-b");
  assert.equal(ctx.searchContent("测试").list[0].vod_name, "测试 搜索结果");
  const item = ctx.detailContent(["2-a"]).list[0];
  assert.equal(item.vod_id, "2-a");
  const url = item.vod_play_url.split("$")[1];
  const play = ctx.playerContent(item.vod_play_from, url, []);
  assert.equal(play.parse, 0);
  assert.equal(play.url, "http://demo.local/a.m3u8");
  return {ok:true, profile:"offline-demo", node:process.versions.node, checks:5};
}

const result = runDemo();
if (process.parentPort) process.parentPort.postMessage(result);
else console.log(JSON.stringify(result));

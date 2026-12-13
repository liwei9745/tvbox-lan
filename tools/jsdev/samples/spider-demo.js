// 演示用 CatVod/FongMi JS 源：不访问网络，用来验证本地测试环境
var rule = {
  title: "本地演示源",
  host: "http://demo.local",
  homeUrl: "/",
  url: "/list?tid=fyclass&page=fypage",
  searchUrl: "/search?wd=**",
  class_name: "电影&电视剧&动漫",
  class_url: "1&2&3",
  headers: { "User-Agent": "TVBox-LAN-jsdev" }
};

function homeContent() {
  return {
    class: [
      { type_id: "1", type_name: "电影" },
      { type_id: "2", type_name: "电视剧" },
      { type_id: "3", type_name: "动漫" }
    ],
    filters: {}
  };
}

function categoryContent(tid, pg, filter, extend) {
  return {
    page: Number(pg || 1), pagecount: 3, limit: 6, total: 18,
    list: [
      { vod_id: tid + "-a", vod_name: "演示影片A", vod_pic: "", vod_remarks: "HD" },
      { vod_id: tid + "-b", vod_name: "演示影片B", vod_pic: "", vod_remarks: "更新至2集" }
    ]
  };
}

function detailContent(ids) {
  return { list: [{ vod_id: ids[0], vod_name: "演示影片A", vod_play_from: "演示线路", vod_play_url: "第1集$http://demo.local/a.m3u8" }] };
}

function searchContent(wd, quick) {
  return { list: [{ vod_id: "s-1", vod_name: wd + " 搜索结果", vod_remarks: "HD" }] };
}

function playerContent(flag, id, vipFlags) {
  return { parse: 0, url: id, header: rule.headers };
}

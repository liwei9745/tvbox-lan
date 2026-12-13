// 演示：通过宿主 req() 访问真实 HTTP（这里用工作台的公开配置做验证）
var rule = { title: "远程请求演示", host: "http://192.168.100.5:18080", headers: { "User-Agent": "tvbox-jsdev" } };

function homeContent() {
  var r = req(rule.host + "/t.json");
  var classes = [];
  try {
    var cfg = JSON.parse(r.content || "{}");
    (cfg.sites || []).slice(0, 5).forEach(function (s, i) {
      classes.push({ type_id: String(i + 1), type_name: s.name });
    });
  } catch (e) {
    return { class: [], error: String(e) };
  }
  return { class: classes, debug: { code: r.code, len: (r.content || "").length, err: r.error || "" } };
}

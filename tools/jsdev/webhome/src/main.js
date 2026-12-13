/* WebHome 演示应用：模拟 index.js 包逻辑。
 * ArcaneTV/CatVod 的首页包就是「一段在 WebView 里跑的 JS + 首页 HTML」，
 * index.js.md5 是构建产物 index.js 的 MD5，客户端用它判断是否需要更新首页包。
 */
(function () {
  var bridge = window.fongmiBridge || window.CatVodBridge || null;
  document.getElementById("bridge").textContent = "bridge: " + (bridge ? "已注入（客户端环境）" : "未注入（本地/浏览器调试）");

  function render(items) {
    var box = document.getElementById("list");
    box.innerHTML = "";
    (items || []).forEach(function (it) {
      var el = document.createElement("div");
      el.className = "item";
      el.innerHTML = "<b>" + (it.name || "") + "</b><div class='hint'>" + (it.desc || "") + "</div>";
      box.appendChild(el);
    });
  }

  // 有宿主 bridge 时走客户端接口，没有时用本地 mock
  function load() {
    document.getElementById("msg").textContent = "加载中…";
    if (bridge && bridge.call) {
      bridge.call("home", {}, function (res) {
        try { render((JSON.parse(res).list) || []); } catch (e) { render([]); }
        document.getElementById("msg").textContent = "来自客户端接口";
      });
      return;
    }
    fetch("/api/mock").then(function (r) { return r.json(); }).then(function (d) {
      render(d.list); document.getElementById("msg").textContent = "来自本地 mock";
    }).catch(function () { render([]); document.getElementById("msg").textContent = "mock 不可用"; });
  }

  document.getElementById("refresh").addEventListener("click", load);
  load();
})();

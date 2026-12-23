/* ============ pages/live.js：直播管理 ============ */
import { api, esc, toast, $ , lanOrigin } from "../core.js";
import { card, tag, empty, drawer } from "../ui.js";

const TYPES = [{ v:0, t:"txt（名称,地址）" }, { v:1, t:"m3u / 通用" }];

export default async function livePage(root){
  let lives = [];
  try{
    const st = await api("/api/state");
    lives = st.lives || [];
  }catch(e){
    root.innerHTML = empty("读取失败", e.message);
    return;
  }
  render();
  function render(){
    root.innerHTML =
      card("直播源",
        '<div class="row" style="gap:8px">' +
          '<input id="lvName" placeholder="名称" style="width:150px;padding:9px 11px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          '<select id="lvType" style="padding:9px 10px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
            TYPES.map(t => '<option value="' + t.v + '">' + t.t + "</option>").join("") + "</select>" +
          '<input id="lvUrl" placeholder="http://…/live.txt 或 .m3u" style="flex:1;min-width:240px;padding:9px 11px;border-radius:8px;border:1px solid var(--line);background:var(--surface-2);color:var(--text)">' +
          '<button class="btn primary" id="lvAdd">添加</button>' +
        "</div>" +
        '<div class="row" style="margin-top:10px">' + tag("共 " + lives.length + " 个") +
          '<button class="btn ghost sm" data-copy="' + esc(lanOrigin().replace(/:\d+$/, ":18091") + "/live.m3u") + '">复制 m3u</button>' +
          '<button class="btn ghost sm" data-copy="' + esc(lanOrigin().replace(/:\d+$/, ":18091") + "/live.txt") + '">复制 txt</button>' +
        "</div>" +
        '<div class="scroll" style="overflow:auto;max-height:56vh;margin-top:12px">' +
          '<table class="tbl"><thead><tr><th>名称</th><th>类型</th><th>地址</th><th>操作</th></tr></thead><tbody id="lvBody"></tbody></table></div>');

    const body = $("#lvBody");
    body.innerHTML = lives.length ? lives.map((it, i) =>
      "<tr>" +
        "<td><b>" + esc(it.name) + "</b></td>" +
        "<td>" + tag(it.type === 1 ? "m3u" : "txt") + "</td>" +
        '<td class="mono hint" style="word-break:break-all;max-width:420px">' + esc(it.url) + "</td>" +
        '<td><div class="row" style="gap:4px">' +
          '<button class="btn ghost sm" data-check="' + i + '">测速</button>' +
          '<button class="btn ghost sm" data-edit="' + i + '">编辑</button>' +
          '<button class="btn danger sm" data-del="' + i + '">删除</button>' +
        "</div></td></tr>").join("")
      : '<tr><td colspan="4">' + empty("还没有直播源", "在上面填名称和地址添加一个") + "</td></tr>";

    body.querySelectorAll("[data-check]").forEach(b => b.addEventListener("click", async () => {
      const it = lives[+b.dataset.check];
      b.disabled = true; b.textContent = "检测中";
      try{
        const r = await api("/api/live-check", { url: it.url });
        if(r.ok) toast("可达 · " + r.status + " · " + r.ms + "ms");
        else toast("不可达：" + (r.error || "超时"), true);
      }catch(e){ toast(e.message, true); }
      b.disabled = false; b.textContent = "测速";
    }));
    body.querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
      const i = +b.dataset.del;
      if(!confirm("删除直播源「" + lives[i].name + "」？")) return;
      lives.splice(i, 1);
      await save();
    }));
    body.querySelectorAll("[data-edit]").forEach(b => b.addEventListener("click", () => editLives(+b.dataset.edit)));
    root.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", () => {
      if(navigator.clipboard) navigator.clipboard.writeText(b.dataset.copy);
      toast("已复制");
    }));
    $("#lvAdd").addEventListener("click", async () => {
      const name = ($("#lvName").value || "").trim() || "直播源";
      const url = ($("#lvUrl").value || "").trim();
      if(!url){ toast("先填地址", true); return; }
      lives.push({ name, type: parseInt($("#lvType").value, 10) || 0, url, playerType: 1 });
      $("#lvName").value = ""; $("#lvUrl").value = "";
      await save();
    });
  }

  async function save(){
    try{
      const r = await api("/api/lives", { lives });
      lives = r.lives || lives;
      toast("已保存");
      render();
    }catch(e){ toast(e.message, true); }
  }

  function editLives(i){
    const it = lives[i] || {};
    let dirty = false;
    const d = drawer({
      title: "编辑直播源",
      body: '<label class="field"><span>名称</span><input id="elName" value="' + esc(it.name || "") + '"></label>' +
            '<label class="field"><span>地址</span><input id="elUrl" value="' + esc(it.url || "") + '"></label>' +
            '<label class="field"><span>类型</span><select id="elType">' +
              TYPES.map(t => '<option value="' + t.v + '"' + (it.type === t.v ? " selected" : "") + ">" + t.t + "</option>").join("") +
            "</select></label>",
      foot: '<button class="btn ghost" data-x>取消</button><button class="btn primary" data-save>保存</button>'
    });
    d.el.querySelectorAll("input").forEach(x => x.addEventListener("input", () => dirty = true));
    d.el.querySelector("[data-x]").addEventListener("click", () => { if(dirty && !confirm("有未保存修改，确定关闭？")) return; d.close(); });
    d.el.querySelector("[data-save]").addEventListener("click", async () => {
      lives[i] = { name: d.el.querySelector("#elName").value.trim() || "直播源",
                   url: d.el.querySelector("#elUrl").value.trim(),
                   type: parseInt(d.el.querySelector("#elType").value, 10) || 0, playerType: 1 };
      d.close(); await save();
    });
  }
}

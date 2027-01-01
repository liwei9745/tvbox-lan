/* 本机 ADB 预览：只使用本次枚举返回的设备，不从连接历史推断目标。 */
import { esc } from "../core.js";
import { card, tag } from "../ui.js";

/* P2-02：错误消息已带终止标点时不再追加「。」，缺标点时只补一个，避免「。。」。 */
const SENTENCE_END = /[。.！!？?；;]$/;
const DANGLING_END = /[，,、：:]+$/;
export function terminate(message){
  const text = String(message == null ? "" : message).trim();
  if(!text) return "";
  if(SENTENCE_END.test(text)) return text;
  return text.replace(DANGLING_END, "") + "。";
}
export function withFollowup(message, followup){
  const head = terminate(message);
  const tail = String(followup == null ? "" : followup).trim();
  return head + tail;
}

const identity = d => `${d.model || "Android"} · ${d.serial}`;
const installed = d => d.installed ? (d.versionName || `版本号 ${d.versionCode ?? "未知"}`) : "未安装";
const edition = d => d.edition === "tv" ? "电视" : d.edition === "mobile" ? "手机" : "类型未知";
const details = rows => `<dl>${rows.map(([key,value]) => `<dt>${key}</dt><dd>${esc(value)}</dd>`).join("")}</dl>`;

async function request(action, body, signal){
  const r = await fetch("/api/device-connections/adb/" + action, {
    method:"POST", mode:"same-origin", redirect:"error", cache:"no-store", signal,
    headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
  });
  if(action === "screen" && r.ok && r.headers.get("Content-Type")?.split(";")[0] === "image/png") return r.blob();
  const data = await r.json().catch(() => null);
  if(!r.ok || !data?.ok || action === "screen") throw new Error(data?.error || `响应异常（HTTP ${r.status}）`);
  if(action !== "list"){
    const d = action === "plan" ? data.plan : data.device;
    if(d?.serial !== body.serial || d.transportId !== body.transportId) throw new Error("设备已变化，请刷新设备列表");
  }
  return data;
}

export function mountAdbPanel(root){
  root.innerHTML = card("ADB 设备画面", `
    <div class="adb-row">
      <label for="adbDevice">已授权设备</label>
      <select id="adbDevice" disabled></select>
      <button class="btn ghost sm" id="adbRefresh" type="button">刷新设备</button>
    </div>
    <div class="hint" id="adbListMsg" role="status"></div>
    <div id="adbNotice" role="status" hidden></div>
    <div class="adb-body" id="adbBody" hidden>
      <div>
        <div class="adb-screen">
          <div id="adbFrame"></div>
          <div id="adbBlank"><svg class="ico" aria-hidden="true"><use href="#i-tv"/></svg><span></span></div>
        </div>
        <div class="adb-row">
          <button class="btn primary sm" id="adbToggle" type="button">开始预览</button>
          <button class="btn ghost sm" id="adbStop" type="button">停止</button>
          <button class="btn ghost sm" id="adbDownload" type="button"><svg class="ico" aria-hidden="true"><use href="#i-download"/></svg>截图 PNG</button>
          <span id="adbStamp" class="hint"></span>
        </div>
        <div id="adbState" class="hint" role="status"></div>
      </div>
      <div class="adb-meta">
        <b id="adbName"></b>
        <div id="adbInfo" role="status"></div>
        <div class="adb-row"><strong>TVBox-LAN</strong>
          <button class="btn ghost sm" id="adbCheck" type="button">检查安装包</button>
        </div>
        <div id="adbPlan" role="status"></div>
        <div class="adb-row">
          <button class="btn primary sm" id="adbApply" type="button" hidden></button>
        </div>
        <div id="adbConfirm" hidden>
          <b id="adbQuestion"></b>
          <div class="adb-row">
            <button class="btn ghost sm" id="adbCancel" type="button">取消</button>
            <button class="btn primary sm" id="adbYes" type="button"></button>
          </div>
        </div>
      </div>
    </div>`, tag("仅本机"));
  const el = name => root.querySelector("#adb" + name);
  const select = el("Device"), refresh = el("Refresh"), toggle = el("Toggle"), check = el("Check");
  let disposed = false;
  const active = () => root.isConnected && !disposed && !document.hidden;
  let devices = [], target = null, session = new AbortController(), intent = 0;
  let stream = null, timer, url = null, pendingUrl = null;
  let plan = null, installing = false;

  function stop(pause = false){
    clearTimeout(timer);
    stream?.abort(); stream = null;
    if(pendingUrl) URL.revokeObjectURL(pendingUrl);
    pendingUrl = null;
    if(!pause && url){
      el("Frame").textContent = "";
      URL.revokeObjectURL(url); url = null;
      el("Stamp").textContent = "";
    }
    el("Blank").hidden = !!url;
    el("Blank").querySelector("span").textContent = "尚未开始预览";
    el("Download").disabled = el("Stop").disabled = !url;
    toggle.textContent = url ? "继续预览" : "开始预览";
    el("State").textContent = (pause ? "已暂停 · " : "") + "每帧完成后 2 秒自动刷新";
  }

  function start(){
    if(!active() || !target || stream) return;
    stream = new AbortController();
    const { signal } = stream;
    let failures = 0;
    toggle.textContent = "暂停预览";
    el("Stop").disabled = false;
    el("Blank").querySelector("span").textContent = "正在获取画面…";
    el("State").textContent = "预览中 · 每帧完成后 2 秒自动刷新";

    // 串行取帧并先解码；设备切换、暂停后，即便旧响应已在解码也不能替换新图。
    async function capture(){
      if(!active() || signal.aborted) return;
      try{
        const blob = await request("screen", target, signal);
        if(!active() || signal.aborted) return;
        const image = new Image();
        image.alt = target.serial + " 的屏幕截图";
        pendingUrl = URL.createObjectURL(blob);
        image.src = pendingUrl;
        await image.decode();
        if(!active() || signal.aborted) return;
        el("Frame").textContent = "";
        el("Frame").appendChild(image);
        if(url) URL.revokeObjectURL(url);
        url = pendingUrl; pendingUrl = null;
        el("Blank").hidden = true;
        el("Download").disabled = false;
        el("Stamp").textContent = `${image.naturalWidth} × ${image.naturalHeight} · ${new Date().toLocaleTimeString()}`;
        if(failures) el("State").textContent = "预览中 · 每帧完成后 2 秒自动刷新";
        failures = 0;
        timer = setTimeout(capture, 2000);
      }catch(e){
        if(!active() || signal.aborted) return;
        if(pendingUrl) URL.revokeObjectURL(pendingUrl);
        pendingUrl = null;
        const error = e.name === "EncodingError" ? "PNG 画面无法解码" : e.message;
        if(++failures >= 3){
          stop();
          toggle.textContent = "重试预览";
          el("Blank").querySelector("span").textContent = "预览已停止";
          el("State").textContent = withFollowup("连续 3 次失败：" + error, "请检查连接后重试。");
          return;
        }
        el("State").textContent = withFollowup("刷新失败：" + error, `5 秒后重试（${failures}/2）。`);
        timer = setTimeout(capture, 5000);
      }
    }
    void capture();
  }

  toggle.onclick = () => { intent++; if(stream) stop(true); else start(); };
  el("Stop").onclick = () => { intent++; stop(); };
  el("Download").onclick = () => {
    if(!active() || !url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = `TVBox-LAN-${target.serial.replace(/[^a-z0-9_-]/gi, "_")}-${Date.now()}.png`;
    a.click();
  };

  function showInfo(d){
    el("Name").textContent = identity(d);
    el("Info").innerHTML = details([
      ["系统", `${edition(d)} · Android ${d.android || "?"} (SDK ${d.sdk || "?"})`],
      ["设备 ABI", d.abis.join(" / ") || "未知"], ["当前版本", installed(d)]
    ]);
  }

  function clearPlan(message){
    plan = null;
    el("Apply").hidden = el("Confirm").hidden = true;
    el("Plan").textContent = message;
  }

  check.onclick = async () => {
    if(!target || !active() || check.disabled) return;
    intent++;
    const { signal } = session;
    check.disabled = true;
    clearPlan("正在匹配安装包…");
    try{
      const { plan:p } = await request("plan", target, signal);
      if(signal.aborted || !active()) return;
      if(p.abis) showInfo(p);
      const status = {current:"已是当前版本", newer:"设备版本更高，不降级", install:"可安装", update:"可更新"};
      el("Plan").innerHTML = tag(status[p.action] || "无法安装") + details([
        ["可用包版本", p.version], ["目标", `${edition(p)} · ${p.abi}`],
        ["来源", p.source], ["安装包", p.asset], ["应用 ID", p.packageName]
      ]);
      if(["install", "update"].includes(p.action) && p.ticket){
        plan = p;
        el("Apply").textContent = p.action === "update" ? "更新 TVBox-LAN" : "安装 TVBox-LAN";
        el("Apply").hidden = false;
      }
    }catch(e){ if(!signal.aborted) clearPlan(terminate("检查失败：" + e.message)); }
    finally{ if(!signal.aborted) check.disabled = false; }
  };

  el("Apply").onclick = () => {
    if(!plan) return;
    intent++;
    const verb = plan.action === "update" ? "更新" : "安装";
    el("Question").textContent = `在 ${identity(plan)} 上${verb} TVBox-LAN（${installed(plan)} → ${plan.version}，${plan.abi}）？`;
    el("Yes").textContent = "确认" + verb;
    el("Apply").hidden = true;
    el("Confirm").hidden = false;
    el("Cancel").focus();
  };
  el("Cancel").onclick = () => {
    el("Confirm").hidden = true;
    el("Apply").hidden = false;
    el("Apply").focus();
  };
  el("Yes").onclick = async () => {
    if(!active() || !plan || el("Confirm").hidden || installing) return;
    const { signal } = session;
    const body = {...target, ticket:plan.ticket, confirm:true};
    const verb = plan.action === "update" ? "更新" : "安装";
    intent++;
    installing = select.disabled = refresh.disabled = check.disabled = true;
    clearPlan(`正在${verb}，请保持设备连接…`);
    try{
      const data = await request("install", body, signal);
      if(signal.aborted || !active()) return;
      showInfo(data.device);
      clearPlan(data.message || `${verb}完成`);
    }catch(e){ if(!signal.aborted) clearPlan(withFollowup(`${verb}失败：` + e.message, "请重新检查安装包。")); }
    finally{
      if(!signal.aborted) installing = select.disabled = refresh.disabled = check.disabled = false;
    }
  };

  function reset(){
    intent++;
    session.abort();
    session = new AbortController();
    stop();
    target = null;
    installing = false;
    el("Body").hidden = true;
    clearPlan("检查不会安装或更新应用。");
  }

  async function choose(device, auto = false){
    reset();
    if(!device || !active()) return;
    const { signal } = session;
    target = {serial:device.serial, transportId:device.transportId};
    el("Body").hidden = false;
    el("Name").textContent = identity(device);
    el("Info").textContent = "正在读取设备信息…";
    check.disabled = true;
    if(auto) start();
    try{
      const { device:d } = await request("info", target, signal);
      if(!signal.aborted && active()) showInfo(d);
    }catch(e){ if(!signal.aborted) el("Info").textContent = terminate("读取失败：" + e.message); }
    finally{ if(!signal.aborted) check.disabled = false; }
  }

  async function list(serial){
    if(!active() || installing) return;
    reset();
    const { signal } = session;
    refresh.disabled = select.disabled = true;
    select.textContent = "";
    select.add(new Option("选择电视或手机", ""));
    devices = [];
    const msg = el("ListMsg");
    msg.textContent = "正在查找已授权的 ADB 设备…";
    try{
      const data = await request("list", {}, signal);
      if(signal.aborted || !active()) return;
      devices = data.devices.filter(d => typeof d.serial === "string" && d.serial && typeof d.transportId === "string" && d.transportId);
      devices.forEach((d,i) => select.add(new Option(identity(d), String(i))));
      select.disabled = !devices.length;
      refresh.disabled = false;
      msg.textContent = devices.length ? `在线 ${devices.length} 台 · USB / 网络` : "暂无在线设备。请确认已允许 USB 调试，或在下方测试 ADB 连接。";
      if(serial){
        const matches = devices.filter(d => d.serial === serial);
        if(matches.length === 1){
          select.selectedIndex = devices.indexOf(matches[0]) + 1;
          void choose(matches[0], true);
        }else msg.textContent = `无法唯一匹配 ${serial}，请手动选择设备。`;
      }
    }catch(e){
      if(signal.aborted) return;
      msg.textContent = withFollowup("读取设备列表失败：" + e.message, "请刷新设备重试。");
      refresh.disabled = false;
    }
  }

  select.onchange = () => { if(!installing) void choose(devices[select.selectedIndex - 1]); };
  refresh.onclick = () => list();

  // 路由也可能在 hash 不变时重绘同一个 #page。
  const observer = new MutationObserver(() => { if(!root.isConnected) dispose(); });
  observer.observe(root.parentNode, {childList:true});
  function dispose(){
    if(disposed) return;
    disposed = true;
    observer.disconnect();
    document.removeEventListener("visibilitychange", visibility);
    window.removeEventListener("pagehide", suspend);
    window.removeEventListener("pageshow", restore);
    window.removeEventListener("hashchange", dispose);
    reset();
  }
  function visibility(){ if(document.hidden) suspend(); else void list(); }
  function restore(e){ if(e.persisted) void list(); }
  function suspend(){
    if(installing){
      el("Notice").textContent = `未收到 ${target.serial} 的安装结果。操作可能仍在进行，请稍后重新选择该设备核对版本。`;
      el("Notice").hidden = false;
    }
    reset();
  }
  document.addEventListener("visibilitychange", visibility);
  window.addEventListener("pagehide", suspend);
  window.addEventListener("pageshow", restore);
  window.addEventListener("hashchange", dispose);
  void list();
  return {
    dispose,
    beginTest(){
      const test = ++intent;
      return serial => {
        if(!active() || test !== intent || installing || !serial) return;
        root.scrollIntoView({block:"nearest"});
        void list(serial);
      };
    }
  };
}

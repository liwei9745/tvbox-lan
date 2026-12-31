# -*- coding: utf-8 -*-
"""TV 遥控 D-pad 焦点图审计。

默认离线矩阵（两主题 × 三视口；可用 --theme classic|apple 限定）：
    python -B tests/tv_focus_audit.py --offline --json tv-focus-audit.json
只在已授权的测试环境显式指定 --base 才使用旧 18 路由模式（报告含页面文字）：
    python -B tests/tv_focus_audit.py --base http://127.0.0.1:18090 --theme classic
离线报告只给 DOM 顺序编号、固定控件标识和按键；不记录 URL、控件值或报错原文。
图的距离从当前入口算（初始默认焦点 / 翻页后保留的焦点），非跨页累计。
steps 按高频入口、列表内部、其余控件分组；deckDist 是当前入口回栏，maxAnyDeckDist 是任意控件
回栏的最远有限距离（无法回栏见 noReturn）；汇总 initialDeckDist 只计首次进入及刷新默认焦点。
hard 为页内 >8 步；longReturns 为到底栏 >6 步；cross/reverse 排除显式焦点引导。
图为独立逐点测量，不模拟所有滚动和分区记忆状态；hardPaths 是图推导而非回放。
另按方向键路径回放分页及返回；若路径失败，记入 issues 并直接定位以继续下一状态。
离线退出非零表示拦截/控制台/未完成或焦点异常；超步数与斜跳、反跳单列诊断。
"""
import argparse
import json
import os
import re
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


RUNTIME = {"kind":"android","label":"Android TV","tvMode":True,"capabilities":{"nodeRunner":True,"cmsDirect":True,"pythonRuntime":True,"httpProbe":True}}
JS = r"""
async (offline = false) => {
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  // Independent inventory: include native tab stops even if the TV selector misses them.
  // A painted track with a zero-sized input used to disappear from both inventories.
  for(const box of document.querySelectorAll(".switch input:enabled")){
    const track=box.closest(".switch");
    if(track.offsetWidth>1 && track.offsetHeight>1 && (box.offsetWidth<=1 || box.offsetHeight<=1)){
      throw new Error("Visible switch has no focus geometry");
    }
  }
  const vis=el=>{ if(el.disabled) return false; if(el.tabIndex<0 && !el.matches("label.btn,label.link")) return false; if(el.closest("[hidden],[inert]")) return false; const det=el.closest("details"); if(det && !det.open && el.closest("summary")?.parentElement!==det) return false; const st=getComputedStyle(el); if(st.display==="none"||st.visibility==="hidden") return false; const r=el.getBoundingClientRect(); if(r.width<=1||r.height<=1) return false; return Number(st.opacity)!==0 || el.matches('input[type="checkbox"],input[type="radio"]'); };
  const zoneOf=el=>{ if(!el||!el.closest) return "other"; if(el.closest("[data-tv-modal]")) return "modal"; if(el.closest("#sideNav")) return "sidebar"; if(el.closest(".bottomnav")) return "bottomnav"; if(el.closest(".topbar")) return "topbar"; if(el.closest("#page")||el.closest(".content")) return "page"; return "other"; };
  const nodes=[...document.querySelectorAll("*")].filter(vis).filter(e=>!e.classList.contains("skip-link"));
  if(offline) document.querySelectorAll("[data-audit-id]").forEach(el=>delete el.dataset.auditId);
  nodes.forEach((el,i)=>el.dataset.auditId="f"+i);
  // Never copy node content, form values or API-derived attributes to offline output.
  const describe = el => {
    const attrs = ["rb","restore","tg","preset","check","tv-more","sim","auto-merge","man-merge","detail","chip","mode"];
    const mark = attrs.find(k=>el.hasAttribute("data-"+k));
    const pager = el.closest("#vPager,#bPager,#tvRowsTools,#presetPager,#ddPager,#tgPager,#libPager");
    const action = ["first","-1","1","last","5","-5"].includes(el.dataset.page) ? el.dataset.page : "";
    const known = ["bnMore","ddCheck","ddApply","bkNow","btnExp","btnQuick","btnAdv","capRefresh","resQ","presetImport","presetAll","presetExport","tgQ","tvShowAllLib","importPairBtn","importPhoneUploadBtn","impGo","impClear","impUrlGo","impInbox","catGo","jsGo","sourceName","impUrl","jsUrls","catUrls","catNodeUrls","syncCheck","syncApply","syncStatus"];
    const fixed = el.querySelector("#fileInput") ? "choose-file" : el.matches('a[href="/api/export?fmt=zip"]') ? "export-zip" : null;
    const scan = ["impUrl", "catUrls", "jsUrls"].includes(el.dataset.scanTarget) ? "scan-"+el.dataset.scanTarget : null;
    const name = scan || fixed || (pager ? pager.id+":"+action : known.includes(el.id) ? el.id : mark || el.localName);
    return el.dataset.auditId+":"+name;
  };
  // Classification only; graph membership and thresholds do not depend on labels.
  function group(el){
    if(el.matches("#importPairBtn,#importPhoneUploadBtn,[data-scan-target],#presetAll,#presetImport,#btnQuick,#resQ,#tvRowsTools [data-page],#bkNow,#expZip,#ddCheck")) return "frequent";
    if(el.closest("#vBody,#bBody,#resBody,#presetList,.dd-group,#tgList,#libGrid")) return "list";
    return "other";
  }
  const covered = new Set();
  function checkVisibility(el){
    if(!offline || !el?.dataset.auditId) return;
    const r=el.getBoundingClientRect();
    const hit=document.elementFromPoint(r.left+r.width/2, r.top+r.height/2);
    const box=el.closest("label") || el;
    if(!box.contains(hit) || r.top < -1 || r.left < -1 || r.right > innerWidth+1 || r.bottom > innerHeight+1){
      covered.add(describe(el));
    }
  }
  const start=document.activeElement, sx0=scrollX, sy0=scrollY;
  const scrolls=offline ? [...document.querySelectorAll("#page *")].filter(e=>e.scrollWidth>e.clientWidth || e.scrollHeight>e.clientHeight).map(e=>[e,e.scrollLeft,e.scrollTop]) : [];
  checkVisibility(start);
  const info=nodes.map(el=>{ const r=el.getBoundingClientRect(); return {id:el.dataset.auditId, tag:el.tagName.toLowerCase(), zone:zoneOf(el), group:group(el), text:offline?describe(el):(el.innerText||el.getAttribute("aria-label")||el.value||el.textContent||"").replace(/\s+/g," ").trim().slice(0,44), x:Math.round(r.left+r.width/2), y:Math.round(r.top+r.height/2), auto:el.hasAttribute("data-tv-autofocus"), idAttr:offline?"":el.id||""}; });
  const idOf=a=>a&&a.dataset&&a.dataset.auditId?a.dataset.auditId:null;
  const defaultId=idOf(document.activeElement);
  const defaultText=offline?(defaultId?describe(start):""):document.activeElement?(document.activeElement.innerText||document.activeElement.getAttribute("aria-label")||document.activeElement.id||"").replace(/\s+/g," ").trim().slice(0,50):"";
  const keys=["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"];
  const edges={};
  const guide={ArrowUp:"tvUp",ArrowDown:"tvDown",ArrowLeft:"tvLeft",ArrowRight:"tvRight"};
  for(const el of nodes){
    const id=el.dataset.auditId; edges[id]={};
    for(const k of keys){
      el.scrollIntoView({block:"center", inline:"nearest"});
      el.focus({preventScroll:true}); if(!offline) await sleep(8);
      if(document.activeElement!==el) throw new Error("Cannot focus "+id);
      const selector=el.dataset[guide[k]];
      // Snapshot before focus transforms and scrolling change element positions.
      const rects=new Map(nodes.map(n=>[n,n.getBoundingClientRect()]));
      const s=rects.get(el);
      el.dispatchEvent(new KeyboardEvent("keydown",{key:k,bubbles:true,cancelable:true}));
      const a=document.activeElement, tr=rects.get(a);
      if(a!==el) checkVisibility(a);
      const sx=s.left+s.width/2, sy=s.top+s.height/2, tx=tr?tr.left+tr.width/2:sx, ty=tr?tr.top+tr.height/2:sy;
      const ovX=tr?Math.max(0,Math.min(s.right,tr.right)-Math.max(s.left,tr.left)):0;
      const ovY=tr?Math.max(0,Math.min(s.bottom,tr.bottom)-Math.max(s.top,tr.top)):0;
      edges[id][k]={to:idOf(a), guided:!!selector && document.querySelector(selector)===a, dx:Math.round(tx-sx), dy:Math.round(ty-sy), ovX:Math.round(ovX), ovY:Math.round(ovY)};
    }
  }
  if(offline){
    start.focus({preventScroll:true});
    for(const [el,x,y] of scrolls){ el.scrollLeft=x; el.scrollTop=y; }
    window.scrollTo(sx0,sy0);
  }
  return {occluded:[...covered],nodes:info, defaultId, defaultText, edges, sw:document.documentElement.scrollWidth};
}"""
ROUTES = ["dashboard","help","import","stage","browser","library","trends","toggles","dedupe","clients","live","ops","settings","devices","update","backup","compat","github"]


def analyze(r):
    nodes={n["id"]:n for n in r["nodes"]}; E=r["edges"]
    default=r["defaultId"] if r["defaultId"] in nodes else None
    dist={}; q=deque()
    paths = {default: []}
    if default: dist[default]=0; q.append(default)
    while q:
        u=q.popleft()
        for k in ("ArrowUp","ArrowDown","ArrowLeft","ArrowRight"):
            e=E.get(u,{}).get(k,{}); v=e.get("to")
            if v in nodes and v not in dist:
                dist[v] = dist[u] + 1
                paths[v] = paths[u] + [k]
                q.append(v)
    unreachable=[n for i,n in nodes.items() if i not in dist]
    rev={i:[] for i in nodes}
    for u,m in E.items():
        for k,e in m.items():
            v=e.get("to")
            if v in nodes and u in nodes: rev[v].append(u)
    nav={i for i,n in nodes.items() if n["zone"] in ("topbar","bottomnav")}
    can=set(nav); q=deque(nav)
    while q:
        u=q.popleft()
        for p in rev.get(u,[]):
            if p not in can: can.add(p); q.append(p)
    traps=[n for i,n in nodes.items() if i not in can]
    deck=[dist[i] for i,n in nodes.items() if n["zone"]=="bottomnav" and i in dist]
    deckDist=min(deck) if deck else None
    # A route to the top bar is not proof of a way back to the deck.
    returns = {i: 0 for i, n in nodes.items() if n["zone"] == "bottomnav"}
    q = deque(returns)
    while q:
        u = q.popleft()
        for i in rev[u]:
            if i not in returns:
                returns[i] = returns[u] + 1
                q.append(i)
    no_return = [n["text"] for i, n in nodes.items() if i not in returns]
    long_returns = [{"text": n["text"], "dist": returns[i]} for i, n in nodes.items()
                    if i in returns and returns[i] > 6]
    revs=[]; cross=[]
    for u,n in nodes.items():
        for k,e in E.get(u,{}).items():
            v=e.get("to"); dx=e.get("dx",0); dy=e.get("dy",0)
            if v not in nodes or v==u: continue
            t=nodes[v]
            if n["zone"]!="page" or t["zone"]!="page" or e["guided"]: continue
            ok={"ArrowRight":dx>4,"ArrowLeft":dx<-4,"ArrowDown":dy>4,"ArrowUp":dy<-4}[k]
            if not ok: revs.append({"from":n["text"],"key":k,"to":t["text"],"dx":dx,"dy":dy})
            primary=abs(dx) if k in ("ArrowLeft","ArrowRight") else abs(dy)
            perp=abs(dy) if k in ("ArrowLeft","ArrowRight") else abs(dx)
            ov = e.get("ovY",0) if k in ("ArrowLeft","ArrowRight") else e.get("ovX",0)
            if ov<=0 and primary>0 and perp>max(100,primary*1.35): cross.append({"from":n["text"],"key":k,"to":t["text"],"dx":dx,"dy":dy})
    hard=[{"text":n["text"],"dist":dist[i]} for i,n in nodes.items() if n["zone"]=="page" and i in dist and dist[i]>8]
    key_paths = {n["text"]: paths[i] for i, n in nodes.items() if n["zone"] == "page" and dist.get(i, 0) > 8}
    groups = {k: {} for k in ("frequent", "list", "other")}
    for i, node in nodes.items():
        if node["zone"] == "page":
            groups[node.get("group", "other")][node["text"]] = dist.get(i)
    return {"steps": groups, "maxAnyDeckDist": max(returns.values(), default=None),
            "hardPaths": key_paths, "defaultMissing": default is None, "noReturn": no_return, "longReturns": long_returns,
            "occluded": r.get("occluded", []), "nodes":len(nodes),"pageNodes":sum(1 for n in nodes.values() if n["zone"]=="page"),"default":r["defaultText"],"defaultId":default,"reach":len(dist),"unreachable":[{"text":n["text"],"zone":n["zone"]} for n in unreachable],"maxDist":max(dist.values()) if dist else 0,"deckDist":deckDist,"hard":hard,"traps":[{"text":n["text"],"zone":n["zone"]} for n in traps],"reverse":revs,"cross":cross,"sw":r["sw"]}


ORIGIN = "https://tv-focus.invalid"
ADMIN = Path(__file__).resolve().parents[1] / "admin"
THEMES = ("classic", "apple")
VIEWPORTS = ((960, 540), (1280, 720), (1920, 1080))
SIZES = {"backup": 5, "stage": 4, "import": 6, "dedupe": 3, "toggles": 8, "library": 6}
PAGERS = {
    "vPager": ("#vBody [data-rb]", "rb"),
    "bPager": ("#bBody [data-restore]", "restore"),
    "tvRowsTools": ("#resBody [data-check]", "check"),
    "presetPager": ("#presetList [data-preset]", "preset"),
    "ddPager": ("#ddOut .dd-group", None),
    "tgPager": ("#tgList [data-tg]", "tg"),
}
LISTS = {"backup": ("vPager", "bPager"), "stage": ("tvRowsTools",),
         "import": ("presetPager",), "dedupe": ("ddPager",), "toggles": ("tgPager",)}
EMPTY = {"backup": "#vBody .empty, #bBody .empty", "stage": "#resBody .empty",
         "dedupe": "#ddOut .empty", "toggles": "#tgList .empty", "library": "#libGrid .empty"}


class Fixture:
    """Only synthetic read models. The dedupe preview uses POST with exactly {}."""

    def __init__(self, count, assets=None):
        # Keep a run on the same resources, even if a concurrent edit locks a file later.
        self.assets = {} if assets is None else assets
        items = [dict(id=f"s{i:03}", key=f"s{i:03}", name=f"样例{i:03}", sourceType="cms",
                      status="untested", ts=1700000000, size=1024) for i in range(count)]
        self.preview = {
            "api": [{"keep": item, "drop": [dict(item, key="extra")]} for item in items[:1]],
            "similar": [{"name": item["name"], "items": [item, dict(item, key="alt-"+item["key"])]}
                        for item in items[1:]],
        }
        self.responses = {
            "/api/runtime": RUNTIME,
            "/api/state": {"sites": items},
            "/api/versions": {"items": items},
            "/api/settings": {"maintenance": {"backups": [x["key"] for x in items]}},
            "/api/source-catalog": {"presets": items},
            "/api/health/summary": {"items": items, "total": count, "counts": {"untested": count}},
            "/api/library": {"items": items, "total": count, "page": 1, "pageCount": 1},
            "/api/update/notice": {}, "/api/backup/groups": {}, "/api/backup/webdav": {},
            "/api/sync/status": {}, "/api/sync/backups": {}, "/api/check/quick": {},
            "/api/browser/status": {}, "/api/parsecheck": {}, "/api/multinode": {},
        }
        self.events = []

    def lookup(self, method, url, body):
        u = urlsplit(url)
        if (u.scheme, u.netloc) != ("https", "tv-focus.invalid"):
            return None
        if method == "POST" and u.path == "/api/dedupe" and not u.query and body == "{}":
            return self.preview
        if method != "GET" or body is not None:
            return None
        if u.path == "/":
            return ADMIN / "app.html"
        if re.fullmatch(r"/assets/(?:(?:pages/)?[a-z-]+[.](?:js|css)|img/(?:logo[.]svg|favicon[.]ico))", u.path):
            asset = ADMIN / u.path[1:]
            if asset in self.assets or (asset.is_file() and asset.resolve().is_relative_to(ADMIN)):
                return asset
        if u.query and (u.path != "/api/library" or u.query != "q=&f=all&sort=name&tag=&js=&mn=&page=1&size=24"):
            return None
        return self.responses.get(u.path)

    def handle(self, route):
        req = route.request
        reply = self.lookup(req.method, req.url, req.post_data)
        if reply is None:
            self.events.append("blocked-request")
            return route.abort()
        if isinstance(reply, Path):
            if reply not in self.assets:
                try:
                    self.assets[reply] = reply.read_bytes()
                except OSError:
                    self.events.append("asset-unreadable")
                    return route.abort()
            mime = {".html": "text/html", ".js": "text/javascript", ".css": "text/css",
                    ".svg": "image/svg+xml", ".ico": "image/x-icon"}
            return route.fulfill(body=self.assets[reply], content_type=mime[reply.suffix])
        return route.fulfill(json=reply)

    def attach(self, context):
        context.route("**/*", self.handle)

        def reject(socket):
            self.events.append("blocked-websocket")
            socket.close()

        context.route_web_socket("**/*", reject)
        context.on("console", lambda m: self.events.append(m.type) if m.type in ("error", "warning") else None)
        context.on("weberror", lambda _: self.events.append("pageerror"))


def chromium(pw):
    from playwright.sync_api import Error
    channels = (None,) if os.getenv("TVBOX_REQUIRE_BROWSER_TESTS") == "1" else (None, "chrome", "msedge")
    for channel in channels:
        try:
            return pw.chromium.launch(channel=channel, args=["--host-resolver-rules=MAP * ~NOTFOUND"])
        except Error:
            if channel == channels[-1]:
                raise


class IncompleteAudit(Exception):
    """Safe diagnostic codes only, no browser text."""


def case_counts(route):
    size = SIZES[route]
    return (0, 1, size, size+1, 197 if route == "toggles" else 24 if route == "library" else 4*size+1)


def visible_keys(page, pager):
    selector, attribute = PAGERS[pager]
    return page.eval_on_selector_all(selector, """(rows, attr) => rows.filter(el => el.offsetWidth && el.offsetHeight)
              .map(el => attr ? el.getAttribute("data-"+attr) :
                   el.querySelector("select option")?.value || el.querySelector(".mono").textContent)""", attribute)


def verify_rows(page, route, count, index):
    size = SIZES[route]
    expected = [f"s{i:03}" for i in range(index*size, min(count, (index+1)*size))]
    if route == "library":
        cards = page.locator("#libGrid article.lib-card:visible")
        if cards.count() != min(size, count):
            raise IncompleteAudit("library-visible-count")
    for pager in LISTS.get(route, ()):
        if page.locator("#"+pager).is_visible() != (count > size):
            raise IncompleteAudit("pager-visibility:" + pager)
        if visible_keys(page, pager) != expected:
            raise IncompleteAudit("page-data:" + pager)
    if not count:
        if route == "import":
            if "目录为空" not in page.locator("#presetList").inner_text():
                raise IncompleteAudit("empty-presets")
        elif page.locator(EMPTY[route]).count() != (2 if route == "backup" else 1):
            raise IncompleteAudit("empty-state")


def ready(page, route, count, theme):
    page.wait_for_selector(f'html.tv-mode[data-ui-theme="{theme}"]', state="attached")
    markers = {"backup": "#bBody tr", "stage": "#resBody tr", "import": "#presetList input",
               "dedupe": "#ddOut .dd-group", "toggles": "#tgList [data-tg]", "library": "#libGrid article"}
    if not count:
        markers.update(EMPTY)
        markers["import"] = "#presetList .hint"
    page.wait_for_selector(markers[route], state="attached")
    # Advance the real app timers (1000 ms initial focus, 14 retries at 350 ms).
    page.clock.run_for(1200)
    if page.evaluate("document.activeElement === document.body"):
        page.clock.run_for(5200)
    verify_rows(page, route, count, 0)


def walk(page, graph, selector, problems):
    """Replay a shortest path before activation. Do not confuse direct focus with reaching a control."""
    target = page.locator(selector).first
    goal = target.get_attribute("data-audit-id")
    start = page.evaluate("document.activeElement.dataset.auditId")
    queue = deque([(start, [])])
    nav = {n["id"] for n in graph["nodes"] if n["zone"] in ("topbar", "bottomnav")}
    seen = {start}
    while queue:
        node, path = queue.popleft()
        if node == goal and goal:
            for key in path:
                page.keyboard.press(key)
            if target.evaluate("el => el === document.activeElement"):
                return
            problems.append("path-drift:" + selector)
            break
        if selector != "#bnMore" and node != start and node in nav:
            # A direction back from navigation recalls the previous content control,
            # not a shortcut to the last element visited while probing.
            continue
        for key, edge in graph["edges"].get(node, {}).items():
            if edge["to"] and edge["to"] not in seen:
                seen.add(edge["to"])
                queue.append((edge["to"], path + [key]))
    else:
        problems.append("no-path:" + selector)
    # Still exercise the next state in isolation; the failed path stays in the report.
    target.focus()
    if not target.evaluate("el => el === document.activeElement"):
        raise IncompleteAudit("activation-target")


def turn(page, graph, route, action, steps, problems):
    for i, pager in enumerate(LISTS[route]):
        if i:
            # Backup has independent tables: a page change can move or remove nodes.
            graph = page.evaluate(JS, True)
        button = f'#{pager} [data-page="{action}"]'
        walk(page, graph, button, problems)
        for _ in range(steps):
            if not page.locator(button).evaluate("el => el === document.activeElement"):
                raise IncompleteAudit("pager-lost-focus:" + pager)
            page.keyboard.press("Enter")
        if not page.locator(button).evaluate("el => el === document.activeElement"):
            problems.append("pager-lost-focus:" + pager)
            continue
        page.keyboard.press("ArrowDown")
        first = PAGERS[pager][0]
        if pager == "ddPager":
            first = "#ddOut .dd-page-current :is(button,select)"
        if pager == "tgPager" and action == "last":
            first = "#tgList tr:last-child [data-tg]"
        if not page.locator(first + ":visible").first.evaluate("el => el === document.activeElement"):
            problems.append("down-target:" + pager)
        # Measure entry from retained pager focus, not the last probe direction.
        page.locator(button).focus()


def back(page, graph, problems):
    walk(page, graph, "#bnMore", problems)
    before = page.url
    page.keyboard.press("Enter")
    page.wait_for_selector("#tvMore.on", state="attached")
    if not page.evaluate("!!document.activeElement.closest('#tvMore') && !!history.state?.__tvboxDrawer"):
        problems.append("more-not-focused")
        return
    page.go_back()
    page.clock.run_for(350)
    page.wait_for_selector("#tvMore", state="detached")
    if page.url != before or page.locator("#tvMore").count() or not page.evaluate("document.activeElement.id === 'bnMore'"):
        problems.append("back-not-restored")


def audit_case(browser, route, count, theme, viewport, *, assets=None):
    width, height = viewport
    fixture = Fixture(count, assets)
    result = dict(theme=theme, viewport=f"{width}x{height}", route=route, count=count,
                  states=[], events=fixture.events)
    with browser.new_context(viewport=dict(width=width, height=height), reduced_motion="reduce",
                             offline=True, service_workers="block", timezone_id="UTC") as context:
        fixture.attach(context)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.clock.install()
        page.goto(f"{ORIGIN}/?nosse=1&ui={theme}#/{route}", wait_until="domcontentloaded")
        ready(page, route, count, theme)
        problems = []

        def snapshot(name, index):
            verify_rows(page, route, count, index)
            graph = page.evaluate(JS, True)
            state = analyze(graph)
            state.update(state=name, page=index+1, issues=problems.copy())
            problems.clear()
            if sum(n["zone"] == "bottomnav" for n in graph["nodes"]) != 5 or not state["pageNodes"]:
                state["issues"].append("incomplete-inventory")
            result["states"].append(state)
            return graph

        graph = snapshot("first" if count else "empty", 0)
        last = (count - 1) // SIZES[route]
        if last > 0 and route in LISTS:
            if route == "import":
                walk(page, graph, "#presetList [data-preset]", problems)
                page.keyboard.press("Enter")
            if last > 1:
                turn(page, graph, route, "1", last//2, problems)
                graph = snapshot("middle", last//2)
            turn(page, graph, route, "last", 1, problems)
            graph = snapshot("last", last)
            if route == "dedupe":
                # Set a non-default retained candidate, then re-check through the real button.
                choice = page.locator(".dd-page-current select").first
                choice.select_option(index=1)
                walk(page, graph, "#ddCheck", problems)
                old_group = page.locator(".dd-page-current").first.element_handle()
                page.keyboard.press("Enter")
                old_group.wait_for_element_state("hidden")
                if not page.evaluate("document.activeElement.id === 'ddCheck'"):
                    problems.append("refresh-lost-focus")
                if choice.evaluate("el => el.selectedIndex") != 1:
                    problems.append("refresh-lost-selection")
                graph = snapshot("recheck", last)
            if route == "import" and not page.locator("#presetList [data-preset]").first.is_checked():
                problems.append("selection-lost")
            back(page, graph, problems)
            snapshot("back", last)
            page.reload(wait_until="domcontentloaded")
            ready(page, route, count, theme)
            snapshot("refresh", 0)
    return result


def matrix(browser, themes=THEMES, viewports=VIEWPORTS):
    assets = {}
    for theme in themes:
        for viewport in viewports:
            for route in SIZES:
                for count in case_counts(route):
                    try:
                        case = audit_case(browser, route, count, theme, viewport, assets=assets)
                    except Exception as exc:
                        # Playwright diagnostics can contain arbitrary page text and URLs.
                        code = str(exc) if isinstance(exc, IncompleteAudit) else type(exc).__name__
                        case = dict(route=route, count=count, theme=theme, viewport="%dx%d" % viewport,
                                    states=[], events=["incomplete:" + code])
                    yield case


def summary(cases):
    states = [s for c in cases for s in c["states"]]
    by_route = {}
    for case in cases:
        for state in case["states"]:
            counts = by_route.setdefault(case["route"], {}).setdefault(state["state"], {})
            for group, steps in state["steps"].items():
                counts[group] = counts.get(group, 0) + sum(d is not None and d > 8 for d in steps.values())
    totals = {k: sum(len(s[k]) for s in states) for k in
              ("unreachable", "traps", "noReturn", "occluded", "hard", "longReturns", "cross", "reverse", "issues")}
    return dict(cases=len(cases), states=len(states), events=sum(len(c["events"]) for c in cases),
                defaultMissing=sum(s["defaultMissing"] for s in states),
                deckUnreachable=sum(s["deckDist"] is None for s in states),
                hardByRouteState=by_route,
                initialDeckDist=max((s["deckDist"] or 0 for s in states
                                     if s["state"] in ("first", "empty", "refresh")), default=0),
                maxAnyDeckDist=max((s["maxAnyDeckDist"] or 0 for s in states), default=0),
                maxDeckDist=max((s["deckDist"] or 0 for s in states), default=0), **totals)


def authorized(args):
    from playwright.sync_api import sync_playwright
    BASE = args.base.rstrip("/")
    args.theme = args.theme or "classic"
    with sync_playwright() as p:
        b=p.chromium.launch(channel="msedge", headless=True)
        out=[]
        for route in ROUTES:
            ctx=b.new_context(viewport={"width":1280,"height":720}, reduced_motion="reduce")
            ctx.route("**/api/runtime", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(RUNTIME)))
            page=ctx.new_page(); errs=[]; page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(BASE+"/?nosse=1&ui="+args.theme+"#/"+route, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_selector(f'html.tv-mode[data-ui-theme="{args.theme}"]', state="attached", timeout=15000)
            if route == "toggles":
                page.wait_for_function("() => document.querySelector('#tgStats')?.textContent.includes('已启用')")
            page.wait_for_timeout(2300)
            # 等待异步页/主操作启用后默认焦点落位（约 10s）
            for _ in range(28):
                ok=page.evaluate("() => { const a=document.activeElement; return !!(a && a !== document.body && a !== document.documentElement && (a.closest('#page') || a.closest('.bottomnav') || a.closest('.topbar'))); }")
                if ok: break
                page.wait_for_timeout(350)
            try: r=page.evaluate(JS)
            except Exception as e: print("ERR",route,str(e)[:200]); ctx.close(); raise
            a=analyze(r); a["route"]=route; a["errs"]=errs[:2]; out.append(a)
            print("==",route,"| nodes",a["nodes"],"page",a["pageNodes"],"| default:",a["default"][:34],"| reach",a["reach"],"/",a["nodes"],"| maxD",a["maxDist"],"| deckDist",a["deckDist"],"| errs",len(a["errs"]))
            if a["unreachable"]: print("  UNREACH",len(a["unreachable"]),[x["text"] for x in a["unreachable"][:8]])
            if a["traps"]: print("  TRAPS",len(a["traps"]),[x["text"] for x in a["traps"][:6]])
            if a["reverse"]: print("  REVERSE",len(a["reverse"]),[(x["from"][:14],x["key"],x["to"][:14],x["dx"],x["dy"]) for x in a["reverse"][:4]])
            if a["cross"]: print("  CROSS",len(a["cross"]),[(x["from"][:14],x["key"],x["to"][:14],x["dx"],x["dy"]) for x in a["cross"][:4]])
            if a["hard"]: print("  HARD>8",len(a["hard"]),[(x["text"][:16],x["dist"]) for x in a["hard"][:5]])
            ctx.close()
        summary={"theme":args.theme,"nodes":sum(a["nodes"] for a in out),"pageNodes":sum(a["pageNodes"] for a in out),"routes":len(out),"defaultMissing":sum(1 for a in out if not a["defaultId"]),"unreachable":sum(len(a["unreachable"]) for a in out),"traps":sum(len(a["traps"]) for a in out),"deckUnreachable":sum(1 for a in out if a["deckDist"] is None),"maxDeckDist":max([a["deckDist"] for a in out if a["deckDist"] is not None] or [0]),"hardPageControls":sum(len(a["hard"]) for a in out),"cross":sum(len(a["cross"]) for a in out),"reverse":sum(len(a["reverse"]) for a in out),"pageerrors":sum(len(a["errs"]) for a in out)}
        print("SUMMARY",json.dumps(summary,ensure_ascii=False))
        if args.json:
            with open(args.json, "w", encoding="utf-8") as fp:
                json.dump(out, fp, ensure_ascii=False, indent=2)
            print("JSON", args.json)
        b.close()


def main():
    ap = argparse.ArgumentParser(description="TV D-pad focus-graph audit (offline by default)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--base", help="Explicitly authorized live test admin origin (legacy audit)")
    mode.add_argument("--offline", action="store_true", help="Run only the synthetic matrix")
    ap.add_argument("--json", default="")
    ap.add_argument("--theme", choices=THEMES)
    args = ap.parse_args()
    if args.base:
        return authorized(args)
    from playwright.sync_api import sync_playwright
    cases = []
    with sync_playwright() as pw, chromium(pw) as browser:
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for case in matrix(browser, (args.theme,) if args.theme else THEMES):
            cases.append(case)
            if not args.json or case["events"]:
                print(json.dumps(case, ensure_ascii=False), flush=True)
        report = dict(startedUTC=started, browser=browser.version, summary=summary(cases), cases=cases)
    print("SUMMARY", json.dumps(report["summary"]))
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    failures = ("events", "issues", "defaultMissing", "unreachable", "traps", "deckUnreachable", "noReturn", "occluded")
    return int(any(report["summary"][key] for key in failures))


if __name__ == "__main__":
    raise SystemExit(main())

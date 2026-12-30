# -*- coding: utf-8 -*-
"""TV 遥控 D-pad 焦点图审计（诊断工具；不参与 unittest discover，不阻塞 CI）。

用法：
    python -B tests/tv_focus_audit.py [--base http://127.0.0.1:18090] [--theme classic|apple] [--json tv-focus-audit.json]
前提：本地已启动 admin 管理后台（默认 18090）；脚本会拦截 /api/runtime 返回 tvMode=true，
      在 1280×720 下逐路由构建真实焦点图（每个可见可聚焦控件 × 四个方向键）。
输出（逐路由 + SUMMARY）：
    defaultMissing      页面加载/异步内容结束后仍无默认焦点
    unreachable         从默认焦点无法到达的控件（BFS）
    traps               无法到达 topbar/bottomnav 的控件（反向可达性）
    deckDist            默认焦点到唯一主导航（底部 deck）的最短方向键次数
    hardPageControls    页内需要 >8 次方向键才能到达的控件
    cross / reverse     页内无轴向重叠的斜向跳跃 / 方向反向跳跃（无显式 focus guide 时）
修复依据：tvOS FOCUS-02/03/06（可预测/焦点引导/默认焦点）、Android R6.10（逻辑阅读顺序）、
          R5.1（一屏一个主操作）。新增/修改页面后用本工具回归，重点看 unreachable/traps/
          defaultMissing/cross/reverse 为 0，并关注 deckDist 与 hardPageControls 是否退化。
"""
from playwright.sync_api import sync_playwright
from collections import deque
import argparse, json
ap = argparse.ArgumentParser(description="TV D-pad focus-graph audit")
ap.add_argument("--base", default="http://127.0.0.1:18090")
ap.add_argument("--json", default="")
ap.add_argument("--theme", choices=("classic", "apple"), default="classic")
args = ap.parse_args()
BASE = args.base.rstrip("/")
RUNTIME = {"kind":"android","label":"Android TV","tvMode":True,"capabilities":{"nodeRunner":True,"cmsDirect":True,"pythonRuntime":True,"httpProbe":True}}
JS = r"""
async () => {
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  // Independent inventory: include native tab stops even if the TV selector misses them.
  // A painted track with a zero-sized input used to disappear from both inventories.
  for(const box of document.querySelectorAll(".switch input:enabled")){
    const track=box.closest(".switch");
    if(track.offsetWidth>1 && track.offsetHeight>1 && (box.offsetWidth<=1 || box.offsetHeight<=1)){
      throw new Error("Visible switch has no focus geometry: "+(box.id || box.dataset.tg || box.outerHTML.slice(0,80)));
    }
  }
  const vis=el=>{ if(el.disabled) return false; if(el.tabIndex<0 && !el.matches("label.btn,label.link")) return false; if(el.closest("[hidden],[inert]")) return false; const det=el.closest("details"); if(det && !det.open && el.closest("summary")?.parentElement!==det) return false; const st=getComputedStyle(el); if(st.display==="none"||st.visibility==="hidden") return false; const r=el.getBoundingClientRect(); if(r.width<=1||r.height<=1) return false; return Number(st.opacity)!==0 || el.matches('input[type="checkbox"],input[type="radio"]'); };
  const zoneOf=el=>{ if(!el||!el.closest) return "other"; if(el.closest("[data-tv-modal]")) return "modal"; if(el.closest("#sideNav")) return "sidebar"; if(el.closest(".bottomnav")) return "bottomnav"; if(el.closest(".topbar")) return "topbar"; if(el.closest("#page")||el.closest(".content")) return "page"; return "other"; };
  const nodes=[...document.querySelectorAll("*")].filter(vis).filter(e=>!e.classList.contains("skip-link"));
  nodes.forEach((el,i)=>el.dataset.auditId="f"+i);
  const info=nodes.map(el=>{ const r=el.getBoundingClientRect(); return {id:el.dataset.auditId, tag:el.tagName.toLowerCase(), zone:zoneOf(el), text:(el.innerText||el.getAttribute("aria-label")||el.value||el.textContent||"").replace(/\s+/g," ").trim().slice(0,44), x:Math.round(r.left+r.width/2), y:Math.round(r.top+r.height/2), auto:el.hasAttribute("data-tv-autofocus"), idAttr:el.id||""}; });
  const idOf=a=>a&&a.dataset&&a.dataset.auditId?a.dataset.auditId:null;
  const defaultId=idOf(document.activeElement);
  const defaultText=document.activeElement?(document.activeElement.innerText||document.activeElement.getAttribute("aria-label")||document.activeElement.id||"").replace(/\s+/g," ").trim().slice(0,50):"";
  const keys=["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"];
  const edges={};
  const guide={ArrowUp:"tvUp",ArrowDown:"tvDown",ArrowLeft:"tvLeft",ArrowRight:"tvRight"};
  for(const el of nodes){
    const id=el.dataset.auditId; edges[id]={};
    for(const k of keys){
      el.scrollIntoView({block:"center", inline:"nearest"});
      el.focus({preventScroll:true}); await sleep(8);
      if(document.activeElement!==el) throw new Error("Cannot focus "+id);
      const selector=el.dataset[guide[k]];
      // Snapshot before focus transforms and scrolling change element positions.
      const rects=new Map(nodes.map(n=>[n,n.getBoundingClientRect()]));
      const s=rects.get(el);
      el.dispatchEvent(new KeyboardEvent("keydown",{key:k,bubbles:true,cancelable:true}));
      const a=document.activeElement, tr=rects.get(a);
      const sx=s.left+s.width/2, sy=s.top+s.height/2, tx=tr?tr.left+tr.width/2:sx, ty=tr?tr.top+tr.height/2:sy;
      const ovX=tr?Math.max(0,Math.min(s.right,tr.right)-Math.max(s.left,tr.left)):0;
      const ovY=tr?Math.max(0,Math.min(s.bottom,tr.bottom)-Math.max(s.top,tr.top)):0;
      edges[id][k]={to:idOf(a), guided:!!selector && document.querySelector(selector)===a, dx:Math.round(tx-sx), dy:Math.round(ty-sy), ovX:Math.round(ovX), ovY:Math.round(ovY)};
    }
  }
  return {nodes:info, defaultId, defaultText, edges, sw:document.documentElement.scrollWidth};
}"""
ROUTES = ["dashboard","help","import","stage","browser","library","trends","toggles","dedupe","clients","live","ops","settings","devices","update","backup","compat","github"]
def analyze(r):
    nodes={n["id"]:n for n in r["nodes"]}; E=r["edges"]
    default=r["defaultId"] if r["defaultId"] in nodes else None
    dist={}; q=deque()
    if default: dist[default]=0; q.append(default)
    while q:
        u=q.popleft()
        for k in ("ArrowUp","ArrowDown","ArrowLeft","ArrowRight"):
            e=E.get(u,{}).get(k,{}); v=e.get("to")
            if v in nodes and v not in dist: dist[v]=dist[u]+1; q.append(v)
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
    return {"nodes":len(nodes),"pageNodes":sum(1 for n in nodes.values() if n["zone"]=="page"),"default":r["defaultText"],"defaultId":default,"reach":len(dist),"unreachable":[{"text":n["text"],"zone":n["zone"]} for n in unreachable],"maxDist":max(dist.values()) if dist else 0,"deckDist":deckDist,"hard":hard,"traps":[{"text":n["text"],"zone":n["zone"]} for n in traps],"reverse":revs,"cross":cross,"sw":r["sw"]}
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

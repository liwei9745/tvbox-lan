#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实测每个源站域名「现在」能不能访问（配合 OpenClash 直连规则做收敛）

用法（在飞牛/PC 上跑，走的是路由器当前的分流规则）：
  python3 probe_direct.py               # 测 domains.txt 里全部域名
  python3 probe_direct.py --workers 12

输出：
  reachable.txt   可达（这些才值得加 DIRECT 规则）
  blocked.txt     不可达（继续走代理）
  probe_report.tsv 明细

用法建议：先按 README 把规则整段加上 → 跑一遍本脚本 → 用它生成的
reachable.txt 重新生成 custom_rules.list（--only reachable.txt），再粘回 OpenClash，
这样「能直连的直连、连不上的继续走代理」就是自动收敛出来的。
"""
import argparse
import concurrent.futures
import os
import ssl
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 Chrome/116 Mobile Safari/537.36"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def check(dom):
    url = "http://" + dom + "/" if dom[0].isdigit() else "https://" + dom + "/"
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=8, context=CTX) as r:
            return dom, r.status, int((time.time() - t0) * 1000), ""
    except Exception as e:
        return dom, 0, int((time.time() - t0) * 1000), "%s: %s" % (type(e).__name__, str(e)[:80])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=10)
    args = ap.parse_args()
    doms = []
    with open(os.path.join(HERE, "domains.txt"), encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                doms.append(s.split("\t")[0].strip().lower())
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for fut in concurrent.futures.as_completed([ex.submit(check, d) for d in doms]):
            rows.append(fut.result())
    ok = sorted(r for r in rows if r[1])
    bad = sorted(r for r in rows if not r[1])
    with open(os.path.join(HERE, "reachable.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(r[0] for r in ok) + "\n")
    with open(os.path.join(HERE, "blocked.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(r[0] for r in bad) + "\n")
    with open(os.path.join(HERE, "probe_report.tsv"), "w", encoding="utf-8", newline="\n") as f:
        for dom, code, ms, err in rows:
            f.write("%s\t%s\t%s\t%s\n" % (dom, code, ms, err))
    print("总 %d，可达 %d，不可达 %d" % (len(rows), len(ok), len(bad)))
    print("-> reachable.txt / blocked.txt / probe_report.tsv")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 TVBox-LAN 的源列表生成 OpenClash 直连规则

用法：
  python3 gen_rules.py                 # 用 domains.txt 生成全部直连规则
  python3 gen_rules.py --only reachable.txt
                                       # 只给「实测直连能通」的域名生成
输出：
  custom_rules.list   → 粘进 OpenClash「覆写设置 → 规则设置 → 自定义规则」
  fake_filter.list    → 粘进 OpenClash「覆写设置 → DNS 设置 → 自定义 Fake-IP Filter」
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
IP_RE = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
DROP = ("localhost", "127.0.0.1", "0.0.0.0", "::1")


def is_private_ip(dom):
    if not IP_RE.match(dom):
        return False
    p = [int(x) for x in dom.split(".")]
    return (p[0] == 10 or p[0] == 127 or (p[0] == 192 and p[1] == 168)
            or (p[0] == 172 and 16 <= p[1] <= 31) or p[0] == 0)


def load_domains():
    path = os.path.join(HERE, "domains.txt")
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            dom = line.split("\t")[0].strip().lower()
            if dom:
                out.append(dom)
    return out


def load_allow(path):
    if not path:
        return None
    allow = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                allow.add(s.split("\t")[0].strip().lower())
    return allow


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="只保留这个文件里列出的域名（实测可达清单）")
    args = ap.parse_args()
    allow = load_allow(args.only)
    domains = [d for d in load_domains()
               if d not in DROP and not is_private_ip(d)
               and (allow is None or d in allow)]

    rules = ["# TVBox-LAN 源站直连规则（%d 条）" % len(domains),
             "# 由 gen_rules.py 生成；接口不对时可整段删掉回滚",
             "# 优先级设为最高，确保排在 GEOIP/兜底规则之前"]
    fake = ["# TVBox-LAN 源站：让 DNS 返回真实 IP，别走 fake-ip",
            "# 由 gen_rules.py 生成"]
    seen = set()
    for dom in domains:
        if dom in seen:
            continue
        seen.add(dom)
        if IP_RE.match(dom):
            rules.append("IP-CIDR,%s/32,DIRECT,no-resolve" % dom)
        else:
            rules.append("DOMAIN-SUFFIX,%s,DIRECT" % dom)
            fake.append("+." + dom)
    text = "\n".join(rules) + "\n"
    with open(os.path.join(HERE, "custom_rules.list"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    with open(os.path.join(HERE, "fake_filter.list"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(fake) + "\n")
    print("rules:", len([x for x in rules if not x.startswith("#")]),
          "fake-filter:", len(fake) - 2)
    print("-> custom_rules.list / fake_filter.list")


if __name__ == "__main__":
    main()

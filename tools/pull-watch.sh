#!/bin/sh
# 实时查看 docker pull 进度（走 Docker API 流式输出）
IMG=$1
[ -z "$IMG" ] && IMG=budtmo/docker-android:emulator_11.0
REPO=$(echo "$IMG" | cut -d: -f1)
TAG=$(echo "$IMG" | cut -d: -f2)
curl -s --unix-socket /var/run/docker.sock -X POST \
  "http://localhost/images/create?fromImage=$REPO&tag=$TAG" | \
python3 -u -c '
import sys, json
cur, tot = {}, {}
last = -1
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        d = json.loads(line)
    except Exception:
        continue
    s = d.get("status") or ""
    pid = d.get("id") or ""
    if pid:
        pd = d.get("progressDetail") or {}
        if pd.get("total"):
            tot[pid] = pd["total"]
            cur[pid] = pd.get("current") or 0
    if s.startswith("Status:"):
        print(s, flush=True)
        if "Downloaded newer" in s or "up to date" in s:
            break
    if tot:
        done = sum(cur.values()); total = sum(tot.values())
        pct = (100.0 * done / total) if total else 0
        if int(pct) != last:
            last = int(pct)
            print("总进度 %.1f%%  %d/%d MB  (层 %d)" % (pct, done // 1048576, total // 1048576, len(tot)), flush=True)
'

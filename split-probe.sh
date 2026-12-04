#!/bin/sh
# 在路由器上跑：实测「直连能不能通」并把结果推给 TVBox-LAN 后台
#
# 用法：
#   ./split-probe.sh /tmp/domains.txt
#   或：ADMIN=http://192.168.100.5:18090 ./split-probe.sh domains.txt
#
# 说明：路由器自身的流量是直连的（不经透明代理），所以这里是干净的「直连」视角。
# 结果会写到后台 data/split.json，界面上的「分流」列和看板卡片随即更新。

ADMIN=${ADMIN:-http://192.168.100.5:18090}
LIST=${1:-/tmp/domains.txt}
TMP=/tmp/split-probe
OUT=/tmp/split.json

command -v curl >/dev/null || { echo "需要 curl"; exit 1; }
[ -f "$LIST" ] || { echo "找不到域名列表: $LIST"; exit 1; }

rm -f $TMP.* $OUT
echo "探测 $(wc -l < "$LIST") 个域名…"

i=0
while [ $i -lt 10 ]; do
  (
    awk -v n="$i" 'NR % 10 == n' "$LIST" | while read -r d; do
      [ -z "$d" ] && continue
      code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 6 \
             -A "Mozilla/5.0 (Linux; Android 13) Chrome/116 Mobile" "https://$d/")
      echo "$code $d" >> $TMP.$i
    done
  ) &
  i=$((i + 1))
done
wait
cat $TMP.* > $TMP.txt 2>/dev/null
rm -f $TMP.[0-9]

{
  echo -n '{"source":"router","domains":{'
  awk 'BEGIN{n=0} { dom=$2; code=$1; if(n++) printf ",";
        st=(code ~ /^[23]/) ? "direct" : "proxy";
        printf "\"%s\":{\"status\":\"%s\",\"code\":\"%s\"}", dom, st, code }' $TMP.txt
  echo '}}'
} > $OUT

echo "推送 $(wc -c < "$OUT") 字节到 $ADMIN/api/split"
curl -s -X POST -H "Content-Type: application/json" --data @$OUT "$ADMIN/api/split"
echo

#!/bin/bash
cd "$(dirname "$0")"
if [ -d "./ms-playwright" ]; then
  PLAYWRIGHT_BROWSERS_PATH="$(cd ./ms-playwright && pwd)"
  export PLAYWRIGHT_BROWSERS_PATH
fi
if [ -d "./ms-playwright" ] && [ -f "./tools/browser-probe.py" ] && command -v python3 >/dev/null 2>&1; then
  BROWSER_PROBE_TOKEN="${BROWSER_PROBE_TOKEN:-tvboxlan-internal}"
  BROWSER_PROBE="${BROWSER_PROBE:-http://127.0.0.1:18093}"
  export BROWSER_PROBE_TOKEN BROWSER_PROBE
  nohup python3 ./tools/browser-probe.py --host 127.0.0.1 --port 18093 >/dev/null 2>&1 &
fi
chmod +x ./tvbox-lan-server 2>/dev/null || true
echo "正在启动 TVBox-LAN 服务端..."
./tvbox-lan-server

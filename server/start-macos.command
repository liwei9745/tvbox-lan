#!/bin/bash
cd "$(dirname "$0")"

chmod +x ./tvbox-lan-server 2>/dev/null || true
echo "正在启动 TVBox-LAN 服务端..."
exec ./tvbox-lan-server "$@"

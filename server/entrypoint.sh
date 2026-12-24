#!/bin/sh
set -e
# TVBox-LAN 全合一服务端入口
# 端口：nginx=80（静态）、admin=8000、player=8001
mkdir -p /srv/www /srv/data/inbox /srv/data/backups /srv/data/disabled /srv/data/deleted /srv/data/cache /srv/data/tmp

export ROOT=/srv
export TZ=Asia/Shanghai
export PLAYER_PORT=8001
export PLAYER_INTERNAL=http://127.0.0.1:8001
export ADMIN_PORT=8000
export LAN_PORT=80
export PUBLIC_HOST="${PUBLIC_HOST:-}"
export PUBLIC_BASE="${PUBLIC_BASE:-}"
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
export JS_DEV=http://127.0.0.1:18097
# 每次启动生成只供本容器 admin↔jsdev 使用的随机 token
if [ -z "${JSDEV_TOKEN:-}" ]; then
  JSDEV_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
  export JSDEV_TOKEN
fi

# 启动 nginx（前台模式由 shell 托管）
nginx -g "daemon off;" &
NGINX_PID=$!

# 启动 Node JS 执行器（仅容器内回环访问，供 JS 预检/Conflux）
PORT=18097 ALLOW_PRIVATE=1 node /srv/tools/jsdev/worker.mjs &
JSDEV_PID=$!

# 启动管理后台（8000）
ROOT=/srv PORT=8000 HOST=0.0.0.0 python3 /srv/admin/admin.py &
ADMIN_PID=$!

# 启动试播服务（8001）
ROOT=/srv PORT=8001 HOST=0.0.0.0 python3 -u /srv/player/player.py &
PLAYER_PID=$!

trap 'kill $NGINX_PID $ADMIN_PID $PLAYER_PID $JSDEV_PID 2>/dev/null; wait; exit 0' TERM INT
wait -n $NGINX_PID $ADMIN_PID $PLAYER_PID $JSDEV_PID 2>/dev/null || true
kill $NGINX_PID $ADMIN_PID $PLAYER_PID $JSDEV_PID 2>/dev/null || true
wait

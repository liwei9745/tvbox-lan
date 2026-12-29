#!/bin/sh
set -e
# TVBox-LAN 全合一服务端入口
# 端口：nginx=80（静态）、admin=8000、player=8001（试播）、jsdev=18097（Node，容器内）
mkdir -p /srv/www /srv/data/inbox /srv/data/backups /srv/data/disabled /srv/data/deleted /srv/data/cache /srv/data/tmp

export ROOT=/srv
export TZ="${TZ:-Asia/Shanghai}"
export PLAYER_PORT=8001
export PLAYER_INTERNAL=http://127.0.0.1:8001
export ADMIN_PORT=8000
export LAN_PORT=80
export PUBLIC_HOST="${PUBLIC_HOST:-}"
export PUBLIC_BASE="${PUBLIC_BASE:-}"
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
export JS_DEV=http://127.0.0.1:18097
# 容器内 admin 默认经回环访问内置浏览器嗅探（entrypoint 启动）；
# 外部 sidecar 可通过环境变量覆盖（如 http://172.17.0.1:18093）。
export BROWSER_PROBE="${BROWSER_PROBE:-http://127.0.0.1:18093}"
# 容器内默认监听 0.0.0.0 才能经 Docker 端口映射供局域网 Android/TV 复用；
# 不映射 18097 时只在容器内可达。远程使用必须携带 JSDEV_TOKEN。
export JSDEV_HOST="${JSDEV_HOST:-0.0.0.0}"
# 每次启动生成只供本容器 admin↔jsdev 使用的随机 token
if [ -z "${JSDEV_TOKEN:-}" ]; then
  JSDEV_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
  export JSDEV_TOKEN
fi

# 浏览器嗅探（可选，开箱即用）：镜像内已内置 Playwright headless shell。
# 默认自动启动且只监听容器内回环（不占端口映射），admin 经 127.0.0.1 访问；
# 不需要时设 BROWSER_PROBE_AUTOSTART=0 或 BROWSER_PROBE="" 关闭。
if [ "${BROWSER_PROBE_AUTOSTART:-1}" = "1" ] && [ -n "${BROWSER_PROBE:-}" ]; then
  if [ -z "${BROWSER_PROBE_TOKEN:-}" ]; then
    BROWSER_PROBE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
    export BROWSER_PROBE_TOKEN
  fi
  PROBE_PY="/srv/tools/browser-probe.py"
  # compose 可能把宿主机 ./tools 挂到 /srv/tools（旧目录可能不含探针脚本）→ 用镜像内兜底副本
  [ -f "$PROBE_PY" ] || PROBE_PY="/opt/tvbox/browser-probe.py"
  if python3 -c "import playwright" 2>/dev/null; then
    python3 "$PROBE_PY" \
      --host "${BROWSER_PROBE_HOST:-127.0.0.1}" --port "${BROWSER_PROBE_PORT:-18093}" &
    BROWSER_PROBE_PID=$!
    echo "[entrypoint] browser-probe started on ${BROWSER_PROBE_HOST:-127.0.0.1}:${BROWSER_PROBE_PORT:-18093}"
  else
    echo "[entrypoint] playwright not installed; browser probe disabled (parse bridge unaffected)"
  fi
fi

# 启动 nginx（前台模式由 shell 托管）
nginx -g "daemon off;" &
NGINX_PID=$!

# 启动 Node JS 执行器（供 JS 预检/Conflux；默认仅容器内 + 显式端口映射可达）
PORT=18097 ALLOW_PRIVATE=1 JSDEV_HOST="$JSDEV_HOST" JSDEV_TOKEN="$JSDEV_TOKEN" node /srv/tools/jsdev/worker.mjs &
JSDEV_PID=$!

# 启动管理后台（8000）
ROOT=/srv PORT=8000 HOST=0.0.0.0 python3 /srv/admin/admin.py &
ADMIN_PID=$!

# 启动试播服务（8001）
ROOT=/srv PORT=8001 HOST=0.0.0.0 python3 -u /srv/player/player.py &
PLAYER_PID=$!

trap 'kill $NGINX_PID $ADMIN_PID $PLAYER_PID $JSDEV_PID ${BROWSER_PROBE_PID:-} 2>/dev/null; wait || true; exit 0' TERM INT

# 镜像里的 /bin/sh 是 dash，没有 bash 的 wait -n。轮询所有子进程；
# 任意一个退出就整体停止并交给 Docker restart 策略，避免容器“空转”。
while kill -0 "$NGINX_PID" 2>/dev/null && kill -0 "$ADMIN_PID" 2>/dev/null \
      && kill -0 "$PLAYER_PID" 2>/dev/null && kill -0 "$JSDEV_PID" 2>/dev/null; do
  sleep 1
done
kill $NGINX_PID $ADMIN_PID $PLAYER_PID $JSDEV_PID ${BROWSER_PROBE_PID:-} 2>/dev/null || true
wait
exit 1

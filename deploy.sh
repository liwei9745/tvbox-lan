#!/bin/sh
# 在飞牛 OS 上部署 TVBox 局域网服务端（nginx 静态托管）
# 用法：cd 到本目录后  sh deploy.sh
set -eu

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PORT=$(sed -n 's/^[[:space:]]*-[[:space:]]*"\([0-9][0-9]*\):80".*/\1/p' "$DIR/docker-compose.yml" | head -n 1)
[ -n "${PORT:-}" ] || PORT=18080

say() { printf '%s\n' "$*"; }
die() { printf '失败: %s\n' "$*" >&2; exit 1; }

# ---------- 1. 找可用的 docker 入口 ----------
if docker info >/dev/null 2>&1; then
  SUDO=""
elif sudo -n docker info >/dev/null 2>&1; then
  SUDO="sudo"
else
  die "当前用户不能免密使用 docker。请在飞牛上执行一次：sudo usermod -aG docker \$USER ，然后退出重连 SSH。"
fi

if $SUDO docker compose version >/dev/null 2>&1; then
  COMPOSE="$SUDO docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE="$SUDO docker-compose"
else
  die "没有 docker compose 插件，也没有 docker-compose。"
fi

say "docker      : $(command -v docker)"
say "compose     : $($COMPOSE version --short 2>/dev/null || echo ok)"
say "部署目录    : $DIR"
say "对外端口    : $PORT"

# ---------- 2. 预检查 ----------
[ -f "$DIR/docker-compose.yml" ] || die "缺少 docker-compose.yml"
[ -f "$DIR/nginx.conf" ] || die "缺少 nginx.conf"
[ -f "$DIR/www/tvbox.json" ] || die "缺少 www/tvbox.json"
[ -d "$DIR/www/py" ] || die "缺少 www/py/"
[ -f "$DIR/player/player.py" ] || die "缺少 player/player.py（试播服务）"
[ -f "$DIR/player/Dockerfile" ] || die "缺少 player/Dockerfile"
[ -f "$DIR/admin/hls.min.js" ] || say "提示: admin/hls.min.js 缺失，网页试播将无法播放 HLS"

PY_COUNT=$(find "$DIR/www/py" -maxdepth 1 -name '*.py' -type f | wc -l | tr -d ' ')
CFG_COUNT=$(grep -c '"key"' "$DIR/www/tvbox.json" || true)
say "py 文件     : $PY_COUNT"
say "配置站点    : $CFG_COUNT"
[ "$PY_COUNT" -ge 1 ] || die "www/py 里没有 py 文件"
[ "$PY_COUNT" = "$CFG_COUNT" ] || die "py 数量($PY_COUNT) 与配置站点数($CFG_COUNT) 不一致"

if ss -ltn 2>/dev/null | grep -q ":$PORT "; then
  if $SUDO docker ps --format '{{.Names}} {{.Ports}}' | grep -q "tvbox-lan"; then
    say "端口 $PORT 已被本项目的容器占用，将重建容器。"
  else
    die "端口 $PORT 已被其他程序占用，请改 docker-compose.yml 里的端口。"
  fi
fi

# ---------- 3. 启动 ----------
cd "$DIR"
say ""
say "开始构建/启动容器（首次会构建试播镜像，可能要几分钟）…"
$COMPOSE up -d --remove-orphans

# ---------- 4. 等待并验证 ----------
i=0
while [ "$i" -lt 30 ]; do
  if curl -fsS "http://127.0.0.1:$PORT/tvbox.json" >/tmp/tvbox_check.json 2>/dev/null; then
    break
  fi
  i=$((i + 1))
  sleep 1
done
[ "$i" -lt 30 ] || {
  $COMPOSE logs --tail 30 || true
  die "容器 30 秒内没有响应，请查看上面的日志。"
}

GOT=$(grep -c '"key"' /tmp/tvbox_check.json || true)
REWRITTEN=$(grep -c "http://[^\" ]*/py/" /tmp/tvbox_check.json || true)
say "返回站点    : $GOT"
if [ "$REWRITTEN" -gt 0 ]; then
  say "路径改写    : 正常（已替换为绝对地址）"
else
  say "路径改写    : 未生效，配置里仍是 ./py/...（多数客户端仍可解析，继续）"
fi
[ "$GOT" = "$CFG_COUNT" ] || die "线上返回的站点数($GOT)与源文件($CFG_COUNT)不一致"

# ---------- 5. 输出访问地址 ----------
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
[ -n "${IP:-}" ] || IP=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')
[ -n "${IP:-}" ] || IP="飞牛IP"

say ""
say "=============================================="
say " 部署完成"
say " 配置地址: http://$IP:$PORT/tvbox.json"
say " 短地址  : http://$IP:$PORT/"
say " 管理后台: http://$IP:18090"
say " 点选试播: http://$IP:18091  （从后台「试播」页进入）"
say "=============================================="

rm -f /tmp/tvbox_check.json

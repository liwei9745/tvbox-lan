# TVBox-LAN 全合一服务端镜像（nginx 静态 + 管理后台 + 试播服务）
# 构建：docker build -f server/Dockerfile -t tvbox-lan .
FROM node:22-alpine AS webhome
WORKDIR /app
# （可选）前端不需要构建；这里保留阶段便于以后扩展

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=60 \
    TZ=Asia/Shanghai

RUN apt-get update && apt-get install -y --no-install-recommends \
      nginx curl ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/nginx/sites-enabled/default

WORKDIR /srv

# 依赖
COPY player/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

# 应用代码
COPY admin /srv/admin
COPY player /srv/player
COPY server/nginx.conf /etc/nginx/conf.d/default.conf
COPY server/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh \
    && mkdir -p /srv/www /srv/data /srv/data/inbox /srv/data/backups \
                /srv/data/disabled /srv/data/deleted /srv/data/cache /srv/data/tmp

EXPOSE 80 8000 8001

# 健康检查：管理后台 /api/health
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/health >/dev/null || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]

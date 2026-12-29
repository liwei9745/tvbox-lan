# TVBox-LAN 全合一服务端镜像（nginx 静态 + 管理后台 + 试播服务 + Node JS 执行器 + 猫爪模板 + 可选浏览器嗅探）
# 一个容器即包含深度复核（试播服务）、JS 预检（Node 执行器）与浏览器嗅探（Playwright headless shell）所需的全部运行环境。
# 构建：docker build -f server/Dockerfile -t tvbox-lan .
# Node 执行器运行时（给最终 Python 镜像提供 node 可执行文件）
FROM node:22-bookworm-slim AS jsdevrt

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=60 \
    TZ=Asia/Shanghai \
    JS_DEV=http://127.0.0.1:18097 \
    JSDEV_HOST=0.0.0.0

# 浏览器嗅探（可选，开箱即用）：Playwright + Chromium headless shell 的系统依赖库。
# 仅装 headless shell（不装完整 Chromium），失败或不需要时可设 BROWSER_PROBE_AUTOSTART=0 关闭。
RUN apt-get update && apt-get install -y --no-install-recommends \
      nginx curl ca-certificates tzdata libstdc++6 libatomic1 \
      libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
      libxkbcommon0 libatspi2.0-0 libxcomposite1 libxdamage1 libxfixes3 \
      libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2 \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/nginx/sites-enabled/default

WORKDIR /srv

# 依赖（PLAYWRIGHT_BROWSERS_PATH 必须在 install 之前设置，否则浏览器会装到 /root/.cache 而运行时找不到）
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
COPY player/requirements.txt /tmp/requirements.txt
COPY tools/requirements-browser.txt /tmp/requirements-browser.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt -r /tmp/requirements-browser.txt \
    && rm /tmp/requirements.txt /tmp/requirements-browser.txt \
    && mkdir -p /opt/ms-playwright \
    && python3 -m playwright install --with-deps --only-shell chromium \
    || echo "[dockerfile] playwright headless shell install failed; browser probe will degrade gracefully"

# 允许 headless shell 以 root 运行并禁用沙箱崩溃
ENV BROWSER_PROBE_HOST=127.0.0.1
ENV BROWSER_PROBE_PORT=18093
ENV BROWSER_PROBE_AUTOSTART=1

# 应用代码
COPY admin /srv/admin
COPY player /srv/player
COPY tools/jsdev /srv/tools/jsdev
COPY tools/catpaw /srv/tools/catpaw
COPY tools/browser-probe.py /srv/tools/browser-probe.py
# 兜底副本：compose 里 ./tools:/srv/tools 会遮蔽镜像内 /srv/tools，旧部署的 tools 目录可能没有 browser-probe.py
COPY tools/browser-probe.py /opt/tvbox/browser-probe.py
COPY tools/requirements-browser.txt /srv/tools/requirements-browser.txt
COPY --from=jsdevrt /usr/local/bin/node /usr/local/bin/node
COPY server/nginx.conf /etc/nginx/conf.d/default.conf
COPY server/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh \
    && mkdir -p /srv/www /srv/data /srv/data/inbox /srv/data/backups \
                /srv/data/disabled /srv/data/deleted /srv/data/cache /srv/data/tmp

EXPOSE 80 8000 8001 18097

# 健康检查：管理后台 /api/health
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/health >/dev/null || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]

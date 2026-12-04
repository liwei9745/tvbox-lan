FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=60

WORKDIR /app

# 只装依赖；代码通过 compose 把 ./ 挂到 /srv 里直接跑，
# 这样改了 py 不用重新构建镜像，和后台容器行为一致。
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000
CMD ["python", "-u", "/srv/player/player.py"]

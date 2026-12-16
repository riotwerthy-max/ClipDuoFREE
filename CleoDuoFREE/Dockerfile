FROM node:24-trixie-slim AS js
FROM python:3.12-slim-trixie
COPY --from=js /usr/local/bin/node /usr/local/bin/node
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/tmp/clipduo TZ=Europe/Moscow MALLOC_ARENA_MAX=2 HOME=/home/clip
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates tzdata libstdc++6 libatomic1 gosu \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 clip \
    && node --version && ffmpeg -version >/dev/null
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && python -m yt_dlp --version
COPY clipduo/ ./clipduo/
COPY entrypoint.sh .
ENTRYPOINT ["sh", "/app/entrypoint.sh"]
CMD ["python", "-m", "clipduo.runtime"]

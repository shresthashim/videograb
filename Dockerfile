FROM node:22.22.2-bookworm-slim@sha256:9f6d5975c7dca860947d3915877f85607946403fc55349f39b4bc3688448bb6e AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM denoland/deno:bin-2.9.8@sha256:b507583d3c68ba69f3ed2ce5969ae5b8b70f43421c781279c7aea06435263543 AS deno

FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8080 \
    VIDEOGRAB_TEMP_DIR=/var/tmp/videograb DENO_NO_UPDATE_CHECK=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 videograb \
    && useradd --no-create-home --uid 10001 --gid 10001 --shell /usr/sbin/nologin videograb \
    && mkdir -p /var/tmp/videograb \
    && chown 10001:10001 /var/tmp/videograb \
    && chmod 0700 /var/tmp/videograb
COPY --from=deno /deno /usr/local/bin/deno
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt && pip check
COPY backend/__init__.py /app/backend/__init__.py
COPY backend/app /app/backend/app
COPY --from=frontend /build/dist /app/frontend/dist
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
    CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/api/v1/health',timeout=3).close()"]
CMD ["python", "-m", "backend.app"]

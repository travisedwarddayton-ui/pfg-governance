# Single container. MinIO, the app, the LangGraph pipeline and the MCP server all
# run in one image, supervised by supervisord. One `docker run` and it is up.
FROM python:3.12-slim-bookworm

ARG DEBIAN_FRONTEND=noninteractive

# ffmpeg gives us ffprobe for video and audio technical metadata.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg curl ca-certificates supervisor \
    && rm -rf /var/lib/apt/lists/*

# MinIO server binary.
#
# NOTE ON PINNING. The MinIO community edition entered maintenance mode in
# December 2025 (security fixes only, evaluated case by case) and is AGPLv3.
# For a production build you should pin an explicit RELEASE tag here and record
# it in your SBOM rather than tracking the moving `latest` URL, and you should
# take legal advice on shipping an AGPL component inside a licensed artifact.
# Override at build time:
#   docker build --build-arg MINIO_URL=https://dl.min.io/server/minio/release/linux-amd64/archive/minio.RELEASE.<tag> .
ARG MINIO_URL=https://dl.min.io/server/minio/release/linux-amd64/minio
RUN curl -fsSL "$MINIO_URL" -o /usr/local/bin/minio && chmod +x /usr/local/bin/minio

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY supervisord.conf /etc/supervisor/conf.d/pfg.conf
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

# /data holds MinIO's object store, the DuckDB file and upload scratch.
# Mount a volume here to persist across container restarts.
VOLUME ["/data"]

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MINIO_ROOT_USER=pfgadmin \
    MINIO_ROOT_PASSWORD=pfgadmin123 \
    MINIO_ENDPOINT=127.0.0.1:9000 \
    DUCKDB_PATH=/data/duckdb/pfg.duckdb \
    LEDGER_PATH=/data/ledger/ledger.db \
    UPLOAD_TMP=/data/tmp \
    LLM_BASE_URL=http://host.docker.internal:8000/v1 \
    LLM_MODEL=qwen3-30b

EXPOSE 8080 9000 9001

HEALTHCHECK --interval=20s --timeout=5s --start-period=45s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8080/health || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]

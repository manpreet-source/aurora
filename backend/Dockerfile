# syntax=docker/dockerfile:1
# Build context: the REPO ROOT (see docker-compose.yml; the eval datasets live in ./datasets). Built and run on a real Docker host in CI (live-stack job).
FROM python:3.12-slim AS build
ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /src
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
# Install the pinned lock (includes every optional extra and psycopg for postgresql+psycopg:// URLs), then the package itself.
COPY backend/requirements.lock.txt backend/pyproject.toml ./
RUN pip install -r requirements.lock.txt
COPY backend/aurora ./aurora
RUN pip install --no-deps .

FROM python:3.12-slim AS run
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH \
    AURORA_HOST=0.0.0.0 AURORA_PORT=8000 AURORA_DATA_DIR=/data AURORA_DATASETS_DIR=/app/datasets
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY datasets /app/datasets
# Non-root, no login shell; /data is the only writable path (mount a volume there; root fs may be read-only).
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin aurora \
    && mkdir -p /data && chown aurora /data
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=2).status==200 else 1)"
# Schema comes from the migrations (never create_all): upgrade to head, then serve. A failed migration stops the container.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn aurora.main:app_factory --factory --host 0.0.0.0 --port 8000 --proxy-headers"]

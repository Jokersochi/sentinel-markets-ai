FROM python:3.12-slim AS base

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --no-dev --no-install-project --frozen

COPY apps/worker/worker ./apps/worker/worker
COPY scripts/entrypoint-worker.sh ./scripts/entrypoint-worker.sh

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app/apps/worker

RUN chmod +x /app/scripts/entrypoint-worker.sh

HEALTHCHECK --interval=60s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, redis; r=redis.Redis.from_url(os.environ['REDIS_URL'], decode_responses=True); h=r.hgetall('sentinel:paper-worker:heartbeat'); raise SystemExit(0 if h.get('state') == 'ready' and h.get('execution_mode') == 'PAPER' else 1)"

LABEL org.opencontainers.image.title="sentinel-markets-paper-worker" \
      org.opencontainers.image.description="Paper-only scheduled pilot worker" \
      org.opencontainers.image.version="0.1.0"

ENTRYPOINT ["/app/scripts/entrypoint-worker.sh"]

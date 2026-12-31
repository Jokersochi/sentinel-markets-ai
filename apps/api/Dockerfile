FROM python:3.12-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --no-dev --no-install-project --frozen

FROM python:3.12-slim AS runtime

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 1001 appgroup \
    && useradd --system --uid 1001 --gid appgroup --create-home appuser \
    && mkdir -p /app/backups \
    && chown -R appuser:appgroup /app/backups

COPY --from=builder --chown=appuser:appgroup /app/.venv /app/.venv
COPY --chown=appuser:appgroup apps/api/app ./apps/api/app
COPY --chown=appuser:appgroup apps/bot/bot ./apps/bot/bot
COPY --chown=appuser:appgroup packages ./packages
COPY --chown=appuser:appgroup scripts ./scripts
COPY --chown=appuser:appgroup apps/api/alembic.ini ./apps/api/
COPY --chown=appuser:appgroup apps/api/app/alembic ./apps/api/app/alembic

RUN chmod +x /app/scripts/entrypoint-api.sh /app/scripts/entrypoint-paper-worker.sh

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app:/app/apps/api:/app/apps/bot:/app/packages/agents:/app/packages/data_providers:/app/packages/shared

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status == 200 else 1)"

LABEL org.opencontainers.image.title="sentinel-markets-api" \
      org.opencontainers.image.description="Sentinel Markets API" \
      org.opencontainers.image.version="0.1.0"

ENTRYPOINT ["/app/scripts/entrypoint-api.sh"]

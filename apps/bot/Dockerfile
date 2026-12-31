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
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 1001 appgroup \
    && useradd --system --uid 1001 --gid appgroup --create-home appuser

COPY --from=builder --chown=appuser:appgroup /app/.venv /app/.venv
COPY --chown=appuser:appgroup apps/bot ./apps/bot
COPY --chown=appuser:appgroup apps/api/app ./apps/api/app
COPY --chown=appuser:appgroup apps/api/alembic.ini ./apps/api/
COPY --chown=appuser:appgroup apps/api/app/alembic ./apps/api/app/alembic
COPY --chown=appuser:appgroup packages ./packages
COPY --chown=appuser:appgroup scripts ./scripts

RUN chmod +x /app/scripts/entrypoint-bot.sh

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app/apps/api:/app/apps/bot:/app/packages/agents:/app/packages/data_providers:/app/packages/shared

USER appuser

HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
    CMD python -c "import os, sys; exec(\"me = str(os.getpid())\\nfound = False\\nfor p in os.listdir('/proc'):\\n    if not p.isdigit() or p == me:\\n        continue\\n    try:\\n        parts = open(f'/proc/{p}/cmdline', 'rb').read().split(bytes([0]))\\n        if b'bot.main' in parts:\\n            found = True\\n            break\\n    except OSError:\\n        pass\\nsys.exit(0 if found else 1)\")"

LABEL org.opencontainers.image.title="sentinel-markets-bot" \
      org.opencontainers.image.description="Sentinel Markets Telegram Bot" \
      org.opencontainers.image.version="0.1.0"

ENTRYPOINT ["/app/scripts/entrypoint-bot.sh"]

FROM python:3.12-slim AS base

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    netcat-openbsd \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

COPY pyproject.toml .
RUN uv sync --no-dev --no-install-project --frozen 2>/dev/null || uv sync --no-dev --no-install-project

COPY apps/api/app ./apps/api/app
COPY apps/bot/bot ./apps/bot/bot
COPY packages ./packages
COPY scripts ./scripts
COPY apps/api/alembic.ini ./apps/api/
COPY apps/api/app/alembic ./apps/api/app/alembic

ENV PYTHONPATH=/app/apps/api:/app/apps/bot:/app/packages/agents:/app/packages/data_providers:/app/packages/shared

EXPOSE 8000

ENTRYPOINT ["/app/scripts/entrypoint-api.sh"]

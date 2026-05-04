FROM python:3.12-slim AS base

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

COPY pyproject.toml .
RUN uv sync --no-dev --frozen 2>/dev/null || uv sync --no-dev

COPY apps/bot ./apps/bot
COPY packages ./packages
COPY apps/api/app/core ./apps/api/app/core

ENV PYTHONPATH=/app/apps/api:/app/apps/bot:/app/packages/agents:/app/packages/data_providers:/app/packages/shared

CMD ["uv", "run", "python", "-m", "bot.main", "--app-dir", "/app/apps/bot"]

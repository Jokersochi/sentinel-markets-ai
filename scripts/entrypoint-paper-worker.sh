#!/bin/sh
set -e

until nc -z postgres 5432; do
  echo "Waiting for postgres..."
  sleep 2
done

cd /app/apps/api
until uv run python -c 'import os; from sqlalchemy import create_engine, inspect; engine=create_engine(os.environ["DATABASE_URL"]); ok=inspect(engine).has_table("paper_runtime_runs"); engine.dispose(); raise SystemExit(0 if ok else 1)'; do
  echo "Waiting for API migrations..."
  sleep 2
done

exec uv run python -m app.workers.paper_runtime

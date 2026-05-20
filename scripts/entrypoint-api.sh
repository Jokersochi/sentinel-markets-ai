#!/bin/sh
set -e

# Wait for Postgres
until nc -z postgres 5432; do
  echo "Waiting for postgres..."
  sleep 2
done

echo "Postgres is up — running migrations"
cd /app/apps/api
alembic upgrade head

echo "Starting API server"
exec uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --app-dir /app/apps/api

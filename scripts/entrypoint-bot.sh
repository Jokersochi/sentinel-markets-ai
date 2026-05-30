#!/bin/sh
set -e

# Wait for Postgres
until nc -z postgres 5432; do
  echo "Waiting for postgres..."
  sleep 2
done

# Wait for API
until nc -z api 8000; do
  echo "Waiting for api..."
  sleep 2
done

echo "Starting Telegram bot"
exec uv run python -m bot.main

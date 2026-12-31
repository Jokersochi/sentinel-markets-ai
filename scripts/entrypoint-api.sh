#!/usr/bin/env bash
set -euo pipefail

WAIT_TIMEOUT_SECONDS="${WAIT_TIMEOUT_SECONDS:-60}"

wait_for_tcp() {
  local host="$1"
  local port="$2"
  local label="$3"
  local deadline=$((SECONDS + WAIT_TIMEOUT_SECONDS))

  until python -c "import socket, sys; s = socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=2); s.close()" "$host" "$port" 2>/dev/null; do
    if (( SECONDS >= deadline )); then
      echo "ERROR: Timed out waiting for ${label} (${host}:${port}) after ${WAIT_TIMEOUT_SECONDS}s" >&2
      exit 1
    fi
    echo "Waiting for ${label} (${host}:${port})..."
    sleep 2
  done
}

wait_for_tcp "${POSTGRES_HOST:-postgres}" "${POSTGRES_PORT:-5432}" "postgres"

echo "Postgres is up — running migrations"
cd /app/apps/api
alembic upgrade head

if (( $# > 0 )); then
  exec "$@"
fi

echo "Starting API server"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --app-dir /app/apps/api

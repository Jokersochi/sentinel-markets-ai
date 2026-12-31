#!/usr/bin/env bash
set -euo pipefail

WAIT_TIMEOUT_SECONDS="${WAIT_TIMEOUT_SECONDS:-60}"
MIGRATION_TIMEOUT_SECONDS="${MIGRATION_TIMEOUT_SECONDS:-120}"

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

cd /app/apps/api
migration_deadline=$((SECONDS + MIGRATION_TIMEOUT_SECONDS))
until python -c 'import os; from sqlalchemy import create_engine, inspect; engine=create_engine(os.environ["DATABASE_URL"]); ok=inspect(engine).has_table("paper_runtime_runs"); engine.dispose(); raise SystemExit(0 if ok else 1)'; do
  if (( SECONDS >= migration_deadline )); then
    echo "ERROR: Timed out waiting for API migrations after ${MIGRATION_TIMEOUT_SECONDS}s" >&2
    exit 1
  fi
  echo "Waiting for API migrations..."
  sleep 2
done

if (( $# > 0 )); then
  exec "$@"
fi

exec python -m app.workers.paper_runtime

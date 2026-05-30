#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# Sentinel Markets AI — Production Deploy Script
# Usage:  ./deploy.sh [--build] [--pull]
# ============================================================

COMPOSE_FILE="docker-compose.prod.yml"
ENV_FILE=".env"

if [ ! -f "$ENV_FILE" ]; then
  echo "ERROR: $ENV_FILE not found. Copy .env.prod to .env and fill in secrets."
  exit 1
fi

# Build images (if --build) or pull from registry
if [ "${1:-}" = "--build" ]; then
  echo "Building images..."
  docker compose -f "$COMPOSE_FILE" build
elif [ "${1:-}" = "--pull" ]; then
  echo "Pulling images..."
  docker compose -f "$COMPOSE_FILE" pull
fi

echo "Starting all services..."
docker compose -f "$COMPOSE_FILE" up -d

echo "Waiting for health checks..."
sleep 10

echo "---"
docker compose -f "$COMPOSE_FILE" ps

echo ""
echo "Deployment complete. Check logs:"
echo "  docker compose -f $COMPOSE_FILE logs -f"
echo ""
echo "Run migrations manually if needed:"
echo "  docker compose -f $COMPOSE_FILE exec api alembic upgrade head"

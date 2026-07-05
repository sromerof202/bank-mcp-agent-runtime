#!/usr/bin/env bash
# Bring up the full stack (Ollama + model pull + API) and wait for health.
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

echo "Starting stack (this pulls gemma3:4b on first run, ~3GB)..."
docker compose up -d --build

echo "Waiting for API health..."
for i in $(seq 1 60); do
  if curl -sf http://localhost:8000/health >/dev/null; then
    echo "API is up: http://localhost:8000"
    curl -s http://localhost:8000/health
    exit 0
  fi
  sleep 2
done

echo "API did not become healthy in time. Check: docker compose logs api"
exit 1

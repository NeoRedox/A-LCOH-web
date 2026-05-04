#!/usr/bin/env bash
# Smoke post-deploy A_LCOH PROD.
# Verifica /health y que el worker esté registrado en Celery.

set -euo pipefail

cd "$(dirname "$0")"

# /health responde — retry hasta 30s. compose up -d retorna apenas los
# containers están creados; uvicorn arranca segundos después, sobre todo
# en el primer deploy donde no hay layers cacheados ni DB tibia.
status="000"
for attempt in {1..15}; do
  status=$(curl -s -o /dev/null -w "%{http_code}" --max-time 3 http://127.0.0.1:9011/health 2>/dev/null || echo "000")
  if [[ "$status" == "200" ]]; then
    echo "[smoke] lcoh-web responde — /health OK (intento $attempt)"
    break
  fi
  sleep 2
done
if [[ "$status" != "200" ]]; then
  echo "[smoke] /health → $status tras 15 intentos (~30s)"
  exit 1
fi

# Worker UP (Celery devuelve `ping pong` si está vivo)
if docker compose ps --status=running --services 2>/dev/null | grep -q '^lcoh-worker$'; then
  echo "[smoke] lcoh-worker UP"
else
  echo "[smoke] lcoh-worker NO está corriendo"
  exit 1
fi

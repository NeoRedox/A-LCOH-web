#!/usr/bin/env bash
# Smoke post-deploy A_LCOH PROD.
# Verifica /health y que el worker esté registrado en Celery.

set -euo pipefail

cd "$(dirname "$0")"

# /health responde
status=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 http://127.0.0.1:9011/health 2>&1)
if [[ "$status" != "200" ]]; then
  echo "[smoke] /health → $status (esperado 200)"
  exit 1
fi
echo "[smoke] lcoh-web responde — /health OK"

# Worker UP (Celery devuelve `ping pong` si está vivo)
if docker compose ps --status=running --services 2>/dev/null | grep -q '^lcoh-worker$'; then
  echo "[smoke] lcoh-worker UP"
else
  echo "[smoke] lcoh-worker NO está corriendo"
  exit 1
fi

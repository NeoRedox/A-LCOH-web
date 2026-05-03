#!/usr/bin/env bash
# Smoke post-deploy de A_LCOH HML.
# jpfpipectl lo invoca tras `compose up -d`.
# Spec §6.1 #6 — bloqueante; rollback automático si falla.
set -e

# Esperar hasta 60s a que la app responda /health
# (más que pipeline_smoke porque A_LCOH tarda más en bootear: alembic + engine init)
for i in $(seq 1 60); do
  if curl -sf http://localhost:9010/health > /dev/null 2>&1; then
    echo "[smoke] lcoh-web responde — /health OK"
    # Verificar también que worker está vivo (Celery)
    if docker compose ps lcoh-worker --format '{{.Status}}' | grep -q "Up"; then
      echo "[smoke] lcoh-worker UP"
    else
      echo "[smoke] WARN — lcoh-worker no UP"
    fi
    exit 0
  fi
  sleep 1
done

echo "[smoke] FAIL — lcoh-web no respondió en 60s en localhost:9010/health"
echo "Logs del último minuto:"
docker compose logs --since 1m lcoh-web | tail -30
exit 1

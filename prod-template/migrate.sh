#!/usr/bin/env bash
# Override de migrate para A_LCOH PROD — alembic upgrade head dentro de lcoh-web.
#
# IMPORTANTE (2026-05-14): NO usamos `compose run --rm` porque su container
# transient ha mostrado heredar env stale del container web running en algunos
# casos (típicamente cuando POSTGRES_PASSWORD fue rotada en .env sin
# recrear los containers). En su lugar:
#
#   1. `compose up -d --force-recreate` SOLO los app services (lcoh-web,
#      lcoh-worker, lcoh-beat). Quedan con el env vigente leído de .env.
#      `db` y `redis` NO se recrean — sus volúmenes son intocados.
#   2. `compose exec` corre alembic en el container recién recreado,
#      usando su env (= .env actual) y rutéandolo a la red interna del
#      compose project (DNS `db` resuelve al container del mismo project).
#
# Esto elimina el footgun "container env baked al create vs .env actual" sin
# poner en riesgo la DB (que conserva su data dir y password sin cambios).

set -euo pipefail
cd "$(dirname "$0")"

docker compose up -d --force-recreate lcoh-web lcoh-worker lcoh-beat
docker compose exec -T lcoh-web alembic upgrade head

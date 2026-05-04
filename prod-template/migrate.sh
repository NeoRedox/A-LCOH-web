#!/usr/bin/env bash
# Override de migrate para A_LCOH PROD — alembic upgrade head dentro de lcoh-web.
# jpfpipectl promote --to=prod ejecuta este script si existe (sino usa default
# `compose run --rm app alembic upgrade head`, que no aplica a A_LCOH).

set -euo pipefail

cd "$(dirname "$0")"
# `run --rm` levanta deps (db, redis) si no están up — funciona tanto para
# bootstrap inicial como para upgrades posteriores. exec requiere container
# vivo que NO existe en el primer deploy.
docker compose run --rm lcoh-web alembic upgrade head

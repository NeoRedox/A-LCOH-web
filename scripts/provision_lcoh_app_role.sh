#!/usr/bin/env bash
# Provision the lcoh_app role on a target database.
# Requires: $LCOH_APP_DB_PASSWORD set; argument = owner DSN for psql.
set -euo pipefail

if [[ -z "${LCOH_APP_DB_PASSWORD:-}" ]]; then
    echo "ERROR: LCOH_APP_DB_PASSWORD must be set" >&2
    exit 1
fi
DSN="${1:?Usage: provision_lcoh_app_role.sh <owner-dsn>}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

psql "$DSN" \
    -v ON_ERROR_STOP=1 \
    -c "SET myvars.app_password = '${LCOH_APP_DB_PASSWORD}';" \
    -f "${HERE}/provision_lcoh_app_role.sql"

echo "OK: lcoh_app provisioned"

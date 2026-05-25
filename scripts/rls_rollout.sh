#!/usr/bin/env bash
# RLS rollout for one environment. Operator-run. Does NOT restart containers.
#
# Provision the lcoh_app role, apply the RLS migration as owner, and verify
# RLS is on + role is non-bypassing + fail-closed count is zero.
#
# Required env:
#   LCOH_APP_DB_PASSWORD  — the lcoh_app password for THIS environment.
#
# Args:
#   $1 = OWNER psql DSN          e.g. postgresql://lcoh:lcoh@<host>:<port>/lcoh_dev
#   $2 = OWNER alembic DSN       e.g. postgresql+asyncpg://lcoh:lcoh@<host>:<port>/lcoh_dev
#   $3 = lcoh_app psql DSN       e.g. postgresql://lcoh_app:<pw>@<host>:<port>/lcoh_dev
#
# Complexity (cyclomatic): 2 (linear with one early-exit guard)
# Complexity (algorithmic): O(1) — fixed number of sequential psql/alembic calls
#
# Example (dev):
#   LCOH_APP_DB_PASSWORD=lcoh_app \
#     ./scripts/rls_rollout.sh \
#       postgresql://lcoh:lcoh@db-dev:5432/lcoh_dev \
#       postgresql+asyncpg://lcoh:lcoh@db-dev:5432/lcoh_dev \
#       postgresql://lcoh_app:lcoh_app@db-dev:5432/lcoh_dev
set -euo pipefail

: "${LCOH_APP_DB_PASSWORD:?LCOH_APP_DB_PASSWORD must be set}"

OWNER_PSQL="${1:?arg1: owner psql DSN required}"
OWNER_ALEMBIC="${2:?arg2: owner alembic DSN required}"
APP_PSQL="${3:?arg3: lcoh_app psql DSN required}"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ALEMBIC_INI="${HERE}/../alembic.ini"

echo "==> 1/3 provision lcoh_app role"
"${HERE}/provision_lcoh_app_role.sh" "$OWNER_PSQL"

echo "==> 2/3 apply migrations as owner (up to head)"
LCOH_MIGRATION_DATABASE_URL="$OWNER_ALEMBIC" alembic -c "$ALEMBIC_INI" upgrade head

echo "==> 3/3 verify RLS on catalysts + membranes, and lcoh_app attributes"
echo "    --- RLS enabled flag per table ---"
psql "$OWNER_PSQL" -v ON_ERROR_STOP=1 -c \
  "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname IN ('catalysts','membranes');"

echo "    --- lcoh_app role attributes (security gate: abort if superuser or bypassrls) ---"
BAD=$(psql "$OWNER_PSQL" -tAc \
  "SELECT 1 FROM pg_roles WHERE rolname='lcoh_app' AND (rolsuper OR rolbypassrls);")
if [[ -n "$BAD" ]]; then
  echo "FATAL: lcoh_app is superuser or has BYPASSRLS — the RLS backstop would be void. Aborting." >&2
  exit 1
fi
echo "    OK: lcoh_app is non-superuser, non-bypassrls."

echo "    --- fail-closed sanity: private rows visible to lcoh_app with no GUC ---"
psql "$APP_PSQL" -v ON_ERROR_STOP=1 -c \
  "SELECT count(*) FILTER (WHERE NOT is_system) AS private_visible_without_context FROM catalysts;"
echo "    (expect private_visible_without_context = 0)"

echo ""
echo "OK: RLS rollout complete for this environment."
echo "Next: recreate the WEB container (operator step) and run browser smoke tests."

#!/usr/bin/env bash
# Smoke tests for A-LCOH API endpoints.
# Usage: BASE_URL=http://10.27.43.53:6010 EMAIL=user@example.com PASSWORD=secret ./tests/curl_smoke.sh
#
# Requires: curl
# Exit codes: 0 = all passed, 1 = at least one failure
#
# Route map (actual paths after router prefixes):
#   GET  /                    → dashboard (no prefix; auth redirects here after login)
#   POST /auth/login          → login form (303 → /)
#   GET  /catalysts           → catalysts page (prefix=/catalysts, route="")
#   GET  /membranes           → membranes page (prefix=/membranes, route="")
#   GET  /optimization/{id}/status  → optimization status API
#   POST /scenarios/{id}/optimize   → start scenario optimization (requires tier=pro)
#   POST /sessions/{id}/optimize    → start session optimization (requires tier=pro)
#   POST /auth/logout         → logout (303 → /auth/login)

set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:6010}"
EMAIL="${EMAIL:-}"
PASSWORD="${PASSWORD:-}"

PASS=0
FAIL=0

# ─── Helpers ──────────────────────────────────────────────────────────────────

green() { printf '\033[32m✔ %s\033[0m\n' "$*"; }
red()   { printf '\033[31m✘ %s\033[0m\n' "$*"; }

check() {
  local label="$1" expected_status="$2" actual_status="$3" body="$4"
  if [[ "$actual_status" == "$expected_status" ]]; then
    green "$label (HTTP $actual_status)"
    ((PASS++)) || true
  else
    red "$label — expected HTTP $expected_status, got $actual_status"
    printf '   Body: %.400s\n' "$body"
    ((FAIL++)) || true
  fi
}

# GET helper — follows redirects, captures final status + body
get() {
  local url="$1"; shift
  curl -s -o /tmp/lcoh_body -w "%{http_code}" -X GET "$url" "$@"
}

# POST helper — does NOT follow redirects (so caller can inspect 303 directly)
post() {
  local url="$1"; shift
  curl -s -o /tmp/lcoh_body -w "%{http_code}" -X POST "$url" "$@"
}

body() { cat /tmp/lcoh_body; }

# ─── 0. Health / root — unauthenticated redirects to login ───────────────────
# -L follows the 303 → /auth/login; final page is the login form (200)

status=$(get "$BASE_URL/" -L)
check "GET / unauthenticated (→ login page)" "200" "$status" "$(body)"

# ─── 1. Auth — login ──────────────────────────────────────────────────────────

if [[ -z "$EMAIL" || -z "$PASSWORD" ]]; then
  echo "⚠  EMAIL and PASSWORD not set — skipping auth-dependent tests"
  echo
  echo "Results: ${PASS} passed, ${FAIL} failed"
  [[ "$FAIL" -eq 0 ]]
  exit $?
fi

# POST /auth/login returns 303; save cookie; do NOT follow redirect here
status=$(post "$BASE_URL/auth/login" \
  -c /tmp/lcoh_cookies \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "email=${EMAIL}&password=${PASSWORD}")
check "POST /auth/login → 303 redirect" "303" "$status" "$(body)"

# ─── 2. Dashboard (GET / when authenticated) ──────────────────────────────────

status=$(get "$BASE_URL/" -b /tmp/lcoh_cookies)
check "GET / (dashboard, authenticated)" "200" "$status" "$(body)"

# ─── 3. Catalysts page ────────────────────────────────────────────────────────

status=$(get "$BASE_URL/catalysts" -b /tmp/lcoh_cookies)
check "GET /catalysts" "200" "$status" "$(body)"

# ─── 4. Membranes page ────────────────────────────────────────────────────────

status=$(get "$BASE_URL/membranes" -b /tmp/lcoh_cookies)
check "GET /membranes" "200" "$status" "$(body)"

# ─── 5. Optimization status — nonexistent UUID returns 404 ───────────────────

status=$(get "$BASE_URL/optimization/00000000-0000-0000-0000-000000000000/status" -b /tmp/lcoh_cookies)
check "GET /optimization/<nonexistent>/status → 404" "404" "$status" "$(body)"

# ─── 6. Start optimization — nonexistent scenario returns 404 ────────────────

status=$(post "$BASE_URL/scenarios/00000000-0000-0000-0000-000000000000/optimize" \
  -b /tmp/lcoh_cookies \
  -H "Content-Type: application/json" \
  -d '{"objective":"min_lcoh"}')
check "POST /scenarios/<nonexistent>/optimize → 404" "404" "$status" "$(body)"

# ─── 7. Session optimization — nonexistent session returns 422 ───────────────
# 422 because session exists but has <2 completed scenarios (validated before DB lookup)

status=$(post "$BASE_URL/sessions/00000000-0000-0000-0000-000000000000/optimize" \
  -b /tmp/lcoh_cookies \
  -H "Content-Type: application/json" \
  -d '{"objective":"min_lcoh"}')
check "POST /sessions/<nonexistent>/optimize → 422" "422" "$status" "$(body)"

# ─── 8. Logout — POST returns 303 ────────────────────────────────────────────

status=$(post "$BASE_URL/auth/logout" -b /tmp/lcoh_cookies)
check "POST /auth/logout → 303 redirect" "303" "$status" "$(body)"

# ─── Summary ──────────────────────────────────────────────────────────────────

echo
echo "────────────────────────────────"
echo "Results: ${PASS} passed, ${FAIL} failed"
echo "────────────────────────────────"

[[ "$FAIL" -eq 0 ]]

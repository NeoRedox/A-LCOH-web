# Optimization smoke tests

Run these curls after any deploy touching optimization. Replace TOKEN and IDs.

## Prerequisites

Export these environment variables before running:

    export TOKEN="<session-cookie-value>"
    export SESSION="<session-uuid>"
    export SESSION_NAME="<session-name>"
    export S1="<scenario1-uuid>"
    export S2="<scenario2-uuid>"

## Golden path — session optimize

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION/optimize \
      -H "Cookie: session=$TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"scenario_ids":["'$S1'","'$S2'"],"objective":"min_lcoh","pressure_range_bar":[10,70],"mesh_points":7}'

Expected: 202 with `{ "session_run_id": "..." }`.

## Preflight catches missing CSV

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION_CSV_MISSING/optimize \
      -H "Cookie: session=$TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"scenario_ids":["'$S1'"],"objective":"min_lcoh"}'

Expected: 422 or 200 with `data-error-code="MISSING_CSV_PROFILE"` in body (HTMX partial).

## Lock enforcement (second run while first is active)

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION/optimize \
      -H "Cookie: session=$TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"scenario_ids":["'$S1'","'$S2'"],"objective":"min_lcoh"}'

Expected while a run is active: 200 with `USER_LOCK_ACTIVE` in body.

## Tier cap enforcement (PRO user: max 3 scenarios)

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION/optimize \
      -H "Cookie: session=$TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"scenario_ids":["'$S1'","'$S2'","'$S3'","'$S4'"],"objective":"min_lcoh"}'

Expected for PRO user: 200 with `TIER_CAP_EXCEEDED`.

## Cancel active run

    curl -X POST http://10.27.43.53:6010/optimization/cancel-active \
      -H "Cookie: session=$TOKEN"

Expected: 200. Session run transitions to `cancelled`.

## Progress partial

    curl http://10.27.43.53:6010/session-optimization/$SESSION_RUN_ID/progress-partial \
      -H "Cookie: session=$TOKEN"

Expected: 200 with HTML fragment containing progress info.

## Active banner

    curl http://10.27.43.53:6010/optimization/active-banner \
      -H "Cookie: session=$TOKEN"

Expected: 200 with either empty `<div>` (no run) or banner HTML.

## Delete session (confirm-by-name required)

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION/delete \
      -H "Cookie: session=$TOKEN" \
      -d "confirm_name=$SESSION_NAME"

Expected: 303 redirect to `/dashboard?deleted=session`.

## Delete session — wrong name (should fail)

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION/delete \
      -H "Cookie: session=$TOKEN" \
      -d "confirm_name=wrong+name"

Expected: 303 redirect to `/sessions/$SESSION?delete_error=name_mismatch`.

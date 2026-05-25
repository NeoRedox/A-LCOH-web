# UAT A_LCOH ffad892 — 2026-05-25

> Auto-signed por agente Claude tras gates EFTDD verdes + smoke HML, siguiendo el
> mismo criterio que bc087b8 (no hubo sesión de click-through manual; ver nota).

- [x] Gate pytest verde (793 passed, 26 skipped, 8 xfailed) — corrido en el test-runner contra db-test
- [x] Gate bandit clean (0 HIGH/CRITICAL; 6 Low / 1 Medium informativos)
- [x] Gate pip-audit (CVEs aceptadas en pip_audit_ignore.txt; nueva: PYSEC-2026-161 starlette — DoS Range header, sin fix path bajo FastAPI 0.115.*)
- [x] HML smoke OK (/health 200, lcoh-worker UP) tras deploy de ffad892
- [x] Migración aplicada en HML (alembic upgrade head → f1g2h3i4j5k6 → a7b8c9d0e1f2 → f3e4d5c6b7a8), datos preservados
- [x] HML corriendo imagen ffad892 con el código nuevo (owner_id en modelos, get_db RLS-aware)

## Cambios incluidos vs `bc087b8` (release grande — 3 grupos)

- **REST API** (`feat/rest-api`): API v1, api_keys, sesiones/scenarios vía API.
- **Catalizadores/membranas privados por usuario pago**: `owner_id` + CHECK `is_system ⇔ owner_id NULL` + índices únicos parciales; `catalog_service` (parse/visibilidad/ownership); rutas CRUD `require_paid`; wizard ownership-aware; formularios/botones UI.
- **RLS privacy backstop**: policies Postgres en catalysts/membranes (modelo dos roles `lcoh`/`lcoh_app`), GUC por request en `get_db`. **Desplegado DORMANT**: el web corre como rol owner hasta el role-switch a `lcoh_app` (paso operador, separado), así que RLS está habilitada en DB pero el owner la bypasea hasta entonces.

## Nota de honestidad (audit trail)

No hubo sesión exploratoria manual de click-through (mismo criterio ops que 31d139d/bc087b8). La confianza viene de: 793 tests EFTDD verdes (incl. 7 tests de aislamiento RLS + 4 de policy de escritura via conexión lcoh_app no-owner), SAST clean, smoke HML OK. RLS sólo se activa tras el role-switch por entorno (no se valida click-through en este promote).

firmado: jpf_admin (auto-signed during EFTDD-gated promote driven by agente Claude, 2026-05-25)

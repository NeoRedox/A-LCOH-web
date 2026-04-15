# Optimization Guardrails — Rearquitectura con State Machine

**Fecha**: 2026-04-15
**Rama**: `feat/optimization-guardrails`
**Autor**: Pablo Fuenzalida + Claude (brainstorming session)
**Estado**: Design approved — ready for implementation plan

---

## Problema

El optimizador de escenarios de la app A-LCOH presenta cuatro síntomas operativos graves:

1. **Falla silenciosa de 10 minutos**: tasks Celery pre-mesh crashean sin traceback visible; el watchdog global detecta el zombie 10 minutos después marcándolo `failed` sin mensaje útil al usuario. Caso documentado: session `e25ffbdc-e815-4b4a-a1f3-25f58676a81c` acumuló 6 intentos fallidos en horas recientes, 15 sub-runs con `total_cases=0`.
2. **Validación tardía**: el endpoint `POST /sessions/{id}/optimize` acepta 202 y delega la validación al task, incluyendo casos predecibles como "scenario con `profile_kind=customized` sin CSV subido" que revienta en cada caso individual con `ValueError: Step 1: Customized profile requires a CSV file upload.`.
3. **Ausencia de límites explícitos por scenario**: existen caps de casos (1000/scenario, 3000/session) pero no de scenarios por optimización de sesión. El sistema de tiers (`Tier.max_scenarios` en `app/models/tier.py:30`) está presente pero no consumido en el path del optimizador.
4. **Feedback de progreso pobre**: polling cada 3s que solo muestra contadores globales; el usuario no sabe qué scenario está corriendo, qué etapa del pipeline está en cada uno, ni por qué falla cuando falla. No existe lock-out visual del botón "Optimizar" ni banner global del run activo.

Adicionalmente, **no existen endpoints DELETE** para sesiones ni scenarios — el usuario acumula basura sin forma de limpiar.

## Objetivos

1. **Errores visibles en ≤ 3 segundos** desde el click del usuario, con código estable y mensaje localizable.
2. **Feedback de progreso por scenario** con etapa del pipeline y ETA calibrada.
3. **Cap configurable por tier** de scenarios por session-optimization-run, integrado al sistema de tiers existente.
4. **Enforcement visual de "1 optimización activa por usuario"**: botón deshabilitado, banner global persistente, endpoint 409 como tercera línea de defensa.
5. **Eficiencia**: reducir defaults de mesh + verificar cache de stages compartidos con gate de hit-rate ≥ 0.90.
6. **Delete seguro** (soft) de sesiones y scenarios con protección contra optimización activa.

## No-goals

- Mesh adaptativa coarse-to-fine (iteración futura).
- Hard-delete físico automático (iteración futura).
- Cuota total de scenarios por usuario.
- WebSockets/SSE para progreso sub-segundo.
- Retry automático de runs failed.
- Feature flags o A/B testing: scope single-tenant, cada fase es un merge reversible.

## Decisiones de diseño

| # | Decisión | Opción elegida |
|---|---|---|
| 1 | Granularidad del progreso | Por scenario (nombre + etapa + % + ETA) |
| 2 | Scope del cap de scenarios | Por tier (reinterpreta `Tier.max_scenarios`) |
| 3 | Reporte de fallas | Validación síncrona en endpoint + try/except global en task |
| 4 | Eficiencia de ejecución | Bajar defaults de mesh + verificar/instrumentar cache |
| 5 | Enforcement de "1 a la vez" | Botón disabled + banner global |
| 6 | Arquitectura | Máquina de estados explícita (`StateMachine`) |
| 7 | Deletion | Soft-delete + confirmación por tipeo + protección contra opt activa |

---

## Sección 1 — Máquina de estados

### OptimizationRun (Módulo 1)

```
          ┌───────────────────────────────────────────────┐
          │                                               ▼
  [created] → [validating] → [meshing] → [executing] → [selecting] → [promoting] → [completed]
                    │             │            │            │             │
                    ▼             ▼            ▼            ▼             ▼
                 [failed]      [failed]   [partial]    [failed]      [failed]
                                              │
                                              ▼
                                         [cancelled]  ← desde cualquier estado via endpoint
```

**Estados terminales**: `completed`, `failed`, `partial`, `cancelled`.
**Estados transitorios**: `created`, `validating`, `meshing`, `executing`, `selecting`, `promoting`.

| Estado | Trabajo | Duración esperada |
|---|---|---|
| `validating` | Preflight: scenario existe, step1 válido, CSV si `customized`, tier cap, user lock | < 200 ms |
| `meshing` | `expand_full_mesh`, cap de casos, insertar `OptimizationCase` rows | < 2 s |
| `executing` | Celery chord de N casos | segundos-minutos |
| `selecting` | `select_best_case()` | < 100 ms |
| `promoting` | `promote_case_to_scenario()` | < 500 ms |

### SessionOptimizationRun (Módulo 2)

```
[created] → [validating] → [dispatching] → [orchestrating] → [finalizing] → [completed]
                 │              │                │                │
                 ▼              ▼                ▼                ▼
              [failed]       [failed]       [partial]         [failed]
```

`orchestrating` = ≥ 1 child `OptimizationRun` vivo. Transición a `finalizing` cuando todos los children son terminales.

### Contrato

- **Fuente única de verdad**: `OptimizationRun.status` (enum).
- **Transiciones atómicas**: una transacción DB, persiste `status`, `state_entered_at`, y si falla `error_code` + `error_details`.
- **Sin transiciones implícitas**: todo cambio pasa por `StateMachine.transition(run_id, from_state, to_state)`. Linter custom o trigger DB detecta bypasses.
- **Cancelación**: cualquier estado transitorio → `cancelled`, atómico.
- **Sin retry automático**: watchdog solo marca `STATE_TIMEOUT` cuando un estado excede su timeout.

### Archivos

- Nuevo: `app/services/optimization_state_machine.py` (~200 líneas).
- Nuevo: `app/models/enums.py` → `OptimizationState`, `OptimizationErrorCode`.
- Migración Alembic: columnas nuevas en `optimization_runs` y `session_optimization_runs`.
- Tocado: `app/tasks/*` — reescritos como secuencia explícita de `sm.transition()` con try/except por bloque.

---

## Sección 2 — Modelo de persistencia

### Columnas nuevas en `optimization_runs` y `session_optimization_runs`

| Columna | Tipo | Nullable | Propósito |
|---|---|---|---|
| `state_entered_at` | `TIMESTAMP WITH TZ` | no | Instante de entrada al estado. Watchdog por-estado. |
| `error_code` | `VARCHAR(48)` | sí | Enum estable consumible por UI y tests. |
| `error_details` | `JSONB` | sí | Contexto (scenario_id, step, stage, exc_type, extras). |
| `cache_stats` | `JSONB` | sí | Solo en `optimization_runs`. `{hits, misses, hit_rate}`. |

### Enum `OptimizationErrorCode`

| Código | Cuándo |
|---|---|
| `TIER_CAP_EXCEEDED` | Scenarios solicitados > `tier.max_scenarios` |
| `CASES_CAP_EXCEEDED` | Mesh > hard cap |
| `USER_LOCK_ACTIVE` | Usuario ya tiene otra optimización activa |
| `SCENARIO_NOT_READY` | Scenario no completó los 7 steps |
| `MISSING_CSV_PROFILE` | `profile_kind=customized` sin upload |
| `INVALID_STEP_CONFIG` | Otra validación de step1 falla |
| `MESH_GENERATION_FAILED` | Excepción en `expand_full_mesh` |
| `EXECUTION_ALL_FAILED` | Todos los casos fallaron |
| `PROMOTION_FAILED` | Falla clonando scenario ganador |
| `STATE_TIMEOUT` | Watchdog: timeout del estado |
| `INTERNAL_ERROR` | Catch-all |
| `ACTIVE_OPTIMIZATION_BLOCKS_DELETE` | Delete rechazado (opt activa) |
| `SCENARIO_DELETED` | Scenario soft-deleted durante ejecución |

Mensajes amigables en template `app/services/optimization_error_messages.py`.

### Índices

- `idx_opt_runs_user_active` parcial: `WHERE status IN ('validating','meshing','executing','selecting','promoting')`.
- `idx_opt_runs_state_entered` sobre `(status, state_entered_at)`.

### Timeouts por estado

| Estado | Default | Env var |
|---|---|---|
| `validating` | 30 s | `LCOH_OPT_TIMEOUT_VALIDATING` |
| `meshing` | 60 s | `LCOH_OPT_TIMEOUT_MESHING` |
| `executing` | 15 min | `LCOH_OPT_TIMEOUT_EXECUTING` |
| `selecting` | 30 s | `LCOH_OPT_TIMEOUT_SELECTING` |
| `promoting` | 60 s | `LCOH_OPT_TIMEOUT_PROMOTING` |

### Backwards compatibility

Mapeo de status legacy en migración:
- `pending` → `created`
- `running` → `executing`
- `finalizing` → `selecting`
- Terminales sin cambio (`completed`, `failed`, `partial`, `cancelled`).

`state_entered_at = updated_at` para filas existentes.

---

## Sección 3 — Preflight validator

### Ubicación

`app/services/optimization_preflight.py` — función pública única:

```python
async def run_preflight(
    session_id: UUID,
    user: User,
    scenario_ids: list[UUID],
    config: OptimizationConfig,
    db: AsyncSession,
) -> PreflightReport
```

Retorna `PreflightReport(is_valid, error_code, error_details, estimated_cases, estimated_seconds)`.

### Chequeos (fail-fast, cortocircuito en el primer error)

| # | Chequeo | Error code |
|---|---|---|
| 1 | No hay otra opt activa del user | `USER_LOCK_ACTIVE` |
| 2 | `len(scenario_ids) ≤ tier.max_scenarios` | `TIER_CAP_EXCEEDED` |
| 3 | Cada scenario pertenece al user y a la sesión | `SCENARIO_NOT_READY` |
| 4 | Cada scenario tiene 7 steps `completed` | `SCENARIO_NOT_READY` |
| 5 | Si `step1.profile_kind=='customized'` → existe artifact CSV | `MISSING_CSV_PROFILE` |
| 6 | `OptimizationConfig` parsea y valida dominio | `INVALID_STEP_CONFIG` |
| 7 | Estimated cases ≤ `max_cases_per_session` | `CASES_CAP_EXCEEDED` |

### Invocación

- **Endpoint `/sessions/{id}/optimize`**: preflight antes de insertar `OptimizationRun`. Si falla: HTMX fragment (200 con alert) o `RedirectResponse(..., status_code=303)` con `?opt_error=CODE` — sigue la regla browser-facing del CLAUDE.md.
- **Endpoint `/optimization/estimate`**: agrega `run_preflight(dry_run=True)` para que el modal muestre los mismos errores antes del submit. Botón "Optimizar" en el modal queda disabled si preflight inválido.
- **Celery task (state `validating`)**: re-chequea preflight. Si falla, SM → `failed` con mismo `error_code`. Defensa en profundidad.

### Archivos

- Nuevo: `app/services/optimization_preflight.py` (~180 líneas).
- Nuevo: `app/templates/components/optimization_error.html`.
- Nuevo: `app/services/optimization_error_messages.py`.
- Tocado: `app/routers/optimization.py` (ambos POST `/optimize`).
- Tocado: `app/routers/estimate.py`.

---

## Sección 3.5 — Deletion (sesiones y scenarios)

### Endpoints nuevos

| Método | Ruta | Propósito |
|---|---|---|
| `POST /sessions/{session_id}/delete` | Soft-delete sesión + cascada |
| `POST /scenarios/{scenario_id}/delete` | Soft-delete scenario + cascada |
| `GET /sessions/{session_id}/delete-confirm` | Modal HTMX de confirmación |
| `GET /scenarios/{scenario_id}/delete-confirm` | Modal HTMX de confirmación |

Usamos `POST` (no `DELETE`) por compat con forms HTML.

### Protección

- Sesión con cualquier run no-terminal → `ACTIVE_OPTIMIZATION_BLOCKS_DELETE`.
- Scenario con runs hijos no-terminales → idem.
- Confirmación por tipeo del nombre del recurso (patrón GitHub) para evitar clicks accidentales.

### Soft-delete

- Nueva columna `deleted_at: TIMESTAMP WITH TZ NULL` en `sessions` y `scenarios`.
- Queries de lectura filtran `WHERE deleted_at IS NULL`.
- **Cascada lógica, no física**: `soft_delete_session(session_id)` marca `deleted_at=now()` en la sesión **y propaga** el mismo timestamp a sus scenarios hijos, artifacts, optimization_runs, optimization_cases (UPDATE masivo transaccional). No tocamos FK `ON DELETE CASCADE`.
- Hard-delete físico vía admin-only task (out of scope ahora).

### Interacción con SM

Celery task verifica `scenario.deleted_at IS NULL` en cada transición. Si se soft-deletó durante la corrida: SM → `cancelled` con `error_code=SCENARIO_DELETED`.

### UI

- Dashboard: icono "🗑" discreto por fila.
- Página de sesión: botón "Eliminar sesión" al pie.
- Wizard stepper: botón "Eliminar scenario" (disabled si es el único de la sesión).

### Archivos

- Migración Alembic: `deleted_at` en `sessions`, `scenarios`.
- Nuevo: `app/services/deletion_service.py` (~120 líneas).
- Nuevo: `app/routers/deletion.py`.
- Tocado: `app/services/scenario_service.py`, `session_service.py` — filtran `deleted_at`.

---

## Sección 4 — Tier-based cap de scenarios

### Semántica

`Tier.max_scenarios` se reinterpreta como **"máximo de scenarios por session-optimization-run"** (no cuota total). Documentado con `comment=` en la migración.

### Defaults seed (configurable)

Seed values applied only to tiers whose `max_scenarios` is currently NULL at migration time. Fully editable afterwards via admin UI (`/admin/tiers`) or direct DB UPDATE — not recompiled into code.

| Tier slug | `max_scenarios` (initial) |
|---|---|
| `free` | 1 |
| `pro` | 3 |
| `plus` | 8 |
| `ultra` | NULL (unlimited) |

### Enforcement

- Preflight check #2 → `TIER_CAP_EXCEEDED`.
- Estimate endpoint muestra cap inline en el modal.
- Checkboxes de scenarios en modal: deshabilita al alcanzar `max_scenarios` con tooltip de CTA upgrade.
- `error_details = {"tier_slug": "pro", "max_allowed": 3, "requested": 5, "upgrade_url": "/account"}`.

### Archivos

- Tocado: `app/services/optimization_preflight.py`.
- Tocado: `app/templates/components/optimization_config_modal.html`.
- Tocado: `app/templates/dashboard.html`.
- Migración Alembic: seed de `max_scenarios` por tier.

---

## Sección 5 — Feedback granular por scenario

### DTOs (pydantic)

```python
class ScenarioOptimizationProgress:
    scenario_id: UUID
    scenario_name: str
    run_id: UUID | None
    state: OptimizationState
    state_label: str
    total_cases: int
    completed_cases: int
    failed_cases: int
    pct: float
    eta_seconds: int | None
    error_code: OptimizationErrorCode | None
    error_message: str | None
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int | None

class SessionOptimizationProgress:
    session_run_id: UUID
    state: OptimizationState
    state_label: str
    scenarios: list[ScenarioOptimizationProgress]
    aggregate_pct: float
    total_cases: int
    completed_cases: int
    failed_cases: int
    eta_seconds: int | None
    started_at: datetime | None
    elapsed_seconds: int
    error_code: OptimizationErrorCode | None
```

### Projector

Nuevo: `app/services/optimization_progress_projector.py`.

```python
async def project_session_progress(session_run_id: UUID, db: AsyncSession) -> SessionOptimizationProgress
```

Proyecta desde DB al DTO. Templates solo renderizan strings preformateados — no llaman servicios (Clean Architecture).

### State labels

All user-facing strings are in **English** (app-wide convention). Centralized in `app/services/optimization_state_labels.py`. The projector composes dynamic labels (e.g. `"Running cases (142/308, 46%)"`) — templates do not.

```python
STATE_LABELS = {
    OptimizationState.validating:  "Validating configuration",
    OptimizationState.meshing:     "Generating case mesh",
    OptimizationState.executing:   "Running cases",  # projector suffixes " (N/M, X%)"
    OptimizationState.selecting:   "Selecting best case",
    OptimizationState.promoting:   "Promoting to child scenario",
    OptimizationState.completed:   "Completed",
    OptimizationState.failed:      "Failed",
    OptimizationState.partial:     "Completed with errors",
    OptimizationState.cancelled:   "Cancelled",
}
```

### Templates

- `app/templates/components/optimization_progress_session.html` (contenedor).
- `app/templates/components/_scenario_progress_row.html` (partial reutilizable).
- `app/templates/components/active_optimization_banner.html` (banner global).

### ETA

`eta_seconds = (total_cases - completed_cases) × avg_case_seconds / active_workers`

- `avg_case_seconds`: calibrada por Celery beat task existente.
- `active_workers`: config (`CELERY_WORKER_CONCURRENCY`, default 8).
- Se muestra solo con `state=executing` y `completed_cases ≥ 5`.

### Polling

- Progress fragment: `hx-trigger="every 3s"`.
- Banner global: `hx-trigger="load, every 5s"`, inyectado en `base.html`.
- En estado terminal: fragment incluye `hx-trigger="load"` que dispara redirect final.

### Archivos

- Nuevo: `app/services/optimization_progress_projector.py` (~140 líneas).
- Nuevo: `app/services/optimization_state_labels.py` (~60 líneas).
- Nuevo: 3 templates (arriba).
- Nuevo endpoint: `GET /optimization/active-banner`.
- Tocado: `app/templates/layouts/base.html`.
- Tocado: progress-partial routes existentes.

---

## Sección 6 — Eficiencia

### A — Defaults de mesh

| Parámetro | Hoy | Nuevo | Env var |
|---|---|---|---|
| `mesh_pressure_points` | 7 | 5 | `LCOH_MESH_PRESSURE_DEFAULT` |
| `mesh_geometry_points` | 11 | 7 | `LCOH_MESH_GEOMETRY_DEFAULT` |
| `mesh_membrane_candidates` | 4 | 4 | `LCOH_MESH_MEMBRANE_DEFAULT` |

Cardinalidad por scenario: 140 (vs 308). 3 scenarios → 420 casos.

### B — Verificación de cache

El `engine_cache_service` ya existe (commit `ef2dec2`) pero sin métricas.

- **B1** — `app/services/engine_cache_metrics.py`: contadores Redis por `run_id` (`hits`, `misses`), persistidos en `OptimizationRun.cache_stats` al transicionar `executing → selecting`.
- **B2** — `tests/test_engine_cache_hits.py`: gate `cache_stats.hit_rate >= 0.90` en un run de 140 casos.
- **B3** — Sub-sección del endpoint `GET /health/optimization` con stats agregadas de últimos N runs.

### C — Observabilidad

Log estructurado único en `StateMachine.transition()`:

```
[opt] run=abc123 state: executing → selecting (took 87.3s, completed=138, failed=2, cache_hit_rate=0.91)
```

### D — Fast-path en estados baratos

Combinar tasks Celery adyacentes:

- `validating + meshing` → un solo task.
- `executing` → chord normal.
- `selecting + promoting` → un solo task.

De 5 tasks a 3 → ahorra ~200-500 ms/run sin perder granularidad (SM reporta 5 estados).

### Archivos

- Tocado: `app/config.py`.
- Nuevo: `app/services/engine_cache_metrics.py` (~80 líneas).
- Nuevo: `tests/test_engine_cache_hits.py` (~120 líneas).
- Tocado: `app/routers/health.py`.
- Tocado: `app/tasks/run_optimization.py` (combina tasks).
- Migración Alembic: `cache_stats JSONB NULL`.

---

## Sección 7 — Migración, rollout, testing

### Migración DB (orden)

**M1** — additive:
- Columnas nuevas en `optimization_runs`, `session_optimization_runs`, `sessions`, `scenarios`.
- Backfill `state_entered_at = updated_at`.
- Map de status legacy.
- Seed de `Tier.max_scenarios`.
- Reversible con `downgrade()` probado localmente.

**M2** — índices:
- Nuevos índices (parciales, multicol).
- Drop de `ix_*_runs_active` obsoletos.
- `CREATE INDEX CONCURRENTLY` donde aplique.

Cero downtime: todo es `ADD COLUMN NULL` + `UPDATE` incremental.

### Rollout (4 fases, PRs separados)

1. **Infra + preflight**: state machine implementada pero no usada; preflight usado en endpoint sin cambiar UI actual.
2. **SM activa en task path**: tasks reescritos con SM; UI sigue legacy; logs estructurados + cache metrics.
3. **UI nueva**: progress template + banner global + deletion UI + tier cap en modal.
4. **Cleanup**: remover validaciones dispersas, watchdog 10-min global, templates legacy.

Sin feature flag. Cada fase es un PR reversible.

### Testing

**Unitarios**:
- `test_optimization_state_machine.py`
- `test_optimization_preflight.py`
- `test_optimization_progress_projector.py`
- `test_deletion_service.py`
- `test_engine_cache_hits.py`
- `test_tier_cap_enforcement.py`

**Integración**:
- `test_optimization_e2e.py`: golden path + CSV faltante + tier cap excedido.

**Smoke curl** en `docs/smoke/optimization.md`: 4-5 curls por deploy. Precondición: existen antes de cada feature (feedback_tdd_first).

**Cobertura objetivo**: ≥ 85% en código nuevo. Objetivo, no gate CI.

### Criterios de éxito

1. Falla visible en ≤ 3 s con `error_code` correcto.
2. Progreso por scenario (nombre + etapa + % + ETA) en vivo.
3. Cap por tier enforced en UI y backend.
4. Lock visible: botón disabled + banner global.
5. Cache hit rate ≥ 0.90 en runs de 140+ casos.
6. Deletion protegida + soft-delete inmediato + cascada.
7. Cero fallas silenciosas de 10 min.

### Riesgos

| Riesgo | Mitigación |
|---|---|
| Migración rompe runs en vuelo | Correr con `active_count == 0` |
| SM introduce bugs en paths estables | Tests verdes requeridos en Fase 2; watchdog como red |
| Soft-delete filter olvidado en query | Grep exhaustivo + tests "listar no muestra deleted" |
| Cache hit rate real < 0.90 | Test failure = nueva issue antes de ship |
| Tier defaults bloquean users actuales | `max_scenarios=NULL` por migración; seed para tiers frescos |

# Spec: Módulos de Optimización — A-LCOH

**Fecha:** 2026-04-13
**Estado:** Aprobado — pendiente de plan de implementación
**Autor:** JPF Admin + Claude

---

## 1. Contexto y Motivación

La aplicación web A-LCOH ejecuta hoy un único escenario por vez (steps 1-5 del wizard). El código de referencia (`simulation_driver.py`) implementa un modo de optimización que evalúa ~220 combinaciones de (membrana × presión catódica × geometría de planta) para encontrar el diseño de planta que minimiza el LCOH o maximiza el NAV.

Este spec define dos módulos que llevan esa capacidad a la app web con una arquitectura apropiada para producción: asíncrona, resiliente a fallos parciales, con feedback en tiempo real, y generando escenarios reutilizables como resultado.

**Fuente de verdad del dominio:** `docs/reference_code/A-LCOH-software/Core/simulation_driver.py`, `electrode_area_optimization_mesh_loop.py`, `geometry_baseline.py`. La física no cambia — solo la arquitectura de ejecución.

---

## 2. Alcance

### 2.1 Módulo 1 — Optimización de Planta

Dado un escenario con steps 1-5 completados, ejecuta un grid search exhaustivo sobre el espacio de optimización y promueve el caso óptimo a un nuevo `Scenario` real en la sesión.

**Variables de optimización:**

| Variable | Tipo | Espacio por defecto |
|---|---|---|
| Membrana | Categórica | {Nafion 212, Gore 80, Nafion 115, Nafion 117} |
| Presión catódica | Discreta | [1, 15, 30, 45, 60, 75, 90] bar, filtrado por `plant_pressure_target` |
| Geometría (n_stacks, n_trains) | Discreta | 11 puntos en densidad de potencia [2.0, 10.2] W/cm² |

**Espacio total:** 4 × 7 × 11 = ~220 casos (configurable).

**Función objetivo:** `min(LCOH)` o `max(NAV)`, elegible por el usuario.

**Resultado:** El escenario padre más 1 nuevo `Scenario` (el óptimo) = X+1 escenarios en la sesión.

### 2.2 Módulo 2 — Optimización de Sesión

Dado una sesión con ≥2 escenarios completados (Step 5), ejecuta el Módulo 1 sobre cada escenario de la sesión y promueve el ganador global como nuevo `Scenario`.

**Resultado:** X escenarios originales + 1 escenario óptimo global = X+1 escenarios.

### 2.3 Lo que NO cambia

- La física: `echem.py`, `BOP_*.py`, objetos de dominio — sin modificaciones.
- El pipeline stages 1-5: se reutiliza exactamente como está.
- El wizard: el usuario no ve más pasos en el flujo normal.
- La estructura de `Scenario` y `ScenarioStep`: se extiende, no se reemplaza.

---

## 3. Pre-condición: Fixes Bloqueantes

Estos bugs deben corregirse **antes** de implementar cualquier lógica de optimización. Sin ellos la malla produce resultados inválidos o bloquea workers.

| ID | Archivo | Problema | Impacto |
|---|---|---|---|
| BUG-04 | `app/engine/stages/stage5_lcoh_scenario.py:84` | Safety break en 10,000h trunca todos los casos al mismo punto | **Bloqueante** — anula comparación por durabilidad de membrana |
| BUG-03 | `app/engine/stages/stage3_plant_design.py:80-84` | BOL H₂ calculado con costo de electricidad en vez de producción | **Bloqueante** — distorsión no uniforme entre casos |
| LAT-01 | `app/engine/stages/stage5_lcoh_scenario.py` | Loop `while True` sin cota máxima | **Bloqueante** — un caso con loop infinito bloquea el worker Celery |
| BUG-01 | `modules/objects/Catalyst.py` | Argumentos 3-6 de `Loading_loss_func` rotados | Correctitud — LCOH absoluto incorrecto |
| BUG-02 | `modules/echem.py:155` | `NameError: initial_loading` en rama "Amplifier" | Correctitud — crash si malla incluye catalizador Amplifier |
| RIESGO-01 | executor / optimization task | Falta `deepcopy` de `plant_obj` antes de Stage 5 | Correctitud — degradación de un caso contamina el siguiente |

**Corrección de BUG-04:** Reemplazar `if operation_time > 10000: break` por:
```python
max_simulation_hours = inputs.get("electrolyzer_lifetime_years", 25) * 8760
if operation_time > max_simulation_hours:
    break
```

---

## 4. Modelo de Datos

### 4.1 Entidades Nuevas

```
OptimizationRun
├── id: UUID (PK)
├── scenario_id: FK → Scenario (escenario padre)
├── session_run_id: FK → SessionOptimizationRun (nullable — solo Módulo 2)
├── status: enum {pending, running, partial, completed, failed}
├── objective: enum {min_lcoh, max_nav}
├── config: JSONB
│   {membrane_candidates: [...], pressure_range_bar: [...],
│    power_density_min: 2.0, power_density_max: 10.2,
│    mesh_points: 11, modular_stack_unit: 25}
├── total_cases: int
├── completed_cases: int (actualizado atómicamente por workers)
├── failed_cases: int (actualizado atómicamente por workers)
├── best_case_id: FK → OptimizationCase (nullable hasta completar)
├── promoted_scenario_id: FK → Scenario (nullable — se llena al promover)
├── started_at: timestamp
└── completed_at: timestamp

OptimizationCase
├── id: UUID (PK)
├── run_id: FK → OptimizationRun
├── membrane_name: str
├── cathode_pressure_bar: float
├── n_stacks_per_train: int
├── n_trains: int
├── status: enum {pending, running, completed, failed}
├── lcoh_usd_per_kg: float (nullable)
├── nav_musd: float (nullable)
├── result_summary: JSONB  — KPIs completos del caso (sin log horario)
├── error_message: text (nullable)
└── celery_task_id: str (nullable)

SessionOptimizationRun
├── id: UUID (PK)
├── session_id: FK → Session
├── status: enum {pending, running, completed, failed}
├── objective: enum {min_lcoh, max_nav}
├── config: JSONB (misma estructura que OptimizationRun.config)
├── best_promoted_scenario_id: FK → Scenario (nullable)
├── started_at: timestamp
└── completed_at: timestamp
```

### 4.2 Relaciones

```
Session
└── scenarios: [Scenario]
    └── optimization_runs: [OptimizationRun]
        └── cases: [OptimizationCase]
            └── (ganador) → promovido a Scenario en la misma Session

Session
└── session_optimization_runs: [SessionOptimizationRun]
    └── runs: [OptimizationRun]  (uno por Scenario de la sesión)
```

La FK `parent_scenario_id` ya existe en `Scenario` — el escenario promovido queda vinculado a su padre para trazabilidad.

### 4.3 result_summary JSONB (estructura mínima por caso)

```json
{
  "stage_2": { "membrane_conductivity": ..., "OCV": ... },
  "stage_3": { "BOL_yearly_hydrogen_production": ..., "accumulated_data": {...} },
  "stage_4": { "total_capex_usd": ..., "stack_cost_usd": ... },
  "stage_5": {
    "LCOH_usd_per_kg": ...,
    "NAV_musd": ...,
    "EOL_hours": ...,
    "n_replacements": ...
  }
}
```

**No se guarda el log horario** (`operation_simulation_log`). Solo KPIs finales. El log completo (100 MB/caso) solo existe en RAM durante la ejecución del worker y se libera al terminar.

---

## 5. Ciclo de Vida Completo

### 5.1 Módulo 1

```
POST /scenarios/{id}/optimize
  ├── Validar: usuario premium, scenario.current_step >= 5
  ├── Crear OptimizationRun (status=pending)
  ├── Generar malla: expand(membranes × pressures × geometries)
  │   └── electrode_area_optimization_mesh_loop_func(baseline_geometry, max_kW)
  ├── Crear N OptimizationCase (status=pending) en bulk insert
  ├── Encolar N Celery tasks: run_optimization_case.delay(case_id)
  ├── run.status = running
  └── Retornar {run_id, total_cases}

Celery: run_optimization_case(case_id)
  ├── Leer case + scenario inputs de BD
  ├── Re-ejecutar Stage 1 (~100ms, idéntico al padre)
  ├── Re-ejecutar Stage 2 (membrane_name, cathode_pressure_bar del case)
  ├── Re-ejecutar Stage 3 (n_stacks_per_train, n_trains del case)
  ├── deepcopy(plant_operation_obj)  ← obligatorio
  ├── Ejecutar Stage 4 + Stage 5
  ├── Guardar KPIs en case.result_summary
  ├── case.status = completed; case.lcoh = ...; case.nav = ...
  ├── UPDATE optimization_runs SET completed_cases = completed_cases + 1
  │   WHERE id = run_id  ← atómico
  ├── Si completed_cases + failed_cases == total_cases:
  │   └── finalize_optimization_run.delay(run_id)
  └── [except Exception]
      ├── case.status = failed; case.error_message = str(e)
      └── UPDATE optimization_runs SET failed_cases = failed_cases + 1

Celery: finalize_optimization_run(run_id)
  ├── Query best: SELECT * FROM optimization_cases
  │   WHERE run_id=X AND status='completed'
  │   ORDER BY lcoh_usd_per_kg ASC LIMIT 1  (o NAV DESC)
  ├── run.best_case_id = best_case.id
  ├── Si run.session_run_id IS NULL:  ← Módulo 1 standalone
  │   ├── promote_case_to_scenario(best_case, parent_scenario)
  │   │   → nuevo Scenario con ScenarioSteps completos (ver §5.3)
  │   └── run.promoted_scenario_id = nuevo_scenario.id
  ├── DELETE FROM optimization_cases WHERE run_id=X  ← limpiar cases transientes
  ├── run.status = completed
  └── Si run.session_run_id IS NOT NULL:  ← Módulo 2 sub-run
      └── UPDATE session_optimization_runs
          SET runs_completed = runs_completed + 1
          WHERE id = session_run_id
          Si runs_completed == total_runs:
              finalize_session_optimization_run.delay(session_run_id)
```

### 5.2 Módulo 2

```
POST /sessions/{id}/optimize
  ├── Validar: usuario premium
  ├── Query: scenarios completados en la sesión (current_step >= 5)
  ├── Validar: ≥2 escenarios completados
  ├── Crear SessionOptimizationRun (status=pending)
  ├── Para cada scenario:
  │   └── Crear OptimizationRun vinculado al session_run (misma config)
  │       + N OptimizationCases + encolar tasks (igual que Módulo 1)
  ├── session_run.status = running
  └── Retornar {session_run_id, runs: [{scenario_id, run_id, total_cases}]}

Celery: finalize_session_optimization_run(session_run_id)
  ├── Query los best_case_id de cada OptimizationRun del session_run
  │   (cases aún en BD porque no se borraron — se borran DESPUÉS de promover)
  ├── Seleccionar case global con min(lcoh_usd_per_kg)  (o max NAV)
  │   entre todos los best_case_id de los sub-runs
  ├── promote_case_to_scenario(global_best_case, su parent_scenario)
  │   → 1 único Scenario nuevo en la sesión
  ├── session_run.best_promoted_scenario_id = nuevo_scenario.id
  ├── DELETE FROM optimization_cases WHERE run_id IN (sub-run IDs)
  │   ← limpiar todos los cases de todos los sub-runs
  ├── session_run.status = completed
  └── Resultado: X escenarios originales + 1 óptimo global = X+1
```

### 5.3 Promoción de Case a Scenario

```python
def promote_case_to_scenario(
    case: OptimizationCase,
    parent: Scenario,
    db: Session,
) -> Scenario:
    """
    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    new_scenario = Scenario(
        user_id=parent.user_id,
        session_id=parent.session_id,
        parent_scenario_id=parent.id,
        name=f"Óptimo de '{parent.name}' — {case.membrane_name}, {case.cathode_pressure_bar} bar",
        status="completed",
        method_version=parent.method_version,
        final_lcoh_usd_per_kg=case.lcoh_usd_per_kg,
        # ... otros KPI columns de case.result_summary
    )

    # Step 1: mismo perfil de potencia que el padre
    step1 = ScenarioStep(step_number=1,
        input_snapshot=parent.step(1).input_snapshot,
        output_summary=parent.step(1).output_summary,
        status="committed", committed_at=now())

    # Step 2: membrana y presión del case óptimo
    step2_inputs = {**parent.step(2).input_snapshot,
        "membrane_name": case.membrane_name,
        "cathode_pressure_bar": case.cathode_pressure_bar}
    step2 = ScenarioStep(step_number=2,
        input_snapshot=step2_inputs,
        output_summary=case.result_summary["stage_2"],
        status="committed", committed_at=now())

    # Step 3: geometría del case óptimo
    step3_inputs = {**parent.step(3).input_snapshot,
        "n_stacks_per_train": case.n_stacks_per_train,
        "n_trains": case.n_trains}
    step3 = ScenarioStep(step_number=3,
        input_snapshot=step3_inputs,
        output_summary=case.result_summary["stage_3"],
        status="committed", committed_at=now())

    # Steps 4 y 5: resultados del case
    step4 = ScenarioStep(step_number=4,
        output_summary=case.result_summary["stage_4"],
        status="committed", committed_at=now())
    step5 = ScenarioStep(step_number=5,
        input_snapshot=parent.step(5).input_snapshot,
        output_summary=case.result_summary["stage_5"],
        status="committed", committed_at=now())

    new_scenario.steps = [step1, step2, step3, step4, step5]
    db.add(new_scenario)
    return new_scenario
```

---

## 6. Ejecución Asíncrona

### 6.1 Tasks Celery

```python
# Configuración
CELERY_TASK_TIME_LIMIT = 300      # 5 min hard timeout por case
CELERY_TASK_SOFT_TIME_LIMIT = 270 # 4.5 min soft limit para cleanup

@celery_app.task(bind=True, name="run_optimization_case",
                 time_limit=300, soft_time_limit=270, max_retries=0)
def run_optimization_case(self, case_id: str) -> None: ...

@celery_app.task(name="finalize_optimization_run")
def finalize_optimization_run(run_id: str) -> None: ...

@celery_app.task(name="finalize_session_optimization_run")
def finalize_session_optimization_run(session_run_id: str) -> None: ...
```

**Sin retries en `run_optimization_case`**: un fallo es un dato (el case queda como `failed`), no un error transitorio a reintentar.

### 6.2 Estrategia de Cacheo

Stage 1 y Stage 2 se **re-ejecutan por worker** en lugar de cachearse en Redis. Razones:
- Stage 1: ~100ms — costo despreciable.
- Stage 2: ~200ms — barato. Los objetos científicos (numpy arrays en `Catalyst`, `Membrane`) no son serializables de forma confiable con pickle.
- Simplicidad > micro-optimización de 300ms.

### 6.3 Concurrencia y Memoria

- Workers paralelos: cada proceso Celery tiene su propio `sys.path` — no hay conflicto de imports.
- Memoria: cada worker usa ~100 MB para el `operation_simulation_log` durante Stage 5. Se libera al salir del task. Con 4 workers: 400 MB peak.
- `operation_simulation_log` se descarta tras calcular `yearly_balances` — no se guarda en BD.

### 6.4 Estimado de Tiempo

```
~15 s/case × 220 cases / 4 workers ≈ 14 minutos (Módulo 1)
~15 s/case × 220 cases / 4 workers × N escenarios ≈ 14N minutos (Módulo 2)
```

---

## 7. API Endpoints

### Módulo 1

```
POST /scenarios/{scenario_id}/optimize
Body: {
    "objective": "min_lcoh" | "max_nav",
    "membrane_candidates": ["Nafion 212", "Gore 80", ...],   // default: todas
    "pressure_range_bar": [1, 15, 30, 45, 60, 75, 90],      // default: lista completa
    "mesh_points": 11,                                        // default: 11, range: [5, 20]
    "modular_stack_unit": 25                                  // default: 25
}
Response 202: {"run_id": "...", "total_cases": 220}
Response 403: usuario no premium
Response 422: scenario sin Step 5 completado

GET /optimization/{run_id}/status
Response: {
    "status": "running",
    "total_cases": 220, "completed_cases": 47, "failed_cases": 1,
    "best_so_far": {"lcoh": 4.23, "membrane": "Gore 80", "pressure_bar": 30},
    "estimated_remaining_s": 390
}

GET /optimization/{run_id}/results
Response: {
    "run": {...},
    "best_case": {OptimizationCase completo},
    "promoted_scenario_id": "...",
    "cases": [lista de OptimizationCase completados]
}

DELETE /optimization/{run_id}
→ Revoca tasks Celery pendientes, run.status = "cancelled"
```

### Módulo 2

```
POST /sessions/{session_id}/optimize
Body: mismo schema que Módulo 1
Response 202: {
    "session_run_id": "...",
    "runs": [{"scenario_id": "...", "scenario_name": "...", "run_id": "...", "total_cases": 220}]
}
Response 422: sesión con <2 escenarios con Step 5 completado

GET /sessions/optimization/{session_run_id}/status
Response: {
    "status": "running",
    "runs": [
        {"run_id": "...", "scenario_name": "...", "completed_cases": 47,
         "best_so_far": {"lcoh": 4.23, "membrane": "Gore 80"}}
    ],
    "global_best_so_far": {"lcoh": 3.98, "scenario_name": "...", "membrane": "Nafion 212"}
}

GET /sessions/optimization/{session_run_id}/results
Response: {
    "session_run": {...},
    "best_promoted_scenario_id": "...",   // único Scenario promovido
    "per_scenario": [
        {"scenario_id": "...", "scenario_name": "...",
         "best_lcoh": 4.23,               // mejor LCOH encontrado para ese escenario padre
         "best_membrane": "Gore 80", "best_pressure_bar": 30}
    ]
}
```

---

## 8. Generador de Malla (MeshGenerator)

Port directo de `electrode_area_optimization_mesh_loop_func` como clase:

```python
class MeshGenerator:
    """Genera la malla discreta de geometrías de planta para optimización.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(mesh_points)
    """

    def generate(
        self,
        baseline_geometry: dict[str, float],
        plant_max_power_kw: float,
        config: OptimizationConfig,
    ) -> list[GeometryPoint]:
        """
        Returns list of (n_stacks_per_train, n_trains) tuples.
        Replica exacta de electrode_area_optimization_mesh_loop_func
        con los magic numbers extraídos a OptimizationConfig.
        """

    def expand_full_mesh(
        self,
        membranes: list[str],
        pressures: list[float],
        geometry_points: list[GeometryPoint],
    ) -> list[MeshPoint]:
        """
        Cyclomatic complexity: 1
        Algorithmic complexity: O(M × P × G)
        Returns product(membranes × pressures × geometry_points).
        """
```

**BaselineCalculator**: port de `geometry_baseline_func` sin filesystem:

```python
class BaselineCalculator:
    """Calcula la geometría de referencia ejecutando Stage 3 con auto-sizing.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1) — una ejecución de Stage 3
    """

    def calculate(
        self,
        scenario_inputs: dict[int, dict],
        executor: StepExecutor,
    ) -> BaselineGeometry:
        """
        Fuerza electrode_area_cm2=None, n_cells=None, n_stacks=None, n_trains=None.
        Ejecuta Stage 3 para obtener auto-sizing.
        Retorna {baseline_electrode_area_cm2, baseline_n_cells_per_stack,
                 baseline_n_stacks_per_train, baseline_n_trains}.
        """
```

---

## 9. Manejo de Errores

| Situación | Comportamiento |
|---|---|
| Case individual falla (excepción) | `case.status = failed`, `error_message` registrado, malla continúa |
| Case individual excede timeout (300s) | Celery `SoftTimeLimitExceeded` → idem arriba |
| Todos los cases fallan | `run.status = failed`, sin promoción |
| >50% de cases fallan | `run.status = partial`, promoción del mejor entre completados |
| Worker Celery muere | Task queda en `started` sin completar → monitoreo externo / re-encola |
| Usuario cancela | `DELETE /optimization/{run_id}` → revoca pendientes, ignora en-curso |

---

## 10. UI

### 10.1 Constraint

Toda la UI sigue el sistema de diseño del proyecto Figma `izpPDcwBJOtuTsc9j5y5VA` (proyecto "Calicat"). Las pantallas de optimización extienden el layout existente `stage_panel + content-step`. **No se introducen nuevos patrones visuales sin diseño previo en Figma.**

### 10.2 Puntos de Entrada

- **Módulo 1:** Botón "Optimizar planta" en la vista de resultados de Step 5/6. Visible solo para usuarios premium. Usa componente `button` existente.
- **Módulo 2:** Botón "Optimizar sesión" en la vista de sesión. Visible si ≥2 escenarios tienen Step 5 completado y el usuario es premium.

### 10.3 Pantallas Nuevas (a diseñar en Figma antes de implementar)

| Pantalla | Patrón base | Componentes |
|---|---|---|
| Modal de configuración de optimización | Componente `alert` | `button-group` (objetivo), `form-item/vertical/select` (membranas, presiones), slider (mesh_points) |
| Vista de progreso | `content-step` + `table` | `announcement` (tiempo estimado), `table` llenándose en tiempo real, progress bar |
| Resultados Módulo 1 | Secciones expandibles de Step 5 | `table` comparativa, heatmap 2D, `button` "Ver escenario óptimo" |
| Resultados Módulo 2 | N secciones Módulo 1 + tabla global | Tabla "ganador de ganadores", `button` "Ver escenario óptimo global" |

### 10.4 Polling de Progreso

El frontend hace polling a `GET /optimization/{run_id}/status` cada 3 segundos via HTMX o fetch. No se requiere WebSocket para el MVP.

### 10.5 Heatmap 2D

- Eje X: Membranas (categórico)
- Eje Y: Presión catódica (bar)
- Color: LCOH (USD/kg) — el mínimo de cada combo membrana×presión, colapsando geometría
- Tooltip al hover: detalle de KPIs del mejor case para ese combo
- Usa la misma librería de charts que el resto de la app (consistencia visual)

---

## 11. Migraciones de Base de Datos

Tres migraciones Alembic secuenciales:

1. **`add_optimization_run`**: crea tabla `optimization_runs`
2. **`add_optimization_case`**: crea tabla `optimization_cases` con FK a `optimization_runs`
3. **`add_session_optimization_run`**: crea tabla `session_optimization_runs` con FK a `sessions`

Orden obligatorio: 1 → 2 → 3 (dependencias de FK).

---

## 12. Estructura de Archivos Nuevos

```
app/
  models/
    optimization_run.py       ← OptimizationRun, OptimizationCase
    session_optimization.py   ← SessionOptimizationRun
  services/
    optimization_service.py   ← CRUD, selección de best, promote_case_to_scenario
    mesh_generator.py         ← MeshGenerator, BaselineCalculator, OptimizationConfig
  tasks/
    run_optimization_case.py  ← Celery task principal
    finalize_optimization.py  ← finalize_run + finalize_session_run
  routers/
    optimization.py           ← endpoints Módulo 1 y Módulo 2
alembic/versions/
  xxxx_add_optimization_run.py
  xxxx_add_optimization_case.py
  xxxx_add_session_optimization_run.py
```

---

## 13. Orden de Implementación

```
Bloque 0 — Fixes bloqueantes (pre-condición)
  1. BUG-04: safety break → cota lifetime
  2. BUG-03: BOL H₂ vs costo
  3. LAT-01: cota máxima Stage 5
  4. BUG-01: Loading_loss_func arg order
  5. BUG-02: NameError Amplifier
  6. RIESGO-01: deepcopy plant_obj

Bloque 1 — Motor sin UI
  7. MeshGenerator + BaselineCalculator
  8. OptimizationConfig dataclass con defaults

Bloque 2 — Persistencia
  9. Modelos OptimizationRun + OptimizationCase + Alembic migrations
  10. Modelo SessionOptimizationRun + migration
  11. optimization_service (CRUD, promote_case_to_scenario, select_best)

Bloque 3 — Ejecución asíncrona
  12. Celery task run_optimization_case
  13. Celery tasks finalize_optimization_run + finalize_session_optimization_run

Bloque 4 — API
  14. Router optimization.py (Módulo 1: start, status, results, cancel)
  15. Endpoints Módulo 2 (session optimize, status, results)

Bloque 5 — UI
  16. Diseño Figma de pantallas nuevas (modal, progreso, resultados)
  17. Botón "Optimizar planta" en Step 5/6 + modal de configuración
  18. Vista de progreso con polling HTMX
  19. Vista de resultados Módulo 1 (heatmap + tabla)
  20. Botón "Optimizar sesión" + vistas de resultados Módulo 2
```

---

## 14. Decisiones de Diseño Tomadas

| Decisión | Alternativa descartada | Razón |
|---|---|---|
| Módulo 1 y 2 comparten el mismo motor (`OptimizationRun`/`OptimizationCase`) | Motor separado por módulo | Evita duplicación de lógica |
| OptimizationCases son entidades transientes (se eliminan al finalizar) | Guardar todos como Scenarios reales | 220 Scenarios saturarían la UI |
| Stage 1 y 2 se re-ejecutan por worker | Cachear en Redis | Objetos científicos no son serializables de forma confiable |
| Un solo Scenario promovido por OptimizationRun | Múltiples promoted | Simetría con el refcode (elimina no-óptimos); UI limpia |
| Polling HTTP cada 3s | WebSocket/SSE | Suficiente para UX; menor complejidad de infraestructura |
| Timeout 300s por case, sin retries | Retries automáticos | Un fallo es un dato (case fallado), no un error transitorio |

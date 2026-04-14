# 06 — Arquitectura del Modo Optimización de Plantas

**Fecha:** 2026-04-13 | **Propósito:** Análisis de cómo implementar la optimización de plantas como modalidad independiente en la aplicación web A-LCOH. La referencia (`simulation_driver.py` et al.) es la fuente de verdad del **dominio físicoquímico** pero su arquitectura de software (loops secuenciales sin cacheo, magic numbers, sin manejo de errores) no se replica — se rediseña para la web.

---

## 1. Qué Hace la Optimización (Dominio)

### 1.1 Objetivo del Negocio

Dado un perfil de potencia y un presupuesto de diseño, encontrar la **combinación óptima de planta** (membrana, presión catódica, geometría de stacks) que minimice el LCOH ($USD/kg) o maximice el NAV ($MUSD).

### 1.2 Variables de Optimización

| Variable | Tipo | Espacio | Control |
|---|---|---|---|
| **Membrana** | Categórica | {Nafion 212, Gore 80, Nafion 115, Nafion 117} | Afecta conductividad, degradación, cruce H₂ |
| **Presión catódica** | Discreta | [1, 15, 30, 45, 60, 75, 90] bar (filtrada por target) | Afecta OCV, compresión BOP, cruce H₂ |
| **Geometría** (n_stacks, n_trains) | Discreta | 11 puntos en rango de densidad de potencia [2, 10.2] W/cm² | Afecta CAPEX, eficiencia operativa |

### 1.3 Función Objetivo

```
min LCOH(membrana, presión, geometría) = Σ(costos_descontados) / Σ(H₂_descontado)
```

donde `costos = electricidad + CAPEX + reemplazo_stacks + O&M`, cada uno descontado a valor presente sobre 25 años.

### 1.4 Lo Que NO Es

- **No es optimización continua** (no hay gradientes). Es grid search exhaustivo sobre un espacio discreto.
- **No es un paso 7** del pipeline. Es un **modo** que ejecuta el pipeline completo (stages 1-5) múltiples veces con diferentes parámetros.
- **No modifica la física**. Usa exactamente los mismos módulos `echem.py`, `BOP_*.py`, etc.

---

## 2. Por Qué la Referencia No Sirve Como Arquitectura Web

La referencia (`simulation_driver.py`) fue escrita por un experto en fisicoquímica como script de investigación. Sus decisiones de arquitectura son anti-patrones para una app web:

| Decisión en Referencia | Problema para Web | Solución Web |
|---|---|---|
| Loop secuencial 220 escenarios | Bloquea el proceso durante horas | Celery tasks asíncronos + progress bar |
| Sin cacheo de Stage 1 ni Stage 2 | Re-ejecuta datos idénticos 220× | Cache por clave de inputs |
| Resultados en filesystem (CSV) | No queryable, no compartible | PostgreSQL + artifacts en volumen Docker |
| Sin manejo de errores | Un fallo aborta todo | Try/catch por escenario, resiliencia parcial |
| Malla hardcodeada en código | No configurable por usuario | UI de configuración en wizard |
| Sin feedback de progreso | Usuario no sabe si está corriendo | WebSocket/SSE con % completado |
| Elimina escenarios no óptimos | Pierde información valiosa | Guarda todos, marca el mejor |
| Sin paralelismo | 1 CPU core | N workers Celery paralelos |

---

## 3. Modelo de Datos Propuesto

### 3.1 Entidades Nuevas

```
OptimizationRun (1 por ejecución de optimización)
├── id: UUID
├── scenario_id: FK → Scenario (el escenario "padre" del wizard)
├── status: enum {pending, running, partial, completed, failed}
├── objective: enum {min_lcoh, max_nav}
├── config: JSONB {membrane_candidates, pressure_range, mesh_points, ...}
├── started_at, completed_at: timestamp
├── total_cases: int (calculado: len(membranas) × len(presiones) × mesh_points)
├── completed_cases: int
├── best_case_id: FK → OptimizationCase (nullable until complete)
└── created_by: FK → User

OptimizationCase (1 por punto de la malla)
├── id: UUID
├── run_id: FK → OptimizationRun
├── membrane_name: str
├── cathode_pressure_bar: float
├── n_stacks_per_train: int
├── n_trains: int
├── status: enum {pending, running, completed, failed, skipped}
├── lcoh_usd_per_kg: float (nullable until completed)
├── nav_musd: float (nullable until completed)
├── eol_hours: int
├── error_message: text (nullable)
├── celery_task_id: str (para tracking)
└── result_summary: JSONB (KPIs del escenario completo)
```

### 3.2 Relación con Modelo Existente

```
User → Scenario → ScenarioStep (1-5, inputs del wizard)
                → OptimizationRun → OptimizationCase (N)
                                   → best_case_id → OptimizationCase
```

El wizard del usuario define los inputs base (perfil de potencia, catalizador, temperatura, etc.). La optimización varía membrana, presión y geometría sobre esa base.

---

## 4. Flujo de Ejecución Propuesto

### 4.1 Vista del Usuario

```
[Wizard Steps 1-5 completados] 
    → El usuario ve sus resultados de escenario único
    → Botón "Optimizar planta" (visible solo para usuarios premium)

[Modal de configuración de optimización]
    → Selección de membranas a evaluar (checkboxes, default: todas)
    → Rango de presiones (slider o input, filtrado por plant_pressure_target)
    → Objetivo: LCOH (default) o NAV
    → Puntos de malla (slider 5-20, default: 11)
    → Botón "Iniciar Optimización"

[Pantalla de progreso]
    → Barra de progreso: "Evaluando escenario 47 de 220..."
    → Estimación de tiempo restante (basada en tiempo promedio por caso)
    → Tabla que se llena en tiempo real con resultados parciales
    → El usuario puede navegar a otras páginas — la optimización corre en background

[Pantalla de resultados]
    → Tabla comparativa de todos los escenarios completados
    → Mejor escenario destacado (crown icon o similar)
    → Heatmap 2D: LCOH vs (membrana × presión) — colapsando geometría al mejor de cada combo
    → Detalle del mejor escenario: misma vista que el escenario único
    → Botón "Usar este diseño" → aplica los parámetros del mejor escenario al wizard
```

### 4.2 Vista del Backend

```
POST /api/optimization/start
    ├── Validar que el usuario es premium
    ├── Validar que steps 1-5 están committed
    ├── Calcular malla: expand(membranes × pressures × geometries)
    ├── Crear OptimizationRun + N OptimizationCases (status=pending)
    ├── Ejecutar Stage 1 una vez, cachear resultado
    ├── Ejecutar Stage 2 una vez por (membrana, presión), cachear resultados
    ├── Encolar N Celery tasks: run_optimization_case(case_id)
    └── Retornar run_id para tracking

Celery task: run_optimization_case(case_id)
    ├── Leer case de BD → obtener (membrane, pressure, n_stacks, n_trains)
    ├── Recuperar Stage 1 + Stage 2 cacheados
    ├── Ejecutar Stage 3 (nueva geometría)
    ├── Ejecutar Stage 4 (CAPEX con nueva geometría)
    ├── Ejecutar Stage 5 (simulación completa de vida útil)
    ├── Guardar resultados en case.result_summary
    ├── Actualizar case.status = completed
    ├── Incrementar run.completed_cases
    ├── Si completed_cases == total_cases: finalizar_run()
    └── En caso de excepción: case.status = failed, case.error_message = str(e)

finalizar_run()
    ├── Query: SELECT * FROM optimization_cases WHERE run_id = X AND status = 'completed'
    ├── Si objective == 'min_lcoh': best = min(lcoh_usd_per_kg)
    ├── Si objective == 'max_nav': best = max(nav_musd)
    ├── Actualizar run.best_case_id = best.id
    └── Actualizar run.status = 'completed'
```

---

## 5. Cacheo Inteligente de Stages

### 5.1 Stage 1 — Invariante por definición

El perfil de potencia no cambia entre escenarios. Se ejecuta **una vez** al inicio de la optimización y el resultado se pasa a todos los cases.

**Clave de cache:** `scenario_id` (ya que el perfil es parte del escenario padre)

**Datos cacheados:** `operation_data` (lista de tuplas), `max_power_kw`, `representative_length_h`

### 5.2 Stage 2 — Varía por (membrana, presión)

Cada combinación (membrana, presión) produce un set único de objetos (Membrane, Catalyst, Electrolysis_cell) y curvas (polarización, crossover).

**Clave de cache:** `(membrane_name, catalyst_name, temperature_C, cathode_pressure_bar, loading, recombination)`

**Datos cacheados:** `membrane_obj`, `catalyst_obj`, `electrolysis_cell_obj`, curvas

**Ahorro:** De 220 ejecuciones a ~20 (4 membranas × ~5 presiones)

### 5.3 Stages 3-5 — Únicos por caso

Cada punto de malla tiene geometría diferente → todo lo demás cambia. No hay cacheo posible entre cases.

Pero dentro de un caso, los objetos de Stage 3 alimentan Stages 4 y 5 sin re-ejecutar Stage 3. Esto ya funciona así en `_execute_pipeline`.

**Nota crítica:** Stage 5 **muta** el `plant_obj` (degradación). Cada case debe recibir un `deepcopy` del objeto de Stage 3.

---

## 6. Paralelismo y Concurrencia

### 6.1 Independencia de Escenarios

Los 220 escenarios son **completamente independientes** una vez que Stage 1 y Stage 2 están cacheados:

```
Stage 1 (1×) ─────────────────────────────┐
Stage 2 (20× unique) ─────────────────────┤
                                           ▼
         ┌─── Case 1:  S3→S4→S5 ──→ LCOH₁
         ├─── Case 2:  S3→S4→S5 ──→ LCOH₂
         ├─── Case 3:  S3→S4→S5 ──→ LCOH₃
         │    ...
         └─── Case 220: S3→S4→S5 ──→ LCOH₂₂₀
```

Cada case accede a:
- Stage 1 result (read-only, compartido)
- Stage 2 objects (read-only, compartidos por key; **deepcopy antes de Stage 5**)
- CSVs de Model Database Input (read-only)

### 6.2 Celery Worker Pool

```python
# Configuración recomendada
CELERY_WORKER_CONCURRENCY = 4  # máx workers simultáneos
CELERY_TASK_TIME_LIMIT = 300   # 5 min timeout por case
CELERY_TASK_SOFT_TIME_LIMIT = 270  # soft limit para cleanup
```

Con 4 workers: `220 cases / 4 workers × ~15s/case = ~825s ≈ 14 minutos`
Con 8 workers: `220 cases / 8 workers × ~15s/case = ~413s ≈ 7 minutos`

### 6.3 Serialización de Datos Compartidos

Los objetos de Stage 1 y Stage 2 deben compartirse entre workers. Opciones:

| Opción | Pros | Contras |
|---|---|---|
| **Redis (pickle)** | Natural con Celery; rápido | Objetos Python pickled; frágil ante cambios de clase |
| **PostgreSQL (JSONB)** | Ya existe; queryable | No soporta objetos Python nativos; necesita serialización |
| **Re-ejecutar por worker** | Simple; sin estado compartido | Duplica Stage 1+2 en cada worker (4 veces) |

**Recomendación:** Re-ejecutar Stage 1 y Stage 2 dentro de cada worker (son baratos: ~300ms total). La simplicidad vale más que el ahorro de 300ms. Evita problemas de serialización de objetos científicos (numpy arrays dentro de objetos Catalyst/Membrane).

---

## 7. Progreso y UX

### 7.1 Feedback en Tiempo Real

```
Fuente: cada Celery task completa → actualiza BD (completed_cases += 1)
Canal: polling API cada 3s O WebSocket/SSE

GET /api/optimization/{run_id}/status
{
    "status": "running",
    "total_cases": 220,
    "completed_cases": 47,
    "failed_cases": 1,
    "best_so_far": {
        "lcoh": 4.23,
        "membrane": "Gore 80",
        "pressure": 30,
        "case_id": "abc-123"
    },
    "estimated_remaining_seconds": 390
}
```

### 7.2 Resultados Parciales

A diferencia de la referencia (que solo muestra resultados al final), la app puede mostrar resultados **en tiempo real**:

- Tabla que se llena fila a fila conforme los cases completan
- "Mejor hasta ahora" se actualiza dinámicamente
- El usuario puede abortar si ve que un rango de parámetros no es prometedor

### 7.3 Visualización de Resultados

**Heatmap 2D principal:**
- Eje X: Membranas (categórico)
- Eje Y: Presión catódica (bar)
- Color: LCOH ($USD/kg) — del mejor geometría para cada combo
- Tooltip: detalle de KPIs al hover

**Tabla comparativa:**
- Sortable por LCOH, NAV, EOL hours, CAPEX
- Filtrable por membrana, rango de presión
- Row del best scenario destacado

**Detalle del mejor escenario:**
- Misma vista que el escenario único (charts de degradación, LCOH breakdown, etc.)
- Botón "Aplicar al wizard" → copia parámetros de Stage 2 y Stage 3

---

## 8. Diferencias Arquitectónicas Clave vs Referencia

| Aspecto | Referencia (script) | Propuesta Web |
|---|---|---|
| **Orquestación** | Loop anidado en `simulation_driver.py` | `OptimizationRun` + N `OptimizationCase` tasks en Celery |
| **Cacheo** | Ninguno | Stage 1 (1×) + Stage 2 (20× unique) |
| **Paralelismo** | Secuencial | N workers Celery |
| **Resiliencia** | Falla total ante cualquier error | Try/catch por case; resultados parciales válidos |
| **Progreso** | Print en consola | API polling + tabla en tiempo real |
| **Resultados** | CSV en disco; elimina no-óptimos | PostgreSQL; guarda todos; marca best |
| **Configuración** | Hardcoded en código | UI modal con defaults editables |
| **Reproducibilidad** | JSON de input en disco | Config serializada en BD + run_id |
| **Malla** | Fija: 4×7×11 | Configurable: N×M×K por usuario premium |
| **Auto-sizing** | `geometry_baseline_func` con `None` en params | Nuevo endpoint que calcula baseline y retorna geometría default |

---

## 9. Componentes a Implementar (Scope)

### Layer 1 — Motor (sin UI)
1. `OptimizationExecutor` — orquesta la malla con cacheo de Stage 1/2
2. `MeshGenerator` — genera las combinaciones (membrana × presión × geometría)
3. `BaselineCalculator` — calcula geometría baseline (port de `geometry_baseline_func`)
4. Fix de bugs bloqueantes (safety break, deepcopy, BOL H₂)

### Layer 2 — Persistencia
5. Modelos `OptimizationRun` + `OptimizationCase` (Alembic migration)
6. Service layer para CRUD + queries de selección de best

### Layer 3 — Ejecución Asíncrona
7. Celery task `run_optimization_case` con timeout y error handling
8. Task de finalización `finalize_optimization_run`

### Layer 4 — API
9. `POST /optimization/start` — iniciar run
10. `GET /optimization/{id}/status` — progreso
11. `GET /optimization/{id}/results` — resultados completos
12. `POST /optimization/{id}/apply/{case_id}` — aplicar best al wizard

### Layer 5 — UI
13. Botón "Optimizar" en vista de resultados (Step 5)
14. Modal de configuración de malla
15. Pantalla de progreso con tabla en tiempo real
16. Pantalla de resultados con heatmap + tabla comparativa
17. Detalle del mejor escenario + botón "Aplicar"

---

## 10. Lo Que NO Debe Implementarse (Anti-scope)

- **No** reimplementar la física. Usar `echem.py`, `BOP_*.py`, objetos de dominio tal cual.
- **No** crear un nuevo pipeline. Reutilizar `stage1_power_profile.run()` ... `stage5_lcoh_scenario.run()`.
- **No** optimización por gradientes ni algoritmos genéticos. Grid search exhaustivo es el método correcto para este dominio (espacio discreto, función objetivo no diferenciable).
- **No** guardar el log horario completo de cada caso (100 MB × 220 = 22 GB). Solo guardar KPIs.
- **No** eliminar escenarios no óptimos (la referencia lo hace; la web los guarda todos).

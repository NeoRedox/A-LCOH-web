# 01 — Estado Actual del Engine vs Código de Referencia

**Fecha:** 2026-04-13 | **Propósito:** Gap analysis entre el engine portado (`app/engine/`) y el código de referencia (`docs/reference_code/A-LCOH-software/`), enfocado en lo necesario para implementar optimización de plantas.

---

## 1. Resumen Ejecutivo

La aplicación web tiene portados los **5 stages científicos** (1-5) como adaptadores delgados que importan los módulos del motor de referencia. Lo que **no existe** en la app es todo el layer de optimización: el orquestador multi-escenario (`simulation_driver.py`), el generador de malla (`electrode_area_optimization_mesh_loop.py`), el auto-dimensionamiento (`geometry_baseline.py`), y la selección del mejor escenario. La app solo soporta ejecución de escenario único.

---

## 2. Inventario Comparativo

### 2.1 Componentes Portados (Funcionales)

| Componente | Referencia | App | Estado |
|---|---|---|---|
| Stage 1 — Power Profile | `modules/stage_1_power_profile.py` | `app/engine/stages/stage1_power_profile.py` | Portado con re-implementación (PV sintético + CSV upload) |
| Stage 2 — Cell Design | `modules/stage_2_cell_design.py` | `app/engine/stages/stage2_cell_design.py` | Portado; carga desde BD web o CSV fallback |
| Stage 3 — Plant Design | `modules/stage_3_plant_design.py` | `app/engine/stages/stage3_plant_design.py` | Portado; 24h BOL |
| Stage 4 — CAPEX | `modules/stage_4_capex.py` | `app/engine/stages/stage4_capex.py` | Portado; lee CSVs de `Model Database Input/` |
| Stage 5 — LCOH Scenario | `modules/stage_5_LCOH_scenario.py` | `app/engine/stages/stage5_lcoh_scenario.py` | Portado; loop de degradación hasta EOL |
| Orquestador | `Core/run_scenario.py` | `app/engine/executor.py` | Re-implementado como `StepExecutor` (stateless, re-run 1..N) |
| Casting de inputs | N/A (JSON directo) | `app/engine/input_builder.py` | Nuevo; bridge wizard→engine |
| Extracción de outputs | N/A (CSV/JSON a disco) | `app/engine/output_extractor.py` | Nuevo; split summary+artifacts para BD |

### 2.2 Componentes NO Portados (Gap Crítico para Optimización)

| Componente | Referencia | Líneas | Función |
|---|---|---|---|
| **Orquestador de optimización** | `Core/simulation_driver.py` | 145 | Decide modo (single/optimization), orquesta loop membrana×presión |
| **Auto-dimensionamiento** | `Core/geometry_baseline.py` | 80 | Fuerza auto-sizing (parámetros=None), ejecuta baseline, extrae geometría de referencia |
| **Generador de malla** | `Core/electrode_area_optimization_mesh_loop.py` | 47 | Genera 11 puntos de geometría (stacks/trains) en rango de densidad de potencia [2, 10.2] W/cm² |
| **Ejecutor de malla** | `Core/run_electrode_mesh.py` | 55 | Loop sobre 11 geometrías, ejecuta `run_scenario_func` por cada una, acumula CSV |
| **Distribución de área** | `modules/total_electrode_area_distribution.py` | 43 | Power-law para calcular geometría default cuando parámetros son None |
| **Selección de mejor escenario** | `simulation_driver.py:116-141` | 25 | Lee CSV compilado, selecciona min(LCOH) o max(NAV) |
| **Visualización 3D** | `modules/plot_rendering/meshplot.py` | ~100 | Heatmap vóxel 3D de la malla de resultados |

### 2.3 Diferencias de Diseño Relevantes

| Aspecto | Referencia | App |
|---|---|---|
| Ejecución | Batch CLI (`python simulation_driver.py`) | Request HTTP (wizard step-by-step) |
| Estado | Escenarios como carpetas en filesystem | Escenarios como filas en PostgreSQL + artifacts en volumen Docker |
| Persistencia | CSV compilado en disco | JSONB en `step_results` + Parquet artifacts |
| Re-ejecución | Stateful: cada stage recibe output del anterior | Stateless: `_execute_pipeline` re-ejecuta 1..N cada vez |
| Paralelismo | Ninguno (secuencial en un solo proceso) | Ninguno (pero la arquitectura permite Celery tasks) |
| Perfil de potencia | Cargado una vez desde JSON | Persistido en BD; re-cargado por `run_step()` |

---

## 3. Flujo de la Optimización en Referencia (Lo Que Falta)

```
simulation_driver.py (ENTRY)
  │
  ├─ geometry_baseline_func(API_input)
  │    → Fuerza electrode_area_cm2 = None, n_cells = None, etc.
  │    → Ejecuta run_scenario_func() con auto-sizing
  │    → Extrae baseline_geometry: {area, cells, stacks, trains}
  │    → Crea carpeta /optimization_{n}/
  │
  └─ FOR membrane IN ["Nafion 212", "Gore 80", "Nafion 115", "Nafion 117"]:
       FOR pressure IN [1, 15, 30, ...] filtrado por plant_pressure_target:
         │
         → run_electrode_optimization_mesh_func()
              │
              ├─ electrode_area_optimization_mesh_loop_func(baseline, max_kW)
              │    → 11 geometrías entre power_density [2, 10.2] W/cm²
              │    → Cada geometría: (n_stacks_per_train, n_trains) con modular_unit=25
              │
              └─ FOR i IN range(11):
                   → deep copy API_input
                   → stage_3["n_stacks_per_train"] = mesh[i]
                   → stage_3["n_trains"] = mesh[i]
                   → run_scenario_func() → LCOH, NAV
                   → append to scenarios_compilation.csv

  → Read CSV → min(LCOH) o max(NAV) → Eliminar escenarios no óptimos
```

**Espacio de búsqueda total:** 4 membranas × ~5 presiones × 11 geometrías = **~220 escenarios**.
Cada escenario ejecuta el pipeline completo (stages 1-5), incluyendo la simulación hora a hora hasta EOL (~50,000h).

---

## 4. Qué Puede Reutilizarse Entre Escenarios

Análisis de lo que es computacionalmente idéntico vs lo que varía por escenario en la malla:

| Dato | ¿Varía? | Razón |
|---|---|---|
| Stage 1 — Power profile | **No** | Perfil de potencia es idéntico para todos los escenarios |
| Stage 2 — Cell objects | **Sí** (por membrana+presión) | 4 membranas × N presiones = ~20 combinaciones únicas |
| Stage 2 — Curva de polarización | **Sí** | Depende de membrana, catalizador y presión |
| Stage 3 — Geometría de planta | **Sí** (por punto de malla) | n_stacks y n_trains varían por geometría |
| Stage 3 — BOL simulation | **Sí** | Depende de la geometría |
| Stage 4 — CAPEX | **Sí** | Depende del área total de electrodos |
| Stage 5 — Degradación + LCOH | **Sí** | Todo varía |
| Baseline geometry | **No** | Se calcula una vez y se reutiliza en toda la malla |

**Oportunidad clave:** Stage 1 se ejecuta 220 veces pero el resultado es idéntico. En la implementación actual (referencia), esto no se cachea.

---

## 5. Brechas Específicas en la App Web

### 5.1 No hay concepto de "escenario múltiple"

`StepExecutor` (`executor.py:39-126`) ejecuta un solo pipeline por invocación. No hay:
- Modelo de datos para "batch de escenarios"
- Forma de agregar resultados de múltiples ejecuciones
- UI para definir espacio de búsqueda

(pero si hay un modelo de sesion - escenarios, quizas se pueden agrupar en los escenarios de una sesion)

### 5.2 No hay auto-dimensionamiento

`_REQUIRED_FIELDS` en `executor.py:130-140` exige que Step 3 tenga valores explícitos:
```python
3: {"electrode_area_cm2", "n_cells_per_stack", "n_stacks_per_train",
    "n_trains", "plant_pressure_target_bar"},
```
El auto-sizing de referencia (`geometry_baseline.py`) funciona enviando `None` en estos campos, lo que dispara `total_electrode_area_distribution_func()`. La app actual no tiene este path.

### 5.3 No hay selección de mejor escenario

No existe equivalente al bloque `simulation_driver.py:116-141` que lee un CSV compilado y selecciona el óptimo. La app tendría que:
- Almacenar resultados de cada escenario en BD
- Hacer una query SQL para min(LCOH) o max(NAV)
- Presentar comparativa al usuario

### 5.4 No hay visualización de malla

No hay equivalente a `meshplot.py` (heatmap 3D). La app necesitaría un chart frontend (Chart.js o similar) para mostrar la superficie LCOH vs (membrana, presión, geometría).

---

## 6. Impacto en la Estrategia de Implementación

### Lo que esto significa para el brainstorming:

1. **El motor científico ya funciona** — los stages 1-5 están portados y producen resultados correctos.
2. **El gap es de orquestación, no de ciencia** — falta el layer que ejecuta N escenarios, no la física.
3. **La arquitectura web actual es stateless** — cada `run_step()` re-ejecuta desde Stage 1. Para optimización, esto es inaceptable (220 × 5 stages). Se necesita cacheo de stages intermedios.
4. **El paralelismo es posible** — la app ya tiene Celery configurado. Los escenarios de la malla son independientes y paralelizables.
5. **La BD ya almacena resultados por step** — el modelo `StepResult` + artifacts podría extenderse para almacenar resultados de malla.

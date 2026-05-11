# Plant + Economics: extracción completa al web app

**Fecha:** 2026-05-11
**Estado:** Diseño aprobado, listo para implementación
**Tipo:** Spike de migración (tercera y última pieza — elimina setup_engine_path y bind-mount de refcode)

---

## 1. Contexto

Continuación de:
- `2026-05-11-electrode-area-engine-extraction-design.md` (entregado)
- `2026-05-11-cell-layer-engine-extraction-design.md` (entregado)

Tras el spike cell, `stage2_cell_design.py` ya no usa `setup_engine_path()`. Quedan dos stages que aún dependen del refcode:
- `stage3_plant_design.py` — importa `Train_stacks` y `Plant_operation`
- `stage5_lcoh_scenario.py` — importa `yearly_balances` (de `yearly_operation.py`) y `economics`

Este spike migra **todo lo que queda** y al final:
- Elimina `setup_engine_path()` por completo.
- Elimina la importación de `_engine_imports.setup_engine_path` de todos los stages.
- El bind-mount `:/app/base_refcode:ro` ya no es requerido por código de runtime (queda solo como referencia documental).

## 2. Inventario de refcode a portar

### 2.1 Capa plant → `app/engine/plant/`

| Archivo refcode | LOC | Destino |
|---|---:|---|
| `modules/BOP_functions.py` | 145 | `app/engine/plant/bop_functions.py` |
| `modules/BOP_energy_and_mass_balances.py` | 179 | `app/engine/plant/bop_balances.py` |
| `modules/Current_density_search_agorithm.py` | 40 | `app/engine/plant/search.py` |
| `modules/plant_state_modeling.py` | 113 | `app/engine/plant/state_modeling.py` |
| `modules/objects/Train_stacks.py` | 117 | `app/engine/plant/train_stacks.py` |
| `modules/objects/Plant_operation.py` | 111 | `app/engine/plant/plant_operation.py` |

### 2.2 Capa economics → `app/engine/economics/`

| Archivo refcode | LOC | Destino |
|---|---:|---|
| `modules/yearly_operation.py` | 115 | `app/engine/economics/yearly_operation.py` |
| `modules/economics.py` | 119 | `app/engine/economics/economics.py` |

**Total a portar: ~939 LOC.**

## 3. Hallazgo clave que habilita el rename

`yearly_operation.yearly_balances` y `economics.economics` **no llaman métodos ni atributos de objetos plant/cell**. Trabajan con `list[dict]` (el `operation_simulation_log`) y DataFrames. Esto significa que los únicos consumidores de los métodos PascalCase de `Electrolysis_cell` son `Train_stacks` (código que portamos aquí) y stage5 web (que solo llama `plant_obj.hourly_operation_method()`, ya snake_case).

Por tanto, **los 4 métodos PascalCase de `Electrolysis_cell` se renombran en este spike**, sin riesgo de romper nada externo.

## 4. Diseño

### 4.1 Política de nombres

| Módulo | Política |
|---|---|
| `bop_functions.py`, `bop_balances.py`, `search.py`, `state_modeling.py` | snake_case (funciones puras sin callers previos) |
| `Train_stacks` atributos y métodos | Verbatim (`stacks_per_train_obj`, `n_cells_per_stack`, `area_of_electrode`, `Power_supply_efficiency`, `total_electrode_area`, `n_stacks_per_train`, `electrolysis_cell_obj`, `stacks_operation_method`, `stacks_power_only`) — leídos por `stage4_capex.py` y `output_extractor.py` |
| `Plant_operation` atributos y métodos | Verbatim (`operation_simulation_log`, `hourly_operation_method`, `calculate_plant_power_method`, `iterate_plant_setpoint_method`, `stacks_per_train_obj`, `n_trains`, `total_electrode_area`) |
| `Electrolysis_cell` 4 métodos PascalCase | **Renombrar a snake_case**: `Cell_HFR_method` → `cell_hfr_method`, `Cell_voltage_method` → `cell_voltage_method`, `H2_crossover_method` → `h2_crossover_method`, `Recombination_method` → `recombination_method` |
| `yearly_operation.py`, `economics.py` | snake_case libre (no tienen callers externos en el web app; `stage5_lcoh_scenario.py` los importará con nombres nuevos) |

### 4.2 Estructura de archivos nueva

```
app/engine/
  plant/
    __init__.py
    bop_functions.py
    bop_balances.py
    search.py
    state_modeling.py
    train_stacks.py
    plant_operation.py
  economics/
    __init__.py
    yearly_operation.py
    economics.py

scripts/
  generate_plant_golden_snapshots.py

tests/engine/
  plant/
    __init__.py
    test_golden_operation_log.py
    fixtures/
      bol_operation_log_350mw.json
  economics/
    __init__.py
    test_golden_lcoh.py
    fixtures/
      lcoh_result.json
```

### 4.3 Cambios en archivos existentes

1. **`app/engine/cell/electrolysis_cell.py`** — renombrar 4 métodos PascalCase (sección 4.1). Actualizar referencias internas (`Recombination_method` llama `H2_crossover_method` → `h2_crossover_method`). Actualizar docstrings.

2. **`app/engine/plant/train_stacks.py`** — usar los nuevos nombres de celda al llamar `electrolysis_cell_obj.cell_voltage_method(...)`, `electrolysis_cell_obj.h2_crossover_method(...)`, `electrolysis_cell_obj.recombination_method(...)`.

3. **`app/engine/stages/stage3_plant_design.py`** — reemplazar:
   ```python
   setup_engine_path()
   from modules.objects.Train_stacks import Train_stacks
   from modules.objects.Plant_operation import Plant_operation
   ```
   por:
   ```python
   from app.engine.plant.train_stacks import Train_stacks
   from app.engine.plant.plant_operation import Plant_operation
   ```

4. **`app/engine/stages/stage5_lcoh_scenario.py`** — reemplazar:
   ```python
   setup_engine_path()
   from modules.yearly_operation import yearly_balances
   from modules.economics import economics
   ```
   por:
   ```python
   from app.engine.economics.yearly_operation import yearly_balances
   from app.engine.economics.economics import economics
   ```

5. **`app/engine/stages/stage4_capex.py`** — eliminar la llamada a `setup_engine_path()` (vestigial — stage4 no importa nada del refcode, solo usa `get_engine_data_path` para rutas CSV). Actualizar import line para no traer `setup_engine_path`.

6. **`app/engine/stages/_engine_imports.py`** — eliminar la función `setup_engine_path` (cero callers tras este spike). Conservar `get_engine_data_path` (aún usado por `stage2_cell_design.py` y `stage4_capex.py` para el CSV fallback).

### 4.4 Dependencias internas de la capa plant

```
plant_operation.py
  → search.py (search_cd)
  → bop_balances.py (BOP_balances, BOP_power_only)
  → state_modeling.py (plant_state_modeling_func)

train_stacks.py
  → bop_functions.py (heat_generation_per_stack, hydrodynamic_flow_requirement_per_stack)
  → app.engine.cell.electrolysis_cell (Electrolysis_cell — cell methods renombrados)
  → numpy

bop_balances.py
  → bop_functions.py (multistage_comp, multistage_comp_power_only)

bop_functions.py
  → numpy, math (sin dependencias propias del app)

search.py
  → (ninguna dependencia interna — función pura con callback)

state_modeling.py
  → numpy (posiblemente)
```

### 4.5 Nota sobre tipos de retorno y numpy

`Train_stacks.stacks_operation_method` retorna una 14-tuple de floats/numpy scalars. `Plant_operation.hourly_operation_method` acumula resultados en `operation_simulation_log` como `list[dict]`. Los dict keys son strings con unidades (ej. `"Plant energy consumption (kWh)"`) — **preservar verbatim** ya que `stage5_lcoh_scenario.py`, `output_extractor.py` y `yearly_operation.py` los leen por clave.

`BOP_functions` y `BOP_balances` usan numpy internamente. El `operation_simulation_log` puede contener `np.float64` values — esto ya está resuelto en el web app existente (el output_extractor hace cast a Python float donde necesita JSON-serializability).

### 4.6 Tests

**Script de parity (Task crítico):** `scripts/generate_plant_golden_snapshots.py`
- Construye triple idéntico (Membrane + Catalyst + Electrolysis_cell + Train_stacks + Plant_operation) con inputs fijos (350 MW, Nafion 212 + Iridium, 60 °C, 30 bar).
- Corre 24h BOL: una vez con refcode objects (vía `setup_engine_path()`), una vez con migrated objects.
- Compara cada campo de cada uno de los 24 log entries a `rel_tol=1e-9` (relajado respecto al `1e-12` cell layer por acumulación float en 14 campos × 24 horas).
- Solo escribe snapshot si cero mismatches.

**Tests plant:**
1. `test_bol_operation_log_matches_golden_350mw` — 24 records × campos clave vs JSON fixture.
2. `test_operation_log_has_expected_schema` — bloquea cambios de keys en el dict de log (usados por stage5, output_extractor, yearly_operation).

**Tests economics:**
3. `test_yearly_balances_matches_golden` — LCOH snapshot con operation_log fijo + capex_dict fijo.
4. `test_economics_matches_golden` — LCOH final value con yearly_balances_df fija.
5. `test_economics_is_pure_function` — `economics()` no muta su input DataFrame.

**Tests arquitectónicos (no-regression):**
6. `test_stage3_uses_app_engine_plant` — `inspect.getsource(stage3)` sin `modules.objects`, sin `setup_engine_path`.
7. `test_stage5_uses_app_engine_economics` — `inspect.getsource(stage5)` sin `modules.yearly_operation`, sin `modules.economics`, sin `setup_engine_path`.
8. `test_electrolysis_cell_methods_are_snake_case` — `Electrolysis_cell` no tiene atributos llamados `Cell_voltage_method`, `H2_crossover_method`, `Recombination_method`, `Cell_HFR_method`.

## 5. Riesgos

| Riesgo | Mitigación |
|---|---|
| `stacks_operation_method` retorna 14-tuple posicionalmente — un elemento mal alineado rompe silenciosamente el cálculo | Port verbatim + script de parity @ `rel_tol=1e-9` detecta cualquier drift |
| `operation_simulation_log` dict keys con unidades — cambiar una clave rompe stage5/output_extractor/yearly_operation | Test de schema (test 2) bloquea cualquier cambio |
| `BOP_balances`/`BOP_power_only` acumulan errores float en multietapas | Tolerancia `rel_tol=1e-9` (no `1e-12`) absorbe la acumulación de punto flotante honesta |
| `Plant_operation` en stage5 es deepcopiado y mutado — la copia debe ser de nuestra clase, no del refcode | Desde stage3 en adelante, `plant_operation_obj` es instancia de `app.engine.plant.PlantOperation`. El deepcopy funciona igual. Test de arquitectura lo verifica. |
| `yearly_operation.yearly_balances` tiene un loop O(años × 8760) — puede ser lento en tests | Usar inputs con `electrolyzer_lifetime_years=2` para el test golden (reduce de 25×8760 a 2×8760 iterations) |
| Rename de `Cell_voltage_method` → rompe si hay callers externos no identificados | Grep exhaustivo antes de renombrar + test 8 como lock |

## 6. Aceptación

- [ ] `app/engine/plant/{__init__,bop_functions,bop_balances,search,state_modeling,train_stacks,plant_operation}.py` creados.
- [ ] `app/engine/economics/{__init__,yearly_operation,economics}.py` creados.
- [ ] 4 métodos PascalCase de `Electrolysis_cell` renombrados.
- [ ] `stage3_plant_design.py` sin `setup_engine_path()` ni `modules.objects`.
- [ ] `stage4_capex.py` sin llamada vestigial a `setup_engine_path()`.
- [ ] `stage5_lcoh_scenario.py` sin `setup_engine_path()` ni `modules.yearly_operation`/`modules.economics`.
- [ ] `setup_engine_path` eliminado de `_engine_imports.py`.
- [ ] Script de parity: 0 mismatches a `rel_tol=1e-9` antes de fijar snapshots.
- [ ] 8 tests pasando.
- [ ] Suite no-E2E completa sin regresiones.
- [ ] Smoke manual: wizard Step 1 → Step 6 produce LCOH en `http://a_lcoh.dev.zt`.

## 7. Lo que queda para el futuro (fuera de este spike)

- Migrar `stage4_capex.py` si actualmente importa del refcode (verificar).
- Eliminar el bind-mount `:/app/base_refcode:ro` del `docker-compose.dev.yml` y del `docker-compose.*.yml` de producción.
- Eliminar `get_engine_data_path` de `_engine_imports.py` + cambiar el CSV fallback de `stage2_cell_design.py` a una ruta configurada por env var.
- Mover `docs/reference_code/A-LCOH-software` a `docs/reference/` como material de archivo (no runtime).

# Cell layer: extracción al web app

**Fecha:** 2026-05-11
**Estado:** Diseño aprobado, listo para implementación
**Tipo:** Spike de migración (segunda pieza de "integración real" del engine)

---

## 1. Contexto

Continuación del spike `2026-05-11-electrode-area-engine-extraction-design.md`. Roadmap acordado: extraer progresivamente las piezas del refcode `docs/reference_code/A-LCOH-software/` al web app hasta eliminar `setup_engine_path()` y el bind-mount `/app/base_refcode:ro`.

Este spike cubre la **capa cell**: las tres clases de dominio físico (`Membrane`, `Catalyst`, `Electrolysis_cell`) y el módulo de funciones de electroquímica (`echem.py`) del que dependen. Tras este spike, `stage2_cell_design.py` deja de necesitar `setup_engine_path()`.

## 2. Estado actual

| Archivo refcode | LOC | Rol |
|---|---:|---|
| `modules/objects/Membrane.py` | 56 | Estado de membrana (espesor, FRR, degradación) y propiedades. |
| `modules/objects/Catalyst.py` | 81 | Estado del catalizador (loading, exchange current, HFR, shutdown). |
| `modules/objects/Electrolysis_cell.py` | 46 | Compone membrana + catalyst; expone Cell_voltage, H2_crossover, Recombination. |
| `modules/echem.py` | 181 | 8 funciones puras de física: `Exchange_current_func`, `HFR_growth_func`, `Cell_voltage_func`, `Loading_loss_func`, `Membrane_degradation_func`, `H2_crossover_func`, `H2_recombination_func`, `Shutdown_degradation_func`. |

**Consumidores en el web app:**
- `app/engine/stages/stage2_cell_design.py` — construye los tres objetos y genera curvas.
- `app/engine/stages/stage3_plant_design.py` — pasa `electrolysis_cell_obj` a `Train_stacks` y `Plant_operation` del refcode, que internamente llaman métodos en él y en sus sub-objetos (`Cell_voltage_method`, `H2_crossover_method`, `Recombination_method`, `degrade_method`, `loading_loss_method`, `shutdown_degradation_method`, `contact_resistance_growth_method`).

## 3. Objetivos

1. **Eliminar dependencia runtime de `stage2_cell_design.py` sobre el refcode.** Sin `setup_engine_path()`, sin `from modules.objects.…`.
2. **Avanzar hacia 100% de independencia del refcode.** Tras este spike, queda pendiente solo la capa plant (`Train_stacks`, `Plant_operation` + cadena `BOP_*`, `plant_state_modeling`) y la capa economics (`yearly_balances`, `economics`).
3. **Cero regresión funcional.** Curvas de polarización y crossover idénticas (al nivel de tolerancia float estricta). Wizard end-to-end produce los mismos PDFs.

Fuera de alcance:
- `Train_stacks`, `Plant_operation`, `BOP_*`, `plant_state_modeling` — siguiente spike.
- `yearly_balances`, `economics` — spike posterior.
- Eliminar `setup_engine_path()` por completo — sigue vivo en stage 3 y stage 5.
- Migración de nombres a snake_case — se hace en el plant spike, en un solo pase coordinado.

## 4. Diseño

### 4.1 Estructura de archivos

```
app/engine/cell/
    __init__.py
    membrane.py            # class Membrane
    catalyst.py            # class Catalyst
    electrolysis_cell.py   # class Electrolysis_cell
    echem.py               # 8 funciones puras
```

Cada archivo es un port 1:1 del refcode con tres cambios obligatorios por CLAUDE.md:

1. **Tipos completos** en firmas de funciones, métodos y atributos de clase relevantes.
2. **Docstring con complejidad** ciclomática + algorítmica por función/método.
3. **Sin `print()`** — el refcode no tiene actualmente en estos archivos, pero la auditoría visual debe confirmarlo.

### 4.2 Política de nombres: preservación verbatim

Los nombres de **métodos** (`Cell_voltage_method`, `H2_crossover_method`, `Recombination_method`, `degrade_method`, `loading_loss_method`, `shutdown_degradation_method`, `contact_resistance_growth_method`, `Cell_HFR_method`, `exchange_current_method`, `conductivity_method`, `membrane_resistance_method`) y **atributos** (`thickness_cm`, `FRR_list`, `loading_mg_per_cm2`, `operating_temperature_K`, `cathode_pressure`, `active_catalyst_fraction`, `I0_anode_standard_t0`, `I0_inf_anode_60C_t0`, etc.) **se preservan exactamente** como en el refcode.

Razón: `Train_stacks` y `Plant_operation` del refcode (no migrados aún) van a recibir instancias de nuestras clases migradas y llamar métodos en ellas. Cualquier desviación rompe stage 3.

La migración a snake_case se difiere al plant spike, donde se hace en un solo pase coordinado sobre todas las clases simultáneamente. Las firmas de los wrappers `to_dict()` en particular **no cambian** ni en nombre ni en keys (consumidores: `output_extractor`, persistencia en DB).

### 4.3 Cambios en `stage2_cell_design.py`

Reemplazos quirúrgicos:

```python
# Antes
from app.engine.stages._engine_imports import setup_engine_path, get_engine_data_path
...
setup_engine_path()
from modules.objects.Membrane import Membrane
from modules.objects.Catalyst import Catalyst
from modules.objects.Electrolysis_cell import Electrolysis_cell

# Después
from app.engine.stages._engine_imports import get_engine_data_path  # solo para CSV fallback
from app.engine.cell.membrane import Membrane
from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell
```

`setup_engine_path()` deja de llamarse en stage 2. **Permanece** en stage 3 y stage 5 hasta sus spikes.

`get_engine_data_path()` sigue importándose porque el fallback CSV todavía lo usa para localizar `Model Database Input/`. Es una ruta de datos, no de código.

### 4.4 Tests (golden curves)

Estructura:

```
tests/engine/cell/
    __init__.py
    test_golden_curves.py
    test_state_mutating_methods.py
    test_serialization_schema.py
    fixtures/
        polarization_nafion212_pt_60c.json
        crossover_nafion212_pt_60c.json
```

**Fixture compartido (en `conftest.py` o helper):** construye un (Membrane, Catalyst, Electrolysis_cell) determinístico con parámetros hardcoded — replica los valores actuales de "Nafion 212" y un catalyst representativo a 60 °C, presión cátodo 30 bar, loading 1.0 mg/cm². Evita acoplar el test al CSV.

**Tests:**

1. `test_polarization_curve_matches_golden_nafion212_pt_60c` — replica el loop `stage2_cell_design.py:187-190` (1500 puntos), compara con `polarization_nafion212_pt_60c.json` punto a punto con `math.isclose(rel_tol=1e-9)`.
2. `test_crossover_curve_matches_golden_nafion212_pt_60c` — idem para curva de crossover.
3. `test_membrane_degrade_method_reduces_thickness` — entrada conocida, output esperado calculado a mano una vez (mismos golden literals como en electrode_area).
4. `test_catalyst_loading_loss_method_reduces_loading` — idem.
5. `test_catalyst_shutdown_degradation_method_reduces_active_fraction` — idem.
6. `test_catalyst_contact_resistance_growth_increases_resistance` — idem.
7. `test_membrane_to_dict_returns_expected_schema` — keys exactas: `name, initial_thickness_cm, density, FRR_list, operating_Temperature_K, water_content_lambda` (nótese el case del refcode).
8. `test_catalyst_to_dict_returns_expected_schema` — 11 keys.
9. `test_electrolysis_cell_to_dict_returns_expected_schema` — 4 keys incluyendo subdicts.

**Test de no-regresión arquitectónica:**

10. `tests/test_stage2_uses_app_engine_cell.py`: `inspect.getsource(stage2.run)` no contiene `from modules.objects.` ni `setup_engine_path()`. Bloquea regresión al hábito anterior.

### 4.5 Generación de los snapshots

Script único, descartable tras el spike: `scripts/generate_cell_golden_snapshots.py`.

Flujo:
1. **Paso de validación (no commiteable):** corre `_generate_curves()` con el **refcode actual** (vía `setup_engine_path()` + import refcode). Guarda los outputs en `/tmp/cell_refcode_baseline.json`.
2. **Paso de comparación:** corre `_generate_curves()` con el **código migrado** (importa desde `app.engine.cell.…`). Compara contra `/tmp/cell_refcode_baseline.json` punto a punto con `rel_tol=1e-12`. Si hay drift, falla y reporta los primeros 10 puntos divergentes.
3. **Paso de fijación:** solo si (2) pasa, escribe los snapshots oficiales en `tests/engine/cell/fixtures/`.

El script se commitea junto a la migración para que la regeneración futura (cuando Roberto actualice upstream) sea repetible. Documentado en el README de `tests/engine/cell/`.

### 4.6 Smoke manual

1. `docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/cell/ tests/test_stage2_uses_app_engine_cell.py -v` — todos verdes.
2. Suite completa (sin E2E/integration/heavy): `pytest tests/ -q --ignore=tests/{e2e,uat,load,volume,recovery,security,mutation,integration}` — sin regresiones.
3. En `http://a_lcoh.dev.zt`: crear escenario, completar Step 1 → Step 4, verificar que el PDF resultante y el `output_summary` de cada step son iguales a los pre-spike (visual + comparación contra escenarios existentes en DB de dev).

## 5. Riesgos

| Riesgo | Mitigación |
|---|---|
| Port introduce drift numérico (orden de operaciones, casteos `float`/`np.float64`) | El script `generate_cell_golden_snapshots.py` valida refcode vs migrado a `rel_tol=1e-12` antes de fijar los snapshots. |
| `Train_stacks`/`Plant_operation` refcode llaman un método o atributo que renombré sin querer | Política: preservación verbatim. El test E2E `test_regression_e2e.py` cubre stage 3 y captura discrepancias. |
| `to_dict()` cambia y rompe `output_extractor` o la persistencia JSONB | Tests #7-#9 lo bloquean. |
| Comportamiento de `numpy` en `FRR_list` (insert/array/tolist) diverge | Port preserva la llamada exacta. Test golden lo verifica indirectamente. |
| El bind-mount `/app/base_refcode:ro` deja de necesitarse en stage 2 pero sigue activo | No es problema — el bind-mount sigue necesario para stage 3 y stage 5; se quita cuando todos los spikes cierran. |

## 6. Aceptación

- [ ] `app/engine/cell/{__init__,membrane,catalyst,electrolysis_cell,echem}.py` creados.
- [ ] Tipos completos en todas las firmas (funciones, métodos, atributos relevantes).
- [ ] Docstrings con complejidad ciclomática + algorítmica en cada función/método.
- [ ] Cero `print()` en los archivos migrados.
- [ ] `tests/engine/cell/test_golden_curves.py` con 2 tests pasando.
- [ ] `tests/engine/cell/test_state_mutating_methods.py` con 4 tests pasando.
- [ ] `tests/engine/cell/test_serialization_schema.py` con 3 tests pasando.
- [ ] `tests/test_stage2_uses_app_engine_cell.py` pasando.
- [ ] `stage2_cell_design.py` ya no llama `setup_engine_path()` ni importa de `modules.objects.`.
- [ ] Suite no-E2E completa verde, sin regresiones.
- [ ] Smoke manual del wizard end-to-end produce outputs idénticos a los pre-spike.

## 7. Próximos spikes (no en este alcance)

1. **Plant layer:** `Train_stacks`, `Plant_operation`, `BOP_energy_and_mass_balances`, `BOP_functions`, `plant_state_modeling` → `app/engine/plant/`. Más invasivo: objetos con estado horario, cadena de dependencias. Incluye migración a snake_case de toda la jerarquía cell+plant en un solo pase coordinado.
2. **Economics layer:** `yearly_balances`, `economics` → `app/engine/economics/`.
3. **Limpieza final:** eliminar `setup_engine_path()`, el helper `_engine_imports.py`, y el bind-mount `:/app/base_refcode:ro` de los docker-compose. El refcode pasa a ser únicamente material de documentación en `docs/reference_code/`.

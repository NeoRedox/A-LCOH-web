# Electrode-area: extracción de la primera pieza del engine al web app

**Fecha:** 2026-05-11
**Estado:** Diseño aprobado, listo para implementación
**Tipo:** Spike de adopción (primera pieza de "integración real" del engine)

---

## 1. Contexto

El refcode `docs/reference_code/A-LCOH-software/` (autoría Roberto, físico-químico) define el motor de simulación LCOH y se monta como `/app/base_refcode:ro` en runtime. Roberto publicó tres commits upstream (`a976652..de72567`) que incluyen un cambio crítico de geometría en `modules/total_electrode_area_distribution.py`:

- Nueva fórmula `A_cell = int((A_stack / slope_cells_per_area) ** 0.5)` (sqrt, replica lógica Excel).
- Default `modular_stack_unit` de `20 → 50`.
- Nuevo parámetro `extra_capex_cost_USD` (ya cubierto independientemente en `app/engine/stages/stage4_capex.py::extra_cost_usd`).
- Nuevo módulo `stage_7_report_making.py` (no afecta a este spike).

Hallazgo del análisis previo a este spec: el web app **no** invoca actualmente `total_electrode_area_distribution_func`. Su sustituto es `app/services/mesh_generator.py::compute_geometry_baseline_defaults`, que hardcodea `area_cm2=1000.0` y `n_cells=80` independientemente del `max_power_kW` y solo deriva `n_stacks_per_train`/`n_trains` vía midpoint de la mesh.

## 2. Objetivos

1. **Aplicar el fix de Roberto** en el camino real del wizard: que `area_cm2` y `n_cells` provengan del `max_power_kW` con la fórmula sqrt, no de constantes.
2. **Independizar el web app** de la versión refcode de esta función específica. Tras este spike, ninguna ruta del web sigue dependiendo de `modules/total_electrode_area_distribution.py`.
3. Inaugurar la estructura `app/engine/geometry/` como destino semántico de las piezas geométricas del engine que se migren progresivamente.

Fuera de alcance:
- Extraer otras piezas del refcode (`Train_stacks`, `Plant_operation`, `Membrane`, `Catalyst`, `yearly_balances`, `economics`). Cada una en su propio spike.
- Eliminar `_engine_imports.py::setup_engine_path`. Sigue vivo hasta migrar todas las piezas.
- Cambios en la mesh de optimización. La mesh sigue usando su algoritmo actual (linear sweep de power density).

## 3. Diseño

### 3.1 Nuevo módulo `app/engine/geometry/electrode_area.py`

Función pura `compute_baseline_geometry`:

```python
def compute_baseline_geometry(
    max_power_kw: float,
    *,
    modular_stack_unit: int = 50,
    max_cells_per_stack: int = 250,
    nominal_power_density_w_per_cm2: float = 3.5,
) -> dict[str, int | float]:
    """Compute baseline plant geometry from target max power.

    Port of A-LCOH-software-2/modules/total_electrode_area_distribution.py
    (Roberto, commit de72567). Replaces the linear cell-per-area heuristic
    with sqrt(A_stack / slope_cells_per_area) (Excel logic).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
```

Diferencias respecto al refcode:
- Snake_case (`max_power_kw` no `max_power_kW`).
- Tipos completos en firma (CLAUDE.md).
- Docstring con complejidad ciclomática + algorítmica (CLAUDE.md).
- Sin `print()` (CLAUDE.md placeholder/debug discipline).
- Constantes internas (`power_law_coeff=2.3`, `power_law_exponent=0.5`, `slope_cells_per_area=0.1`) quedan como literales en el cuerpo, con un comentario corto sobre su origen — son parte del modelo físico, no configuración. Si en el futuro Roberto las parametriza, las exponemos como kwargs.

Retorno (keys idénticas al refcode para que un swap futuro sea trivial):

```python
{
    "max_power_kW": max_power_kw,
    "stack_power_kW": P_stack,
    "n_trains": n_trains,
    "n_stacks_per_train": n_stacks_per_train,
    "n_cells_per_stack": n_cells_per_stack,
    "electrode_area_per_cell_cm2": A_cell,
}
```

### 3.2 Integración en `compute_geometry_baseline_defaults`

`app/services/mesh_generator.py::compute_geometry_baseline_defaults` deja de hardcodear `area_cm2=1000.0` / `n_cells=80` y los 4 valores de geometría se toman del resultado de `compute_baseline_geometry`. El parámetro `pressure_bar=30.0` permanece (Roberto no lo modela; sigue siendo defecto del web).

Antes:
```python
def compute_geometry_baseline_defaults(
    max_power_kw: float, area_cm2: float = 1000.0, n_cells: int = 80, pressure_bar: float = 30.0,
) -> dict[str, int | float]:
    ...
    points = MeshGenerator().generate(baseline_geometry, max_power_kw, config)
    mid = points[len(points) // 2]
    return {
        "electrode_area_cm2": int(area_cm2),
        "n_cells_per_stack": n_cells,
        "n_stacks_per_train": mid.n_stacks_per_train,
        "n_trains": mid.n_trains,
        "plant_pressure_target_bar": int(pressure_bar),
    }
```

Después:
```python
def compute_geometry_baseline_defaults(
    max_power_kw: float, *, pressure_bar: float = 30.0,
) -> dict[str, int | float]:
    from app.engine.geometry.electrode_area import compute_baseline_geometry
    geom = compute_baseline_geometry(max_power_kw)
    return {
        "electrode_area_cm2": int(geom["electrode_area_per_cell_cm2"]),
        "n_cells_per_stack": int(geom["n_cells_per_stack"]),
        "n_stacks_per_train": int(geom["n_stacks_per_train"]),
        "n_trains": int(geom["n_trains"]),
        "plant_pressure_target_bar": int(pressure_bar),
    }
```

Consecuencia: la `MeshGenerator` ya no se invoca dentro del baseline. Sigue usándose en la optimización (que es su rol). Nada cambia para esa ruta.

### 3.3 Test (golden)

`tests/engine/geometry/test_electrode_area.py`:

- **Caso 1 (350 MW, defaults de Roberto):** snapshot del dict completo. Valores esperados se calculan a mano una vez (con la fórmula nueva) y se congelan. Si Roberto vuelve a tocar la fórmula, el test rompe y obliga a revisar.
- **Caso 2 (3.5 MW, escala original):** snapshot. Detecta regresiones en el rango pre-scale-up.
- **Caso 3 (sanity):** `max_power_kw > 0` produce todos los outputs > 0, `electrode_area_per_cell_cm2 <= 250` (max cells cap).

Adicionalmente, un test de integración corto:

`tests/test_baseline_defaults_uses_roberto_formula.py` (o agregar a `test_mesh_defaults_lowered.py` si encaja):
- Llama `compute_geometry_baseline_defaults(350_000.0)` y verifica que `electrode_area_cm2` != 1000 (asegura que el hardcoded ya no aplica) y que coincide con `compute_baseline_geometry(350_000.0)["electrode_area_per_cell_cm2"]`.

### 3.4 Smoke manual

1. `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/geometry/ tests/test_mesh_defaults_lowered.py -x`
2. Abrir `http://a_lcoh.dev.zt`, crear escenario nuevo, completar Step 1, llegar a Step 3, verificar que las sugerencias de baseline ya no son 1000/80 sino los valores derivados.

## 4. Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Escenarios existentes en DB de dev tienen baseline 1000/80 guardado | El baseline solo se sugiere cuando el draft está vacío (`wizard.py:436`). Escenarios ya guardados no son afectados. |
| El nuevo baseline cae fuera del rango de la mesh de optimización | La mesh recomputa min/max dinámicamente a partir del baseline (`mesh_generator.py:111-118`). Funciona para cualquier `area_cm2` razonable. Test de integración lo verifica. |
| `modular_stack_unit` default cambió de 20 a 50 | Es un cambio físico de Roberto, no del web. Documentado en el test golden. |
| Drift entre `mesh_generator.OptimizationConfig.modular_stack_unit=25` y el default `50` del nuevo módulo | Son dos contextos: el primero es la mesh de optimización (resolución de muestreo); el segundo, la planta nominal de baseline. No deben unificarse. Comentario inline lo documenta. |

## 5. Aceptación

- [ ] `app/engine/geometry/__init__.py` y `electrode_area.py` creados con tipos, docstring (complejidad), sin `print`.
- [ ] `tests/engine/geometry/test_electrode_area.py` con 3 casos pasa.
- [ ] `compute_geometry_baseline_defaults` ya no hardcodea `area_cm2`/`n_cells`.
- [ ] Test de integración (paso 3.3) pasa.
- [ ] Suite completa de `tests/` no regresiona (`pytest tests/ -x --timeout=60`).
- [ ] Smoke manual en dev: Step 3 muestra baseline derivado de Roberto.

## 6. Próximos spikes (no en este alcance)

- Extracción de `Train_stacks` y `Plant_operation` a `app/engine/plant/` — más invasivo, son objetos con estado.
- Extracción de `Membrane`, `Catalyst`, `Electrolysis_cell` a `app/engine/cell/`.
- Extracción de `yearly_balances`, `economics` a `app/engine/economics/`.
- Eliminar `setup_engine_path` y el bind-mount `:/app/base_refcode:ro` (cuando todo esté migrado).

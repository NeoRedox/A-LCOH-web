# Extracción de propiedades hardcodeadas al modelo de datos

**Fecha:** 2026-05-11
**Estado:** Diseño aprobado, listo para implementación
**Tipo:** Refactor de Clean Architecture — elimina type-code smell en funciones de física

---

## 1. Problema

Tres propiedades físicas que pertenecen al modelo de datos están hardcodeadas en el código:

| Propiedad | Ubicación actual | Problema |
|---|---|---|
| `grc_thickness_cm3_per_mg`, `grc_kinetic_constant` | Switch en `H2_recombination_func` por `catalyst_name: str` | La función conoce nombres de catalizadores; cuando v2 cambió el espesor del Amplifier de `_PLAT_SPEC_VOL*1` a `*2`, el bug pasó desapercibido. |
| `F_mass_fraction = 0.5` | Hardcodeado en `Membrane.__init__` | Siempre 0.5, imposible variar por tipo de membrana. |
| `water_content_lambda = 22` | Default fijo en `Membrane.__init__`, no almacenado en DB | Siempre 22 independientemente de la membrana seleccionada. |

El resto de echem ya sigue el patrón correcto: `Exchange_current_func` recibe `I0_anode_standard_t0` y `I0_inf_anode_60C_t0` como parámetros; `Loading_loss_func` recibe `peak_loss_rate` y `potential_step_dissolution`. `H2_recombination_func` es la excepción.

## 2. Objetivos

1. Mover GRC properties al modelo `Catalyst` (DB + engine object).
2. Mover `f_mass_fraction` y `water_content_lambda` al modelo `Membrane` (DB + engine object).
3. Que `H2_recombination_func` no conozca nombres de catalizadores — mismo patrón que el resto de echem.
4. Que el ground-of-truth test `test_h2_recombination_amplifier_matches_v2` pase.

## 3. Cambios de schema (Alembic)

### 3.1 `catalysts` — 2 columnas nullable

```sql
ALTER TABLE catalysts
  ADD COLUMN grc_thickness_cm3_per_mg FLOAT,
  ADD COLUMN grc_kinetic_constant      FLOAT;
```

`NULL` = catalizador sin capacidad de recombinación catalítica del H2 en el ánodo.

**Seed values** (en la misma migración vía `op.execute`):

| name | grc_thickness_cm3_per_mg | grc_kinetic_constant |
|---|---|---|
| Defended Iridium | `6e-5` | `5.0` |
| Iridium | `6e-5` | `2.5` |
| Amplifier | `12e-5` (`_PLAT_SPEC_VOL * 2`, fiel a v2) | `6.0` |
| Todos los demás | `NULL` | `NULL` |

El seed se ejecuta condicionalmente por `name`; si un catalizador no existe en esa instalación, el `UPDATE` afecta 0 filas sin error.

### 3.2 `membranes` — 2 columnas NOT NULL con default

```sql
ALTER TABLE membranes
  ADD COLUMN f_mass_fraction      FLOAT NOT NULL DEFAULT 0.5,
  ADD COLUMN water_content_lambda FLOAT NOT NULL DEFAULT 22.0;
```

Los registros existentes reciben los defaults automáticamente. No se requiere seed adicional.

## 4. Cambios de código

### 4.1 `app/models/catalyst.py`

Agregar 2 columnas nullable a `Catalyst`:

```python
grc_thickness_cm3_per_mg: Mapped[Optional[float]] = mapped_column(
    Float, nullable=True, default=None,
    comment="GRC layer thickness (cm3/mg Pt). NULL = no GRC capability."
)
grc_kinetic_constant: Mapped[Optional[float]] = mapped_column(
    Float, nullable=True, default=None,
    comment="H2 recombination kinetic constant. NULL = no GRC capability."
)
```

### 4.2 `app/models/membrane.py`

Agregar 2 columnas NOT NULL a `Membrane`:

```python
f_mass_fraction: Mapped[float] = mapped_column(
    Float, nullable=False, server_default="0.5",
    comment="Fluorine mass fraction (dimensionless). Nafion/PFSA: 0.5."
)
water_content_lambda: Mapped[float] = mapped_column(
    Float, nullable=False, server_default="22.0",
    comment="Water content lambda (mol H2O / mol SO3H). Fully hydrated Nafion: 22."
)
```

### 4.3 `app/engine/cell/echem.py` — `H2_recombination_func`

Firma nueva (elimina `catalyst_name: str`):

```python
def H2_recombination_func(
    grc_thickness_cm3_per_mg: float | None,
    grc_kinetic_constant: float | None,
    flux_H2_inlet: float,
    flux_O2_gen: float,
    Operating_Temperature_K: float,
    add_recombination_catalyst: str,
) -> tuple[float, float]:
```

Lógica:
- `flux_H2_inlet == 0` → `(0.0, 0.0)` (sin crossover, sin efecto GRC)
- `grc_thickness is None` o `grc_kinetic_constant is None` → catalizador sin capacidad GRC. Se devuelve `(pct_before, 0.0 if add_recombination_catalyst == "Yes" else pct_before)`, donde `pct_before = flux_H2_inlet / (flux_H2_inlet + flux_O2_gen * 1000)`.
- Caso normal: usa los parámetros en vez del switch por nombre. Los constantes `_PLAT_SPEC_VOL` y `_ANODE_PRESSURE` desaparecen (los valores ahora vienen del parámetro).

Cyclomatic complexity: 4 (tres ramas: zero_flux, no_grc, normal) — igual que antes.

### 4.4 `app/engine/cell/catalyst.py`

`Catalyst.__init__` recibe 2 parámetros nuevos opcionales:

```python
def __init__(self, ...,
    grc_thickness_cm3_per_mg: float | None = None,
    grc_kinetic_constant: float | None = None,
) -> None:
    ...
    self.grc_thickness_cm3_per_mg: float | None = grc_thickness_cm3_per_mg
    self.grc_kinetic_constant: float | None = grc_kinetic_constant
```

`to_dict()` incluye los 2 campos nuevos.

### 4.5 `app/engine/cell/membrane.py`

`Membrane.__init__` recibe `f_mass_fraction` como parámetro (ya no hardcodeado):

```python
def __init__(self, ...,
    f_mass_fraction: float = 0.5,
    water_content_lambda: float = 22,
) -> None:
    ...
    self.F_mass_fraction: float = f_mass_fraction   # ya no = 0.5 literal
    self.water_content_lambda: float = water_content_lambda
```

`to_dict()` ya retorna `water_content_lambda`; agregar `f_mass_fraction`.

### 4.6 `app/engine/cell/electrolysis_cell.py`

`recombination_method` pasa los atributos del catalizador en vez del nombre:

```python
def recombination_method(self, current_density: float) -> tuple[float, float]:
    flux_H2_inlet, _, flux_O2_gen, _ = self.h2_crossover_method(current_density)
    return H2_recombination_func(
        grc_thickness_cm3_per_mg=self.catalyst_obj.grc_thickness_cm3_per_mg,
        grc_kinetic_constant=self.catalyst_obj.grc_kinetic_constant,
        flux_H2_inlet=flux_H2_inlet,
        flux_O2_gen=flux_O2_gen,
        Operating_Temperature_K=self.operating_temperature_K,
        add_recombination_catalyst=self.add_recombination_catalyst,
    )
```

### 4.7 `app/engine/stages/stage2_cell_design.py`

**`_load_catalyst_from_db`** — agrega los 2 campos GRC:
```python
"grc_thickness_cm3_per_mg": db_data.get("grc_thickness_cm3_per_mg"),
"grc_kinetic_constant": db_data.get("grc_kinetic_constant"),
```

**`_load_membrane_from_db`** — agrega los 2 campos de membrana al retorno (6-tuple):
```python
return (
    name, thickness, density, frr_list,
    float(db_data.get("f_mass_fraction", 0.5)),
    float(db_data.get("water_content_lambda", 22.0)),
)
```

**`run()`** — desestructura la 6-tuple y pasa los valores al constructor de `Membrane` y `Catalyst`:
```python
membrane_name, initial_thickness_cm, membrane_density, frr_list, f_mass_fraction, water_content_lambda = (
    _load_membrane_from_db(membrane_db_data, operating_temperature_k)
)
membrane_obj = Membrane(
    ...,
    f_mass_fraction=f_mass_fraction,
    water_content_lambda=water_content_lambda,
)
...
cat_props = _load_catalyst_from_db(catalyst_db_data)
catalyst_obj = Catalyst(
    ...,
    grc_thickness_cm3_per_mg=cat_props.get("grc_thickness_cm3_per_mg"),
    grc_kinetic_constant=cat_props.get("grc_kinetic_constant"),
)
```

El bloque CSV fallback también debe pasar `f_mass_fraction=0.5` y `water_content_lambda=22` explícitamente (los valores que los CSV siempre tendrían).

### 4.8 `app/engine/plant/state_modeling.py`

No cambia — `plant_state_modeling_func` llama a `electrolysis_cell_obj.recombination_method(cd)`, que internamente ya usa los params del catalizador.

### 4.9 `scripts/generate_cell_golden_snapshots.py` y `scripts/generate_plant_golden_snapshots.py`

Ambos construyen `Catalyst` directamente con parámetros hardcodeados. Agregar:
```python
Catalyst(..., grc_thickness_cm3_per_mg=6e-5, grc_kinetic_constant=2.5)
```
(Iridium values). El `Membrane` no necesita cambio (usa defaults correctos).

## 5. Tests

### 5.1 Actualizar snapshots de golden curves

`scripts/generate_cell_golden_snapshots.py` y `scripts/generate_plant_golden_snapshots.py` deben re-ejecutarse después de los cambios porque la firma de `H2_recombination_func` cambia. Los snapshots de crossover/recombination pueden diferir levemente si el nuevo código path es distinto (aunque los valores de Iridium son iguales a v1).

**Protocolo:**
1. Correr `generate_cell_golden_snapshots.py` — debe reportar 0 mismatches vs refcode v1 (mismos valores, misma firma, mismo resultado para Iridium).
2. Correr `generate_plant_golden_snapshots.py` — idem.
3. Si hay mismatch, abortar e investigar antes de fixar snapshots.

### 5.2 Tests nuevos (unitarios)

`tests/engine/cell/test_grc_properties.py`:
- `test_catalyst_grc_fields_none_by_default` — un Catalyst sin GRC tiene ambos campos `None`.
- `test_recombination_without_grc_returns_same_pct_before_and_after` — cuando GRC es None y `add_recombination_catalyst="No"`, before == after.
- `test_recombination_without_grc_with_grc_yes_returns_zero_after` — cuando GRC es None y `add_recombination_catalyst="Yes"`, after == 0.
- `test_membrane_f_mass_fraction_not_hardcoded` — pasar `f_mass_fraction=0.3` y verificar que `Membrane_degradation_func` recibe ese valor.
- `test_membrane_water_content_lambda_from_constructor` — pasar `water_content_lambda=18` y verificar `conductivity_method` usa ese valor.

### 5.3 Actualizar ground-of-truth tests

`tests/ground_of_truth/test_echem_v2.py`:
- `test_h2_recombination_amplifier_matches_v2` — **debe pasar** después del fix (ya no diverge de v2).
- Actualizar los llamados a `H2_recombination_func` para que usen la nueva firma (pasar `grc_thickness_cm3_per_mg` y `grc_kinetic_constant` en vez de `catalyst_name`).

`tests/ground_of_truth/test_cell_objects_v2.py`:
- `test_recombination_method_matches_v2` — actualizar construcción del `Catalyst` para que incluya los valores GRC de Iridium.

### 5.4 Test de Alembic

- Verificar que la migración corre en dev sin error y que los seed values quedan correctamente en la tabla.
- `docker exec devel_a_lcoh-lcoh-web-1 alembic upgrade head`
- `docker exec devel_a_lcoh-lcoh-web-1 python -c "import asyncio; from app.db import async_session; ..."` — query rápida de los campos nuevos.

## 6. Fuera de alcance

- `Power_supply_efficiency`: ya es param del constructor, sin UI expuesto — no hay valor en moverlo al DB sin wizard.
- `search_cd` j_min/j_max: límites físicos del espacio de operación PEM, constantes del modelo, no propiedades de material.
- UI para editar `f_mass_fraction`, `water_content_lambda`, `grc_*` en el admin de catalizadores/membranas — fuera de este spike.

## 7. Aceptación

- [ ] Migración Alembic limpia en dev.
- [ ] Seed values correctos en DB (`grc_thickness`, `grc_kinetic` para 3 catalizadores).
- [ ] `H2_recombination_func` ya no tiene el parámetro `catalyst_name`.
- [ ] `Catalyst` engine object tiene `grc_thickness_cm3_per_mg` y `grc_kinetic_constant`.
- [ ] `Membrane` engine object usa `f_mass_fraction` y `water_content_lambda` del constructor.
- [ ] Snapshots de golden re-generados con 0 mismatches vs refcode v1.
- [ ] Ground-of-truth: `test_h2_recombination_amplifier_matches_v2` pasa.
- [ ] 5 tests nuevos unitarios pasan.
- [ ] Suite no-E2E completa sin regresiones.

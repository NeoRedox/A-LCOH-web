# Catalyst pricing in DB + centralized engine-data resolver

**Date:** 2026-05-26
**Status:** Design — awaiting user review
**Related:** [`2026-05-25-private-catalysts-membranes-design.md`](./2026-05-25-private-catalysts-membranes-design.md) (introduced the gap), [`2026-05-25-catalog-rls-privacy-backstop-design.md`](./2026-05-25-catalog-rls-privacy-backstop-design.md)

## Problem

A client reported: choosing a different catalyst (specifically a user-created one, "Ru") does **not** affect the cost, while in the reference engine it does.

### Root cause (reproduced empirically)

The private-catalysts feature added physical params + `owner_id` to the `catalysts` table but **no price field**. The cost engine (`stage4_capex.py`) still reads each catalyst's price from a per-catalyst CSV cost library:

```python
catalyst_cost_path = os.path.join(data_path, "Model Database Input", "CAPEX library",
    "Catalyst cost library", f"{catalyst_name} Cost Library.csv")
```

These CSVs exist only for the 3 **system** catalysts (Iridium, Defended Iridium, Amplifier). Selecting a user catalyst like `Establized Ru` raises:

```
FileNotFoundError: .../Catalyst cost library/Establized Ru Cost Library.csv
```

So a user catalyst's price has nowhere to live and never enters the calculation.

### Verified facts

- The engine **does** make catalyst/membrane affect LCOH for system catalysts (Iridium 4.31, Defended Iridium 4.33, Amplifier 4.71 $/kg; verified via both CSV and the production DB path).
- `Electrolyzer_total_CAPEX_USD` / `Installed_CAPEX_per_kW_USD` are catalyst-independent — but this **matches the reference** (formula unchanged since Feb, not touched by the v2 pull, which only fixed `Catalyst.py` BUG-01/BUG-02 — both already present in our port).
- Stage 4 **never** reads a per-type membrane cost (faithful to refcode). Membrane affects only efficiency/LCOH. → **Scope: catalyst only.**

### Cost unit (from refcode)

Each cost library has derivation rows; stage 4 consumes only two values from the `Total` row resolution:

| System catalyst | `cost_usd_per_g` (Total "Cost by gram of catalyst $USD/g") | `recycling_fraction` (`Recycling (-)`, `.iloc[0]`) |
|---|---|---|
| Iridium | 204 | 0.85 |
| Defended Iridium | 204 | 0.8 |
| Amplifier | 90 | 0.95 |

Stage 4 converts: `cost_by_cm2 = cost_usd_per_g / 1000 * initial_loading_mg_per_cm2`, then `* markup (1.3)`; `recycling_fraction` reduces the replacement cost.

## Similar bugs (same class) found

| # | Location | Issue |
|---|---|---|
| 1 | `stage4_capex.py:55` | The reported bug: cost-by-name CSV → `FileNotFoundError` for user catalysts. |
| 2 | `tasks/run_optimization_case.py` | Builds `inputs_by_step` from snapshots, **does not inject** `_catalyst_db_data`/`_membrane_db_data` → user catalyst hits stage-2 CSV fallback → `IndexError`. Optimization crashes. |
| 3 | `tasks/run_step.py` (Celery) | Same missing injection (latent). |
| 4 | `routers/wizard.py` only | The DB→engine injection (~50 lines) lives in exactly one place; missing everywhere else. DRY violation per CLAUDE.md; root cause of #2/#3. |
| 5 | `stage4_capex.py:83` | `if catalyst_name in ["Defended Iridium", ...]` name-coupled special case (reads Amplifier's library). Won't generalize. Documented limitation. |

## Decisions

- **Scope:** catalyst pricing only (no membrane cost; matches refcode).
- **Price required** for user catalysts (enforced at form + resolver fail-closed; DB columns stay nullable to avoid stamping fake prices on existing user rows).
- **Centralize** the DB→engine resolution into a shared service used by wizard + optimization + Celery (fixes #2/#3 in the same change).

## Design

### 1. Schema — additive migration (down_revision `f3e4d5c6b7a8`)

`catalysts` table:
- `cost_usd_per_g FLOAT NULL` — all-in cost per gram of catalyst.
- `recycling_fraction FLOAT NULL` — recovery fraction at replacement.

Migration steps: add columns nullable → backfill 3 system catalysts (table above) → leave nullable. RLS already covers `catalysts`; columns are additive. No destructive ops.

Existing user rows (e.g. `Establized Ru`) stay NULL; the form forces a value on next edit, and the resolver fails closed if a NULL-cost catalyst is used in a run.

### 2. Shared resolver — `app/services/catalog_service.py`

```python
async def resolve_catalyst_engine_data(db, name: str, user) -> dict[str, Any]: ...
async def resolve_membrane_engine_data(db, name: str, user) -> dict[str, Any]: ...
```

- Query: `name == X AND (is_system OR owner_id == user.id)`, `order_by(is_system.asc())` (prefer private on name clash) — same rule as today's wizard code.
- Catalyst dict includes `cost_usd_per_g`, `recycling_fraction`.
- **Fail-closed:** raise `UserFacingError` if not found, or if `cost_usd_per_g`/`recycling_fraction` is NULL ("This catalyst has no price defined — edit it to add a cost before running.").
- Callers replaced to use it: `routers/wizard.py`, `tasks/run_optimization_case.py`, `tasks/run_step.py`.

### 3. Engine

- `app/engine/cell/catalyst.py`: add attributes `cost_usd_per_g: float | None`, `recycling_fraction: float | None` (constructor kwargs, default `None`). Update header complexity comments.
- `app/engine/stages/stage2_cell_design.py`:
  - `_load_catalyst_from_db` returns the two cost fields.
  - `Catalyst(...)` construction passes them.
  - CSV fallback (system, no DB data) leaves them `None` → stage 4 falls back to CSV library (parity).
- `app/engine/stages/stage4_capex.py`:
  - If `catalyst_obj.cost_usd_per_g is not None`: use object's cost + recycling (DB-first).
  - Else: current CSV cost-library read (legacy/parity).
  - `catalyst_markup = 1.3` stays constant (global factor, matches refcode).
  - "Defended Iridium" special case unchanged (name-keyed, system only). Documented limitation: user catalysts cannot use the defender-layer logic.

### 4. UI / service form

- `parse_catalyst_form`: add `cost_usd_per_g`, `recycling_fraction` to required floats; validate `recycling_fraction ∈ [0, 1]` → new `CatalogValidationError("bad_recycling")`.
- Templates `catalysts/form.html` + `admin/catalyst_form.html`: two number inputs (English labels: "Catalyst cost (USD/g)", "Recycling fraction (0–1)"). Error messages rendered from `?error=` (browser-facing standard).
- `save_catalyst` route unchanged (already `setattr`s from parsed dict).

## Data flow

```
catalyst create/edit form ──parse_catalyst_form──▶ catalysts row (cost_usd_per_g, recycling_fraction)
wizard / optimization / celery ──resolve_catalyst_engine_data──▶ _catalyst_db_data{...,cost,recycling}
stage2 ──▶ Catalyst object (carries cost) ──▶ plant_obj
stage4 reads catalyst_obj.cost_usd_per_g ──▶ MEA upfront/replacement ──▶ stage5 LCOH
```

## Error handling

- Missing/NULL cost at run time → `UserFacingError` (wizard: error fragment / redirect with `?error=`; optimization: case fails with logged reason, never silent 0).
- `recycling_fraction` out of `[0,1]` → form validation error.
- No silent error swallowing (CLAUDE.md).

## Testing (EFTDD, fail-first)

- **Unit:** `parse_catalyst_form` accepts cost fields; rejects missing cost; rejects recycling out of range.
- **Unit:** `Catalyst` object carries cost attrs; `resolve_catalyst_engine_data` builds dict with cost; fails closed on NULL/not-found.
- **Parity (regression):** the 3 system catalysts produce **identical** stage-4 numbers DB-cost vs CSV-cost (e.g. Iridium MEA_upfront_plant 859,550; Amplifier 622,750).
- **Integration:** user catalyst with distinct `cost_usd_per_g` → MEA upfront and LCOH change; two different prices → two different costs.
- **Optimization:** `run_optimization_case` with a user catalyst no longer raises (resolver injects data).
- **Migration:** backfill values correct for the 3 system catalysts.

## Pipeline

dev → hml → prod via jpfpipectl gates. Additive migration + system backfill; no destructive operations. Worker must be restarted on deploy (Celery tasks import changed modules — see `feedback_celery_worker_no_autoreload`).

## Out of scope (YAGNI / follow-up)

- Membrane cost (refcode doesn't model it).
- Including MEA/stack cost in `Electrolyzer_total_capex` headline (matches refcode; product decision).
- Generalizing the "Defended Iridium" defender-layer logic to user catalysts.

# LCOH Web Platform — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a web wizard (6-step) that wraps the LCOH scientific engine, with async execution, Postgres persistence, and LaTeX PDF generation.

**Architecture:** FastAPI server-rendered app (Jinja2 + HTMX + Bootstrap 5) backed by PostgreSQL for metadata/state and Docker volumes for large artifacts (parquets). Celery + Redis for async job execution. Scientific engine runs unmodified via re-execution strategy (re-run stages 0..N-1 to execute stage N).

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, Jinja2, HTMX, Bootstrap 5, Celery, Redis, PostgreSQL, Jinja2-LaTeX, pandas, numpy, scipy

**Design doc:** `docs/plans/2026-02-28-lcoh-web-design.md`
**Reference code (read-only):** `base_refcode_doNotModify/`

---

## Phases Overview

| Phase | Name | Tasks | Delivers |
|-------|------|-------|----------|
| 0 | Project Scaffold | 1-4 | Docker, DB, FastAPI skeleton, first route |
| 1 | Engine Adapter | 5-8 | Python wrapper that calls scientific engine per-step |
| 2 | DB Models + Migrations | 9-12 | SQLAlchemy models, Alembic, CRUD |
| 3 | Auth | 13-15 | Login/signup/session middleware |
| 4 | Wizard Core | 16-22 | Step state machine, forms, run/commit, invalidation |
| 5 | Async Execution | 23-26 | Celery worker, job tracking, progress polling |
| 6 | Artifact Storage | 27-29 | Parquet/JSON save/load, volume management |
| 7 | Visualizations | 30-32 | Charts per step (polarization, LCOH, etc.) |
| 8 | PDF Generation | 33-35 | LaTeX template, on-demand generation |
| 9 | Integration + Polish | 36-38 | End-to-end flow, error handling, deploy config |

---

## Phase 0: Project Scaffold

### Task 1: Initialize project structure

**Files:**
- Create: `admin/A_LCOH/app/__init__.py`
- Create: `admin/A_LCOH/app/main.py`
- Create: `admin/A_LCOH/app/config.py`
- Create: `admin/A_LCOH/requirements.txt`
- Create: `admin/A_LCOH/Dockerfile`
- Create: `admin/A_LCOH/.env.example`

**Step 1: Create directory structure**

```bash
mkdir -p /srv/docker/admin/A_LCOH/app/{routers,models,schemas,services,templates,static}
mkdir -p /srv/docker/admin/A_LCOH/app/templates/{layouts,auth,wizard,components}
mkdir -p /srv/docker/admin/A_LCOH/app/static/{css,js}
mkdir -p /srv/docker/admin/A_LCOH/tests
mkdir -p /srv/docker/admin/A_LCOH/alembic
```

**Step 2: Write `requirements.txt`**

```
fastapi==0.115.*
uvicorn[standard]==0.34.*
sqlalchemy[asyncio]==2.0.*
asyncpg==0.30.*
alembic==1.14.*
jinja2==3.1.*
python-multipart==0.0.*
itsdangerous==2.2.*
bcrypt==4.2.*
celery[redis]==5.4.*
redis==5.2.*
httpx==0.28.*
pandas==2.2.*
numpy==2.1.*
scipy==1.14.*
pyarrow==18.*
pytest==8.3.*
pytest-asyncio==0.24.*
```

**Step 3: Write `app/config.py`**

```python
"""Application configuration from environment variables.
Cyclomatic complexity: 1
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from env vars."""

    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://lcoh_user:lcoh_pass@db_postgres:5432/lcoh_db",
    )
    redis_url: str = os.getenv("REDIS_URL", "redis://lcoh-redis:6379/0")
    secret_key: str = os.getenv("SECRET_KEY", "change-me-in-production")
    artifacts_path: str = os.getenv("ARTIFACTS_PATH", "/data/artifacts")
    engine_base_path: str = os.getenv("ENGINE_BASE_PATH", "/app/engine")
    debug: bool = os.getenv("DEBUG", "false").lower() == "true"
    session_max_age: int = int(os.getenv("SESSION_MAX_AGE", "86400"))


settings = Settings()
```

**Step 4: Write `app/main.py`**

```python
"""FastAPI application entrypoint.
Cyclomatic complexity: 1
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings

app = FastAPI(title="LCOH Web Platform", docs_url="/docs" if settings.debug else None)

app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, max_age=settings.session_max_age)

app.mount("/static", StaticFiles(directory="app/static"), name="static")

templates = Jinja2Templates(directory="app/templates")


@app.get("/health")
async def health() -> dict[str, str]:
    """Health check endpoint.
    Cyclomatic complexity: 1
    """
    return {"status": "ok"}
```

**Step 5: Write `.env.example`**

```
DATABASE_URL=postgresql+asyncpg://lcoh_user:lcoh_pass@db_postgres:5432/lcoh_db
REDIS_URL=redis://lcoh-redis:6379/0
SECRET_KEY=change-me-in-production
ARTIFACTS_PATH=/data/artifacts
ENGINE_BASE_PATH=/app/engine
DEBUG=true
SESSION_MAX_AGE=86400
```

**Step 6: Commit**

```bash
git add admin/A_LCOH/app/ admin/A_LCOH/requirements.txt admin/A_LCOH/.env.example admin/A_LCOH/tests/
git commit -m "feat(lcoh): scaffold project structure with FastAPI skeleton"
```

---

### Task 2: Dockerfile + docker-compose

**Files:**
- Create: `admin/A_LCOH/Dockerfile`
- Create: `admin/A_LCOH/docker-compose.yml`
- Create: `admin/A_LCOH/docker-compose.dev.yml`

**Step 1: Write Dockerfile**

```dockerfile
FROM python:3.12-slim

# LaTeX for PDF generation (minimal)
RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-latex-base texlive-latex-recommended texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Engine code is mounted or copied at build time
# Model Database Input is mounted as volume

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Step 2: Write `docker-compose.dev.yml`** (for development in admin/)

```yaml
services:
  lcoh-web:
    build:
      context: .
      dockerfile: Dockerfile
    ports:
      - "6010:8000"
    environment:
      - DATABASE_URL=postgresql+asyncpg://lcoh_user:lcoh_pass@db_postgres:5432/lcoh_db
      - REDIS_URL=redis://lcoh-redis:6379/0
      - SECRET_KEY=dev-secret-key-change-in-prod
      - ARTIFACTS_PATH=/data/artifacts
      - ENGINE_BASE_PATH=/app/base_refcode_doNotModify
      - DEBUG=true
    volumes:
      - ./app:/app/app
      - ./base_refcode_doNotModify:/app/base_refcode_doNotModify:ro
      - lcoh_artifacts:/data/artifacts
    networks:
      - neoredox_net
    depends_on:
      - lcoh-redis

  lcoh-worker:
    build:
      context: .
      dockerfile: Dockerfile
    command: celery -A app.worker worker --loglevel=info --concurrency=2
    environment:
      - DATABASE_URL=postgresql+asyncpg://lcoh_user:lcoh_pass@db_postgres:5432/lcoh_db
      - REDIS_URL=redis://lcoh-redis:6379/0
      - ARTIFACTS_PATH=/data/artifacts
      - ENGINE_BASE_PATH=/app/base_refcode_doNotModify
    volumes:
      - ./app:/app/app
      - ./base_refcode_doNotModify:/app/base_refcode_doNotModify:ro
      - lcoh_artifacts:/data/artifacts
    networks:
      - neoredox_net
    depends_on:
      - lcoh-redis

  lcoh-redis:
    image: redis:7-alpine
    networks:
      - neoredox_net
    volumes:
      - lcoh_redis_data:/data

volumes:
  lcoh_artifacts:
    name: neoredox_apps_lcoh_artifacts
  lcoh_redis_data:
    name: neoredox_apps_lcoh_redis_data

networks:
  neoredox_net:
    external: true
```

**Step 3: Verify compose parses**

Run: `cd /srv/docker/admin/A_LCOH && docker compose -f docker-compose.dev.yml config --quiet`
Expected: no errors

**Step 4: Commit**

```bash
git add admin/A_LCOH/Dockerfile admin/A_LCOH/docker-compose.dev.yml
git commit -m "feat(lcoh): add Dockerfile and dev compose with Redis"
```

---

### Task 3: Create `lcoh_db` in existing Postgres

**Step 1: Create database and user**

```bash
docker exec neoredox_postgres-postgres-1 psql -U nr_superuser -d postgres -c "
  CREATE USER lcoh_user WITH PASSWORD 'lcoh_pass';
  CREATE DATABASE lcoh_db OWNER lcoh_user;
  GRANT ALL PRIVILEGES ON DATABASE lcoh_db TO lcoh_user;
"
```

> NOTE: Credentials MUST be changed before production. Use env vars from `.env`.

**Step 2: Verify connection**

```bash
docker exec neoredox_postgres-postgres-1 psql -U lcoh_user -d lcoh_db -c "SELECT 1;"
```

Expected: returns `1`

**Step 3: No commit needed** (DB state, not code)

---

### Task 4: Alembic setup + first migration

**Files:**
- Create: `admin/A_LCOH/alembic.ini`
- Create: `admin/A_LCOH/alembic/env.py`
- Create: `admin/A_LCOH/alembic/versions/` (empty dir)

**Step 1: Write `alembic.ini`**

```ini
[alembic]
script_location = alembic
sqlalchemy.url = postgresql+asyncpg://lcoh_user:lcoh_pass@db_postgres:5432/lcoh_db

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARN
handlers = console

[logger_sqlalchemy]
level = WARN
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
```

**Step 2: Write `alembic/env.py`**

This will be the async Alembic env. The exact implementation depends on SQLAlchemy models (Task 9). Create a placeholder now:

```python
"""Alembic environment configuration.
Cyclomatic complexity: 3
"""
from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Will be imported after models are created in Task 9
# from app.models.base import Base
# target_metadata = Base.metadata
target_metadata = None


def run_migrations_offline() -> None:
    """Run migrations in offline mode.
    Cyclomatic complexity: 1
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:  # type: ignore[no-untyped-def]
    """Run migrations with connection.
    Cyclomatic complexity: 1
    """
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations in async mode.
    Cyclomatic complexity: 1
    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in online mode.
    Cyclomatic complexity: 1
    """
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

**Step 3: Create versions directory**

```bash
mkdir -p /srv/docker/admin/A_LCOH/alembic/versions
touch /srv/docker/admin/A_LCOH/alembic/versions/.gitkeep
```

**Step 4: Commit**

```bash
git add admin/A_LCOH/alembic.ini admin/A_LCOH/alembic/
git commit -m "feat(lcoh): add Alembic async setup"
```

---

## Phase 1: Engine Adapter

> This phase wraps the scientific engine in a clean Python interface callable from the web app,
> without modifying `base_refcode_doNotModify/`.

### Task 5: Engine adapter — step executor interface

**Files:**
- Create: `admin/A_LCOH/app/engine/__init__.py`
- Create: `admin/A_LCOH/app/engine/executor.py`
- Test: `admin/A_LCOH/tests/test_engine_executor.py`

**Step 1: Write the failing test**

```python
"""Tests for engine executor interface.
These tests validate the adapter layer, NOT the scientific engine itself.
The scientific engine is treated as a black box.
"""
import pytest
from app.engine.executor import StepExecutor, StepResult


def test_step_executor_validates_step_range():
    """Step number must be 1-6."""
    executor = StepExecutor(engine_base_path="/tmp/fake")
    with pytest.raises(ValueError, match="step_number must be between 1 and 6"):
        executor.run_step(step_number=0, inputs_by_step={})


def test_step_executor_validates_missing_prior_inputs():
    """Running step 3 requires committed inputs for steps 1 and 2."""
    executor = StepExecutor(engine_base_path="/tmp/fake")
    with pytest.raises(ValueError, match="Missing committed inputs for steps"):
        executor.run_step(step_number=3, inputs_by_step={1: {"some": "data"}})


def test_step_result_structure():
    """StepResult must have output_summary and artifacts."""
    result = StepResult(output_summary={"kpi": 1.0}, artifacts={"file.parquet": b"data"})
    assert result.output_summary["kpi"] == 1.0
    assert "file.parquet" in result.artifacts
```

**Step 2: Run test to verify it fails**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_engine_executor.py -v`
Expected: FAIL (module not found)

**Step 3: Write minimal implementation**

```python
"""Engine executor adapter.
Wraps the scientific engine (base_refcode_doNotModify) in a clean interface.
Does NOT modify the scientific code — only calls it.

Cyclomatic complexity: see per-method annotations.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class StepResult:
    """Result from executing a single step.
    Cyclomatic complexity: 1
    """

    output_summary: dict[str, Any]
    artifacts: dict[str, bytes] = field(default_factory=dict)


class StepExecutor:
    """Adapter between web app and scientific engine.

    Strategy: re-execute stages 0..N-1 with committed inputs,
    then execute stage N to produce fresh results.
    This avoids serializing mutable Python objects between steps.

    Cyclomatic complexity: see per-method annotations.
    """

    VALID_STEPS: range = range(1, 7)

    def __init__(self, engine_base_path: str) -> None:
        """Initialize with path to engine code root.
        Cyclomatic complexity: 1
        """
        self._engine_base_path = engine_base_path

    def run_step(
        self,
        step_number: int,
        inputs_by_step: dict[int, dict[str, Any]],
    ) -> StepResult:
        """Execute a single step, re-running prior steps internally.

        Args:
            step_number: Which step to execute (1-6).
            inputs_by_step: Dict mapping step_number -> committed inputs for that step.
                            Must contain entries for all steps 1..step_number.

        Returns:
            StepResult with output_summary (small, goes to DB) and artifacts (large, goes to volume).

        Cyclomatic complexity: 3
        """
        if step_number not in self.VALID_STEPS:
            msg = f"step_number must be between 1 and 6, got {step_number}"
            raise ValueError(msg)

        required_prior = set(range(1, step_number))
        provided = set(inputs_by_step.keys())
        missing = required_prior - provided
        if missing:
            msg = f"Missing committed inputs for steps: {sorted(missing)}"
            raise ValueError(msg)

        # TODO 2026-02-28: Implement actual engine calls.
        # Inputs: inputs_by_step (dict of step_number -> input dict)
        # Outputs: StepResult with output_summary and artifacts dict
        # Must call base_refcode_doNotModify stages 0..step_number sequentially.
        raise NotImplementedError("Engine integration pending — requires Model Database Input files")
```

**Step 4: Run tests to verify they pass (first 2 pass, 3rd passes by construction)**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_engine_executor.py -v`
Expected: 3 PASS

**Step 5: Commit**

```bash
git add admin/A_LCOH/app/engine/ admin/A_LCOH/tests/test_engine_executor.py
git commit -m "feat(lcoh): add engine executor adapter with validation"
```

---

### Task 6: Engine adapter — build API_input from step inputs

**Files:**
- Create: `admin/A_LCOH/app/engine/input_builder.py`
- Test: `admin/A_LCOH/tests/test_input_builder.py`

**Step 1: Write the failing test**

```python
"""Tests for API_input builder.
Validates that web form inputs are correctly mapped to the engine's API_input format.
"""
from app.engine.input_builder import build_api_input


def test_build_api_input_step1_generated():
    inputs_by_step = {
        1: {
            "used_power_profile": "Generated",
            "power_profile_type": "PV",
            "plant_design_capacity_kw": 3500,
            "generated_capacity_factor": 0.25,
            "electricity_price_usd_kwh": 0.03,
        },
    }
    api_input = build_api_input(inputs_by_step, up_to_step=1)
    assert api_input["stage_1_power_profile"]["used_power_profile"] == "Generated"
    assert api_input["stage_1_power_profile"]["plant_design_capacity_kw"] == 3500
    assert "stage_0_session" in api_input


def test_build_api_input_step5_full():
    inputs_by_step = {
        1: {"used_power_profile": "Generated", "power_profile_type": "Constant",
            "plant_design_capacity_kw": 1000, "generated_capacity_factor": 1.0,
            "electricity_price_usd_kwh": 0.05},
        2: {"operating_temperature_C": 80, "membrane_name": "Gore 80",
            "catalyst_name": "Iridium", "initial_loading_mg_per_cm2": 2,
            "cathode_pressure_bar": 30, "add_recombination_catalyst": "Yes"},
        3: {"electrode_area_cm2": 1000, "n_cells_per_stack": 80,
            "n_stacks_per_train": 10, "n_trains": 1,
            "plant_pressure_target_bar": 100},
        4: {},
        5: {"electrolyzer_lifetime_years": 25, "stack_replacement_downtime_h": 48,
            "selling_price_hydrogen_USD_per_kg": 15, "discount_rate": 0.08,
            "efficiency_degradation_percentage_of_EOL": 0.1},
    }
    api_input = build_api_input(inputs_by_step, up_to_step=5)
    assert api_input["stage_5_LCOH_scenario"]["discount_rate"] == 0.08
    assert api_input["stage_4_capex"] is None
```

**Step 2: Run test to verify it fails**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_input_builder.py -v`
Expected: FAIL

**Step 3: Write implementation**

```python
"""Builds the engine's API_input dict from web form inputs.

Maps step-number-keyed inputs to the engine's expected stage-keyed format.
Cyclomatic complexity: 2
"""
from __future__ import annotations

from typing import Any


# Mapping from step number to engine's API_input key
_STEP_TO_KEY: dict[int, str] = {
    1: "stage_1_power_profile",
    2: "stage_2_cell_design",
    3: "stage_3_plant_design",
    4: "stage_4_capex",
    5: "stage_5_LCOH_scenario",
}


def build_api_input(
    inputs_by_step: dict[int, dict[str, Any]],
    up_to_step: int,
    session_id: str = "web_session",
) -> dict[str, Any]:
    """Build engine-compatible API_input from wizard step inputs.

    Args:
        inputs_by_step: Dict mapping step_number -> input dict from web forms.
        up_to_step: Include inputs for steps 1..up_to_step.
        session_id: Session identifier for stage 0.

    Returns:
        Dict matching the engine's API_input format.

    Cyclomatic complexity: 2
    """
    api_input: dict[str, Any] = {
        "stage_0_session": {"session_id": session_id},
    }

    for step_num in range(1, up_to_step + 1):
        key = _STEP_TO_KEY.get(step_num)
        if key is None:
            continue
        step_inputs = inputs_by_step.get(step_num, {})
        api_input[key] = step_inputs if step_inputs else None

    return api_input
```

**Step 4: Run tests**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_input_builder.py -v`
Expected: 2 PASS

**Step 5: Commit**

```bash
git add admin/A_LCOH/app/engine/input_builder.py admin/A_LCOH/tests/test_input_builder.py
git commit -m "feat(lcoh): add API_input builder from wizard step inputs"
```

---

### Task 7: Engine adapter — output extractor per step

**Files:**
- Create: `admin/A_LCOH/app/engine/output_extractor.py`
- Test: `admin/A_LCOH/tests/test_output_extractor.py`

> This module takes the raw engine output (dicts with nested data, large DataFrames)
> and splits it into: (a) output_summary (small, for DB JSONB) and (b) artifact bytes (parquets, for volume).

**Step 1: Write the failing test**

```python
"""Tests for output extractor."""
from app.engine.output_extractor import extract_step_output


def test_extract_step1_output():
    """Step 1 raw output should produce summary + parquet artifact."""
    raw_results = {
        "representative_length_h": 24,
        "profile_time_interval_h": 1,
        "max_power_kw": 3500.0,
        "operation_data": [(0, 0, -1, 0.0, 0.03), (1, 1, -1, 100.0, 0.03)],
    }
    summary, artifacts = extract_step_output(step_number=1, raw_results=raw_results)
    assert summary["max_power_kw"] == 3500.0
    assert "operation_data.parquet" in artifacts
    assert isinstance(artifacts["operation_data.parquet"], bytes)


def test_extract_step4_output_no_artifacts():
    """Step 4 (CAPEX) is small enough to live entirely in summary."""
    raw_results = {
        "MEA_upfront_costs": {"cost": 1000},
        "Plant_installed_cost": {"total": 50000},
    }
    summary, artifacts = extract_step_output(step_number=4, raw_results=raw_results)
    assert summary["MEA_upfront_costs"]["cost"] == 1000
    assert len(artifacts) == 0
```

**Step 2: Run test to verify it fails**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_output_extractor.py -v`
Expected: FAIL

**Step 3: Write implementation**

```python
"""Extracts output_summary (for DB) and artifact bytes (for volume) from engine output.

Each step produces different data shapes. This module normalizes them.
Cyclomatic complexity: 7 (one branch per step)
"""
from __future__ import annotations

import io
import json
from typing import Any

import pandas as pd


def extract_step_output(
    step_number: int,
    raw_results: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract summary and artifacts from raw engine output.

    Args:
        step_number: Which step produced this output (1-6).
        raw_results: Raw dict from the engine stage function.

    Returns:
        Tuple of (output_summary for DB, artifacts dict of filename -> bytes).

    Cyclomatic complexity: 7
    """
    extractors = {
        1: _extract_step1,
        2: _extract_step2,
        3: _extract_step3,
        4: _extract_step4,
        5: _extract_step5,
        6: _extract_step6,
    }
    extractor = extractors.get(step_number)
    if extractor is None:
        msg = f"No extractor for step {step_number}"
        raise ValueError(msg)
    return extractor(raw_results)


def _df_to_parquet_bytes(df: pd.DataFrame) -> bytes:
    """Serialize DataFrame to parquet bytes.
    Cyclomatic complexity: 1
    """
    buf = io.BytesIO()
    df.to_parquet(buf, index=False, engine="pyarrow")
    return buf.getvalue()


def _extract_step1(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Step 1: Power Profile.
    Cyclomatic complexity: 1
    """
    columns = ["Operation time (h)", "Time of the day (h)", "month",
               "Power input (kW)", "Price of electricity ($USD/kWh)"]
    df = pd.DataFrame(raw["operation_data"], columns=columns)

    summary = {
        "representative_length_h": raw["representative_length_h"],
        "profile_time_interval_h": raw["profile_time_interval_h"],
        "max_power_kw": raw["max_power_kw"],
        "avg_power_kw": float(df["Power input (kW)"].mean()),
        "n_rows": len(df),
    }
    artifacts = {"operation_data.parquet": _df_to_parquet_bytes(df)}
    return summary, artifacts


def _extract_step2(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Step 2: Cell Design.
    Cyclomatic complexity: 1
    """
    output = raw.get("output", raw)
    pol_df = pd.DataFrame(output["polarization_curve"])
    cross_df = pd.DataFrame(output["crossover_curve"])

    summary = {
        "membrane": output.get("membrane", {}),
        "catalyst": output.get("catalyst", {}),
        "electrolysis_cell": output.get("electrolysis_cell", {}),
    }
    artifacts = {
        "polarization_curve.parquet": _df_to_parquet_bytes(pol_df),
        "crossover_curve.parquet": _df_to_parquet_bytes(cross_df),
    }
    return summary, artifacts


def _extract_step3(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Step 3: Plant Design. Separates BOP from modeling data.
    Cyclomatic complexity: 2
    """
    model_data = raw["Model_data"]
    df = pd.DataFrame(model_data)

    bop_col = "BOP energy and mass balances"
    bop_data: dict[str, Any] = {}
    if bop_col in df.columns:
        bop_data = {str(i): row for i, row in enumerate(df[bop_col].tolist())}
        df = df.drop(columns=[bop_col])

    summary = raw.get("accumulated_data", {})
    if "BOL_yearly_hydrogen_production" in raw:
        summary["BOL_yearly_hydrogen_production"] = raw["BOL_yearly_hydrogen_production"]

    artifacts: dict[str, bytes] = {
        "modeling_data.parquet": _df_to_parquet_bytes(df),
    }
    if bop_data:
        artifacts["bop_streams.json"] = json.dumps(bop_data, default=str).encode()

    return summary, artifacts


def _extract_step4(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Step 4: CAPEX. Small enough for DB only.
    Cyclomatic complexity: 1
    """
    return raw, {}


def _extract_step5(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Step 5: LCOH Scenario.
    Cyclomatic complexity: 1
    """
    lcoh_calc = raw.get("LCOH_calculation", {})
    lcoh_df = pd.DataFrame(lcoh_calc.get("LCOH_data", []))
    model_df = pd.DataFrame(raw.get("Model_data", []))

    summary = {
        "lcoh_usd_per_kg": lcoh_calc.get("LCOH ($USD/kg)"),
        "contributions": lcoh_calc.get("contributions_dict", {}),
    }

    artifacts: dict[str, bytes] = {}
    if not lcoh_df.empty:
        artifacts["lcoh_yearly.parquet"] = _df_to_parquet_bytes(lcoh_df)
    if not model_df.empty:
        # Drop BOP column if present (same as step 3)
        bop_col = "BOP energy and mass balances"
        if bop_col in model_df.columns:
            model_df = model_df.drop(columns=[bop_col])
        artifacts["operation_log.parquet"] = _df_to_parquet_bytes(model_df)

    return summary, artifacts


def _extract_step6(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Step 6: Consolidation. Produces scenario_results.json.
    Cyclomatic complexity: 1
    """
    artifacts = {
        "scenario_results.json": json.dumps(raw, default=str, indent=2).encode(),
    }
    return {"status": "consolidated"}, artifacts
```

**Step 4: Run tests**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_output_extractor.py -v`
Expected: 2 PASS

**Step 5: Commit**

```bash
git add admin/A_LCOH/app/engine/output_extractor.py admin/A_LCOH/tests/test_output_extractor.py
git commit -m "feat(lcoh): add output extractor with BOP separation"
```

---

### Task 8: Engine adapter — integration test with real engine (BLOCKED)

> **BLOCKED BY:** Missing `Model Database Input/` directory.
> This task cannot be implemented until José Pablo uploads the data files.
> When available, write an integration test that runs `StepExecutor.run_step(1, ...)` with real data
> and validates output structure.

**Placeholder test file:**

```python
"""Integration tests for engine executor with real scientific code.
BLOCKED: Requires Model Database Input files.
TODO 2026-02-28: Implement when data files are uploaded.
    Inputs: StepExecutor with real engine_base_path
    Outputs: StepResult with valid operation_data parquet
"""
import pytest

pytestmark = pytest.mark.skip(reason="Blocked: Model Database Input not available")


def test_run_step1_with_real_engine():
    pass


def test_run_step1_through_5_full_scenario():
    pass
```

---

## Phase 2: DB Models + Migrations

### Task 9: SQLAlchemy models

**Files:**
- Create: `admin/A_LCOH/app/models/__init__.py`
- Create: `admin/A_LCOH/app/models/base.py`
- Create: `admin/A_LCOH/app/models/user.py`
- Create: `admin/A_LCOH/app/models/session.py`
- Create: `admin/A_LCOH/app/models/scenario.py`
- Create: `admin/A_LCOH/app/models/scenario_step.py`
- Create: `admin/A_LCOH/app/models/job.py`
- Create: `admin/A_LCOH/app/models/artifact.py`
- Test: `admin/A_LCOH/tests/test_models.py`

**Step 1: Write `app/models/base.py`**

```python
"""SQLAlchemy declarative base and common mixins.
Cyclomatic complexity: 1
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    """Adds created_at and updated_at columns.
    Cyclomatic complexity: 1
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class UUIDPrimaryKeyMixin:
    """Adds UUID primary key.
    Cyclomatic complexity: 1
    """

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
```

**Step 2: Write each model file** (following the schema from the design doc exactly)

Each model maps 1:1 to the SQL from the design doc. I won't repeat the full SQL here — the models follow standard SQLAlchemy 2.0 mapped_column patterns with:
- `User`: email, password_hash, display_name, plan_type, is_active
- `Session`: user_id FK, name, description
- `Scenario`: user_id FK, session_id FK, name, status, current_step, method_version, KPI columns
- `ScenarioStep`: scenario_id FK, step_number, status, input_draft/snapshot JSONB, output_summary JSONB, commit_hash
- `Job`: scenario_id FK, step_id FK, job_type, status, celery_task_id
- `Artifact`: scenario_id FK, step_id FK, artifact_type, file_path, is_current

**Step 3: Write `app/models/__init__.py`** (re-exports all models)

```python
"""SQLAlchemy models re-export.
Cyclomatic complexity: 1
"""
from app.models.artifact import Artifact
from app.models.base import Base
from app.models.job import Job
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session import Session
from app.models.user import User

__all__ = ["Base", "User", "Session", "Scenario", "ScenarioStep", "Job", "Artifact"]
```

**Step 4: Update `alembic/env.py`** to import `target_metadata = Base.metadata`

**Step 5: Generate first migration inside container**

```bash
cd /srv/docker/admin/A_LCOH
# Run inside lcoh-web container:
docker compose -f docker-compose.dev.yml run --rm lcoh-web \
    alembic revision --autogenerate -m "initial schema"
```

**Step 6: Apply migration**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web alembic upgrade head
```

**Step 7: Commit**

```bash
git add admin/A_LCOH/app/models/ admin/A_LCOH/alembic/
git commit -m "feat(lcoh): add SQLAlchemy models and initial migration"
```

---

### Task 10: Database session factory

**Files:**
- Create: `admin/A_LCOH/app/db.py`

**Step 1: Write DB session factory**

```python
"""Async database session factory.
Cyclomatic complexity: 2
"""
from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, echo=settings.debug)

async_session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields a DB session.
    Cyclomatic complexity: 2
    """
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
```

**Step 2: Commit**

```bash
git add admin/A_LCOH/app/db.py
git commit -m "feat(lcoh): add async DB session factory"
```

---

### Task 11-12: CRUD services for scenarios and steps

> Standard CRUD layer. Create `app/services/scenario_service.py` and `app/services/step_service.py`
> with functions: `create_scenario()`, `get_scenario()`, `list_user_scenarios()`,
> `update_step_status()`, `commit_step()`, `invalidate_subsequent_steps()`.
> Each function is async, takes `AsyncSession`, follows repository pattern.
> Tests use an in-memory SQLite or test Postgres.

---

## Phase 3: Auth

### Task 13-15: Auth routes + middleware

> Standard session-based auth. Create:
> - `app/services/auth_service.py` — `register_user()`, `authenticate_user()`, `get_current_user()`
> - `app/routers/auth.py` — `POST /auth/signup`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/login` (form)
> - `app/middleware/auth.py` — `require_auth` dependency that reads session cookie
> - Templates: `auth/login.html`, `auth/signup.html`

---

## Phase 4: Wizard Core

### Task 16: Base layout + stepper component

**Files:**
- Create: `admin/A_LCOH/app/templates/layouts/base.html`
- Create: `admin/A_LCOH/app/templates/components/stepper.html`
- Create: `admin/A_LCOH/app/static/css/app.css`

> Base layout with Bootstrap 5 CDN, HTMX CDN, sidebar stepper component.
> Stepper receives `steps` list (step_number, label, status) and renders badges:
> locked=green checkmark, running=spinner, dirty=yellow pencil, needs_rerun=orange warning,
> error=red X, disabled=gray lock, available/ready_to_commit=blue dot.

---

### Task 17: Dashboard + session/scenario CRUD routes

**Files:**
- Create: `admin/A_LCOH/app/routers/dashboard.py`
- Create: `admin/A_LCOH/app/templates/dashboard.html`
- Create: `admin/A_LCOH/app/templates/session_detail.html`

> Routes: `GET /` (dashboard), `POST /sessions`, `GET /sessions/{id}`, `POST /sessions/{id}/scenarios`
> Dashboard shows: list of sessions, create button. Session detail shows: list of scenarios, create button.

---

### Task 18: Wizard router — step navigation

**Files:**
- Create: `admin/A_LCOH/app/routers/wizard.py`
- Create: `admin/A_LCOH/app/templates/wizard/layout.html`
- Create: `admin/A_LCOH/app/templates/wizard/step1.html` through `step6.html`

> Routes:
> - `GET /scenarios/{id}/steps/{n}` — render step form + results (if committed)
> - Step templates extend wizard/layout.html which includes the stepper sidebar.
> - Each step template has: form inputs, "Run Step" button (HTMX POST), results area, "Commit & Next" button.

---

### Task 19: Step forms — Step 1 (Power Profile) with CSV upload

**Files:**
- Modify: `admin/A_LCOH/app/templates/wizard/step1.html`
- Modify: `admin/A_LCOH/app/routers/wizard.py`

> Step 1 form: radio (Generated/Customized), conditional fields.
> If Customized: file upload input. File saved to artifacts volume.
> HTMX: form submission saves `input_draft` to DB without running.

---

### Task 20: Step forms — Steps 2-5

> Each step gets its form template with appropriate inputs.
> Step 2: dropdowns for membrane_name/catalyst_name (values from Model Database CSV headers), number fields.
> Step 3: number fields for area, cells, stacks, trains, pressure.
> Step 4: "Using default model" (no form, just info display).
> Step 5: number fields for lifetime, downtime, selling price, discount rate, degradation.

---

### Task 21: Run Step endpoint

**Files:**
- Modify: `admin/A_LCOH/app/routers/wizard.py`

> Route: `POST /scenarios/{id}/steps/{n}/run`
> Logic:
> 1. Read `input_draft` for current step + `input_snapshot` for all prior locked steps.
> 2. For steps 1-4: call `StepExecutor.run_step()` synchronously (fast, <2s).
> 3. For step 5: dispatch Celery task (see Phase 5).
> 4. Save `output_summary` to `scenario_steps`.
> 5. Save artifacts to volume + `artifacts` table.
> 6. Set step status to `ready_to_commit`.
> 7. Return HTMX partial with results.

---

### Task 22: Commit Step + invalidation cascade

**Files:**
- Modify: `admin/A_LCOH/app/routers/wizard.py`
- Modify: `admin/A_LCOH/app/services/step_service.py`

> Route: `POST /scenarios/{id}/steps/{n}/commit`
> Logic:
> 1. Copy `input_draft` → `input_snapshot`, compute `commit_hash`.
> 2. Set step status to `locked`, set `committed_at`.
> 3. Set step N+1 to `available`.
> 4. If step was previously `locked` (re-commit): invalidate steps N+1..6 → `needs_rerun`.
> 5. Mark invalidated artifacts as `is_current=false`.
> 6. Return HTMX: redirect to step N+1 or refresh stepper.

---

## Phase 5: Async Execution (Celery)

### Task 23: Celery app setup

**Files:**
- Create: `admin/A_LCOH/app/worker.py`

> Celery app configured with Redis broker from `settings.redis_url`.
> Task autodiscovery from `app.tasks`.

---

### Task 24: Run Step 5 as Celery task

**Files:**
- Create: `admin/A_LCOH/app/tasks/run_step.py`

> Celery task `run_step_task(scenario_id, step_number)`:
> 1. Load inputs from DB (sync SQLAlchemy for Celery worker).
> 2. Call `StepExecutor.run_step()`.
> 3. Save results to DB + volume.
> 4. Update step status.

---

### Task 25: Progress polling endpoint

**Files:**
- Modify: `admin/A_LCOH/app/routers/wizard.py`

> Route: `GET /scenarios/{id}/steps/{n}/status` (HTMX polling)
> Returns partial HTML: spinner + progress message while `running`, results when `ready_to_commit`.
> HTMX: `hx-trigger="every 3s"` on the results container while step is running.

---

### Task 26: Job tracking

**Files:**
- Modify: `admin/A_LCOH/app/services/step_service.py`

> On run: create `Job` row with `celery_task_id`. On completion: update `Job` with runtime, status.
> On failure: set step to `error`, save error_message.

---

## Phase 6: Artifact Storage

### Task 27-29: Artifact save/load service

**Files:**
- Create: `admin/A_LCOH/app/services/artifact_service.py`

> Functions: `save_artifact(scenario_id, step_number, filename, data_bytes)` → saves to volume + DB row.
> `load_artifact(artifact_id)` → reads from volume, returns bytes.
> `invalidate_artifacts(scenario_id, from_step)` → marks `is_current=false`.
> Volume path: `{ARTIFACTS_PATH}/{scenario_id}/step_{n}/{filename}`.

---

## Phase 7: Visualizations

### Task 30-32: Chart rendering per step

> Use server-side chart generation (matplotlib → SVG/PNG embedded in HTML) or
> client-side with a lightweight JS chart library (Chart.js via CDN).
>
> Charts needed:
> - Step 1: Power profile line chart (time vs kW)
> - Step 2: Polarization curve (current density vs voltage), Crossover curve
> - Step 3: Daily operation profile (stacked areas: stacks, BOP, compression)
> - Step 5: LCOH per year (bar chart), contribution breakdown (stacked bar)
>
> Recommendation: Chart.js client-side. Data passed as JSON in `<script>` tags from Jinja2.
> Each step template includes a `<canvas>` and chart init script.

---

## Phase 8: PDF Generation

### Task 33: LaTeX template

**Files:**
- Create: `admin/A_LCOH/app/templates/pdf/report.tex`

> Jinja2-flavored LaTeX template. Uses `\VAR{lcoh_value}` syntax (custom Jinja2 env with LaTeX-safe delimiters).
> Sections: Title page, Executive Summary, Inputs, Results per step, LCOH breakdown, Disclaimers.

---

### Task 34: PDF generation service

**Files:**
- Create: `admin/A_LCOH/app/services/pdf_service.py`

> Function: `generate_pdf(scenario_id)` → bytes
> 1. Load scenario data from DB (KPIs, inputs, output_summaries).
> 2. Render LaTeX template with Jinja2 (custom env: `block_start_string='\BLOCK{'`, `variable_start_string='\VAR{'`).
> 3. Write rendered .tex to temp dir.
> 4. Run `pdflatex` via subprocess.
> 5. Read resulting .pdf, return bytes.
> 6. Clean up temp dir.

---

### Task 35: PDF download endpoint

**Files:**
- Modify: `admin/A_LCOH/app/routers/wizard.py`

> Route: `GET /scenarios/{id}/pdf`
> Calls `generate_pdf()`, returns `StreamingResponse` with `content-disposition: attachment`.

---

## Phase 9: Integration + Polish

### Task 36: End-to-end smoke test

> Manual test: create user → create session → create scenario → fill all 6 steps → run → download PDF.
> Document any issues found.

---

### Task 37: Error handling + edge cases

> - Network errors during Celery task → retry with backoff (max 3 attempts)
> - Invalid CSV upload → user-friendly error message in step 1
> - Engine computation error → step goes to `error` status with message
> - Session expiry → redirect to login
> - Concurrent access to same scenario → DB-level locking on `scenario_steps` row

---

### Task 38: Production docker-compose + ingress config

**Files:**
- Create: `tenants/neoredox/02-apps/lcoh/docker-compose.yml`
- Modify: `shared/ingress/neoredox/conf.d/neoredox.conf` (add lcoh route)

> Production compose: no volume mounts for code (COPY in Dockerfile), env vars from `compose-env/`.
> Ingress: `lcoh.neoredox.zt` → `lcoh-web:8000`.

---

## Dependencies Graph

```
Phase 0 (scaffold) ──→ Phase 1 (engine adapter)
       │                       │
       ├──→ Phase 2 (DB) ─────┤
       │         │             │
       │         ├──→ Phase 3 (auth)
       │         │             │
       │         └──→ Phase 4 (wizard) ──→ Phase 5 (async)
       │                                        │
       │                                        ├──→ Phase 6 (artifacts)
       │                                        │
       │                                        ├──→ Phase 7 (charts)
       │                                        │
       │                                        └──→ Phase 8 (PDF)
       │
       └──────────────────────────────────────→ Phase 9 (integration)
```

## Blocked Items

| Item | Blocked by | Impact |
|------|-----------|--------|
| Task 8 (engine integration test) | Model Database Input files not uploaded | Cannot validate engine adapter end-to-end |
| Task 21 (Run Step with real engine) | Same | Steps will return mock data until files available |
| Step 2 dropdown values | Membrane/Catalyst CSV headers needed | Can use hardcoded list initially |
| Step 4 CAPEX computation | CAPEX library CSVs needed | Returns mock data until available |

"""add min_tier_slug to catalysts/membranes and seed system records from CSV

Revision ID: a1b2c3d4e5f6
Revises: 606f5d7c1d7c
Create Date: 2026-03-30 00:00:00.000000

"""
from __future__ import annotations

import json
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '606f5d7c1d7c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# ---------------------------------------------------------------------------
# System catalysts — from Model Database Input/Catalyst Library/Catalysts_Properties.csv
# ---------------------------------------------------------------------------
_CATALYSTS = [
    {
        "name": "Amplifier",
        "exchange_current_298k": 1.00e-10,
        "hfr_growth_constant": 4.00e-07,
        "initial_loading": 1.5,
        "peak_dissolution": 6.40e-04,
        "contact_resistance": 0.03,
        "exchange_current_inf_60c": 4.00e-08,
        "potential_step_dissolution": 0.001,
        "shutdown_degradation_factor": 0.9976,
    },
    {
        "name": "Defended Iridium",
        "exchange_current_298k": 6.70e-07,
        "hfr_growth_constant": 6.00e-07,
        "initial_loading": 3.0,
        "peak_dissolution": 7.80e-03,
        "contact_resistance": 0.04,
        "exchange_current_inf_60c": 1.80e-04,
        "potential_step_dissolution": 0.0078,
        "shutdown_degradation_factor": 0.9976,
    },
    {
        "name": "Iridium",
        "exchange_current_298k": 6.70e-07,
        "hfr_growth_constant": 1.20e-06,
        "initial_loading": 3.0,
        "peak_dissolution": 7.80e-03,
        "contact_resistance": 0.04,
        "exchange_current_inf_60c": 1.80e-04,
        "potential_step_dissolution": 0.0078,
        "shutdown_degradation_factor": 0.993,
    },
]

# ---------------------------------------------------------------------------
# System membranes — from Model Database Input/Membrane Library/Membranes data.csv
# Each entry groups all FRR rows for one membrane name.
# ---------------------------------------------------------------------------
_MEMBRANES = [
    {
        "name": "Nafion 115",
        "initial_thickness_cm": 0.0125,
        "density_g_per_cm3": 1.97,
        "frr_data": [
            {"temperature_k": 333, "current_density": 1, "frr": 3.50e-07},
            {"temperature_k": 333, "current_density": 2, "frr": 2.10e-07},
            {"temperature_k": 333, "current_density": 3, "frr": 2.00e-07},
            {"temperature_k": 333, "current_density": 4, "frr": 1.90e-07},
            {"temperature_k": 343, "current_density": 1, "frr": 5.00e-07},
            {"temperature_k": 343, "current_density": 2, "frr": 3.20e-07},
            {"temperature_k": 343, "current_density": 3, "frr": 3.00e-07},
            {"temperature_k": 343, "current_density": 4, "frr": 2.50e-07},
            {"temperature_k": 353, "current_density": 1, "frr": 7.00e-07},
            {"temperature_k": 353, "current_density": 2, "frr": 4.00e-07},
            {"temperature_k": 353, "current_density": 3, "frr": 3.80e-07},
            {"temperature_k": 353, "current_density": 4, "frr": 3.00e-07},
        ],
    },
    {
        "name": "Nafion 117",
        "initial_thickness_cm": 0.018,
        "density_g_per_cm3": 1.97,
        "frr_data": [
            {"temperature_k": 333, "current_density": 1, "frr": 3.50e-07},
            {"temperature_k": 333, "current_density": 2, "frr": 2.00e-07},
            {"temperature_k": 333, "current_density": 3, "frr": 1.90e-07},
            {"temperature_k": 333, "current_density": 4, "frr": 1.90e-07},
            {"temperature_k": 343, "current_density": 1, "frr": 5.00e-07},
            {"temperature_k": 343, "current_density": 2, "frr": 3.20e-07},
            {"temperature_k": 343, "current_density": 3, "frr": 3.00e-07},
            {"temperature_k": 343, "current_density": 4, "frr": 2.50e-07},
            {"temperature_k": 353, "current_density": 1, "frr": 7.00e-07},
            {"temperature_k": 353, "current_density": 2, "frr": 4.00e-07},
            {"temperature_k": 353, "current_density": 3, "frr": 3.80e-07},
            {"temperature_k": 353, "current_density": 4, "frr": 3.00e-07},
        ],
    },
    {
        "name": "Nafion 212",
        "initial_thickness_cm": 0.005,
        "density_g_per_cm3": 1.97,
        "frr_data": [
            {"temperature_k": 333, "current_density": 1, "frr": 2.50e-07},
            {"temperature_k": 333, "current_density": 2, "frr": 1.70e-07},
            {"temperature_k": 333, "current_density": 3, "frr": 1.60e-07},
            {"temperature_k": 333, "current_density": 4, "frr": 1.50e-07},
            {"temperature_k": 343, "current_density": 1, "frr": 5.00e-07},
            {"temperature_k": 343, "current_density": 2, "frr": 3.20e-07},
            {"temperature_k": 343, "current_density": 3, "frr": 1.80e-07},
            {"temperature_k": 343, "current_density": 4, "frr": 1.70e-07},
            {"temperature_k": 353, "current_density": 1, "frr": 7.00e-07},
            {"temperature_k": 353, "current_density": 2, "frr": 4.00e-07},
            {"temperature_k": 353, "current_density": 3, "frr": 2.00e-07},
            {"temperature_k": 353, "current_density": 4, "frr": 1.90e-07},
        ],
    },
    {
        "name": "Gore 80",
        "initial_thickness_cm": 0.008,
        "density_g_per_cm3": 1.97,
        "frr_data": [
            {"temperature_k": 333, "current_density": 1, "frr": 3.50e-07},
            {"temperature_k": 333, "current_density": 2, "frr": 2.10e-07},
            {"temperature_k": 333, "current_density": 3, "frr": 2.00e-07},
            {"temperature_k": 333, "current_density": 4, "frr": 1.90e-07},
            {"temperature_k": 353, "current_density": 1, "frr": 5.00e-07},
            {"temperature_k": 353, "current_density": 2, "frr": 3.20e-07},
            {"temperature_k": 353, "current_density": 3, "frr": 3.00e-07},
            {"temperature_k": 353, "current_density": 4, "frr": 2.50e-07},
        ],
    },
]


def upgrade() -> None:
    # Asegurar que `is_system` existe en catalysts y membranes ANTES del INSERT.
    # Históricamente esta columna se agregaba por fuera de alembic (manualmente
    # en master), causando que esta migración fallara en DBs limpias (ej. db-test).
    # IF NOT EXISTS hace el ALTER idempotente para DBs que ya la tienen.
    op.execute(
        "ALTER TABLE catalysts ADD COLUMN IF NOT EXISTS is_system BOOLEAN NOT NULL DEFAULT false"
    )
    op.execute(
        "ALTER TABLE membranes ADD COLUMN IF NOT EXISTS is_system BOOLEAN NOT NULL DEFAULT false"
    )

    op.add_column(
        "catalysts",
        sa.Column("min_tier_slug", sa.Text(), nullable=True),
    )
    op.add_column(
        "membranes",
        sa.Column("min_tier_slug", sa.Text(), nullable=True),
    )

    conn = op.get_bind()

    for cat in _CATALYSTS:
        conn.execute(
            sa.text(
                """
                INSERT INTO catalysts (
                    id, name, exchange_current_298k, hfr_growth_constant,
                    initial_loading, peak_dissolution, contact_resistance,
                    exchange_current_inf_60c, potential_step_dissolution,
                    shutdown_degradation_factor, is_system, min_tier_slug,
                    created_at, updated_at
                ) VALUES (
                    :id, :name, :exchange_current_298k, :hfr_growth_constant,
                    :initial_loading, :peak_dissolution, :contact_resistance,
                    :exchange_current_inf_60c, :potential_step_dissolution,
                    :shutdown_degradation_factor, true, null,
                    now(), now()
                )
                ON CONFLICT (name) DO NOTHING
                """
            ),
            {"id": str(uuid.uuid4()), **cat},
        )

    for mem in _MEMBRANES:
        conn.execute(
            sa.text(
                """
                INSERT INTO membranes (
                    id, name, initial_thickness_cm, density_g_per_cm3,
                    frr_data, is_system, min_tier_slug, created_at, updated_at
                ) VALUES (
                    :id, :name, :initial_thickness_cm, :density_g_per_cm3,
                    CAST(:frr_data AS JSONB), true, null, now(), now()
                )
                ON CONFLICT (name) DO NOTHING
                """
            ),
            {
                "id": str(uuid.uuid4()),
                "name": mem["name"],
                "initial_thickness_cm": mem["initial_thickness_cm"],
                "density_g_per_cm3": mem["density_g_per_cm3"],
                "frr_data": json.dumps(mem["frr_data"]),
            },
        )


def downgrade() -> None:
    op.drop_column("membranes", "min_tier_slug")
    op.drop_column("catalysts", "min_tier_slug")

"""add_optimization_tables

Adds three tables for the plant optimization module (Module 2):
  - session_optimization_runs  — top-level orchestrator per session
  - optimization_runs          — one run per scenario+config combination
  - optimization_cases         — individual parameter-sweep cases per run

Revision ID: b2c3d4e5f6a1
Revises: a1b2c3d4e5f6
Create Date: 2026-04-13 00:00:00.000000

# Cyclomatic complexity: 1 (linear upgrade / downgrade)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "b2c3d4e5f6a1"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. session_optimization_runs — must be created first because
    #    optimization_runs holds a FK that references it.
    # ------------------------------------------------------------------
    op.create_table(
        "session_optimization_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sessions.id"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("objective", sa.Text(), server_default="min_lcoh", nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=True),
        sa.Column("total_runs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("runs_completed", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "best_promoted_scenario_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scenarios.id"),
            nullable=True,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # ------------------------------------------------------------------
    # 2. optimization_runs
    #    NOTE: best_case_id is intentionally a plain UUID column with
    #    NO ForeignKey constraint (avoids circular dependency with
    #    optimization_cases and simplifies bulk inserts).
    # ------------------------------------------------------------------
    op.create_table(
        "optimization_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "scenario_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scenarios.id"),
            nullable=False,
        ),
        sa.Column(
            "session_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("session_optimization_runs.id"),
            nullable=True,
        ),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("objective", sa.Text(), server_default="min_lcoh", nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=True),
        sa.Column("total_cases", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completed_cases", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failed_cases", sa.Integer(), server_default="0", nullable=False),
        # Plain UUID — no FK constraint (see note above)
        sa.Column("best_case_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "promoted_scenario_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scenarios.id"),
            nullable=True,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # ------------------------------------------------------------------
    # 3. optimization_cases — FK to optimization_runs (must come last).
    # ------------------------------------------------------------------
    op.create_table(
        "optimization_cases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("optimization_runs.id"),
            nullable=False,
        ),
        sa.Column("membrane_name", sa.Text(), nullable=False),
        sa.Column("cathode_pressure_bar", sa.Numeric(), nullable=False),
        sa.Column("n_stacks_per_train", sa.Integer(), nullable=False),
        sa.Column("n_trains", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("lcoh_usd_per_kg", sa.Numeric(), nullable=True),
        sa.Column("nav_musd", sa.Numeric(), nullable=True),
        sa.Column("result_summary", postgresql.JSONB(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("celery_task_id", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    # Drop in reverse order of creation (child tables first).
    op.drop_table("optimization_cases")
    op.drop_table("optimization_runs")
    op.drop_table("session_optimization_runs")

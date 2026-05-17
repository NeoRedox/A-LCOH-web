"""optimization promoted-completed partial index

Revision ID: f1g2h3i4j5k6
Revises: 8a83fdf56b1f
Create Date: 2026-05-17
"""
from __future__ import annotations

from alembic import op

revision = "f1g2h3i4j5k6"
down_revision = "8a83fdf56b1f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_opt_runs_promoted_completed "
        "ON optimization_runs (promoted_scenario_id) "
        "WHERE status = 'completed'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_opt_runs_promoted_completed")

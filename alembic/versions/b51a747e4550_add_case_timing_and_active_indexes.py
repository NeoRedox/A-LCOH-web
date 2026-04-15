"""add case timing and active indexes

Revision ID: b51a747e4550
Revises: c3d4e5f6a7b8
Create Date: 2026-04-15 01:20:53.114602

"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b51a747e4550'
down_revision: str = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add started_at/completed_at to optimization_cases and 3 performance indexes.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1) (DDL)
    """
    op.add_column(
        "optimization_cases",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "optimization_cases",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_optimization_runs_active "
        "ON optimization_runs (status) "
        "WHERE status IN ('pending','running','finalizing')"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_session_optimization_runs_active "
        "ON session_optimization_runs (status) "
        "WHERE status IN ('pending','running','finalizing')"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_optimization_cases_run_status "
        "ON optimization_cases (run_id, status)"
    )


def downgrade() -> None:
    """Reverse upgrade — drop 3 indexes and 2 columns.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1) (DDL)
    """
    op.execute("DROP INDEX IF EXISTS ix_optimization_cases_run_status")
    op.execute("DROP INDEX IF EXISTS ix_session_optimization_runs_active")
    op.execute("DROP INDEX IF EXISTS ix_optimization_runs_active")
    op.drop_column("optimization_cases", "completed_at")
    op.drop_column("optimization_cases", "started_at")

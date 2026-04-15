"""optimization guardrails indices

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""
from __future__ import annotations

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None

ACTIVE_STATES = "('validating','meshing','executing','selecting','promoting','dispatching','orchestrating','finalizing')"


def upgrade() -> None:
    # Partial index on active FSM states (used by banner + user-lock query)
    op.execute(f"""
        CREATE INDEX IF NOT EXISTS ix_opt_runs_active
        ON optimization_runs (scenario_id)
        WHERE status IN {ACTIVE_STATES}
    """)
    op.execute(f"""
        CREATE INDEX IF NOT EXISTS ix_session_opt_runs_active
        ON session_optimization_runs (session_id)
        WHERE status IN {ACTIVE_STATES}
    """)
    # Watchdog per-state timeout scan
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_opt_runs_state_entered
        ON optimization_runs (status, state_entered_at)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_session_opt_runs_state_entered
        ON session_optimization_runs (status, state_entered_at)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_session_opt_runs_state_entered")
    op.execute("DROP INDEX IF EXISTS ix_opt_runs_state_entered")
    op.execute("DROP INDEX IF EXISTS ix_session_opt_runs_active")
    op.execute("DROP INDEX IF EXISTS ix_opt_runs_active")

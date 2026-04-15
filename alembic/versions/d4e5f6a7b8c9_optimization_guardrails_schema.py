"""optimization guardrails schema

Revision ID: d4e5f6a7b8c9
Revises: fe789eb68a5a
Create Date: 2026-04-15
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d4e5f6a7b8c9"
down_revision = "fe789eb68a5a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. optimization_runs: new columns
    op.add_column("optimization_runs", sa.Column(
        "state_entered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("optimization_runs", sa.Column(
        "error_code", sa.String(48), nullable=True))
    op.add_column("optimization_runs", sa.Column(
        "error_details", postgresql.JSONB(), nullable=True))
    op.add_column("optimization_runs", sa.Column(
        "cache_stats", postgresql.JSONB(), nullable=True))

    # 2. session_optimization_runs: new columns
    op.add_column("session_optimization_runs", sa.Column(
        "state_entered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("session_optimization_runs", sa.Column(
        "error_code", sa.String(48), nullable=True))
    op.add_column("session_optimization_runs", sa.Column(
        "error_details", postgresql.JSONB(), nullable=True))

    # 3. soft-delete columns
    op.add_column("sessions", sa.Column(
        "deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("scenarios", sa.Column(
        "deleted_at", sa.DateTime(timezone=True), nullable=True))

    # 4. Backfill state_entered_at from updated_at for existing rows
    op.execute("UPDATE optimization_runs SET state_entered_at = updated_at "
               "WHERE state_entered_at IS NULL")
    op.execute("UPDATE session_optimization_runs SET state_entered_at = updated_at "
               "WHERE state_entered_at IS NULL")

    # 5. Map legacy status values to new FSM states
    op.execute("UPDATE optimization_runs SET status = 'created' WHERE status = 'pending'")
    op.execute("UPDATE optimization_runs SET status = 'executing' WHERE status = 'running'")
    op.execute("UPDATE optimization_runs SET status = 'selecting' WHERE status = 'finalizing'")
    op.execute("UPDATE session_optimization_runs SET status = 'created' WHERE status = 'pending'")
    op.execute("UPDATE session_optimization_runs SET status = 'orchestrating' WHERE status = 'running'")
    op.execute("UPDATE session_optimization_runs SET status = 'finalizing' WHERE status = 'finalizing'")

    # 6. Seed tier.max_scenarios only where currently NULL
    op.execute("UPDATE tiers SET max_scenarios = 1 WHERE slug = 'free' AND max_scenarios IS NULL")
    op.execute("UPDATE tiers SET max_scenarios = 3 WHERE slug = 'pro' AND max_scenarios IS NULL")
    op.execute("UPDATE tiers SET max_scenarios = 8 WHERE slug = 'plus' AND max_scenarios IS NULL")
    # 'ultra' stays NULL (unlimited)


def downgrade() -> None:
    op.drop_column("scenarios", "deleted_at")
    op.drop_column("sessions", "deleted_at")
    op.drop_column("session_optimization_runs", "error_details")
    op.drop_column("session_optimization_runs", "error_code")
    op.drop_column("session_optimization_runs", "state_entered_at")
    op.drop_column("optimization_runs", "cache_stats")
    op.drop_column("optimization_runs", "error_details")
    op.drop_column("optimization_runs", "error_code")
    op.drop_column("optimization_runs", "state_entered_at")
    # Legacy status map and tier seed are left as-is on downgrade
    # (non-destructive: seed only touched NULLs).

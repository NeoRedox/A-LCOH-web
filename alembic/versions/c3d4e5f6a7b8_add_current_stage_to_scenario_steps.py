"""add_current_stage_to_scenario_steps

Adds current_stage (nullable integer) to scenario_steps to track which
engine stage is actively running, enabling real-time progress feedback
in the UI via polling.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a1
Create Date: 2026-04-14 00:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scenario_steps",
        sa.Column("current_stage", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scenario_steps", "current_stage")

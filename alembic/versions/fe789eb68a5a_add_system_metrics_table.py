"""add system metrics table

Revision ID: fe789eb68a5a
Revises: b51a747e4550
Create Date: 2026-04-15 01:25:59.999271

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "fe789eb68a5a"
down_revision: Union[str, None] = "b51a747e4550"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create key/value metrics table with computed_at timestamp.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1) (DDL)
    """
    op.create_table(
        "system_metrics",
        sa.Column("key", sa.String(64), primary_key=True, nullable=False),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
    )


def downgrade() -> None:
    """Drop system_metrics table.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1) (DDL)
    """
    op.drop_table("system_metrics")

"""scenarios_session_id_nullable

Afloja el constraint NOT NULL en scenarios.session_id para alinear el schema
con el modelo SQLAlchemy (app/models/scenario.py:30, nullable=True) y con el
spec del producto: usuarios Free crean escenarios sueltos (sin Session).

Revision ID: 1a2b3c4d5e6f
Revises: 0f4748f722ac
Create Date: 2026-05-07
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '1a2b3c4d5e6f'
down_revision: Union[str, None] = '0f4748f722ac'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "scenarios",
        "session_id",
        existing_type=sa.dialects.postgresql.UUID(as_uuid=True),
        nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "scenarios",
        "session_id",
        existing_type=sa.dialects.postgresql.UUID(as_uuid=True),
        nullable=False,
    )

"""add owner_id to catalysts/membranes; per-owner uniqueness; backfill system

Revision ID: a7b8c9d0e1f2
Revises: f1g2h3i4j5k6
Create Date: 2026-05-25 00:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, None] = "f1g2h3i4j5k6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _upgrade_table(table: str) -> None:
    # 1) Backfill: todo lo existente es catálogo admin → system, sin dueño.
    op.add_column(table, sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        f"fk_{table}_owner", table, "users",
        ["owner_id"], ["id"], ondelete="CASCADE",
    )
    op.execute(f"UPDATE {table} SET is_system = true, owner_id = NULL")

    # 2) Reemplazar unicidad global de name por índices parciales.
    op.drop_constraint(f"{table}_name_key", table, type_="unique")
    op.create_index(
        f"uq_{table}_system_name", table, ["name"],
        unique=True, postgresql_where=sa.text("is_system"),
    )
    op.create_index(
        f"uq_{table}_owner_name", table, ["owner_id", "name"],
        unique=True, postgresql_where=sa.text("NOT is_system"),
    )

    # 3) Invariante is_system ⇔ owner_id NULL.
    op.create_check_constraint(
        f"ck_{table}_is_system_owner", table,
        "(is_system AND owner_id IS NULL) OR (NOT is_system AND owner_id IS NOT NULL)",
    )


def _downgrade_table(table: str) -> None:
    # PRECONDITION: recreating the global UNIQUE on `name` will fail if two owners
    # hold private items with the same name (an inherent consequence of removing
    # per-owner uniqueness). Downgrades are dev-only and blocked in HML/PROD by safety.py.
    op.drop_constraint(f"ck_{table}_is_system_owner", table, type_="check")
    op.drop_index(f"uq_{table}_owner_name", table_name=table)
    op.drop_index(f"uq_{table}_system_name", table_name=table)
    op.create_unique_constraint(f"{table}_name_key", table, ["name"])
    op.drop_constraint(f"fk_{table}_owner", table, type_="foreignkey")
    op.drop_column(table, "owner_id")


def upgrade() -> None:
    _upgrade_table("catalysts")
    _upgrade_table("membranes")


def downgrade() -> None:
    _downgrade_table("membranes")
    _downgrade_table("catalysts")

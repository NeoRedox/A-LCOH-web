"""enable RLS + ownership policies on catalysts/membranes

Revision ID: f3e4d5c6b7a8
Revises: a7b8c9d0e1f2
Create Date: 2026-05-25 00:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "f3e4d5c6b7a8"
down_revision: Union[str, None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SELECT_USING = (
    "current_setting('app.is_admin', true)::boolean IS TRUE "
    "OR is_system "
    "OR owner_id = nullif(current_setting('app.user_id', true), '')::uuid"
)
_WRITE_PRED = (
    "current_setting('app.is_admin', true)::boolean IS TRUE "
    "OR (NOT is_system AND owner_id = nullif(current_setting('app.user_id', true), '')::uuid)"
)


def _enable(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    # NOT 'FORCE': the owner role (lcoh) must keep bypassing RLS so migrations,
    # seeds, the worker, and the owner-connected test suite are unaffected.
    op.execute(f"CREATE POLICY {table}_rls_select ON {table} FOR SELECT USING ({_SELECT_USING})")
    op.execute(
        f"CREATE POLICY {table}_rls_modify ON {table} FOR ALL "
        f"USING ({_WRITE_PRED}) WITH CHECK ({_WRITE_PRED})"
    )


def _disable(table: str) -> None:
    op.execute(f"DROP POLICY IF EXISTS {table}_rls_modify ON {table}")
    op.execute(f"DROP POLICY IF EXISTS {table}_rls_select ON {table}")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")


def upgrade() -> None:
    _enable("catalysts")
    _enable("membranes")


def downgrade() -> None:
    _disable("membranes")
    _disable("catalysts")

"""add catalyst cost columns (cost_usd_per_g, recycling_fraction) + backfill system catalysts

Lets a catalyst carry its own price so user-created catalysts enter the CAPEX/LCOH
calculation. Backfills the 3 system catalysts from the refcode cost libraries.
See docs/superpowers/specs/2026-05-26-catalyst-pricing-design.md.

Revision ID: c4d5e6f7a8b9
Revises: f3e4d5c6b7a8
Create Date: 2026-05-26

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4d5e6f7a8b9"
down_revision: Union[str, None] = "f3e4d5c6b7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (cost_usd_per_g, recycling_fraction) from "Model Database Input/CAPEX library/
# Catalyst cost library/{name} Cost Library.csv": cost = Total row
# "Cost by gram of catalyst ($USD/g)"; recycling = first row of "Recycling (-)".
_SYSTEM_COSTS: dict[str, tuple[float, float]] = {
    "Iridium": (204.0, 0.85),
    "Defended Iridium": (204.0, 0.8),
    "Amplifier": (90.0, 0.95),
}


def upgrade() -> None:
    op.add_column(
        "catalysts",
        sa.Column(
            "cost_usd_per_g", sa.Float(), nullable=True,
            comment="All-in catalyst cost (USD/g), refcode 'Cost by gram of catalyst'. "
                    "NULL = no price defined; fails closed at run time.",
        ),
    )
    op.add_column(
        "catalysts",
        sa.Column(
            "recycling_fraction", sa.Float(), nullable=True,
            comment="Recovery fraction at stack replacement (0-1), refcode 'Recycling (-)'.",
        ),
    )

    # Backfill the system catalysts so existing scenarios keep producing the same
    # numbers (parity with the CSV cost-library path).
    stmt = sa.text(
        "UPDATE catalysts SET cost_usd_per_g = :cost, recycling_fraction = :rec "
        "WHERE name = :name AND is_system IS true"
    )
    bind = op.get_bind()
    for name, (cost, rec) in _SYSTEM_COSTS.items():
        bind.execute(stmt, {"cost": cost, "rec": rec, "name": name})


def downgrade() -> None:
    op.drop_column("catalysts", "recycling_fraction")
    op.drop_column("catalysts", "cost_usd_per_g")

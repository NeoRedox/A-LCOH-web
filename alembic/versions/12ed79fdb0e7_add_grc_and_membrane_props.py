"""add grc and membrane props

Revision ID: 12ed79fdb0e7
Revises: 1a2b3c4d5e6f
Create Date: 2026-05-11

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "12ed79fdb0e7"
down_revision: Union[str, None] = "1a2b3c4d5e6f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # catalysts: 2 nullable GRC columns
    op.add_column(
        "catalysts",
        sa.Column(
            "grc_thickness_cm3_per_mg",
            sa.Float(),
            nullable=True,
            comment="GRC layer thickness (cm3/mg Pt). NULL = no GRC capability.",
        ),
    )
    op.add_column(
        "catalysts",
        sa.Column(
            "grc_kinetic_constant",
            sa.Float(),
            nullable=True,
            comment="H2 recombination kinetic constant. NULL = no GRC capability.",
        ),
    )

    # membranes: 2 NOT NULL columns with server defaults
    op.add_column(
        "membranes",
        sa.Column(
            "f_mass_fraction",
            sa.Float(),
            nullable=False,
            server_default="0.5",
            comment="Fluorine mass fraction (dimensionless). Nafion/PFSA: 0.5.",
        ),
    )
    op.add_column(
        "membranes",
        sa.Column(
            "water_content_lambda",
            sa.Float(),
            nullable=False,
            server_default="22.0",
            comment="Water content lambda (mol H2O / mol SO3H). Fully hydrated Nafion: 22.",
        ),
    )

    # Seed GRC values for the three catalysts that have recombination capability.
    # UPDATEs that match 0 rows (catalyst not present) are silent — no error.
    op.execute(
        "UPDATE catalysts "
        "SET grc_thickness_cm3_per_mg = 6e-5, grc_kinetic_constant = 5.0 "
        "WHERE name = 'Defended Iridium'"
    )
    op.execute(
        "UPDATE catalysts "
        "SET grc_thickness_cm3_per_mg = 6e-5, grc_kinetic_constant = 2.5 "
        "WHERE name = 'Iridium'"
    )
    op.execute(
        "UPDATE catalysts "
        "SET grc_thickness_cm3_per_mg = 12e-5, grc_kinetic_constant = 6.0 "
        "WHERE name = 'Amplifier'"
    )


def downgrade() -> None:
    op.drop_column("membranes", "water_content_lambda")
    op.drop_column("membranes", "f_mass_fraction")
    op.drop_column("catalysts", "grc_kinetic_constant")
    op.drop_column("catalysts", "grc_thickness_cm3_per_mg")

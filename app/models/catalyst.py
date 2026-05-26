"""Catalyst model — stores electrochemical properties for PEM electrolysis catalysts.

Replaces the CSV file at Model Database Input/Catalyst Library/Catalysts_Properties.csv.

Cyclomatic complexity: 0 (data class, no logic)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Catalyst(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "catalysts"

    name: Mapped[str] = mapped_column(Text, nullable=False)
    exchange_current_298k: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Exchange current at 298 K (A/cm2)"
    )
    hfr_growth_constant: Mapped[float] = mapped_column(
        Float, nullable=False, comment="HFR growth constant (ohm*cm4/Ah)"
    )
    initial_loading: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Initial Loading (mg/cm2)"
    )
    peak_dissolution: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Peak dissolution (ug/h/cm2)"
    )
    contact_resistance: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Contact resistance (ohm*cm2)"
    )
    exchange_current_inf_60c: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Exchange current at inf loading 60C (A/cm2)"
    )
    potential_step_dissolution: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Potential step dissolution (ug/cm2)"
    )
    shutdown_degradation_factor: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Shutdown degradation factor (ohm*cm2/shutdown)"
    )
    grc_thickness_cm3_per_mg: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True, default=None,
        comment="GRC layer thickness (cm3/mg Pt). NULL = no GRC capability."
    )
    grc_kinetic_constant: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True, default=None,
        comment="H2 recombination kinetic constant. NULL = no GRC capability."
    )
    cost_usd_per_g: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True, default=None,
        comment="All-in catalyst cost (USD/g), refcode 'Cost by gram of catalyst'. "
                "NULL = no price defined; fails closed at run time."
    )
    recycling_fraction: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True, default=None,
        comment="Recovery fraction at stack replacement (0-1), refcode 'Recycling (-)'."
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false",
        comment="True = shipped with the platform, read-only. False = user-created, editable."
    )
    min_tier_slug: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, default=None,
        comment="Minimum tier slug required to see/use this catalyst. NULL = visible to all."
    )
    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True, default=None,
        comment="NULL = system item (admin-created). Set = private to this user.",
    )

    __table_args__ = (
        CheckConstraint(
            "(is_system AND owner_id IS NULL) OR (NOT is_system AND owner_id IS NOT NULL)",
            name="ck_catalysts_is_system_owner",
        ),
        Index(
            "uq_catalysts_system_name", "name",
            unique=True, postgresql_where=text("is_system"),
        ),
        Index(
            "uq_catalysts_owner_name", "owner_id", "name",
            unique=True, postgresql_where=text("NOT is_system"),
        ),
    )

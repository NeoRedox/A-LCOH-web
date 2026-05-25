"""Membrane model — stores physical properties and FRR data for PEM membranes.

Replaces the CSV file at Model Database Input/Membrane Library/Membranes data.csv.
FRR (Fluoride Release Rate) data is stored as JSONB array — each entry is a dict
with keys: temperature_k, current_density, frr.

Cyclomatic complexity: 0 (data class, no logic)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Membrane(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "membranes"

    name: Mapped[str] = mapped_column(Text, nullable=False)
    initial_thickness_cm: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Initial thickness (cm)"
    )
    density_g_per_cm3: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Membrane density (g/cm3)"
    )
    frr_data: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list,
        comment="Array of {temperature_k, current_density, frr} entries"
    )
    f_mass_fraction: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="0.5",
        comment="Fluorine mass fraction (dimensionless). Nafion/PFSA: 0.5."
    )
    water_content_lambda: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="22.0",
        comment="Water content lambda (mol H2O / mol SO3H). Fully hydrated Nafion: 22."
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false",
        comment="True = shipped with the platform, read-only. False = user-created, editable."
    )
    min_tier_slug: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, default=None,
        comment="Minimum tier slug required to see/use this membrane. NULL = visible to all."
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
            name="ck_membranes_is_system_owner",
        ),
        Index(
            "uq_membranes_system_name", "name",
            unique=True, postgresql_where=text("is_system"),
        ),
        Index(
            "uq_membranes_owner_name", "owner_id", "name",
            unique=True, postgresql_where=text("NOT is_system"),
        ),
    )

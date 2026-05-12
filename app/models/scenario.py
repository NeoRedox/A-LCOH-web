"""Scenario model."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.artifact import Artifact
    from app.models.job import Job
    from app.models.optimization_run import OptimizationRun
    from app.models.scenario_step import ScenarioStep
    from app.models.session import Session
    from app.models.user import User


class Scenario(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "scenarios"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessions.id"), nullable=True
    )
    name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, server_default="draft", nullable=False)
    # Source channel: 'web' (wizard UI) or 'api' (REST API). See migration 8a83fdf56b1f.
    source: Mapped[str] = mapped_column(Text, server_default="web", nullable=False)
    current_step: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    method_version: Mapped[str] = mapped_column(Text, server_default="1.0.0", nullable=False)
    # TODO 2026-03-10: Populate when running steps for reproducibility tracking
    engine_version_hash: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # TODO 2026-03-10: Supports scenario branching (not yet implemented). Remove if descoped.
    parent_scenario_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=True
    )

    # KPI columns
    final_lcoh_usd_per_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    final_capex_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    final_h2_kg_per_year: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    final_efficiency_kwh_per_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)

    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    user: Mapped[User] = relationship(back_populates="scenarios")
    session: Mapped[Optional[Session]] = relationship(back_populates="scenarios")
    parent_scenario: Mapped[Optional[Scenario]] = relationship(
        remote_side="Scenario.id", back_populates="child_scenarios"
    )
    child_scenarios: Mapped[list[Scenario]] = relationship(back_populates="parent_scenario")
    steps: Mapped[list[ScenarioStep]] = relationship(back_populates="scenario")
    # TODO 2026-03-10: Job relationship unused — Celery infrastructure not yet active
    jobs: Mapped[list[Job]] = relationship(back_populates="scenario")
    artifacts: Mapped[list[Artifact]] = relationship(back_populates="scenario")
    optimization_runs: Mapped[list[OptimizationRun]] = relationship(
        foreign_keys="[OptimizationRun.scenario_id]",
        back_populates="scenario",
    )

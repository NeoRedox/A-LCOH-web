"""Optimization models: OptimizationRun and OptimizationCase.

Cyclomatic complexity: 0 (declarative models)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.scenario import Scenario
    from app.models.session_optimization import SessionOptimizationRun


class OptimizationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "optimization_runs"

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=False,
    )
    session_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("session_optimization_runs.id"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False,
    )
    objective: Mapped[str] = mapped_column(
        Text, server_default="min_lcoh", nullable=False,
    )
    config: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    total_cases: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    completed_cases: Mapped[int] = mapped_column(
        Integer, server_default="0", nullable=False,
    )
    failed_cases: Mapped[int] = mapped_column(
        Integer, server_default="0", nullable=False,
    )
    best_case_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), nullable=True,
    )
    promoted_scenario_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=True,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    state_entered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    error_code: Mapped[Optional[str]] = mapped_column(
        String(48), nullable=True,
    )
    error_details: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSONB, nullable=True,
    )
    cache_stats: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSONB, nullable=True,
    )

    # Relationships
    scenario: Mapped[Scenario] = relationship(
        foreign_keys=[scenario_id], back_populates="optimization_runs",
    )
    promoted_scenario: Mapped[Optional[Scenario]] = relationship(
        foreign_keys=[promoted_scenario_id],
    )
    session_run: Mapped[Optional[SessionOptimizationRun]] = relationship(
        back_populates="runs",
    )
    cases: Mapped[list[OptimizationCase]] = relationship(
        back_populates="run", cascade="all, delete-orphan",
    )


class OptimizationCase(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "optimization_cases"

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("optimization_runs.id"), nullable=False,
    )
    membrane_name: Mapped[str] = mapped_column(Text, nullable=False)
    cathode_pressure_bar: Mapped[float] = mapped_column(Numeric, nullable=False)
    n_stacks_per_train: Mapped[int] = mapped_column(Integer, nullable=False)
    n_trains: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False,
    )
    lcoh_usd_per_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    nav_musd: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    result_summary: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSONB, nullable=True,
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    celery_task_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    # Relationships
    run: Mapped[OptimizationRun] = relationship(back_populates="cases")

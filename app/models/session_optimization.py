"""SessionOptimizationRun model — orchestrates Module 2.

Cyclomatic complexity: 0 (declarative model)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.optimization_run import OptimizationRun
    from app.models.scenario import Scenario
    from app.models.session import Session


class SessionOptimizationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "session_optimization_runs"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessions.id"), nullable=False,
    )
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False,
    )
    objective: Mapped[str] = mapped_column(
        Text, server_default="min_lcoh", nullable=False,
    )
    config: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    total_runs: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    runs_completed: Mapped[int] = mapped_column(
        Integer, server_default="0", nullable=False,
    )
    best_promoted_scenario_id: Mapped[Optional[uuid.UUID]] = mapped_column(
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

    # Relationships
    session: Mapped[Session] = relationship()
    best_promoted_scenario: Mapped[Optional[Scenario]] = relationship()
    runs: Mapped[list[OptimizationRun]] = relationship(back_populates="session_run")

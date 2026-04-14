"""ScenarioStep model."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.artifact import Artifact
    from app.models.job import Job
    from app.models.scenario import Scenario


class ScenarioStep(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "scenario_steps"
    __table_args__ = (
        UniqueConstraint("scenario_id", "step_number"),
        CheckConstraint("step_number BETWEEN 1 AND 6", name="ck_step_number_range"),
    )

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=False
    )
    step_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, server_default="disabled", nullable=False)
    input_draft: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    input_snapshot: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    output_summary: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    commit_hash: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # TODO 2026-03-10: engine_version_hash never populated — for reproducibility tracking
    engine_version_hash: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ended_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    committed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    current_stage: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Relationships
    scenario: Mapped[Scenario] = relationship(back_populates="steps")
    jobs: Mapped[list[Job]] = relationship(back_populates="step")
    artifacts: Mapped[list[Artifact]] = relationship(back_populates="step")

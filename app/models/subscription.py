"""Subscription model — links a user to a tier via a gateway payment."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.tier import Tier
    from app.models.user import User


class Subscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One subscription record per payment attempt.

    gateway_ref: session_id returned by the payment gateway.
    Unique constraint prevents double activation.
    status: pending → active | cancelled | past_due

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    __tablename__ = "subscriptions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    tier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tiers.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False
    )  # pending | active | cancelled | past_due
    gateway_ref: Mapped[Optional[str]] = mapped_column(
        Text, unique=True, nullable=True
    )
    current_period_end: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    mode: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )  # "onetime" | "recurring"
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )
    stripe_subscription_id: Mapped[Optional[str]] = mapped_column(
        Text, unique=True, nullable=True
    )

    user: Mapped["User"] = relationship(back_populates="subscriptions")
    tier: Mapped["Tier"] = relationship()

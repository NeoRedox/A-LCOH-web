"""Tier model — defines subscription plans configured by admins."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import Boolean, Integer, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Tier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A subscription plan tier.

    rank: higher number = more privileged. free=0, pro=10, enterprise=20.
    require_tier("pro") passes if user_tier.rank >= required_tier.rank.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    __tablename__ = "tiers"

    slug: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    price_usd_month: Mapped[float] = mapped_column(
        Numeric, server_default="0", nullable=False
    )
    rank: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    max_scenarios: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_runs_month: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, server_default="true", nullable=False
    )
    stripe_price_id_onetime: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )
    stripe_price_id_recurring: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )
